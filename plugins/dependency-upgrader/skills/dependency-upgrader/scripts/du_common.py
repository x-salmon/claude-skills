"""Shared helpers: command runner, git wrapper, input validation.

All subprocess work goes through ``run_command`` and ``which`` so tests can
replace them with fakes (no package manager is ever needed to run the tests).
"""
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

TAIL_CHARS = 4000
# Names and versions end up in argv lists (never a shell). Reject anything that
# could be read as an option or smuggle whitespace, e.g. from a tampered plan file.
NAME_RE = re.compile(r"^[A-Za-z0-9@][A-Za-z0-9@/._~+-]*$")
VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+~-]*$")


class DuError(Exception):
    """A problem the user must fix; the CLI prints it and exits 2."""


@dataclass
class Result:
    rc: int
    out: str = ""
    err: str = ""
    missing: bool = False
    timed_out: bool = False

    @property
    def ok(self):
        return self.rc == 0 and not self.missing and not self.timed_out

    @property
    def text(self):
        parts = [p for p in (self.out, self.err) if p]
        return "\n".join(parts)


def which(name):
    return shutil.which(name)


def run_command(cmd, cwd, timeout=900):
    """Run argv ``cmd`` in ``cwd`` without a shell. Never raises."""
    exe = which(cmd[0])
    if not exe:
        return Result(127, err=f"command not found: {cmd[0]}", missing=True)
    try:
        p = subprocess.run([exe] + list(cmd[1:]), cwd=str(cwd), capture_output=True,
                           stdin=subprocess.DEVNULL, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired as e:
        return Result(124, out=_s(e.stdout), err=_s(e.stderr) + "\ntimed out", timed_out=True)
    except OSError as e:
        return Result(126, err=str(e), missing=True)
    return Result(p.returncode, p.stdout or "", p.stderr or "")


def _s(v):
    if v is None:
        return ""
    return v.decode("utf-8", "replace") if isinstance(v, bytes) else v


def tail(text, limit=TAIL_CHARS):
    text = text.strip()
    return text if len(text) <= limit else "...[truncated]...\n" + text[-limit:]


def check_name(name):
    if not isinstance(name, str) or not NAME_RE.match(name):
        raise DuError(f"refusing unsafe package name: {name!r}")
    return name


def check_version(version):
    if not isinstance(version, str) or not VERSION_RE.match(version):
        raise DuError(f"refusing unsafe version string: {version!r}")
    return version


def fmt_cmd(argv):
    return " ".join(a if re.match(r"^[\w@%+=:,./\\-]+$", a) else '"' + a.replace('"', '\\"') + '"' for a in argv)


def git(top, *args):
    return run_command(["git", "-c", "core.fsmonitor=false", *args], top, timeout=120)


def git_top(root):
    """Return (top Path, prefix) for the repo containing root, or None."""
    r = git(root, "rev-parse", "--show-toplevel", "--show-prefix")
    if not r.ok:
        return None
    lines = r.out.splitlines()
    if not lines:
        return None
    return Path(lines[0].strip()), (lines[1].strip() if len(lines) > 1 else "")


def parse_status(text):
    """Parse ``git status --porcelain=v1 -z`` into [(code, path)]."""
    out, entries = [], text.split("\0")
    i = 0
    while i < len(entries):
        e = entries[i]
        i += 1
        if len(e) < 4:
            continue
        code, path = e[:2], e[3:]
        if code[0] in "RC":
            i += 1  # skip the original-path field
        out.append((code, path))
    return out
