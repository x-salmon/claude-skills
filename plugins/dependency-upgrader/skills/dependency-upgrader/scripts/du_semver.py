"""Version parsing and patch/minor/major classification.

Tolerant of semver, PEP 440 (1.2.3rc1, 1.0.post1), Go (v1.2.3, +incompatible)
and NuGet (1.2.3.4) shapes. See references/semver-and-pre-1.0.md.
"""
import re

LEVELS = ["patch", "minor", "major", "unknown"]
RANK = {lv: i for i, lv in enumerate(LEVELS)}
_RE = re.compile(r"^(\d+(?:\.\d+){0,3})(.*)$")
_POST = re.compile(r"^(post|rev|r)\.?\d*$", re.I)


class Version:
    __slots__ = ("raw", "release", "pre", "post")

    def __init__(self, raw, release, pre, post):
        self.raw, self.release, self.pre, self.post = raw, release, pre, post

    @property
    def major(self):
        return self.release[0]

    @property
    def minor(self):
        return self.release[1]

    def key(self):
        pre_key = (1,) if self.pre is None else (0, _natural(self.pre))
        return (self.release, pre_key, self.post)

    def __repr__(self):
        return f"Version({self.raw!r})"


def _natural(s):
    return tuple((0, int(p)) if p.isdigit() else (1, p) for p in re.findall(r"\d+|[A-Za-z]+", s.lower()))


def parse(raw):
    """Return a Version or None when ``raw`` is not a version."""
    if not isinstance(raw, str):
        return None
    s = raw.strip().lstrip("=vV").strip()
    s = s.split("+", 1)[0]
    m = _RE.match(s)
    if not m:
        return None
    nums = [int(x) for x in m.group(1).split(".")]
    release = tuple((nums + [0, 0, 0, 0])[:4])
    rest = m.group(2).lstrip("-._")
    if not rest:
        return Version(raw, release, None, 0)
    if _POST.match(rest):
        digits = re.findall(r"\d+", rest)
        return Version(raw, release, None, int(digits[0]) if digits else 1)
    return Version(raw, release, rest, 0)


def compare(a, b):
    ka, kb = a.key(), b.key()
    return (ka > kb) - (ka < kb)


def classify(current, target):
    """Return (level, is_prerelease). level is patch/minor/major/unknown/same/downgrade."""
    a, b = parse(current), parse(target)
    if a is None or b is None:
        return "unknown", False
    c = compare(b, a)
    if c == 0:
        return "same", False
    if c < 0:
        return "downgrade", False
    for i, (x, y) in enumerate(zip(a.release, b.release)):
        if x != y:
            return ("major", "minor", "patch", "patch")[i], b.pre is not None
    return "patch", b.pre is not None


def effective_level(current, target, level, strict_zero=True):
    """Apply the pre-1.0 rule: for 0.y.z a minor bump may break, for 0.0.z any bump may."""
    if not strict_zero or level not in ("minor", "patch"):
        return level
    a = parse(current)
    if a is None or a.major != 0:
        return level
    if a.minor == 0:
        return "major"
    return "major" if level == "minor" else level


def max_level(levels):
    return max(levels, key=lambda lv: RANK.get(lv, 3)) if levels else "patch"


def within(level, ceiling):
    return RANK.get(level, 3) <= RANK[ceiling]


def pre_1_0_risk(current, level):
    a = parse(current)
    return bool(a and a.major == 0 and level in ("minor", "patch"))
