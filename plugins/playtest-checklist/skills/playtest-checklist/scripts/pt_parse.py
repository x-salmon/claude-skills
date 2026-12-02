"""Parse, validate and summarise a PLAYTEST.md. Standard library only."""
import re
from dataclasses import dataclass, field

ID_RE = r"[A-Z][A-Z0-9]{1,5}-\d{2,3}"
SEP = r"\s*[·:–—-]\s*"
TEST_HEAD = re.compile(rf"^###\s+({ID_RE}){SEP}(.+?)\s*$")
BUG_HEAD = re.compile(rf"^###\s+(BUG-\d+){SEP}(.+?)\s*$")
FIELD = re.compile(r"^\s*-\s+\*\*([^*:]+?):\*\*\s*(.*)$")
RESULT = re.compile(r"^\s*-\s+\[( |x|X)\]\s+\*\*Result:\*\*\s*(.*)$")
STEP = re.compile(r"^\s+\d+\.\s+\S")
STATUSES = ("PASS", "FAIL", "BLOCKED", "SKIPPED", "RETIRED", "NOT RUN")
WEAK_EVIDENCE = {"ok", "okay", "works", "worked", "fine", "good", "yes", "pass",
                 "passed", "done", "seen", "saw it", "looks good", "it works"}
SEVERITIES = ("Blocker", "Major", "Minor")
BUG_STATUS = re.compile(r"^(Open|Fixed \(verified run \d+\)|Won't fix|Duplicate)", re.I)
PLACEHOLDER = re.compile(r"\{(?:…|\.\.\.|[A-Za-z][A-Za-z ,/]{10,})\}")
SPAN = re.compile(r"`([^`]+)`(\s*\((?:game|loader)[^)]*\))?", re.I)
QUOTED = re.compile(r'"[^"\n]*"|“[^”\n]*”|`[^`\n]*`')
PLACEHOLDER_SPAN = re.compile(r"\{[^}]*\}")
MIN_EVIDENCE_CHARS = 8
MIN_LOG_PIECE = 3

SECTION_CHECKS = (
    ("load check", re.compile(r"load|install|launch|start-?up|first run", re.I)),
    ("persistence check", re.compile(r"save|persist|restart|reload|relaunch", re.I)),
    ("removal check", re.compile(r"remov|uninstall|disabl|clean", re.I)),
)


@dataclass
class Test:
    id: str
    title: str
    line: int
    section: str
    result_line: int = 0
    checked: bool = False
    status: str = ""
    run: int = 0
    evidence: str = ""
    bug_refs: list = field(default_factory=list)
    stale: bool = False
    fields: dict = field(default_factory=dict)
    steps: int = 0


@dataclass
class Bug:
    id: str
    title: str
    line: int
    text: str = ""
    fields: dict = field(default_factory=dict)


@dataclass
class Doc:
    tests: list = field(default_factory=list)
    bugs: list = field(default_factory=list)
    status_line: str = ""
    quick_pass: list = field(default_factory=list)
    sections: list = field(default_factory=list)
    history_runs: list = field(default_factory=list)
    has_before_start: bool = False
    has_history: bool = False


@dataclass
class Issue:
    level: str
    line: int
    where: str
    message: str

    def render(self):
        return f"{self.level} line {self.line} [{self.where}]: {self.message}"


def strip_comments(text):
    """Blank out HTML comments but keep line numbers stable."""
    return re.sub(r"<!--.*?-->", lambda m: "\n" * m.group().count("\n"), text, flags=re.S)


def parse_result(raw):
    """Split a result line's text into (status, run, evidence, bug refs, stale)."""
    m = re.match(r"(PASS|FAIL|BLOCKED|SKIPPED|RETIRED|not run)\b(.*)$", raw.strip(), re.I)
    if not m:
        return "", 0, "", [], False
    status, rest = m.group(1).upper(), m.group(2).strip()
    run, paren = 0, ""
    pm = re.match(r"\(([^)]*)\)\s*", rest)
    if pm:
        paren = pm.group(1)
        rest = rest[pm.end():]
        rm = re.search(r"run\s+(\d+)", paren)
        run = int(rm.group(1)) if rm else 0
    rest = rest.lstrip(":").strip()
    return status, run, rest, re.findall(r"BUG-\d+", rest), "retest" in paren.lower()


