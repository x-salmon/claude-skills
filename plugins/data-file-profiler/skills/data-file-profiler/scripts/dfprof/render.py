"""Text and Markdown renderers for a profile dict."""
from .common import fmt_num, human_bytes


def _rows_text(t):
    if t["rows_exact"] and t["rows"] is not None:
        return f"{t['rows']:,} rows"
    est = t.get("rows_estimated")
    base = f"at least {t['rows_read']:,} rows"
    return f"{base} (about {est:,} total, estimated from bytes read)" if est else base


def _type_text(c):
    d = c.get("date")
    if d and d.get("format"):
        return f"{c['type']} [{d['format']}]"
    return c["type"]


def _distinct_text(c):
    return f"{c['distinct']:,}" + ("" if c["distinct_exact"] else " (estimated)")


def column_details(c):
    lines = []
    if c["type"] == "mixed":
        lines.append("kinds: " + ", ".join(f"{k} {v}" for k, v in c["kinds"].items()))
    num = c.get("numeric")
    if num:
        parts = [f"{k} {fmt_num(num[k])}" for k in ("min", "max", "mean", "median", "std") if k in num]
        if "q1" in num:
            parts.append(f"IQR {fmt_num(num['q1'])}..{fmt_num(num['q3'])}")
        approx = " (quantiles from a reservoir sample)" if num.get("quantiles_approximate") else ""
        lines.append("numeric: " + "  ".join(parts) + approx)
        o = num.get("outliers")
        if o and "skipped" in o:
            lines.append(f"outliers: skipped, {o['skipped']}")
        elif o and not o["count"]:
            lines.append(f"outliers: none outside {fmt_num(o['lower_fence'])}..{fmt_num(o['upper_fence'])} (1.5 x IQR)")
        elif o:
            lines.append(f"outliers: {o['count']}{' (estimated)' if o['estimated'] else ''} outside "
                         f"{fmt_num(o['lower_fence'])}..{fmt_num(o['upper_fence'])}, {o['extreme']} extreme")
    sl = c.get("string_length")
    if sl:
        lines.append(f"string length: min {sl['min']}  max {sl['max']}  mean {fmt_num(sl['mean'])}")
    d = c.get("date")
    if d and "min" in d:
        lines.append(f"{d['kind']} range: {d['min']} .. {d['max']}")
    if c.get("top"):
        tag = "" if c.get("top_exact") else " (among the first distinct values tracked)"
        quote = repr if c["type"] == "string" else str
        lines.append("top: " + ", ".join(f"{quote(t['value'])} x{t['count']}" for t in c["top"]) + tag)
    if c.get("examples"):
        lines.append("examples: " + ", ".join(repr(e) for e in c["examples"]))
    if "pii" in c:
        kinds = ", ".join(f"{k}: {v}" for k, v in c["pii"]["kinds"].items()) or "name only"
        lines.append(f"PII hint: {kinds} (values withheld)")
    if "presence_pct" in c:
        lines.append(f"present in {c['presence_pct']}% of records")
    return lines


def _head_lines(prof):
    f = prof["file"]
    bits = [f"{human_bytes(f['size_bytes'])}", f["format"]]
    enc = f.get("encoding")
    if enc:
        bits.append(f"encoding {enc['label']}{' with BOM' if enc['bom'] else ''}")
    le = f.get("line_endings")
    if le:
        bits.append(f"line endings {le['style']}")
    return [f"FILE {f['name']}", "  " + " | ".join(bits)]


def _table_head(t):
    meta = t["meta"]
    bits = []
    if "delimiter" in meta:
        d = meta["delimiter"]
        bits.append("delimiter " + ("TAB" if d == "\t" else repr(d)) + ("" if meta["delimiter_detected"] else " (assumed)"))
        bits.append(f"quote {meta['quote']!r}")
    if "header" in meta:
        bits.append("header " + ("yes" if meta["header"] else "no") + (f" ({meta['header_reason']})" if "header_reason" in meta else ""))
    if meta.get("shape"):
        bits.append(meta["shape"])
    if meta.get("object_type"):
        bits.append(meta["object_type"])
    if meta.get("primary_key"):
        bits.append("declared primary key " + "+".join(meta["primary_key"]))
    return bits


