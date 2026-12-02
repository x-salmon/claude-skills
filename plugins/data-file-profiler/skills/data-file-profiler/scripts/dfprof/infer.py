"""Per-value type inference: null/empty/bool/int/float/date/datetime/time/string, PII shapes, odd Unicode.

See references/type-inference.md and references/date-formats.md for the rules this implements.
"""
import datetime as _dt
import ipaddress
import math
import re
from decimal import Decimal

NULL_TOKENS = frozenset({"null", "none", "nan", "n/a", "na", "nil", "#n/a", "<null>"})
BOOL_WORDS = frozenset({"true", "false", "yes", "no"})

INT_RE = re.compile(r"[+-]?(?:0|[1-9][0-9]*)")
LEADING_ZERO_RE = re.compile(r"[+-]?0[0-9]+")
FLOAT_RE = re.compile(r"[+-]?(?:[0-9]+\.[0-9]*|\.[0-9]+|[0-9]+)(?:[eE][+-]?[0-9]+)?")
NUM_RE = re.compile(r"[+-]?(?:(?P<i>0|[1-9][0-9]*)|(?P<z>0[0-9]+)"
                    r"|(?P<f>(?:[0-9]+\.[0-9]*|\.[0-9]+|[0-9]+)(?:[eE][+-]?[0-9]+)?))")
_NUM_START = frozenset("0123456789+-.")
NUMERIC_TEXT_RE = re.compile(
    r"[+-]?[$\u20ac\u00a3\u00a5]?\s?[+-]?[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?%?"
    r"|[+-]?[$\u20ac\u00a3\u00a5]\s?[0-9]+(?:\.[0-9]+)?"
    r"|[+-]?[0-9]+(?:\.[0-9]+)?\s?%"
)

# ---------------------------------------------------------------- dates

_MONTHS = {}
for _i, _name in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                            "september", "october", "november", "december"], 1):
    _MONTHS[_name] = _i
    _MONTHS[_name[:3]] = _i
_MONTHS["sept"] = 9

_T = (r"(\d{1,2}):(\d{2})(?::(\d{2})(?:[.,](\d{1,9}))?)?(?:\s?([AaPp][Mm]))?"
      r"(?:\s?(Z|[+-]\d{2}(?::?\d{2})?))?")
_TIME_ONLY = re.compile(_T)
_YMD = re.compile(r"(\d{4})([-/.])(\d{1,2})\2(\d{1,2})(?:([T ])" + _T + r")?")
_XXY = re.compile(r"(\d{1,2})([-/.])(\d{1,2})\2(\d{4})(?:([T ])" + _T + r")?")
_DMY_NAME = re.compile(r"(\d{1,2})([ -])([A-Za-z]{3,9})\.?\2(\d{4})")
_MDY_NAME = re.compile(r"([A-Za-z]{3,9})\.? (\d{1,2})(,?) (\d{4})")


def _valid_date(y, m, d):
    try:
        _dt.date(y, m, d)
        return True
    except ValueError:
        return False


def _time_part(h, mi, s, frac, ampm, tz):
    """Return ((H, M, S), fmt) or None when the clock time is impossible."""
    hh, mm, ss = int(h), int(mi), int(s) if s else 0
    if ampm:
        if not 1 <= hh <= 12:
            return None
        hh = hh % 12 + (12 if ampm.lower() == "pm" else 0)
    elif hh > 23:
        return None
    if mm > 59 or ss > 59:
        return None
    fmt = ("%I" if ampm else "%H") + ":%M" + (":%S" if s else "") + (".%f" if frac else "")
    if ampm:
        fmt += " %p"
    if tz:
        fmt += "Z" if tz == "Z" else "%z"
    return (hh, mm, ss), fmt


def _with_time(date_cands, groups, sep):
    """groups = (h, mi, s, frac, ampm, tz). Returns ('date'|'datetime', cands) or None."""
    if not date_cands:
        return None
    if groups[0] is None:
        return "date", date_cands
    tp = _time_part(*groups)
    if tp is None:
        return None
    (hh, mm, ss), tfmt = tp
    return "datetime", [(f"{f}{sep}{tfmt}", t[:3] + (hh, mm, ss)) for f, t in date_cands]


