"""Format readers. Every reader yields rows lazily so files larger than memory can be profiled.

A Table has start() -> (columns, iterator). Row tables yield lists of cells; record tables (JSON, JSONL)
yield one decoded value per record and have columns None.
"""
import csv
import io
import json
import os
import sqlite3
from pathlib import Path

from .common import MissingDependency, ProfileError
from .sniff import sniff_csv, sniff_encoding, sniff_line_endings

JSON_LOAD_LIMIT = 200 * 1024 * 1024
JSON_CHUNK = 1024 * 1024
EXT_FORMATS = {".csv": "csv", ".tsv": "csv", ".tab": "csv", ".txt": "csv", ".json": "json", ".jsonl": "jsonl",
               ".ndjson": "jsonl", ".sqlite": "sqlite", ".sqlite3": "sqlite", ".db": "sqlite",
               ".parquet": "parquet", ".pq": "parquet", ".xlsx": "xlsx", ".xlsm": "xlsx"}
FORMATS = ("csv", "json", "jsonl", "sqlite", "parquet", "xlsx")


class Table:
    def __init__(self, name, kind, text_source, start, meta=None, total_rows=None, progress=None, close=None):
        self.name, self.kind, self.text_source = name, kind, text_source
        self.start, self.meta, self.total_rows = start, meta or {}, total_rows
        self.progress = progress or (lambda: None)
        self.close = close or (lambda: None)


def _char_width(codec):
    """Bytes per character for byte-position estimates (exact for ASCII text)."""
    return 2 if codec.startswith("utf-16") else 4 if codec.startswith("utf-32") else 1


def _raise_field_limit():
    limit = 2 ** 31 - 1
    while True:
        try:
            csv.field_size_limit(limit)
            return
        except OverflowError:
            limit //= 2


# ---------------------------------------------------------------- format detection

def detect_format(path, forced=None):
    if forced:
        if forced not in FORMATS:
            raise ProfileError(f"unknown format {forced!r}; choose from {', '.join(FORMATS)}")
        return forced
    with open(path, "rb") as f:
        head = f.read(4096)
    if head.startswith(b"SQLite format 3\x00"):
        return "sqlite"
    if head.startswith(b"PAR1"):
        return "parquet"
    ext = os.path.splitext(path)[1].lower()
    if head.startswith(b"PK\x03\x04") and ext in (".xlsx", ".xlsm", ".zip", ""):
        return "xlsx"
    fmt = EXT_FORMATS.get(ext)
    if fmt in ("json", "jsonl") or fmt is None:
        stripped = head.lstrip(b"\xef\xbb\xbf \t\r\n")
        if stripped[:1] in (b"{", b"["):
            return "jsonl" if _looks_jsonl(path) else "json"
    return fmt or "csv"


def _looks_jsonl(path):
    good = 0
    try:
        with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
            for line in f:
                if not line.strip():
                    continue
                if not isinstance(json.loads(line), (dict, list)):
                    return False
                good += 1
                if good >= 2:
                    return True
    except (ValueError, OSError):
        return False
    return False


def open_tables(path, opts):
    """Return (file_info, [Table]). The caller must close() each table."""
    p = Path(path)
    if not p.is_file():
        raise ProfileError(f"not a file: {path}")
    size = p.stat().st_size
    fmt = detect_format(str(p), opts.fmt)
    info = {"path": str(p.resolve()), "name": p.name, "size_bytes": size, "format": fmt}
    if fmt == "sqlite":
        tables = sqlite_tables(str(p), opts)
    elif fmt == "parquet":
        tables = parquet_tables(str(p), opts)
    elif fmt == "xlsx":
        tables = xlsx_tables(str(p), opts)
    else:
        enc = sniff_encoding(str(p), opts.encoding)
        info["encoding"] = {k: enc[k] for k in ("label", "bom", "method")}
        info["encoding"]["codec"] = enc["codec"]
        info["line_endings"] = sniff_line_endings(str(p), enc["codec"])
        tables = [csv_table(str(p), opts, size, enc, info) if fmt == "csv"
                  else json_table(str(p), opts, size, enc, fmt)]
    if opts.table and len(tables) > 1:
        picked = [t for t in tables if t.name == opts.table]
        if not picked:
            for t in tables:
                t.close()
            raise ProfileError(f"no table {opts.table!r}; available: {', '.join(t.name for t in tables)}")
        for t in tables:
            if t not in picked:
                t.close()
        tables = picked
    return info, tables