def parse(text):
    doc = Doc()
    state = {"test": None, "bug": None, "current": None}
    section, in_fence, in_history = "", False, False
    for n, line in enumerate(strip_comments(text).splitlines(), 1):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        if in_fence:
            continue
        if line.startswith("## "):
            _close(doc, state)
            section = line[3:].strip()
            doc.sections.append(section)
            low = section.lower()
            in_history = low.startswith("run history")
            doc.has_history = doc.has_history or in_history
            doc.has_before_start = doc.has_before_start or low.startswith("before you start")
        elif line.startswith("### "):
            _close(doc, state)
            _open_block(doc, state, line, n, section)
        elif in_history and line.startswith("|"):
            first = line.strip("| ").split("|")[0].strip()
            if first.isdigit():
                doc.history_runs.append(int(first))
        elif state["test"] is None and state["bug"] is None:
            _scan_header(doc, line)
        else:
            _scan_block(state, line, n)
    _close(doc, state)
    return doc


def _close(doc, state):
    if state["test"] is not None:
        doc.tests.append(state["test"])
    state.update(test=None, bug=None, current=None)


def _open_block(doc, state, line, n, section):
    bm, tm = BUG_HEAD.match(line), TEST_HEAD.match(line)
    if bm:
        state["bug"] = Bug(bm.group(1), bm.group(2), n)
        doc.bugs.append(state["bug"])
    elif tm:
        state["test"] = Test(tm.group(1), tm.group(2), n, section)


def _scan_header(doc, line):
    if line.startswith("**Status:**") and not doc.status_line and not doc.tests:
        doc.status_line = line
    elif line.startswith("**Quick pass"):
        doc.quick_pass = _quick_pass_ids(line)


def _quick_pass_ids(line):
    """IDs in the leading list after the colon; prose after the list may mention other IDs."""
    body = line.split(":**", 1)[-1]
    lead = re.match(rf"\s*(?:{ID_RE}(?:\s*(?:,|and|&)\s*)?)+", body)
    ids = re.findall(ID_RE, lead.group(0) if lead else body)
    return list(dict.fromkeys(ids))


def _scan_block(state, line, n):
    test, bug = state["test"], state["bug"]
    if bug is not None:
        bug.text += line + "\n"
    rm = RESULT.match(line)
    if rm and test is not None:
        test.result_line, test.checked = n, rm.group(1).lower() == "x"
        (test.status, test.run, test.evidence,
         test.bug_refs, test.stale) = parse_result(rm.group(2))
        state["current"] = None
        return
    target = test.fields if test is not None else bug.fields
    fm = FIELD.match(line)
    if fm:
        name = fm.group(1).strip().split(" ")[0].lower()
        target[name] = fm.group(2).strip()
        state["current"] = name
        return
    if test is not None and STEP.match(line):
        test.steps += 1
    current = state["current"]
    if current and line.strip():
        target[current] += " " + line.strip()


# ---------------------------------------------------------------- validate

MIN_PREFIX, MIN_SUFFIX, MAX_GAP = 6, 4, 40


def _assembled_from_source(piece, source_text):
    """True when the piece is a longer prefix and suffix found in source with a short joined part
    between them, as in "[Tag] " + what + " failed: ". Looser than an exact match, so it only warns."""
    pre = next((n for n in range(len(piece), MIN_PREFIX - 1, -1) if piece[:n] in source_text), 0)
    suf = next((n for n in range(len(piece), MIN_SUFFIX - 1, -1) if piece[-n:] in source_text), 0)
    return bool(pre and suf and pre + suf >= len(piece) - MAX_GAP and pre < len(piece))


def _log_pieces(span):
    return [p.strip() for p in PLACEHOLDER_SPAN.split(span) if len(p.strip()) >= MIN_LOG_PIECE]


def _check_log(test, issues, source_text, log_text=None):
    for span, tag in SPAN.findall(test.fields.get("log", "")):
        pieces = _log_pieces(span)
        if tag and pieces:
            # Printed by the game or loader, so it is not in this project: it must come from a real log.
            if log_text is not None and any(p not in log_text for p in pieces):
                issues.append(Issue("WARN", test.line, test.id,
                                    f"Game/loader line {span!r} not found in the log given with --log"))
            continue
        if not pieces and PLACEHOLDER.search(span):
            issues.append(Issue("WARN", test.line, test.id, "Log span is still a template placeholder"))
        elif not pieces:
            issues.append(Issue("ERROR", test.line, test.id,
                                f"Log span `{span}` has no fixed text; it would match every line"))
        elif source_text is not None:
            missing = [p for p in pieces if p not in source_text]
            joined = [p for p in missing if _assembled_from_source(p, source_text)]
            if len(joined) < len(missing):
                bad = next(p for p in missing if p not in joined)
                issues.append(Issue("ERROR", test.line, test.id,
                                    f"Log text {bad!r} not found in source; never invent log lines. "
                                    "If the game or loader prints it, copy it from a real log and add (game) after the span"))
            elif joined:
                issues.append(Issue("WARN", test.line, test.id,
                                    f"Log text {joined[0]!r} is assembled from pieces in source; "
                                    "write the variable part as {…} or confirm it against a real log"))


