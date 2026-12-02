"""Emit a JSON Schema, SQL CREATE TABLE or Python model from a table profile."""
import keyword
import re

from .common import ProfileError

TARGETS = ("jsonschema", "sql", "dataclass", "pydantic")
DIALECTS = ("postgres", "sqlite", "mysql")
JSON_TYPES = {"int": ("integer", None), "float": ("number", None), "bool": ("boolean", None),
              "date": ("string", "date"), "datetime": ("string", "date-time"), "time": ("string", "time"),
              "string": ("string", None), "bytes": ("string", None), "object": ("object", None),
              "array": ("array", None)}


class Node:
    def __init__(self):
        self.col = None
        self.children = {}
        self.items = None


def build_tree(table):
    root = Node()
    for c in table["columns"]:
        node = root
        for seg in c.get("segments") or [c["name"]]:
            if seg == "[]":
                node.items = node.items or Node()
                node = node.items
            else:
                node = node.children.setdefault(seg, Node())
        node.col = c
    return root


def _info(node, table):
    """(kinds, nullable, required) for one node."""
    c = node.col
    rows = table["rows_profiled"]
    kinds = list(c["kinds"]) if c else (["object"] if node.children else ["array"])
    csv_like = table["meta"].get("delimiter") is not None
    if not c:
        return kinds, False, True
    explicit_nulls = c["nulls"] - (0 if "[]" in (c.get("segments") or []) else max(rows - c.get("presence", rows), 0))
    nullable = explicit_nulls > 0 or (csv_like and c["empties"] > 0)
    required = c.get("presence", rows) >= rows if rows else True
    return kinds, nullable, required


# ------------------------------------------------------------------ JSON Schema

def _json_node(node, table):
    kinds, nullable, _ = _info(node, table)
    parts = []
    for k in kinds:
        if k == "object":
            props = {name: _json_node(ch, table) for name, ch in node.children.items()}
            req = [n for n, ch in node.children.items() if _info(ch, table)[2]]
            d = {"type": "object", "properties": props}
            if req:
                d["required"] = req
            parts.append(d)
        elif k == "array":
            d = {"type": "array"}
            if node.items is not None:
                d["items"] = _json_node(node.items, table)
            parts.append(d)
        else:
            t, f = JSON_TYPES.get(k, ("string", None))
            d = {"type": t}
            if f and len(kinds) == 1:
                d["format"] = f
            parts.append(d)
    if not parts:
        schema = {}
    elif len(parts) == 1:
        schema = parts[0]
    elif all(set(p) <= {"type", "format"} for p in parts):
        types = sorted({p["type"] for p in parts})
        schema = {"type": types if len(types) > 1 else types[0]}
    else:
        schema = {"anyOf": parts}
    if nullable and schema:
        if "type" in schema and isinstance(schema["type"], str):
            schema["type"] = [schema["type"], "null"]
        elif "type" in schema:
            schema["type"] = schema["type"] + ["null"]
        else:
            schema = {"anyOf": schema.get("anyOf", []) + [{"type": "null"}]}
    d = node.col.get("date") if node.col else None
    if d and d.get("format") and d["format"] != "mixed" and not d.get("ambiguous"):
        schema["description"] = f"detected format {d['format']}"
    return schema


def to_jsonschema(table):
    root = build_tree(table)
    props = {n: _json_node(ch, table) for n, ch in root.children.items()}
    req = [n for n, ch in root.children.items() if _info(ch, table)[2]]
    schema = {"$schema": "https://json-schema.org/draft/2020-12/schema", "title": table["name"],
              "type": "object", "properties": props}
    if req:
        schema["required"] = req
    return schema


# ------------------------------------------------------------------ SQL

def _sql_type(c, dialect):
    t = c["type"]
    num = c.get("numeric") or {}
    if t == "int":
        big = abs(num.get("min", 0)) > 2 ** 31 - 1 or abs(num.get("max", 0)) > 2 ** 31 - 1
        return "INTEGER" if dialect == "sqlite" else ("BIGINT" if big else "INTEGER")
    if t == "float":
        return {"sqlite": "REAL", "postgres": "DOUBLE PRECISION", "mysql": "DOUBLE"}[dialect]
    if t == "bool":
        return "INTEGER" if dialect == "sqlite" else "BOOLEAN"
    if t in ("date", "datetime", "time"):
        if dialect == "sqlite":
            return "TEXT"
        return {"date": "DATE", "datetime": "TIMESTAMP" if dialect == "postgres" else "DATETIME", "time": "TIME"}[t]
    if t == "bytes":
        return {"sqlite": "BLOB", "postgres": "BYTEA", "mysql": "BLOB"}[dialect]
    if t in ("object", "array"):
        return {"sqlite": "TEXT", "postgres": "JSONB", "mysql": "JSON"}[dialect]
    if t == "string" and dialect == "mysql":
        mx = (c.get("string_length") or {}).get("max", 255)
        for size in (64, 128, 255):
            if mx <= size:
                return f"VARCHAR({size})"
    return "TEXT"


def _flatten_sql(node, table, prefix, out, forced_nullable=False):
    for name, ch in node.children.items():
        full = f"{prefix}_{name}" if prefix else name
        c = ch.col
        if c and c["type"] == "object" and ch.children:
            _flatten_sql(ch, table, full, out, forced_nullable or _info(ch, table)[1] or not _info(ch, table)[2])
            continue
        kinds, nullable, required = _info(ch, table)
        out.append((full, c, nullable or not required or forced_nullable))