# ---------------------------------------------------------------- CSV / TSV

def _unique_names(names):
    seen, out, notes = {}, [], []
    for i, raw in enumerate(names, 1):
        name = raw.strip() if raw is not None else ""
        if not name:
            name = f"column_{i}"
            notes.append(f"blank header in column {i} named {name}")
        if name in seen:
            seen[name] += 1
            new = f"{name}_{seen[name]}"
            notes.append(f"duplicate header {name!r} in column {i} renamed {new}")
            name = new
        else:
            seen[name] = 1
        out.append(name)
    return out, notes


def csv_table(path, opts, size, enc, info):
    _raise_field_limit()
    sn = sniff_csv(path, enc["codec"], opts.delimiter, opts.header) if size else {
        "delimiter": opts.delimiter or ",", "delimiter_detected": False, "delimiter_scores": {}, "quote": '"',
        "quoted_fields_seen": False, "header": False, "header_reason": "empty file", "sample_rows": []}
    meta = {"delimiter": sn["delimiter"], "delimiter_detected": sn["delimiter_detected"],
            "quote": sn["quote"], "quoted_fields_seen": sn["quoted_fields_seen"], "header": sn["header"],
            "header_reason": sn["header_reason"], "delimiter_scores": sn["delimiter_scores"],
            "ragged": {"short": 0, "long": 0, "max_width": 0, "examples": []}, "blank_lines": 0,
            "parse_errors": 0, "header_notes": []}
    state = {"raw": None, "chars": 0}
    width = _char_width(enc["codec"])

    def start():
        raw = open(path, "rb")
        state["raw"] = raw
        text = io.TextIOWrapper(raw, encoding=enc["codec"], errors="replace", newline="")
        state["text"] = text

        def counted_lines():
            for line in text:
                state["chars"] += len(line)
                yield line

        reader = csv.reader(counted_lines(), delimiter=sn["delimiter"], quotechar='"', strict=False)

        def next_record():
            last_line = -1
            while True:
                try:
                    return next(reader)
                except StopIteration:
                    return None
                except csv.Error:
                    meta["parse_errors"] += 1
                    if reader.line_num == last_line or meta["parse_errors"] > 1000:
                        return None
                    last_line = reader.line_num

        first = next_record()
        while first is not None and not first:
            meta["blank_lines"] += 1
            first = next_record()
        if first is None:
            return [], iter(())
        if sn["header"]:
            cols, notes = _unique_names(first)
            meta["header_notes"] = notes
            pending = None
        else:
            cols = [f"col{i}" for i in range(1, len(first) + 1)]
            pending = first
        width = len(cols)
        rag = meta["ragged"]
        rag["max_width"] = width

        def pad(rec):
            n = len(rec)
            if n == width:
                return rec
            if n < width:
                rag["short"] += 1
                rec = rec + [None] * (width - n)
            else:
                rag["long"] += 1
                rag["max_width"] = max(rag["max_width"], n)
                rec = rec[:width]
            if len(rag["examples"]) < 5:
                rag["examples"].append(reader.line_num)
            return rec

        def gen():
            if pending is not None:
                yield pad(pending)
            while True:
                rec = next_record()
                if rec is None:
                    return
                if not rec:
                    meta["blank_lines"] += 1
                    continue
                yield pad(rec)

        return cols, gen()

    def progress():
        return int(state["chars"] * width)

    def close():
        for key in ("text", "raw"):
            if state.get(key):
                state[key].close()

    return Table(Path(path).stem, "rows", True, start, meta, None, progress, close)


# ---------------------------------------------------------------- JSON / JSONL

