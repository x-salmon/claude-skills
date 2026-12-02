"""Checks for a single skill folder (the one that holds SKILL.md)."""
import os
import re
from pathlib import Path

from sl_budget import DESC_CAP, entry_cost
from sl_frontmatter import parse_frontmatter, as_bool
from sl_model import ERROR, WARN, INFO
from sl_text import (extract_links, extract_path_mentions, has_trigger_cue, is_external,
                     strip_target, bad_name_chars, TRIGGER_CUES, VAGUE_RE, SELF_REF_RE)

NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
NAME_MAX = 64          # Agent Skills spec; not re-confirmed on the Claude Code page
DESC_SPEC_MAX = 1024   # Agent Skills spec / claude.ai upload limit; approximate
DESC_MIN_CHARS = 50
DESC_MIN_WORDS = 8
MAX_BODY_LINES = 500   # confirmed on the skills page
NEAR_BODY_LINES = 400
KNOWN_FIELDS = {
    "name", "description", "when_to_use", "argument-hint", "arguments",
    "disable-model-invocation", "user-invocable", "allowed-tools", "disallowed-tools",
    "model", "effort", "context", "agent", "background", "hooks", "paths", "shell",
    "metadata", "license", "compatibility",
}
PORTABLE_FIELDS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
BOOL_FIELDS = ("disable-model-invocation", "user-invocable", "background")
EFFORTS = {"low", "medium", "high", "xhigh", "max"}
ORPHAN_DIRS = ("scripts", "references", "assets", "templates", "examples", "resources")
IGNORED_FILES = {"__init__.py", ".gitkeep", ".ds_store", "thumbs.db", ".gitignore"}
TEXT_EXTS = {".md", ".txt", ".py", ".sh", ".ps1", ".json", ".yml", ".yaml", ".toml", ".js",
             ".ts", ".cfg", ".ini", ".csv", ".html", ".css", ".scad", ".bat", ".cmd", ".rb"}


def rel(path, root):
    return os.path.relpath(path, root).replace(os.sep, "/")


def read_text(path):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def lint_skill(skill_dir, report, root, opts):
    """Lint one skill folder. Returns (name, listing_cost) or None if unreadable."""
    skill_dir = Path(skill_dir)
    md = skill_dir / "SKILL.md"
    shown = rel(md, root)
    text = read_text(md)
    if text is None:
        report.add("FM001", ERROR, "SKILL.md not found or unreadable", rel(skill_dir, root))
        return None
    fm = parse_frontmatter(text)
    for rule, sev, msg, line in fm.problems:
        hint = ""
        if rule == "FM003":
            hint = "Claude Code loads the skill with no fields at all when the YAML does not parse"
        report.add(rule, sev, msg, shown, line, hint)
    if not fm.present:
        report.add("FM002", ERROR, "no frontmatter: the first line of SKILL.md must be '---'",
                   shown, 1, "without it name and description are ignored")
    folder = skill_dir.name
    name = check_name(fm, folder, report, shown)
    desc, cue_pos = check_description(fm, report, shown)
    check_fields(fm, report, shown)
    check_body(text, fm, skill_dir, report, shown, opts)
    check_links(text, skill_dir, md, report, root)
    check_other_markdown(skill_dir, report, root)
    check_orphans(skill_dir, text, report, root)
    label = name or folder
    cost = entry_cost(label, desc, str(fm.fields.get("when_to_use", "") or ""))
    return label, cost