def to_sql(table, dialect="postgres", table_name=None):
    q = "`" if dialect == "mysql" else '"'

    def ident(s):
        return q + s.replace(q, q * 2) + q

    cols = []
    _flatten_sql(build_tree(table), table, "", cols)
    lines, notes = [], []
    pk = table.get("likely_primary_key")
    for name, c, nullable in cols:
        sql_t = _sql_type(c, dialect) if c else "TEXT"
        null = "" if nullable else " NOT NULL"
        comment = ""
        if c and c["type"] == "mixed":
            comment = "  -- mixed types: " + ", ".join(c["kinds"])
        elif c and c.get("date", {}).get("ambiguous"):
            comment = "  -- day/month order ambiguous in the data"
        lines.append(f"  {ident(name)} {sql_t}{null}")
        notes.append(comment)
    pk_clause = None
    if pk and any(n == pk for n, _, _ in cols) and table["keys_exact"]:
        pk_clause = f"  PRIMARY KEY ({ident(pk)})"
    body = []
    total = len(lines) + (1 if pk_clause else 0)
    for i, (ln, note) in enumerate(zip(lines, notes), 1):
        body.append(ln + ("," if i < total else "") + note)
    if pk_clause:
        body.append(pk_clause)
    name = table_name or table["name"]
    header = f"-- generated from a profile of {table['rows_profiled']:,} rows; check constraints before use\n"
    if pk and not pk_clause:
        header += f"-- {pk} looked unique in the profiled rows but this is not proven (sampled or estimated)\n"
    return header + f"CREATE TABLE {ident(name)} (\n" + "\n".join(body) + "\n);\n"


# ------------------------------------------------------------------ Python models

def _ident(name, used):
    s = re.sub(r"\W", "_", name).strip("_") or "field"
    if s[0].isdigit():
        s = "f_" + s
    if keyword.iskeyword(s) or s in ("self", "cls"):
        s += "_"
    base, n = s, 2
    while s in used:
        s = f"{base}_{n}"
        n += 1
    used.add(s)
    return s


def _class_name(name):
    parts = re.findall(r"[A-Za-z0-9]+", re.sub(r"\.[A-Za-z0-9]+$", "", name))
    s = "".join(p[:1].upper() + p[1:] for p in parts) or "Record"
    return "Row_" + s if s[0].isdigit() else s


PY_TYPES = {"int": "int", "float": "float", "bool": "bool", "date": "datetime.date",
            "datetime": "datetime.datetime", "time": "datetime.time", "string": "str", "bytes": "bytes"}


def _py_type(node, table, cls_name, blocks, style):
    kinds, nullable, _ = _info(node, table)
    types = []
    for k in kinds:
        if k == "object":
            if node.children:
                blocks.extend(_py_class(node, table, cls_name, style))
                types.append(cls_name)
            else:
                types.append("Dict[str, Any]")
        elif k == "array":
            inner = "Any"
            if node.items is not None:
                inner = _py_type(node.items, table, cls_name + "Item", blocks, style)[0]
            types.append(f"List[{inner}]")
        else:
            types.append(PY_TYPES.get(k, "Any"))
    if not types:
        types = ["Any"]
    t = types[0] if len(types) == 1 else "Union[" + ", ".join(types) + "]"
    return t, nullable


def _py_class(node, table, name, style):
    blocks, used, req, opt = [], set(), [], []
    for key, ch in node.children.items():
        child_cls = name + _class_name(key)
        t, nullable = _py_type(ch, table, child_cls, blocks, style)
        required = _info(ch, table)[2]
        attr = _ident(key, used)
        alias = key if attr != key else None
        date = ch.col.get("date") if ch.col else None
        note = f"  # format {date['format']}" if date and date.get("format") and "|" not in date["format"] \
            and date["format"] not in ("mixed",) and not date.get("ambiguous") else ""
        entry = (attr, t, alias, note)
        (opt if (nullable or not required) else req).append(entry)
    lines = ["@dataclass" if style == "dataclass" else f"class {name}(BaseModel):"]
    if style == "dataclass":
        lines.append(f"class {name}:")
    else:
        lines.append("    model_config = ConfigDict(populate_by_name=True)")
    body = False
    for attr, t, alias, note in req:
        if style == "pydantic" and alias:
            lines.append(f'    {attr}: {t} = Field(alias={alias!r}){note}')
        else:
            lines.append(f"    {attr}: {t}{note}" + (f"  # original name: {alias!r}" if alias else ""))
        body = True
    for attr, t, alias, note in opt:
        if style == "pydantic":
            arg = f"default=None, alias={alias!r}" if alias else "default=None"
            lines.append(f"    {attr}: Optional[{t}] = Field({arg}){note}")
        else:
            lines.append(f"    {attr}: Optional[{t}] = None{note}" + (f"  # original name: {alias!r}" if alias else ""))
        body = True
    if style == "dataclass" and not body:
        lines.append("    pass")
    blocks.append("\n".join(lines))
    return blocks


def to_python(table, style):
    tree = build_tree(table)
    cls = _class_name(table["name"])
    blocks = _py_class(tree, table, cls, style)
    head = ["from __future__ import annotations", "", "import datetime", "from typing import Any, Dict, List, Optional, Union"]
    if style == "dataclass":
        head.insert(2, "from dataclasses import dataclass")
    else:
        head.append("")
        head.append("from pydantic import BaseModel, ConfigDict, Field")
    return "\n".join(head) + "\n\n\n" + "\n\n\n".join(blocks) + "\n"


def emit(table, target, dialect="postgres"):
    if target == "jsonschema":
        import json
        return json.dumps(to_jsonschema(table), indent=2) + "\n"
    if target == "sql":
        return to_sql(table, dialect)
    if target in ("dataclass", "pydantic"):
        return to_python(table, target)
    raise ProfileError(f"unknown schema target {target!r}; choose from {', '.join(TARGETS)}")