def _iter_json_array(text):
    dec = json.JSONDecoder()
    state = {"buf": "", "idx": 0, "eof": False, "size": JSON_CHUNK}

    def more():
        if state["eof"]:
            return False
        chunk = text.read(state["size"])
        if not chunk:
            state["eof"] = True
            return False
        state["buf"] = state["buf"][state["idx"]:] + chunk
        state["idx"] = 0
        state["size"] *= 2
        return True

    def skip(chars):
        while True:
            buf, i = state["buf"], state["idx"]
            while i < len(buf) and buf[i] in chars:
                i += 1
            state["idx"] = i
            if i < len(buf) or not more():
                return

    more()
    skip(" \t\r\n\ufeff")
    if state["idx"] >= len(state["buf"]) or state["buf"][state["idx"]] != "[":
        raise ProfileError("JSON file does not start with an array")
    state["idx"] += 1
    while True:
        skip(" \t\r\n,")
        buf, i = state["buf"], state["idx"]
        if i >= len(buf):
            raise ProfileError("JSON array is not terminated (file truncated?)")
        if buf[i] == "]":
            return
        try:
            obj, end = dec.raw_decode(buf, i)
        except json.JSONDecodeError as exc:
            if not more():
                raise ProfileError(f"invalid JSON near character {exc.pos}: {exc.msg}")
            continue
        if end >= len(buf) and more():
            continue
        state["idx"] = end
        state["size"] = JSON_CHUNK
        yield obj


def json_table(path, opts, size, enc, fmt):
    meta = {"parse_errors": 0, "error_lines": []}
    state = {"raw": None, "chars": 0}
    width = _char_width(enc["codec"])

    def open_text():
        raw = open(path, "rb")
        state["raw"] = raw
        state["text"] = io.TextIOWrapper(raw, encoding=enc["codec"], errors="replace", newline="")
        return state["text"]

    def start_jsonl():
        text = open_text()

        def gen():
            for lineno, line in enumerate(text, 1):
                state["chars"] += len(line)
                if not line.strip():
                    continue
                try:
                    yield json.loads(line)
                except ValueError:
                    meta["parse_errors"] += 1
                    if len(meta["error_lines"]) < 5:
                        meta["error_lines"].append(lineno)
        return None, gen()

    def start_json():
        text = open_text()
        first = text.read(1)
        while first and first in " \t\r\n\ufeff":
            first = text.read(1)
        text.seek(0)
        if first == "[":
            meta["shape"] = "array of records (streamed)"
            return None, _iter_json_array(text)
        if size > JSON_LOAD_LIMIT:
            raise ProfileError("top-level JSON object is larger than 200 MB and cannot be streamed; "
                               "convert it to JSONL (one record per line) or profile a slice")
        try:
            doc = json.load(text)
        except ValueError as exc:
            raise ProfileError(f"invalid JSON: {exc}")
        if isinstance(doc, dict):
            lists = [k for k, v in doc.items() if isinstance(v, list) and v and all(isinstance(x, dict) for x in v)]
            if len(lists) == 1:
                meta["wrapper_key"] = lists[0]
                meta["shape"] = f"object wrapping records under {lists[0]!r}"
                meta["loaded_in_memory"] = True
                return None, iter(doc[lists[0]])
            meta["shape"] = "single object (one record)"
            return None, iter([doc])
        meta["shape"] = "scalar" if not isinstance(doc, list) else "array"
        return None, iter(doc if isinstance(doc, list) else [doc])

    def progress():
        if fmt == "jsonl":
            return int(state["chars"] * width)
        raw = state["raw"]
        return raw.tell() if raw and not raw.closed else None

    def close():
        for key in ("text", "raw"):
            if state.get(key):
                state[key].close()

    return Table(Path(path).stem, "records", False, start_jsonl if fmt == "jsonl" else start_json,
                 meta, None, progress, close)


# ---------------------------------------------------------------- SQLite

def _q(name):
    return '"' + name.replace('"', '""') + '"'


