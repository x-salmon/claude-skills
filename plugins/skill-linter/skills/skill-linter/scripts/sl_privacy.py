"""Optionally run privacy-check when it is installed next to the skill."""
import json
import subprocess
import sys
from pathlib import Path

from sl_model import ERROR, WARN, INFO

TIMEOUT_SECONDS = 120
REL_SCRIPT = Path("privacy-check") / "skills" / "privacy-check" / "scripts" / "privacy_check.py"


def find_privacy_check(start, extra=None):
    """Look for privacy_check.py in sibling plugin folders or ~/.claude/skills."""
    start = Path(start).resolve()
    candidates = [Path(extra)] if extra else []
    for parent in [start] + list(start.parents)[:6]:
        candidates.append(parent / REL_SCRIPT)
        candidates.append(parent / "plugins" / REL_SCRIPT)
        candidates.append(parent / "privacy-check" / "scripts" / "privacy_check.py")
    candidates.append(Path.home() / ".claude" / "skills" / "privacy-check" / "scripts" / "privacy_check.py")
    for c in candidates:
        if c.is_file():
            return c
    return None


def run_privacy_check(target, report, script=None):
    """Run the scanner (isolated mode, no personal denylist) and record findings."""
    script = find_privacy_check(target, script)
    if script is None:
        report.add("PV001", INFO, "privacy-check was not found next to this skill, so the privacy scan was skipped",
                   hint="install the privacy-check plugin and re-run with --privacy")
        return
    cmd = [sys.executable, "-I", str(script), str(target), "--no-default-denylist", "--json"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT_SECONDS)
        data = json.loads(proc.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        report.add("PV002", WARN, "privacy-check could not be run: %s" % type(exc).__name__)
        return
    for f in data.get("findings", []):
        sev = ERROR if f.get("severity") == "high" else WARN if f.get("severity") == "medium" else INFO
        report.add("PV003", sev, "privacy-check %s [%s]: %s" % (f.get("severity"), f.get("rule"), f.get("snippet", "")),
                   str(f.get("file", "")).replace("\\", "/"), int(f.get("line") or 0), f.get("fix", ""))