def check_name(fm, folder, report, shown):
    line = fm.lines.get("name", 0)
    name = fm.fields.get("name")
    if bad := bad_name_chars(folder):
        report.add("NM006", ERROR, "folder name %r contains %s; Claude Code will not load it" % (folder, bad), shown)
    if folder.lower() == "synced":
        report.add("NM005", ERROR, "folder name 'synced' is reserved for claude.ai syncing", shown)
    if name is None or name == "":
        if fm.present:
            report.add("NM001", WARN, "no 'name' in frontmatter (Claude Code falls back to the "
                       "folder name %r)" % folder, shown, 1, "set it explicitly so the command name is stable")
        return None
    if not isinstance(name, str):
        report.add("NM002", ERROR, "'name' must be a string", shown, line)
        return None
    if bad := bad_name_chars(name):
        report.add("NM006", ERROR, "name contains %s; it will not appear in the / menu" % bad, shown, line)
    if not NAME_RE.match(name):
        report.add("NM002", ERROR, "name %r is not lowercase-hyphen (a-z, 0-9, single hyphens, "
                   "no leading or trailing hyphen)" % name, shown, line)
    if len(name) > NAME_MAX:
        report.add("NM003", ERROR, "name is %d characters; the Agent Skills spec allows %d (approximate: "
                   "not restated on the Claude Code page)" % (len(name), NAME_MAX), shown, line)
    if name != folder:
        report.add("NM004", ERROR, "name %r does not match its folder %r" % (name, folder), shown, line,
                   "rename one so they agree; the spec requires a match")
    if name.startswith("anthropic-skills"):
        report.add("NM005", ERROR, "names starting with 'anthropic-skills' are reserved", shown, line)
    elif re.search(r"(^|-)(claude|anthropic)(-|$)", name):
        report.add("NM005", WARN, "name contains the word 'claude' or 'anthropic'; best-practice guidance "
                   "reserves these (approximate)", shown, line)
    return name


def check_description(fm, report, shown):
    line = fm.lines.get("description", 0)
    desc = fm.fields.get("description")
    when = fm.fields.get("when_to_use", "")
    when = when if isinstance(when, str) else ""
    if not fm.present:
        return "", -1
    if desc is None or (isinstance(desc, str) and not desc.strip()):
        report.add("DS001", ERROR, "no 'description'", shown, 1,
                   "Claude Code falls back to the first body line, which triggers badly")
        return "", -1
    if not isinstance(desc, str):
        report.add("DS001", ERROR, "'description' must be a string", shown, line)
        return "", -1
    combined = desc + (" " + when if when else "")
    n = len(desc)
    if len(combined) > DESC_CAP:
        report.add("DS003", WARN, "description%s is %d characters; the listing cuts each entry at %d" % (
            " + when_to_use" if when else "", len(combined), DESC_CAP), shown, line,
            "put the key use case first and trim")
    elif n > DESC_SPEC_MAX:
        report.add("DS002", WARN, "description is %d characters; the Agent Skills spec and claude.ai "
                   "upload allow %d (approximate), Claude Code accepts up to %d" % (n, DESC_SPEC_MAX, DESC_CAP),
                   shown, line, "shorten it if you also upload the skill to claude.ai or the API")
    if n < DESC_MIN_CHARS or len(desc.split()) < DESC_MIN_WORDS:
        report.add("DS004", WARN, "description is very short (%d characters, %d words); it will rarely "
                   "match a user's request" % (n, len(desc.split())), shown, line,
                   "say what the skill does and when to use it")
    cue = has_trigger_cue(combined)
    if cue < 0:
        report.add("DS005", WARN, "no trigger cue: the description never says when to use the skill",
                   shown, line, "add 'Use when ...' with phrases a user would actually say")
    elif cue > DESC_CAP:
        report.add("DS005", WARN, "the first trigger cue is past character %d, so the listing cuts it off" % DESC_CAP,
                   shown, line, "move the 'Use when' sentence to the front")
    elif cue > 600:
        report.add("DS005", INFO, "the first trigger cue is %d characters in; leading with it is safer when "
                   "the listing is squeezed" % cue, shown, line)
    if VAGUE_RE.search(desc):
        report.add("DS006", WARN, "vague wording (%r); name the concrete inputs, outputs and triggers" %
                   VAGUE_RE.search(desc).group(0), shown, line)
    name = str(fm.fields.get("name", "") or "")
    words = set(re.findall(r"[a-z0-9]+", desc.lower()))
    if name and words and words <= set(name.split("-")) | {"a", "the", "tool", "skill"}:
        report.add("DS006", WARN, "description only restates the name", shown, line)
    if SELF_REF_RE.search(desc):
        report.add("DS007", INFO, "description is written in the first or second person; third person "
                   "reads more reliably in the listing", shown, line)
    if "<" in combined or ">" in combined:
        report.add("DS009", WARN, "'<' or '>' in the description are shown as &lt; and &gt;", shown, line,
                   "use [square brackets] for placeholders")
    return desc, cue


