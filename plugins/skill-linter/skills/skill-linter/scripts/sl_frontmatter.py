"""A small, strict-enough reader for SKILL.md YAML frontmatter.

Claude Code treats frontmatter whose YAML does not parse as empty, so the
skill loses its description. Full YAML is not available in the stdlib, so this
reads the subset skills actually use (scalars, quoted strings, block scalars,
lists, one level of nested map) and reports the mistakes real YAML parsers
reject. Where it cannot be sure it stays quiet rather than guess.
"""
import re
from dataclasses import dataclass, field

KEY_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*:(?:\s+(.*)|\s*)$")
BOOL_TRUE = {"true", "yes", "on", "1"}
BOOL_FALSE = {"false", "no", "off", "0"}


@dataclass
class Frontmatter:
    present: bool = False
    terminated: bool = False
    fields: dict = field(default_factory=dict)     # key -> python value
    lines: dict = field(default_factory=dict)      # key -> 1-based line
    problems: list = field(default_factory=list)   # (rule, severity, message, line)
    body_start: int = 1                            # 1-based line where body begins
    body: str = ""


def split_frontmatter(text):
    """Return (lines_of_frontmatter or None, first_body_line_index, terminated)."""
    if text.startswith("﻿"):
        text = text[1:]
    lines = text.splitlines()
    if not lines or lines[0].rstrip() != "---":
        return None, 0, False
    for i in range(1, len(lines)):
        if lines[i].rstrip() in ("---", "..."):
            return lines[1:i], i + 1, True
    return lines[1:], len(lines), False


def parse_quoted(raw, line_no, problems):
    quote = raw[0]
    i, out = 1, []
    while i < len(raw):
        c = raw[i]
        if quote == '"' and c == "\\" and i + 1 < len(raw):
            nxt = raw[i + 1]
            out.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\", "/": "/"}.get(nxt, "\\" + nxt))
            i += 2
            continue
        if quote == "'" and c == "'" and raw[i + 1:i + 2] == "'":
            out.append("'")
            i += 2
            continue
        if c == quote:
            rest = raw[i + 1:].strip()
            if rest and not rest.startswith("#"):
                problems.append(("FM003", "error",
                                 "text after the closing quote makes the YAML invalid", line_no))
            return "".join(out)
        out.append(c)
        i += 1
    problems.append(("FM003", "error", "unterminated quoted string in frontmatter", line_no))
    return "".join(out)


def parse_flow_list(raw):
    inner = raw.strip()[1:-1]
    return [p.strip().strip("'\"") for p in inner.split(",") if p.strip()]


def parse_plain(raw, line_no, problems):
    value = raw.strip()
    if not value:
        return ""
    if re.search(r"\s#", value):
        problems.append(("FM008", "warn",
                         "' #' starts a YAML comment, so the rest of this value is dropped; "
                         "quote the value", line_no))
        value = re.split(r"\s#", value)[0].strip()
    if ": " in value or value.endswith(":"):
        problems.append(("FM003", "error",
                         "unquoted value contains ': ', which YAML rejects; quote the whole value "
                         "or reword", line_no))
    if value[0] in "@`":
        problems.append(("FM003", "error",
                         "value starts with a reserved YAML character (%s); quote it" % value[0],
                         line_no))
    elif value[0] in "*&!%" and not value.startswith("!!"):
        problems.append(("FM003", "error",
                         "value starts with YAML indicator '%s'; quote it" % value[0], line_no))
    elif value[0] in "[{":
        closer = "]" if value[0] == "[" else "}"
        if not value.endswith(closer):
            problems.append(("FM003", "error", "unterminated flow collection", line_no))
        elif value[0] == "[":
            return parse_flow_list(value)
    return value


def block_scalar(style, chunk):
    folded = style.startswith(">")
    strip = "-" in style
    lines = [l.strip() for l in chunk]
    if folded:
        paras, cur = [], []
        for l in lines:
            if l:
                cur.append(l)
            elif cur:
                paras.append(" ".join(cur))
                cur = []
        if cur:
            paras.append(" ".join(cur))
        text = "\n".join(paras)
    else:
        text = "\n".join(lines)
    return text if strip else text.rstrip("\n")


def indent_of(line):
    return len(line) - len(line.lstrip(" "))


def parse_frontmatter(text):
    fm = Frontmatter()
    raw_lines, body_idx, terminated = split_frontmatter(text)
    all_lines = text.lstrip("﻿").splitlines()
    if raw_lines is None:
        fm.body = text
        return fm
    fm.present, fm.terminated = True, terminated
    fm.body_start = body_idx + 1
    fm.body = "\n".join(all_lines[body_idx:]) if terminated else ""
    if not terminated:
        fm.problems.append(("FM003", "error",
                            "frontmatter is never closed with a second '---' line", 1))
    i = 0
    while i < len(raw_lines):
        line, line_no = raw_lines[i], i + 2
        if not line.strip() or line.lstrip().startswith("#"):
            i += 1
            continue
        if "\t" in line[:indent_of(line) + 1]:
            fm.problems.append(("FM003", "error", "tab used for indentation (YAML forbids it)", line_no))
        m = KEY_RE.match(line) if indent_of(line) == 0 else None
        if not m:
            fm.problems.append(("FM003", "error",
                                "line is not a 'key: value' pair: %r" % line.strip()[:60], line_no))
            i += 1
            continue
        key, rest = m.group(1), (m.group(2) or "").strip()
        j = i + 1
        chunk = []
        while j < len(raw_lines) and (not raw_lines[j].strip() or indent_of(raw_lines[j]) > 0
                                      or raw_lines[j].startswith("- ")):
            chunk.append(raw_lines[j])
            j += 1
        while chunk and not chunk[-1].strip():
            chunk.pop()
        if key in fm.fields:
            fm.problems.append(("FM006", "warn", "duplicate frontmatter key %r (last one wins)" % key, line_no))
        fm.lines[key] = line_no
        fm.fields[key] = read_value(rest, chunk, line_no, fm.problems)
        i = j
    return fm


def read_value(rest, chunk, line_no, problems):
    if rest[:1] in ("|", ">"):
        return block_scalar(rest, chunk)
    if rest[:1] in ("'", '"'):
        text = parse_quoted(rest, line_no, problems)
        if chunk and not text:
            return " ".join(c.strip() for c in chunk)
        return text
    if not rest and chunk:
        stripped = [c for c in chunk if c.strip()]
        if all(c.lstrip().startswith("- ") for c in stripped):
            return [c.lstrip()[2:].strip().strip("'\"") for c in stripped]
        mapping = {}
        for c in stripped:
            mm = KEY_RE.match(c.strip())
            if mm:
                mapping[mm.group(1)] = (mm.group(2) or "").strip().strip("'\"")
        return mapping
    value = parse_plain(rest, line_no, problems)
    if chunk and isinstance(value, str):
        for offset, c in enumerate(chunk):
            if ": " in c.strip() or c.strip().endswith(":"):
                problems.append(("FM003", "error",
                                 "continuation line contains ': ', which YAML rejects; quote the "
                                 "value or use a '>' block", line_no + 1 + offset))
                break
        value = (value + " " + " ".join(c.strip() for c in chunk if c.strip())).strip()
    return value


def as_bool(value):
    """Return True/False, or None when value is not an accepted boolean spelling."""
    if isinstance(value, bool):
        return value
    v = str(value).strip().lower()
    if v in BOOL_TRUE:
        return True
    if v in BOOL_FALSE:
        return False
    return None