def parse_temporal(st):
    """Classify a stripped string as a date/datetime/time.

    Returns (kind, cands) where cands is a list of (strptime-style format, sort tuple). Two candidates mean
    the day/month order is ambiguous for this value. None when it is not a valid date or time.
    """
    c = st[0]
    if c.isdigit():
        if ":" in st[1:3]:
            m = _TIME_ONLY.fullmatch(st)
            if m:
                tp = _time_part(*m.groups())
                return ("time", [(tp[1], (0, 0, 0) + tp[0])]) if tp else None
            return None
        if st[4:5] in ("-", "/", "."):
            m = _YMD.fullmatch(st)
            if m:
                y, sp, mo, d = m.group(1), m.group(2), int(m.group(3)), int(m.group(4))
                cands = [(f"%Y{sp}%m{sp}%d", (int(y), mo, d, 0, 0, 0))] if _valid_date(int(y), mo, d) else []
                return _with_time(cands, m.groups()[5:], m.group(5) or " ")
        m = _XXY.fullmatch(st)
        if m:
            a, sp, b, y = int(m.group(1)), m.group(2), int(m.group(3)), int(m.group(4))
            cands = []
            if _valid_date(y, b, a):
                cands.append((f"%d{sp}%m{sp}%Y", (y, b, a, 0, 0, 0)))
            if _valid_date(y, a, b) and a != b:
                cands.append((f"%m{sp}%d{sp}%Y", (y, a, b, 0, 0, 0)))
            return _with_time(cands, m.groups()[5:], m.group(5) or " ")
        m = _DMY_NAME.fullmatch(st)
        if m and m.group(3).lower() in _MONTHS:
            d, sp, name, y = int(m.group(1)), m.group(2), m.group(3), int(m.group(4))
            if _valid_date(y, _MONTHS[name.lower()], d):
                f = "%b" if len(name) == 3 else "%B"
                return "date", [(f"%d{sp}{f}{sp}%Y", (y, _MONTHS[name.lower()], d, 0, 0, 0))]
        return None
    if c.isalpha():
        m = _MDY_NAME.fullmatch(st)
        if m and m.group(1).lower() in _MONTHS:
            name, d, comma, y = m.group(1), int(m.group(2)), m.group(3), int(m.group(4))
            if _valid_date(y, _MONTHS[name.lower()], d):
                f = "%b" if len(name) == 3 else "%B"
                return "date", [(f"{f} %d{comma} %Y", (y, _MONTHS[name.lower()], d, 0, 0, 0))]
    return None


def render_ts(t, kind):
    y, mo, d, h, mi, s = t
    if kind == "date":
        return f"{y:04d}-{mo:02d}-{d:02d}"
    if kind == "time":
        return f"{h:02d}:{mi:02d}:{s:02d}"
    return f"{y:04d}-{mo:02d}-{d:02d}T{h:02d}:{mi:02d}:{s:02d}"


# ---------------------------------------------------------------- classification

def classify(v, text_source):
    """Return (kind, info). kind is one of null, empty, bool, int, float, date, datetime, time, string,
    bytes, object, array. info is the parsed number (int/float), the date candidates, or a string flag."""
    if v is None:
        return "null", None
    t = type(v)
    if t is str:
        return _classify_str(v, text_source)
    if t is bool:
        return "bool", None
    if t is int:
        return "int", v
    if t is float:
        return ("float", v) if not math.isnan(v) else ("null", None)
    if t is _dt.datetime:
        return "datetime", None
    if t is _dt.date:
        return "date", None
    if t is _dt.time:
        return "time", None
    if t is dict:
        return "object", None
    if t in (list, tuple):
        return "array", None
    if isinstance(v, (bytes, bytearray, memoryview)):
        return "bytes", None
    if isinstance(v, Decimal):
        return ("float", float(v)) if v.is_finite() else ("null", None)
    if isinstance(v, int):
        return "int", int(v)
    if isinstance(v, float):
        return ("float", float(v)) if not math.isnan(v) else ("null", None)
    return "string", None


def _classify_str(s, text_source):
    st = s.strip()
    if not st:
        return "empty", None
    return classify_str(st, text_source)


