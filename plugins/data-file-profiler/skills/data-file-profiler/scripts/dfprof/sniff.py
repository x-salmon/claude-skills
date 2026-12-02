"""Encoding, BOM, line-ending, delimiter, quote and header sniffing. See references/encoding-and-delimiters.md."""
import codecs
import csv
import io
import os
from collections import Counter

from .common import LINE_END_BYTES, ProfileError, SNIFF_BYTES
from .infer import classify

_BOMS = (
    (codecs.BOM_UTF32_LE, "utf-32", "UTF-32 LE"),
    (codecs.BOM_UTF32_BE, "utf-32", "UTF-32 BE"),
    (codecs.BOM_UTF16_LE, "utf-16", "UTF-16 LE"),
    (codecs.BOM_UTF16_BE, "utf-16", "UTF-16 BE"),
    (codecs.BOM_UTF8, "utf-8-sig", "UTF-8"),
)
CANDIDATE_DELIMS = (",", ";", "\t", "|")
TYPED = frozenset({"int", "float", "bool", "date", "datetime", "time"})
CSV_SAMPLE_BYTES = 256 * 1024


def sniff_encoding(path, override=None):
    """Return {codec, label, bom, method}. codec is a Python codec name usable with open()."""
    if override:
        try:
            codecs.lookup(override)
        except LookupError:
            raise ProfileError(f"unknown encoding: {override}")
        return {"codec": override, "label": override, "bom": False, "method": "forced"}
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        head = f.read(SNIFF_BYTES)
    for bom, codec, label in _BOMS:
        if head.startswith(bom):
            return {"codec": codec, "label": label, "bom": True, "method": "bom"}
    if not head:
        return {"codec": "utf-8", "label": "utf-8", "bom": False, "method": "empty-file"}
    if b"\x00" in head:
        half = len(head) // 2
        even, odd = head[0::2].count(0), head[1::2].count(0)
        if odd > 0.3 * half and even < 0.05 * half:
            return {"codec": "utf-16-le", "label": "UTF-16 LE", "bom": False, "method": "nul-pattern"}
        if even > 0.3 * half and odd < 0.05 * half:
            return {"codec": "utf-16-be", "label": "UTF-16 BE", "bom": False, "method": "nul-pattern"}
    try:
        codecs.getincrementaldecoder("utf-8")().decode(head, final=len(head) >= size)
        label = "ascii" if head.isascii() else "utf-8"
        return {"codec": "utf-8", "label": label, "bom": False, "method": "strict-utf8"}
    except UnicodeDecodeError:
        pass
    try:
        head.decode("cp1252")
        return {"codec": "cp1252", "label": "cp1252 (guessed)", "bom": False, "method": "fallback"}
    except UnicodeDecodeError:
        return {"codec": "latin-1", "label": "latin-1 (guessed)", "bom": False, "method": "fallback"}


def sniff_line_endings(path, codec):
    """Count CRLF, LF and lone CR in the first LINE_END_BYTES, decoded with the file's encoding."""
    dec = codecs.getincrementaldecoder(codec)(errors="replace")
    lf = crlf = cr = 0
    carry = ""
    scanned = 0
    with open(path, "rb") as f:
        while scanned < LINE_END_BYTES:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            scanned += len(chunk)
            text = carry + dec.decode(chunk)
            carry = ""
            if text.endswith("\r"):
                carry, text = "\r", text[:-1]
            c = text.count("\r\n")
            crlf += c
            cr += text.count("\r") - c
            lf += text.count("\n") - c
        carry_text = carry + dec.decode(b"", final=True)
        cr += carry_text.count("\r")
    kinds = [n for n, v in (("LF", lf), ("CRLF", crlf), ("CR", cr)) if v]
    style = "none" if not kinds else (kinds[0] if len(kinds) == 1 else "mixed")
    final = None
    if codec in ("utf-8", "utf-8-sig", "cp1252", "latin-1", "ascii"):
        with open(path, "rb") as f:
            size = os.path.getsize(path)
            if size:
                f.seek(size - 1)
                final = f.read(1) in (b"\n", b"\r")
    return {"lf": lf, "crlf": crlf, "cr": cr, "style": style, "mixed": style == "mixed",
            "final_newline": final, "scanned_bytes": scanned}


def read_sample_text(path, codec, nbytes=CSV_SAMPLE_BYTES):
    with open(path, "rb") as f:
        raw = f.read(nbytes)
    text = codecs.getincrementaldecoder(codec)(errors="replace").decode(raw)
    if len(raw) >= nbytes and "\n" in text:
        text = text[: text.rfind("\n") + 1]
    return text


def _score_delimiter(text, delim):
    rows = []
    try:
        for rec in csv.reader(io.StringIO(text), delimiter=delim, quotechar='"'):
            if rec:
                rows.append(len(rec))
            if len(rows) >= 200:
                break
    except csv.Error:
        pass
    if len(rows) > 3:
        rows = rows[:-1]
    if not rows:
        return 0.0, 1
    modal, freq = Counter(rows).most_common(1)[0]
    return freq / len(rows), modal


def sniff_delimiter(text, forced=None, ext=None):
    scores = {d: _score_delimiter(text, d) for d in CANDIDATE_DELIMS}
    summary = {repr(d): {"consistency": round(s[0], 3), "columns": s[1]} for d, s in scores.items()}
    if forced:
        return forced, True, summary
    if ext == ".tsv" and scores["\t"][1] > 1:
        return "\t", True, summary
    ranked = [(round(s[0], 2), s[1], -i, d) for i, (d, s) in enumerate(scores.items()) if s[1] > 1]
    if not ranked:
        return ",", False, summary
    return max(ranked)[3], True, summary


def sniff_header(rows):
    """Decide whether the first row is a header. Returns (is_header, reason)."""
    if not rows:
        return True, "no rows"
    r0, data = rows[0], rows[1:101]
    score = 0
    for j, cell in enumerate(r0):
        col = Counter(classify(r[j], True)[0] for r in data if j < len(r) and r[j].strip())
        if not col:
            continue
        dk = col.most_common(1)[0][0]
        ck = classify(cell, True)[0]
        if dk in TYPED:
            score += 1 if ck == "string" else (-1 if ck in TYPED else 0)
    if score > 0:
        return True, "first row is text above typed columns"
    if score < 0:
        return False, "first row looks like data (typed values)"
    labels = [c.strip() for c in r0]
    if all(labels) and len(set(labels)) == len(labels) and all(classify(c, True)[0] == "string" for c in labels):
        return True, "first row is unique non-empty text"
    return False, "first row has empty, repeated or non-text cells"


def sniff_csv(path, codec, forced_delim=None, forced_header=None):
    text = read_sample_text(path, codec)
    ext = os.path.splitext(path)[1].lower()
    delim, found, scores = sniff_delimiter(text, forced_delim, ext)
    rows = []
    try:
        for rec in csv.reader(io.StringIO(text), delimiter=delim, quotechar='"'):
            if rec:
                rows.append(rec)
            if len(rows) >= 102:
                break
    except csv.Error:
        pass
    if forced_header is None:
        header, reason = sniff_header(rows)
    else:
        header, reason = forced_header, "forced"
    return {"delimiter": delim, "delimiter_detected": found, "delimiter_scores": scores, "quote": '"',
            "quoted_fields_seen": '"' in text, "header": header, "header_reason": reason,
            "sample_rows": rows[:5]}