def render_text(prof, max_columns=50):
    out = _head_lines(prof)
    for p in prof["file_problems"]:
        out.append(f"  [{p['severity']}] {p['message']}")
    for t in prof["tables"]:
        out.append("")
        out.append(f"TABLE {t['name']}: {_rows_text(t)}, {t['columns_count']} columns")
        bits = _table_head(t)
        if bits:
            out.append("  " + " | ".join(bits))
        s = t["sampling"]
        out.append(("  SAMPLED: " if s["sampled"] else "  stats: ") + s["note"])
        dup = t["duplicate_rows"]
        keyline = f"  duplicate rows: {dup['count']}"
        if t["likely_primary_key"]:
            keyline += f" | likely primary key: {t['likely_primary_key']}"
        if t["candidate_keys"]:
            keyline += f" | unique columns: {', '.join(t['candidate_keys'])}"
        out.append(keyline + ("" if t["keys_exact"] else " (not exact)"))
        if t["pii_columns"]:
            out.append("  PII hints: " + "; ".join(
                f"{p['column']} ({', '.join(f'{k} {v}' for k, v in p['kinds'].items()) or 'name only'})"
                for p in t["pii_columns"]) + " - values withheld")
        if t["problems"]:
            out.append(f"  PROBLEMS ({len(t['problems'])})")
            for p in t["problems"]:
                col = f"{p['column']}: " if p["column"] else ""
                out.append(f"    [{p['severity']}] {col}{p['message']}")
        else:
            out.append("  PROBLEMS: none found")
        out.append("  COLUMNS")
        for c in t["columns"][:max_columns]:
            head = f"    {c['name']}  {_type_text(c)}  nulls {c['nulls']} ({c['null_pct']}%)"
            if c["type"] not in ("object", "array"):
                head += f"  empty {c['empties']}  distinct {_distinct_text(c)}" + ("  UNIQUE" if c["unique"] else "")
            out.append(head)
            out.extend("        " + ln for ln in column_details(c))
        if len(t["columns"]) > max_columns:
            out.append(f"    ... {len(t['columns']) - max_columns} more columns (use --max-columns or --json)")
    return "\n".join(out) + "\n"


def _md_cell(s):
    return str(s).replace("|", "\\|").replace("\n", " ")


def render_markdown(prof, max_columns=50):
    f = prof["file"]
    out = [f"# Profile: `{f['name']}`", ""]
    out.append(f"- size: {human_bytes(f['size_bytes'])}, format: {f['format']}")
    if f.get("encoding"):
        out.append(f"- encoding: {f['encoding']['label']}{' with BOM' if f['encoding']['bom'] else ''}, "
                   f"line endings: {f['line_endings']['style']}")
    for p in prof["file_problems"]:
        out.append(f"- **{p['severity']}**: {p['message']}")
    for t in prof["tables"]:
        out += ["", f"## Table `{t['name']}`", "", f"- {_rows_text(t)}; {t['columns_count']} columns"]
        out += [f"- {b}" for b in _table_head(t)]
        s = t["sampling"]
        out.append(("- **SAMPLED**: " if s["sampled"] else "- stats: ") + s["note"])
        out.append(f"- duplicate rows: {t['duplicate_rows']['count']}; likely primary key: "
                   f"{t['likely_primary_key'] or 'none'}")
        if t["pii_columns"]:
            out.append("- PII hints (values withheld): " + ", ".join(p["column"] for p in t["pii_columns"]))
        if t["problems"]:
            out += ["", "### Problems", ""]
            for p in t["problems"]:
                col = f"`{p['column']}`: " if p["column"] else ""
                out.append(f"- **{p['severity']}** {col}{_md_cell(p['message'])}")
        out += ["", "### Columns", "", "| column | type | nulls | empty | distinct |", "|---|---|---|---|---|"]
        for c in t["columns"][:max_columns]:
            out.append(f"| `{_md_cell(c['name'])}` | {_md_cell(_type_text(c))} | {c['nulls']} ({c['null_pct']}%) | "
                       f"{c['empties']} | {_distinct_text(c)} |")
        if len(t["columns"]) > max_columns:
            out.append(f"\n{len(t['columns']) - max_columns} more columns not shown.")
        for c in t["columns"][:max_columns]:
            details = column_details(c)
            if details:
                out += ["", f"**`{_md_cell(c['name'])}`**", ""] + [f"- {_md_cell(d)}" for d in details]
    return "\n".join(out) + "\n"
