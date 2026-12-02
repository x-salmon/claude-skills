"""Turn raw statistics into a ranked list of problems. Messages carry counts and names, never cell values."""
from .common import pct

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
UNICODE_MESSAGES = {
    "nbsp": ("medium", "non-breaking or exotic space characters"),
    "zero_width": ("medium", "zero-width or bidirectional control characters"),
    "replacement_char": ("high", "U+FFFD replacement characters (bytes that were not valid in the file's encoding)"),
    "control_char": ("medium", "control characters"),
    "mojibake": ("high", "mojibake (UTF-8 text decoded as Latin-1/cp1252, for example '\u00c3\u00a9' for '\u00e9')"),
}


def _p(sev, column, code, message):
    return {"severity": sev, "column": column, "code": code, "message": message}


def _column_problems(c, rows):
    name, out = c["name"], []
    nonnull = c["non_null"]
    if rows and c["type"] == "null":
        out.append(_p("medium", name, "all_null", "every value is null or empty"))
        return out
    if c["type"] == "mixed":
        parts = ", ".join(f"{k} {pct(v, nonnull)}%" for k, v in c["kinds"].items())
        out.append(_p("high", name, "mixed_type", f"mixed types: {parts}"))
    nt = c.get("numeric_text", 0)
    if nt:
        strings = c["kinds"].get("string", 0)
        if strings == nt:
            out.append(_p("medium", name, "numeric_text",
                          f"numbers stored as text (currency, percent, thousands separators or quoted digits): "
                          f"{nt} of {nonnull} values"))
        else:
            out.append(_p("medium", name, "numeric_text", f"{nt} number-like values stored as text"))
    if c.get("leading_zero_text"):
        out.append(_p("low", name, "leading_zero",
                      f"{c['leading_zero_text']} digit strings with leading zeros kept as text (identifiers?)"))
    num = c.get("numeric") or {}
    out_info = num.get("outliers")
    if out_info and out_info.get("count"):
        tilde = "about " if out_info.get("estimated") else ""
        out.append(_p("medium", name, "outliers",
                      f"{tilde}{out_info['count']} IQR outliers ({out_info['low']} low, {out_info['high']} high; "
                      f"{out_info['extreme']} extreme) outside {out_info['lower_fence']:g}..{out_info['upper_fence']:g}"))
    d = c.get("date")
    if d:
        if d.get("format") == "mixed":
            out.append(_p("high", name, "mixed_date_format",
                          "dates use several formats: " + ", ".join(f"{k} ({v})" for k, v in d["formats"].items())))
        elif d.get("ambiguous"):
            out.append(_p("medium", name, "ambiguous_date",
                          f"day/month order cannot be determined ({d['format']}); no value has a day above 12"))
    for cat, count in (c.get("unicode") or {}).items():
        sev, text = UNICODE_MESSAGES[cat]
        out.append(_p(sev, name, cat, f"{count} values contain {text}"))
    if c.get("padded_whitespace"):
        out.append(_p("low", name, "padded_whitespace", f"{c['padded_whitespace']} values have leading or trailing whitespace"))
    if c["empties"] and c["empties"] < rows:
        out.append(_p("low", name, "empty_strings", f"{c['empties']} empty-string values (separate from {c['nulls']} nulls)"))
    if c["distinct_exact"] and c["distinct"] == 1 and nonnull >= 2 and c["nulls"] + c["empties"] == 0:
        out.append(_p("low", name, "constant", "every value is the same"))
    if c.get("repeated_values") and c.get("_primary_name"):
        out.append(_p("high", name, "duplicate_key_values",
                      f"key-like column has {c['repeated_values']} repeated values "
                      f"({c['repeated_extra_rows']} extra rows)" + ("" if c.get("repeats_exact") else " (lower bound)")))
    if "pii" in c:
        kinds = ", ".join(f"{k} {v}" for k, v in c["pii"]["kinds"].items()) or "by column name only"
        out.append(_p("low", name, "pii", f"looks like personal data ({kinds}); values withheld from this report"))
    return out


def build_table_problems(t, sampled):
    rows = t["rows_profiled"]
    out = []
    if t.get("stream_error"):
        out.append(_p("high", None, "stream_error", f"reading stopped early: {t['stream_error']}"))
    meta = t.get("meta", {})
    if rows == 0 and not t["columns"]:
        out.append(_p("high", None, "empty", "no data: the file or table is empty"))
        return out
    if rows == 0:
        out.append(_p("medium", None, "no_rows", "header present but no data rows"))
    rag = meta.get("ragged") or {}
    if rag.get("short") or rag.get("long"):
        out.append(_p("high", None, "ragged_rows",
                      f"{rag['short']} rows shorter and {rag['long']} rows longer than the header "
                      f"(max width {rag['max_width']}); first at line(s) {rag['examples']}"))
    if meta.get("parse_errors"):
        where = f" (lines {meta['error_lines']})" if meta.get("error_lines") else ""
        out.append(_p("high", None, "parse_errors", f"{meta['parse_errors']} records could not be parsed{where}"))
    for note in meta.get("header_notes") or []:
        out.append(_p("medium", None, "header", note))
    if meta.get("delimiter_detected") is False and len(t["columns"]) <= 1 and rows > 1:
        out.append(_p("low", None, "delimiter", "no delimiter found; treated as a single column"))
    dup = t["duplicate_rows"]
    if dup["count"]:
        scope = "in the sample" if sampled else ("among the first %d rows" % dup["capped_at"] if dup["capped_at"] else "")
        out.append(_p("medium", None, "duplicate_rows", f"{dup['count']} duplicate rows ({dup['pct']}%) {scope}".strip()))
    if t["empty_rows"] and t["kind"] == "rows":
        out.append(_p("low", None, "empty_rows", f"{t['empty_rows']} rows are entirely empty"))
    if t["candidate_keys"] == [] and rows >= 2 and t["kind"] == "rows" and not meta.get("primary_key"):
        out.append(_p("low", None, "no_key", "no column is unique and non-null: no single-column key"))
    for c in t["columns"]:
        out.extend(_column_problems(c, rows))
    out.sort(key=lambda p: SEVERITY_ORDER[p["severity"]])
    return out


def build_file_problems(info, tables):
    out = []
    enc = info.get("encoding")
    if enc and enc["method"] == "fallback":
        out.append(_p("high", None, "encoding_guess",
                      f"the file is not valid UTF-8; decoded as {enc['label']}. Pass --encoding to override"))
    le = info.get("line_endings")
    if le and le["mixed"]:
        out.append(_p("medium", None, "line_endings",
                      f"mixed line endings: {le['lf']} LF, {le['crlf']} CRLF, {le['cr']} CR"))
    if enc and enc["bom"] and enc["label"].startswith("UTF-8"):
        out.append(_p("low", None, "bom", "UTF-8 byte-order mark present (some tools show it as a stray first character)"))
    return out
