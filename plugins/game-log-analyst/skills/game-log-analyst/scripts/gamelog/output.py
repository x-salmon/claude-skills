"""Write events and runs as JSON and CSV. Every file is written to a temp file and then swapped in, so a crash
never leaves half a file, and a link planted in the output folder is replaced, never written through."""
import csv
import io
import json
import os
from pathlib import Path

from gamelog.model import EVENT_FIELDS

TEXT_FIELDS = {"message", "mod", "source"}
FORMULA_LEADS = ("=", "+", "-", "@", "\t", "\r")


def write_atomic(path, text: str, encoding: str = "utf-8") -> str:
    path = Path(path)
    tmp = path.with_name(path.name + ".part")
    if tmp.exists():
        tmp.unlink()
    try:
        with open(tmp, "x", encoding=encoding, newline="") as f:
            f.write(text)
        os.replace(str(tmp), str(path))
    finally:
        if tmp.exists():
            tmp.unlink()
    return str(path)


def _csv_cell(name: str, value):
    """Log text can come from other players or a server; keep spreadsheets from running it as a formula."""
    if value is None:
        return ""
    if name in TEXT_FIELDS and isinstance(value, str) and value.startswith(FORMULA_LEADS):
        return "'" + value
    if isinstance(value, bool):
        return "true" if value else "false"
    return value


def write_events(events: list, out_dir) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path, csv_path = out_dir / "events.json", out_dir / "events.csv"
    write_atomic(json_path, json.dumps(events, indent=1, ensure_ascii=False))
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(EVENT_FIELDS)
    for e in events:
        w.writerow([_csv_cell(k, e.get(k)) for k in EVENT_FIELDS])
    write_atomic(csv_path, buf.getvalue(), encoding="utf-8-sig")  # BOM: Excel opens UTF-8 correctly
    return {"events_json": str(json_path), "events_csv": str(csv_path)}


def write_json(obj, path) -> str:
    return write_atomic(path, json.dumps(obj, indent=2, ensure_ascii=False))


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))
