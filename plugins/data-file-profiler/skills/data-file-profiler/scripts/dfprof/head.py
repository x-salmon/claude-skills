"""Safe row preview: truncates long cells, escapes control characters, optionally masks PII."""
import json

from .common import ProfileError, display
from .infer import pii_kind, pii_name_hint
from .readers import open_tables


def collect_rows(path, opts, n):
    opts.max_rows = n
    info, tables = open_tables(path, opts)
    try:
        tbl = tables[0]
        if opts.table is None and len(tables) > 1:
            names = ", ".join(t.name for t in tables)
            first = f"showing the first of {len(tables)} tables ({names}); use --table to choose"
        else:
            first = None
        cols, it = tbl.start()
        rows = []
        for item in it:
            if len(rows) >= n:
                break
            rows.append(item)
        if cols is None:
            cols = []
            for rec in rows:
                keys = rec.keys() if isinstance(rec, dict) else ["$"]
                cols.extend(k for k in keys if k not in cols)
            rows = [[(r.get(c) if isinstance(r, dict) else r) for c in cols] for r in rows]
        return info, tbl.name, list(cols), [list(r) for r in rows], first
    finally:
        for t in tables:
            t.close()


def _mask(cols, rows):
    hints = [pii_name_hint(c) for c in cols]
    out = []
    for r in rows:
        new = []
        for v, h in zip(r, hints):
            if h and v not in (None, ""):
                new.append(f"<{h} withheld>")
            elif isinstance(v, str) and pii_kind(v.strip()):
                new.append(f"<{pii_kind(v.strip())} withheld>")
            else:
                new.append(v)
        out.append(new)
    return out


def render_head(path, opts, n=10, max_cell=60, select=None, mask=False, as_json=False):
    info, name, cols, rows, note = collect_rows(path, opts, n)
    if select:
        missing = [c for c in select if c not in cols]
        if missing:
            raise ProfileError(f"unknown column(s): {', '.join(missing)}; available: {', '.join(cols)}")
        idx = [cols.index(c) for c in select]
        cols, rows = select, [[r[i] for i in idx] for r in rows]
    if mask:
        rows = _mask(cols, rows)
    if as_json:
        data = [{c: _json_cell(v, max_cell) for c, v in zip(cols, r)} for r in rows]
        return json.dumps({"file": info["name"], "table": name, "columns": cols, "rows": data, "note": note},
                          indent=2, ensure_ascii=True) + "\n"
    cells = [[display(v, max_cell) if v is not None else "NULL" for v in r] for r in rows]
    heads = [display(c, max_cell) for c in cols]
    widths = [max([len(h)] + [len(r[i]) for r in cells]) for i, h in enumerate(heads)]
    lines = [f"{info['name']} / {name}: first {len(rows)} rows, {len(cols)} columns"]
    if note:
        lines.append(note)
    lines.append("  #  " + "  ".join(h.ljust(w) for h, w in zip(heads, widths)))
    for i, r in enumerate(cells, 1):
        lines.append(f"{i:>3}  " + "  ".join(c.ljust(w) for c, w in zip(r, widths)))
    lines = [ln.rstrip() for ln in lines]
    return "\n".join(lines) + "\n"


def _json_cell(v, max_cell):
    if v is None or isinstance(v, (bool, int, float)):
        return v
    return display(v, max_cell)