def sqlite_tables(path, opts):
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    try:
        con = sqlite3.connect(uri, uri=True)
        con.text_factory = lambda b: b.decode("utf-8", "replace")
        listing = con.execute("SELECT name, type FROM sqlite_master WHERE type IN ('table','view') "
                              "AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
    except sqlite3.Error as exc:
        raise ProfileError(f"cannot open SQLite database: {exc}")
    if not listing:
        con.close()
        raise ProfileError("SQLite database has no tables or views")
    shared = {"n": len(listing)}
    tables = []

    def make(name, kind):
        info = con.execute(f"PRAGMA table_info({_q(name)})").fetchall()
        cols = [r[1] for r in info]
        meta = {"object_type": kind, "declared_types": {r[1]: (r[2] or "") for r in info},
                "primary_key": [r[1] for r in sorted((r for r in info if r[5]), key=lambda r: r[5])],
                "not_null": [r[1] for r in info if r[3]]}
        try:
            fks = con.execute(f"PRAGMA foreign_key_list({_q(name)})").fetchall()
            meta["foreign_keys"] = [{"from": r[3], "table": r[2], "to": r[4]} for r in fks]
            idx = con.execute(f"PRAGMA index_list({_q(name)})").fetchall()
            meta["unique_indexes"] = [r[1] for r in idx if r[2]]
        except sqlite3.Error:
            pass
        total = con.execute(f"SELECT COUNT(*) FROM {_q(name)}").fetchone()[0]

        def start():
            sql = f"SELECT * FROM {_q(name)}"
            if opts.max_rows and not opts.sample:
                sql += f" LIMIT {int(opts.max_rows) + 1}"
            return cols, iter(con.execute(sql))

        def close():
            shared["n"] -= 1
            if shared["n"] == 0:
                con.close()

        return Table(name, "rows", False, start, meta, total, None, close)

    for name, kind in listing:
        tables.append(make(name, kind))
    return tables


# ---------------------------------------------------------------- Parquet (optional)

def parquet_tables(path, opts):
    try:
        import pyarrow.parquet as pq
    except ImportError:
        raise MissingDependency("Parquet needs pyarrow: pip install pyarrow (see requirements-optional.txt)")
    try:
        pf = pq.ParquetFile(path)
    except Exception as exc:  # pyarrow raises ArrowInvalid and friends
        raise ProfileError(f"cannot read Parquet file: {exc}")
    schema = pf.schema_arrow
    meta = {"row_groups": pf.metadata.num_row_groups, "created_by": pf.metadata.created_by,
            "declared_types": {f.name: str(f.type) for f in schema}}

    def start():
        def gen():
            for batch in pf.iter_batches(batch_size=10000):
                cols = [batch.column(i).to_pylist() for i in range(batch.num_columns)]
                yield from (list(r) for r in zip(*cols))
        return list(schema.names), gen()

    return [Table(Path(path).stem, "rows", False, start, meta, pf.metadata.num_rows)]


# ---------------------------------------------------------------- XLSX (optional)

def xlsx_tables(path, opts):
    try:
        import openpyxl
    except ImportError:
        raise MissingDependency("XLSX needs openpyxl: pip install openpyxl (see requirements-optional.txt)")
    try:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:
        raise ProfileError(f"cannot read workbook: {exc}")
    shared = {"n": len(wb.sheetnames)}
    tables = []

    def make(sheet):
        ws = wb[sheet]
        meta = {"header": opts.header is not False, "ragged": {"short": 0, "long": 0, "max_width": 0,
                                                                "examples": []}, "blank_lines": 0,
                "header_notes": []}

        def start():
            it = ws.iter_rows(values_only=True)
            first = next((r for r in it if any(c is not None and str(c).strip() != "" for c in r)), None)
            if first is None:
                return [], iter(())
            last = max(i for i, c in enumerate(first) if c is not None and str(c).strip() != "") + 1
            width = last
            if meta["header"]:
                cols, notes = _unique_names([("" if c is None else str(c)) for c in first[:width]])
                meta["header_notes"] = notes
                pending = None
            else:
                cols, pending = [f"col{i}" for i in range(1, width + 1)], first
            rag = meta["ragged"]
            rag["max_width"] = width

            def fit(r):
                r = list(r)
                if len(r) > width and any(c is not None for c in r[width:]):
                    rag["long"] += 1
                    rag["max_width"] = max(rag["max_width"], len(r))
                return (r + [None] * width)[:width]

            def gen():
                if pending is not None:
                    yield fit(pending)
                for r in it:
                    if all(c is None for c in r):
                        meta["blank_lines"] += 1
                        continue
                    yield fit(r)
            return cols, gen()

        total = ws.max_row if isinstance(getattr(ws, "max_row", None), int) else None

        def close():
            shared["n"] -= 1
            if shared["n"] == 0:
                wb.close()

        meta["max_row_hint"] = total
        return Table(sheet, "rows", False, start, meta, None, None, close)

    for sheet in wb.sheetnames:
        tables.append(make(sheet))
    return tables
