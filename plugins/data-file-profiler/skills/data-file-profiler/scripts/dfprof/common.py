"""Shared constants, options and small text helpers."""
from dataclasses import dataclass
from typing import Optional

DEFAULT_DISTINCT_CAP = 20000      # exact distinct/top-k tracking per column, then estimate
DEFAULT_RESERVOIR = 50000         # numeric values kept per column for quantiles/outliers
DEFAULT_DUP_CAP = 500000          # row hashes kept for duplicate-row detection
DEFAULT_TOP = 5
KMV_K = 2048                      # k-minimum-values sketch size (about 2% error)
SNIFF_BYTES = 4 * 1024 * 1024     # bytes examined for encoding
LINE_END_BYTES = 16 * 1024 * 1024  # bytes examined for line endings
EXAMPLE_CHARS = 40
LONG_KEY_CHARS = 256              # strings longer than this are tracked by hash + prefix
MAX_ARRAY_OBSERVE = 1000          # elements of one JSON array observed per record
MAX_JSON_DEPTH = 32


class ProfileError(Exception):
    """A user-facing failure (bad file, unsupported format, bad option)."""


class MissingDependency(ProfileError):
    """An optional library (pyarrow, openpyxl) is not installed."""


@dataclass
class Options:
    sample: Optional[int] = None
    max_rows: Optional[int] = None
    top: int = DEFAULT_TOP
    distinct_cap: int = DEFAULT_DISTINCT_CAP
    reservoir: int = DEFAULT_RESERVOIR
    dup_cap: int = DEFAULT_DUP_CAP
    seed: int = 0
    fmt: Optional[str] = None
    table: Optional[str] = None
    delimiter: Optional[str] = None
    encoding: Optional[str] = None
    header: Optional[bool] = None
    examples: int = 3


def human_bytes(n):
    size = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{int(size)} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024


def clean_text(s):
    """Make a string inert and printable: escape control, NBSP, zero-width and other non-printables."""
    out = []
    for ch in s:
        if ch.isprintable():
            out.append(ch)
        else:
            out.append(ch.encode("unicode_escape").decode("ascii"))
    return "".join(out)


def trunc(s, n):
    if len(s) <= n:
        return s
    return s[: max(n - 3, 0)] + "..."


def display(value, n=EXAMPLE_CHARS):
    """Safe one-line rendering of any cell value."""
    if isinstance(value, (bytes, bytearray)):
        return f"<{len(value)} bytes>"
    if isinstance(value, (dict, list, tuple)):
        import json
        try:
            value = json.dumps(value, ensure_ascii=False, default=str, separators=(",", ":"))
        except (TypeError, ValueError):
            value = str(value)
    s = str(value)
    hidden = len(s) - max(n - 3, 0) if len(s) > n else 0
    s = clean_text(trunc(s, n))
    return f"{s} (+{hidden} chars)" if hidden else s


def fmt_num(x):
    if isinstance(x, bool):
        return str(x)
    if isinstance(x, int):
        return str(x)
    if x is None:
        return "-"
    if x != x:
        return "nan"
    if abs(x) >= 1e15 or (x != 0 and abs(x) < 1e-4):
        return f"{x:.4g}"
    text = f"{x:.6f}".rstrip("0").rstrip(".")
    return text or "0"


def pct(part, whole):
    return round(100.0 * part / whole, 2) if whole else 0.0