def check_fields(fm, report, shown):
    if not fm.present:
        return
    for key in fm.fields:
        line = fm.lines.get(key, 0)
        if key not in KNOWN_FIELDS:
            report.add("FM004", WARN, "unknown frontmatter field %r (Claude Code silently ignores it; "
                       "check the spelling)" % key, shown, line)
        elif key not in PORTABLE_FIELDS:
            report.add("FM005", INFO, "field %r works in Claude Code but claude.ai uploads and the Skills "
                       "API reject it" % key, shown, line)
    for key in BOOL_FIELDS:
        if key in fm.fields and as_bool(fm.fields[key]) is None:
            report.add("FM007", WARN, "%r should be true or false, got %r" % (key, fm.fields[key]),
                       shown, fm.lines.get(key, 0))
    eff = fm.fields.get("effort")
    if isinstance(eff, str) and eff and eff not in EFFORTS:
        report.add("FM007", WARN, "effort %r is not one of %s" % (eff, ", ".join(sorted(EFFORTS))),
                   shown, fm.lines.get("effort", 0))
    ctx = fm.fields.get("context")
    if isinstance(ctx, str) and ctx and ctx != "fork":
        report.add("FM007", WARN, "context only accepts 'fork', got %r" % ctx, shown, fm.lines.get("context", 0))
    compat = fm.fields.get("compatibility")
    if isinstance(compat, str) and len(compat) > 500:
        report.add("FM007", WARN, "compatibility is %d characters; the limit is 500" % len(compat),
                   shown, fm.lines.get("compatibility", 0))
    if as_bool(fm.fields.get("disable-model-invocation", False)) and as_bool(fm.fields.get("user-invocable", True)) is False:
        report.add("FM009", WARN, "disable-model-invocation: true together with user-invocable: false "
                   "leaves nobody able to invoke the skill", shown, fm.lines.get("user-invocable", 0))


def check_body(text, fm, skill_dir, report, shown, opts):
    total = len(text.splitlines())
    limit = opts.get("max_lines", MAX_BODY_LINES)
    has_refs = (skill_dir / "references").is_dir()
    if total > limit:
        tip = ("move detail into references/ files and link them from SKILL.md" if not has_refs else
               "move more detail into the existing references/ files and link them")
        report.add("BD001", WARN, "SKILL.md is %d lines; keep it under %d (progressive disclosure)" % (total, limit),
                   shown, limit + 1, tip)
    elif total > opts.get("near_lines", NEAR_BODY_LINES):
        report.add("BD001", INFO, "SKILL.md is %d lines, approaching the %d line guideline" % (total, limit), shown)
    if fm.present and fm.terminated and len([l for l in fm.body.splitlines() if l.strip()]) < 3:
        report.add("BD002", WARN, "the body has almost no instructions", shown, fm.body_start)


def resolve(base_dir, target):
    return (base_dir / target.replace("\\", "/")).resolve() if target else None


def check_links(text, skill_dir, md, report, root):
    shown = rel(md, root)
    seen_links = set()
    for line, target in extract_links(text):
        if is_external(target):
            continue
        clean = strip_target(target)
        if not clean:
            continue
        seen_links.add(clean.lstrip("./"))
        if "\\" in clean:
            report.add("LK007", WARN, "link %r uses backslashes; use forward slashes" % target, shown, line)
        if clean.startswith("/") or re.match(r"^[A-Za-z]:[\\/]", clean) or clean.startswith("~"):
            report.add("LK003", WARN, "link %r is an absolute path and will not exist on other machines" % target,
                       shown, line)
            continue
        dest = resolve(skill_dir, clean)
        if not dest.exists():
            report.add("LK001", ERROR, "broken link: %r does not exist" % clean, shown, line)
        elif skill_dir.resolve() not in dest.parents and dest != skill_dir.resolve():
            report.add("LK004", WARN, "link %r leaves the skill folder; it may not be shipped with the skill" %
                       clean, shown, line)
    for line, path in extract_path_mentions(text):
        if path.lstrip("./") in seen_links:
            continue
        if not (skill_dir / path).exists():
            report.add("LK002", WARN, "mentioned path %r does not exist in the skill folder" % path, shown, line,
                       "fix the path, or ignore if it is a file the skill creates")


