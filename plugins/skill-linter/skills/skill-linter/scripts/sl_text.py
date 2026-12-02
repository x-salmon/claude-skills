"""Text helpers: link and path extraction, and the description heuristics."""
import re
import unicodedata

FENCE_RE = re.compile(r"^\s*(```|~~~)")
LINK_RE = re.compile(r"!?\[[^\]\n]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
PATH_DIRS = ("scripts", "references", "assets", "templates", "examples", "resources",
             "evals", "data", "docs", "agents")
PATH_RE = re.compile(
    r"(?<![\w/.~$}\\-])(?:\./|\$\{CLAUDE_SKILL_DIR\}/)?"
    r"((?:%s)/[^\s`'\")\]>,;:|*<{}$]+)" % "|".join(PATH_DIRS))

TRIGGER_CUES = re.compile(
    r"\b(use (this |it |the skill )?(skill )?(when|whenever|for|if|before|after|to|any ?time)"
    r"|when(ever)? (the )?(user|you|someone|asked|asking|a user|working|building|writing|editing)"
    r"|trigger(s|ed)?\b|activate[sd]? (when|for|on)|invoke (when|for)"
    r"|if (the )?(user|you)\b|asks? (for|to|about|you)\b|should be used"
    r"|call (this )?(skill )?(when|for)|(requests?|tasks?|questions?) (to|about|that|involving|like)"
    r"|mentions?\b|says?\b|wants? to\b)", re.I)
QUOTED_PHRASE = re.compile(r"[\"“][^\"”]{3,}[\"”]")
VAGUE_RE = re.compile(
    r"\b(helps? (you )?with|assist(s|ant)? (you )?with|various|miscellaneous|utility|utilities"
    r"|stuff|things|general[- ]purpose|handles? (everything|all|tasks)|and more|etc\.?)\b", re.I)
SELF_REF_RE = re.compile(r"(^\s*(i|we)\b)|\bI (can|will|help|am)\b|\byou can use this\b", re.I)
NEGATIVE_SCOPE_RE = re.compile(r"\b(not for|don'?t use|do not use|instead use|out of scope|separate work)\b", re.I)


def iter_lines_outside_fences(text):
    """Yield (line_number, line) for lines not inside a fenced code block."""
    in_fence = False
    for n, line in enumerate(text.splitlines(), 1):
        if FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if not in_fence:
            yield n, line


def extract_links(text):
    """Markdown link targets outside code fences: list of (line, raw target)."""
    out = []
    for n, line in iter_lines_outside_fences(text):
        scrubbed = re.sub(r"`[^`\n]*`", "", line)
        for m in LINK_RE.finditer(scrubbed):
            out.append((n, m.group(1)))
    return out


def is_external(target):
    return (not target or target.startswith("#") or target.startswith("//")
            or bool(SCHEME_RE.match(target)))


def strip_target(target):
    return re.split(r"[#?]", target, maxsplit=1)[0]


def extract_path_mentions(text):
    """Skill-relative path mentions anywhere in the text: list of (line, path)."""
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        for m in PATH_RE.finditer(line):
            path = m.group(1).rstrip(".")
            if "..." in path or path.endswith("/") and path.count("/") < 1:
                continue
            out.append((n, path))
    return out


def has_trigger_cue(text):
    """Return the character offset of the first trigger cue, or -1."""
    best = -1
    for rx in (TRIGGER_CUES, QUOTED_PHRASE):
        m = rx.search(text)
        if m and (best < 0 or m.start() < best):
            best = m.start()
    return best


def bad_name_chars(name):
    """Describe characters Claude Code refuses in a skill name, or ''."""
    problems = []
    if "<" in name or ">" in name:
        problems.append("angle brackets")
    if "  " in name or name != name.strip():
        problems.append("leading, trailing or doubled spaces")
    for ch in name:
        cat = unicodedata.category(ch)
        if cat in ("Cc", "Cf", "Co", "Cn") or ch in "   ":
            problems.append("control, zero-width, bidi or private-use character U+%04X" % ord(ch))
            break
    return "; ".join(problems)