def _check_result(test, issues, bug_ids):
    if not test.result_line or not test.status:
        issues.append(Issue("ERROR", test.line, test.id,
                            "Missing or unreadable '- [ ] **Result:**' line"))
        return
    s, line, tid = test.status, test.result_line, test.id
    if test.checked and s != "PASS":
        issues.append(Issue("ERROR", line, tid, f"Box is ticked but result is {s}"))
    if s == "PASS" and not test.checked:
        issues.append(Issue("ERROR", line, tid, "PASS needs a ticked box"))
    if s not in ("NOT RUN", "RETIRED") and not test.run:
        issues.append(Issue("ERROR", line, tid, f"{s} needs a run number, e.g. {s} (run 2)"))
    if s == "PASS":
        ev = test.evidence or test.fields.get("evidence", "")
        if len(ev) < MIN_EVIDENCE_CHARS or ev.lower().strip(" .!") in WEAK_EVIDENCE:
            issues.append(Issue("ERROR", line, tid,
                                "PASS has no evidence: say what was seen (screen text, log line, number)"))
    if s in ("BLOCKED", "SKIPPED") and len(test.evidence) < 3:
        issues.append(Issue("ERROR", line, tid, f"{s} needs a reason"))
    if s == "FAIL":
        if not test.bug_refs:
            issues.append(Issue("ERROR", line, tid, "FAIL must link a bug, e.g. -> BUG-3"))
        for ref in test.bug_refs:
            if ref not in bug_ids:
                issues.append(Issue("ERROR", line, tid, f"{ref} is not in the Bugs section"))


def _check_test(test, issues, bug_ids, source_text, log_text=None):
    _check_result(test, issues, bug_ids)
    if test.status == "RETIRED":
        return
    for name in ("setup", "do", "expect"):
        if not test.fields.get(name) and not (name == "do" and test.steps):
            issues.append(Issue("ERROR", test.line, test.id, f"Missing '{name.capitalize()}' field"))
    if not test.fields.get("confirm") and not test.fields.get("log"):
        issues.append(Issue("WARN", test.line, test.id, "No Confirm or Log field: where is the proof?"))
    for name in ("setup", "do", "expect", "confirm"):
        # {n} inside quoted on-screen text or a code span is a runtime value, not a template hole.
        if PLACEHOLDER.search(QUOTED.sub("", test.fields.get(name, ""))):
            issues.append(Issue("WARN", test.line, test.id, f"'{name}' still holds a template placeholder"))
    _check_log(test, issues, source_text, log_text)


def _check_bug(bug, issues, test_ids):
    t = bug.text
    status = re.search(r"\*\*Status:\*\*\s*([^·\n]+)", t)
    sev = re.search(r"\*\*Severity:\*\*\s*([A-Za-z]+)", t)
    ref = re.search(r"\*\*Test:\*\*\s*([^·\n]+)", t)
    if not status or not BUG_STATUS.match(status.group(1).strip()):
        issues.append(Issue("ERROR", bug.line, bug.id,
                            "Status must be Open, Fixed (verified run N), Won't fix or Duplicate"))
    if not sev or sev.group(1).capitalize() not in SEVERITIES:
        issues.append(Issue("ERROR", bug.line, bug.id, "Severity must be Blocker, Major or Minor"))
    if not ref:
        issues.append(Issue("ERROR", bug.line, bug.id, "Missing **Test:** reference"))
    else:
        ids = re.findall(ID_RE, ref.group(1))
        if not ids and "outside the script" not in ref.group(1).lower():
            issues.append(Issue("ERROR", bug.line, bug.id,
                                "Test must be a test ID or 'found outside the script'"))
        for i in ids:
            if i not in test_ids:
                issues.append(Issue("ERROR", bug.line, bug.id, f"Test {i} does not exist"))
    for name in ("seen", "expected", "evidence"):
        if not bug.fields.get(name):
            issues.append(Issue("ERROR", bug.line, bug.id, f"Missing '{name.capitalize()}' field"))