def check_other_markdown(skill_dir, report, root):
    files = [skill_dir / "README.md"] + sorted((skill_dir / "references").glob("**/*.md")) \
        if (skill_dir / "references").is_dir() else [skill_dir / "README.md"]
    for f in files:
        if not f.is_file():
            continue
        text = read_text(f) or ""
        for line, target in extract_links(text):
            if is_external(target) or not strip_target(target):
                continue
            clean = strip_target(target)
            if clean.startswith(("/", "~")) or re.match(r"^[A-Za-z]:[\\/]", clean):
                continue
            if not resolve(f.parent, clean).exists():
                report.add("LK005", WARN, "broken link: %r does not exist" % clean, rel(f, root), line)


def candidate_files(skill_dir):
    out = []
    for d in ORPHAN_DIRS:
        base = skill_dir / d
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*")):
            if (p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
                    and p.name.lower() not in IGNORED_FILES and not p.name.lower().startswith("requirements")):
                out.append(p)
    return out


IMPORT_STMT = re.compile(r"(?m)^[ \t]*(?:from|import)\b[^\n(]*(?:\([^)]*\))?[^\n]*")


def mentioned_by(target, skill_dir, source_text, source_is_py):
    r = target.relative_to(skill_dir).as_posix()
    if r in source_text:
        return True
    if re.search(r"(?<![\w.-])%s(?![\w-])" % re.escape(target.name), source_text):
        return True
    parts = r.split("/")
    for depth in range(2, len(parts)):          # a mentioned sub-folder covers its files
        if re.search(r"(?<![\w.-])%s(?![\w.-])" % re.escape("/".join(parts[:depth])), source_text):
            return True
    if source_is_py and target.suffix == ".py":
        stem = re.compile(r"\b%s\b" % re.escape(target.stem))
        return any(stem.search(m.group(0)) for m in IMPORT_STMT.finditer(source_text))
    return False


def all_source_files(skill_dir):
    out = []
    for d in ORPHAN_DIRS:
        base = skill_dir / d
        if base.is_dir():
            out.extend(p for p in sorted(base.rglob("*")) if p.is_file() and "__pycache__" not in p.parts)
    return out


def check_orphans(skill_dir, skill_text, report, root):
    cands = candidate_files(skill_dir)
    if not cands:
        return
    sources = {"SKILL.md": ("SKILL.md", skill_text, False)}
    texts = {}
    for p in [skill_dir / "README.md"] + all_source_files(skill_dir):
        if p.is_file() and p.suffix.lower() in TEXT_EXTS:
            texts[p] = read_text(p) or ""
    for p, t in texts.items():
        sources[p.relative_to(skill_dir).as_posix()] = (p, t, p.suffix == ".py")
    graph = {k: set() for k in sources}
    mentioned_anywhere = set()
    for key, (src, t, is_py) in sources.items():
        for c in cands:
            ck = c.relative_to(skill_dir).as_posix()
            if ck != key and mentioned_by(c, skill_dir, t, is_py):
                graph[key].add(ck)
                mentioned_anywhere.add(ck)
    reachable, stack = set(), ["SKILL.md"]
    while stack:
        cur = stack.pop()
        for nxt in graph.get(cur, ()):
            if nxt not in reachable:
                reachable.add(nxt)
                stack.append(nxt)
    unreached = []
    for c in cands:
        ck = c.relative_to(skill_dir).as_posix()
        if ck not in mentioned_anywhere:
            report.add("OR001", WARN, "orphan: %s is never mentioned by any file" % ck, rel(c, root), 0,
                       "link it from SKILL.md or delete it")
        elif ck not in reachable:
            unreached.append(ck)
    if unreached:
        shown_names = ", ".join(unreached[:5]) + (" and %d more" % (len(unreached) - 5) if len(unreached) > 5 else "")
        report.add("OR002", INFO, "%d file(s) are mentioned only by README or tests, never reachable from "
                   "SKILL.md: %s" % (len(unreached), shown_names), rel(skill_dir, root), 0,
                   "mention them in SKILL.md if Claude needs them")