def classify_str(st, text_source):
    """Classify a stripped, non-empty string."""
    if len(st) <= 6:
        low = st.lower()
        if low in NULL_TOKENS:
            return "null", None
        if text_source and low in BOOL_WORDS:
            return "bool", None
    c = st[0]
    if c in _NUM_START:
        m = NUM_RE.fullmatch(st)
        if m:
            if not text_source:
                return "string", "numeric_text"
            g = m.lastgroup
            if g == "i":
                return "int", int(st)
            if g == "z":
                return "string", "leading_zero"
            x = float(st)
            if x - x == 0:
                return "float", x
            return "string", None
    if c.isdigit():
        if len(st) >= 4 and not st.isalnum():
            tv = parse_temporal(st)
            if tv is not None:
                return tv
    elif c.isalpha() and len(st) >= 9 and st[:3].lower() in _MONTHS:
        tv = parse_temporal(st)
        if tv is not None:
            return tv
    if (c.isdigit() or c in "+-$\u20ac\u00a3\u00a5") and NUMERIC_TEXT_RE.fullmatch(st):
        return "string", "numeric_text"
    return "string", None


# ---------------------------------------------------------------- PII shapes (names/counts only, never values)

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_PHONE_RES = (
    re.compile(r"(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{3}\)\s?|\d{3}[\s.-])\d{3}[\s.-]\d{4}"),
    re.compile(r"\+\d{1,3}(?:[\s.-]?\d{2,4}){2,5}"),
    re.compile(r"\d{3}-\d{4}"),
)
_IPV4_RE = re.compile(r"(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)")
_HEX6 = frozenset("0123456789abcdefABCDEF:.")

PII_NAME_TOKENS = {
    "email": "email", "mail": "email",
    "phone": "phone", "mobile": "phone", "tel": "phone", "telephone": "phone", "cell": "phone", "fax": "phone",
    "ip": "ip", "ipaddr": "ip", "ipaddress": "ip",
}


def pii_kind(s):
    """'email', 'phone', 'ip' or None for one string value."""
    n = len(s)
    if n < 7 or n > 45:
        return None
    if "@" in s:
        return "email" if _EMAIL_RE.fullmatch(s) else None
    if ":" in s and set(s) <= _HEX6:
        try:
            ipaddress.IPv6Address(s)
            return "ip"
        except ValueError:
            return None
    if s[0] in "+(0123456789":
        if _IPV4_RE.fullmatch(s):
            return "ip"
        for rx in _PHONE_RES:
            if rx.fullmatch(s):
                return "phone"
    return None


def name_tokens(name):
    spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(name))
    return re.findall(r"[a-z]+|\d+", spaced.lower())


def pii_name_hint(name):
    for tok in name_tokens(name):
        if tok in PII_NAME_TOKENS:
            return PII_NAME_TOKENS[tok]
    return None


KEY_NAME_TOKENS = frozenset({"id", "uuid", "guid", "key", "pk", "sku"})
PRIMARY_NAME_TOKENS = frozenset({"id", "uuid", "guid", "pk", "key"})


def _stem(text):
    text = re.sub(r"[^a-z0-9]", "", text.lower())
    return text[:-1] if text.endswith("s") else text


def looks_like_primary_name(column, table):
    """True for names that usually denote this table's own key: id, uuid, pk, or <table>_id."""
    if "." in column or "[" in column:
        return False
    toks = name_tokens(column)
    if len(toks) == 1:
        return toks[0] in PRIMARY_NAME_TOKENS
    return bool(toks) and toks[-1] in PRIMARY_NAME_TOKENS and _stem("".join(toks[:-1])) == _stem(table)


def looks_like_key_name(name):
    toks = name_tokens(name)
    return bool(toks) and (toks[-1] in KEY_NAME_TOKENS or toks[0] in KEY_NAME_TOKENS)


# ---------------------------------------------------------------- odd Unicode

_ODD_RE = re.compile(
    "[\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000\u200b-\u200f\u2060\u202a-\u202e\ufeff\ufffd"
    "\x00-\x08\x0b\x0c\x0e-\x1f\x7f]"
    "|\u00c3[\u0080-\u00bf]|\u00c2[\u00a0-\u00bf]|\u00e2\u20ac"
)
_ODD_CATS = (
    ("nbsp", re.compile("[\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000]")),
    ("zero_width", re.compile("[\u200b-\u200f\u2060\u202a-\u202e\ufeff]")),
    ("replacement_char", re.compile("\ufffd")),
    ("control_char", re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")),
    ("mojibake", re.compile("\u00c3[\u0080-\u00bf]|\u00c2[\u00a0-\u00bf]|\u00e2\u20ac")),
)


def odd_unicode(s):
    """Names of odd-Unicode categories present in s (empty tuple for the common clean case)."""
    if _ODD_RE.search(s) is None:
        return ()
    return tuple(name for name, rx in _ODD_CATS if rx.search(s))
