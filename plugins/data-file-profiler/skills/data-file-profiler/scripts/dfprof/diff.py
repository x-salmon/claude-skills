"""Compare the schemas and statistics of two profiles."""
from .common import fmt_num


def _d(scope, kind, message, table=None, column=None, a=None, b=None, schema=False):
    return {"scope": scope, "kind": kind, "table": table, "column": column, "a": a, "b": b,
            "schema": schema, "message": message}


def _rel(a, b):
    if a == b:
        return 0.0
    base = max(abs(a), abs(b))
    return abs(a - b) / base if base else 0.0


def _file_diffs(a, b):
    out = []
    fa, fb = a["file"], b["file"]
    for key, label in (("format", "format"),):
        if fa[key] != fb[key]:
            out.append(_d("file", "format", f"{label}: {fa[key]} -> {fb[key]}", a=fa[key], b=fb[key]))
    ea, eb = fa.get("encoding"), fb.get("encoding")
    if ea and eb and ea["label"] != eb["label"]:
        out.append(_d("file", "encoding", f"encoding: {ea['label']} -> {eb['label']}", a=ea["label"], b=eb["label"]))
    la, lb = fa.get("line_endings"), fb.get("line_endings")
    if la and lb and la["style"] != lb["style"]:
        out.append(_d("file", "line_endings", f"line endings: {la['style']} -> {lb['style']}", a=la["style"], b=lb["style"]))
    return out


def _meta_diffs(ta, tb, name):
    out = []
    for key in ("delimiter", "header"):
        if key in ta["meta"] and key in tb["meta"] and ta["meta"][key] != tb["meta"][key]:
            out.append(_d("table", key, f"{key}: {ta['meta'][key]!r} -> {tb['meta'][key]!r}", name,
                          a=ta["meta"][key], b=tb["meta"][key]))
    return out


def _column_diffs(ca, cb, tname):
    n, out = ca["name"], []

    def add(kind, msg, a=None, b=None, schema=False):
        out.append(_d("column", kind, msg, tname, n, a, b, schema))

    if ca["type"] != cb["type"]:
        add("type", f"type: {ca['type']} -> {cb['type']}", ca["type"], cb["type"], True)
    ma, mb = ca["nulls"] + ca["empties"], cb["nulls"] + cb["empties"]
    pa, pb = round(ca["null_pct"] + ca["empty_pct"], 2), round(cb["null_pct"] + cb["empty_pct"], 2)
    if (ma > 0) != (mb > 0):
        add("nullable", f"missing values: {'yes' if ma else 'no'} -> {'yes' if mb else 'no'}", ma, mb, True)
    elif abs(pa - pb) >= 5:
        add("null_pct", f"null or empty rate: {pa}% -> {pb}%", pa, pb)
    if ca["unique"] != cb["unique"]:
        add("unique", f"unique: {ca['unique']} -> {cb['unique']}", ca["unique"], cb["unique"])
    da, db = ca.get("date"), cb.get("date")
    if da and db:
        if da.get("format") != db.get("format"):
            add("date_format", f"date format: {da.get('format')} -> {db.get('format')}", da.get("format"), db.get("format"), True)
        elif da.get("min") != db.get("min") or da.get("max") != db.get("max"):
            add("date_range", f"date range: {da.get('min')}..{da.get('max')} -> {db.get('min')}..{db.get('max')}")
    na, nb = ca.get("numeric"), cb.get("numeric")
    if na and nb:
        if "min" in na and "min" in nb and (na["min"] != nb["min"] or na["max"] != nb["max"]):
            add("range", f"range: {fmt_num(na['min'])}..{fmt_num(na['max'])} -> {fmt_num(nb['min'])}..{fmt_num(nb['max'])}")
        if "mean" in na and _rel(na["mean"], nb["mean"]) >= 0.1:
            add("mean", f"mean: {fmt_num(na['mean'])} -> {fmt_num(nb['mean'])}", na["mean"], nb["mean"])
    sa, sb = ca.get("string_length"), cb.get("string_length")
    if sa and sb and _rel(sa["max"], sb["max"]) >= 0.2:
        add("max_length", f"longest string: {sa['max']} -> {sb['max']} chars", sa["max"], sb["max"])
    if ("pii" in ca) != ("pii" in cb):
        add("pii", f"personal-data hint: {'yes' if 'pii' in ca else 'no'} -> {'yes' if 'pii' in cb else 'no'}")
    return out


def _table_diffs(ta, tb, label):
    out = _meta_diffs(ta, tb, label)
    ra = ta["rows"] if ta["rows"] is not None else ta["rows_read"]
    rb = tb["rows"] if tb["rows"] is not None else tb["rows_read"]
    if ra != rb:
        change = f" ({(rb - ra) / ra * 100:+.1f}%)" if ra else ""
        out.append(_d("table", "rows", f"rows: {ra:,} -> {rb:,}{change}", label, a=ra, b=rb))
    ca = {c["name"]: c for c in ta["columns"]}
    cb = {c["name"]: c for c in tb["columns"]}
    for n in ca:
        if n not in cb:
            out.append(_d("column", "removed", f"column removed ({ca[n]['type']})", label, n, ca[n]["type"], None, True))
    for n in cb:
        if n not in ca:
            out.append(_d("column", "added", f"column added ({cb[n]['type']})", label, n, None, cb[n]["type"], True))
    common = [n for n in ca if n in cb]
    if common and [n for n in ca if n in cb] != [n for n in cb if n in ca]:
        out.append(_d("table", "order", "column order changed", label, schema=True))
    for n in common:
        out.extend(_column_diffs(ca[n], cb[n], label))
    if ta["likely_primary_key"] != tb["likely_primary_key"]:
        out.append(_d("table", "primary_key", f"likely primary key: {ta['likely_primary_key']} -> {tb['likely_primary_key']}", label))
    return out


def diff_profiles(a, b):
    out = _file_diffs(a, b)
    ta = {t["name"]: t for t in a["tables"]}
    tb = {t["name"]: t for t in b["tables"]}
    if len(ta) == 1 and len(tb) == 1:
        x, y = a["tables"][0], b["tables"][0]
        label = x["name"] if x["name"] == y["name"] else f"{x['name']} / {y['name']}"
        out.extend(_table_diffs(x, y, label))
    else:
        for n in ta:
            if n not in tb:
                out.append(_d("table", "removed", "table removed", n, schema=True))
        for n in tb:
            if n not in ta:
                out.append(_d("table", "added", "table added", n, schema=True))
        for n in ta:
            if n in tb:
                out.extend(_table_diffs(ta[n], tb[n], n))
    return {"a": a["file"]["name"], "b": b["file"]["name"], "schema_changed": any(d["schema"] for d in out),
            "differences": out, "counts": {"schema": sum(d["schema"] for d in out),
                                           "stats": sum(not d["schema"] for d in out)}}


def render_diff(d):
    out = [f"DIFF {d['a']} -> {d['b']}",
           f"  schema changes: {d['counts']['schema']} | statistic changes: {d['counts']['stats']}"]
    if not d["differences"]:
        out.append("  no differences found")
    for section, flag in (("SCHEMA", True), ("STATS", False)):
        items = [x for x in d["differences"] if x["schema"] is flag]
        if items:
            out.append(f"  {section}")
            for x in items:
                where = ".".join(p for p in (x["table"], x["column"]) if p)
                out.append(f"    {where + ': ' if where else ''}{x['message']}")
    return "\n".join(out) + "\n"