def _check_doc(doc, issues, test_ids):
    if not doc.has_before_start:
        issues.append(Issue("WARN", 1, "doc", "No 'Before you start' section (backup, install check)"))
    if not doc.has_history:
        issues.append(Issue("WARN", 1, "doc", "No 'Run history' section"))
    for label, rx in SECTION_CHECKS:
        if not any(rx.search(t.title) or rx.search(t.section) for t in doc.tests):
            issues.append(Issue("WARN", 1, "doc", f"No {label} found"))
    for i in doc.quick_pass:
        if i not in test_ids:
            issues.append(Issue("ERROR", 1, "quick pass", f"Quick pass lists unknown test {i}"))
    for t in doc.tests:
        if t.run and doc.history_runs and t.run not in doc.history_runs:
            issues.append(Issue("WARN", t.result_line, t.id, f"run {t.run} has no row in Run history"))
    if doc.status_line:
        _check_status_line(doc, issues)


def _check_status_line(doc, issues):
    counts = summarise(doc)["counts"]
    for word, key in (("passed", "PASS"), ("failed", "FAIL"),
                      ("blocked", "BLOCKED"), ("not run", "NOT RUN")):
        m = re.search(rf"(\d+)\s+{word}", doc.status_line)
        if m and int(m.group(1)) != counts[key]:
            issues.append(Issue("ERROR", 1, "status line",
                                f"says {m.group(1)} {word} but the tests show {counts[key]}"))


def validate(text, source_text=None, log_text=None):
    """Return (Doc, [Issue]). source_text enables the invented-log-line check."""
    doc = parse(text)
    issues = []
    if not doc.tests:
        issues.append(Issue("ERROR", 1, "doc", "No tests found (expected '### XX-01 · title' headings)"))
    seen = {}
    for t in doc.tests:
        if t.id in seen:
            issues.append(Issue("ERROR", t.line, t.id, f"Duplicate ID (first at line {seen[t.id]})"))
        seen.setdefault(t.id, t.line)
    bug_ids = {b.id for b in doc.bugs}
    for t in doc.tests:
        _check_test(t, issues, bug_ids, source_text, log_text)
    for b in doc.bugs:
        _check_bug(b, issues, set(seen))
    _check_doc(doc, issues, set(seen))
    return doc, issues


# ------------------------------------------------------------------ status

def summarise(doc):
    counts = {k: 0 for k in STATUSES}
    by_section = {}
    for t in doc.tests:
        key = t.status or "NOT RUN"
        counts[key] += 1
        sec = by_section.setdefault(t.section, {k: 0 for k in STATUSES})
        sec[key] += 1
    passed = {t.id for t in doc.tests if t.status == "PASS"}
    return {
        "total": sum(1 for t in doc.tests if t.status != "RETIRED"),
        "counts": counts,
        "stale": [t.id for t in doc.tests if t.stale],
        "failed": [t.id for t in doc.tests if t.status == "FAIL"],
        "blocked": [t.id for t in doc.tests if t.status == "BLOCKED"],
        "untested": [t.id for t in doc.tests if t.status in ("", "NOT RUN")],
        "quick_pass_remaining": [i for i in doc.quick_pass if i not in passed],
        "open_bugs": [b.id for b in doc.bugs
                      if not re.search(r"\*\*Status:\*\*\s*(Fixed|Won't|Duplicate)", b.text, re.I)],
        "by_section": by_section,
    }


def render_status(summary):
    c = summary["counts"]
    lines = [f"{c['PASS']} passed · {c['FAIL']} failed · {c['BLOCKED']} blocked · "
             f"{c['SKIPPED']} skipped · {c['NOT RUN']} not run (of {summary['total']})"]
    for label, key in (("Failed", "failed"), ("Blocked", "blocked"),
                       ("Stale passes (retest)", "stale"),
                       ("Quick pass still to do", "quick_pass_remaining"),
                       ("Open bugs", "open_bugs")):
        if summary[key]:
            lines.append(f"{label}: {', '.join(summary[key])}")
    for name, sec in summary["by_section"].items():
        lines.append(f"  {name or '(no section)'}: {sec['PASS']} pass, {sec['FAIL']} fail, "
                     f"{sec['BLOCKED']} blocked, {sec['NOT RUN']} not run")
    return "\n".join(lines)
