"""Shared OpenSCAD helpers: find the binary, run it, parse its log, read a file's part list.

Standard library only, so render_views.py and export_stl.py run with any Python 3.9+.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_TIMEOUT_S = 900  # CGAL renders of detailed parts in 2021.01 can take minutes
PROBE_TIMEOUT_S = 60  # --version / --help answer in about a second

# Checked in order after $OPENSCAD and PATH. On Windows, openscad.com is the console
# build: it prints ECHO/WARNING lines to the terminal, openscad.exe does not.
WINDOWS_CANDIDATES = [
    r"C:\Program Files\OpenSCAD\openscad.com",
    r"C:\Program Files\OpenSCAD (Nightly)\openscad.com",
    r"C:\Program Files (x86)\OpenSCAD\openscad.com",
]
MAC_CANDIDATES = ["/Applications/OpenSCAD.app/Contents/MacOS/OpenSCAD"]
# Unzipped development snapshots (files.openscad.org/snapshots), one folder per version. Checked before
# the installed release because snapshots have the Manifold backend, which exports 10-100x faster.
SNAPSHOT_ROOT = (
    Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Programs" / "OpenSCAD-nightly"
)

# Views that are not printable parts. Anything else in the `part` list gets exported.
NON_PRINTABLE_PARTS = {"assembly", "all", "exploded"}

PART_LINE = re.compile(r'^\s*part\s*=\s*"([^"]*)"\s*;\s*//\s*\[([^\]]*)\]', re.MULTILINE)
NUMBER = re.compile(r"^-?\d+(\.\d+)?$")


@dataclass
class RunResult:
    returncode: int
    echoes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    log: str = ""

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.errors


def snapshot_candidates(root: Path = SNAPSHOT_ROOT) -> list[str]:
    """openscad.com in each unzipped snapshot folder, newest version first (names sort by date)."""
    return [str(p) for p in sorted(root.glob("OpenSCAD-*/openscad.com"), reverse=True)]


def find_openscad() -> str:
    """Return the path of the OpenSCAD executable, or exit with install instructions."""
    env = os.environ.get("OPENSCAD")
    if env and Path(env).exists():
        return env
    for name in ("openscad.com", "openscad"):
        found = shutil.which(name)
        if found:
            return found
    candidates = [*snapshot_candidates(), *WINDOWS_CANDIDATES] if os.name == "nt" else MAC_CANDIDATES
    for path in candidates:
        if Path(path).exists():
            return path
    sys.exit(
        "OpenSCAD not found. Install it from https://openscad.org/downloads.html, "
        "or set the OPENSCAD environment variable to the executable's path."
    )


def _probe(exe: str, flag: str) -> str:
    """Combined output of a quick `openscad <flag>`; exits with a clear message if it hangs."""
    try:
        out = subprocess.run(
            [exe, flag], capture_output=True, text=True, timeout=PROBE_TIMEOUT_S, check=False
        )
    except subprocess.TimeoutExpired:
        sys.exit(f"`{exe} {flag}` did not answer in {PROBE_TIMEOUT_S}s; is OpenSCAD stuck on a dialog?")
    return out.stdout + out.stderr


def openscad_version(exe: str) -> str:
    text = _probe(exe, "--version").strip()
    match = re.search(r"version\s+(\S+)", text)
    return match.group(1) if match else text


def supports_manifold(exe: str) -> bool:
    """Builds from 2024 on have the Manifold backend, which renders 10-100x faster than CGAL."""
    return "--backend" in _probe(exe, "--help")


def scad_literal(value: str) -> str:
    """Turn a command-line value into an OpenSCAD literal: numbers, booleans, vectors and
    already-quoted strings pass through; anything else becomes a quoted string."""
    v = value.strip()
    if NUMBER.match(v) or v in ("true", "false", "undef") or v.startswith(("[", '"')):
        return v
    return '"' + v.replace('"', '\\"') + '"'


def define_args(defines: list[str] | None) -> list[str]:
    """['part=lid', 'wall=2'] -> ['-D', 'part="lid"', '-D', 'wall=2']"""
    args: list[str] = []
    for item in defines or []:
        if "=" not in item:
            sys.exit(f"Bad -D value {item!r}: expected name=value")
        name, value = item.split("=", 1)
        args += ["-D", f"{name.strip()}={scad_literal(value)}"]
    return args


def parse_log(text: str) -> tuple[list[str], list[str], list[str]]:
    echoes, warnings, errors = [], [], []
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("ECHO:"):
            echoes.append(line[5:].strip())
        elif line.startswith(("WARNING:", "EXPORT-WARNING:", "DEPRECATED:")):
            warnings.append(line.split(":", 1)[1].strip())
        elif line.startswith("ERROR:") or "Parser error" in line:
            errors.append(line.split(":", 1)[1].strip() if ":" in line else line)
    return echoes, warnings, errors


def run_openscad(exe: str, args: list[str], timeout: int = DEFAULT_TIMEOUT_S) -> RunResult:
    try:
        out = subprocess.run([exe, *args], capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return RunResult(returncode=124, errors=[f"OpenSCAD timed out after {timeout}s"])
    log = (out.stdout or "") + (out.stderr or "")
    echoes, warnings, errors = parse_log(log)
    return RunResult(out.returncode, echoes, warnings, errors, log)


def report_log(result: RunResult, label: str) -> None:
    """Print ECHO/WARNING/ERROR lines once per label, so the caller sees what OpenSCAD said."""
    for line in dict.fromkeys(result.echoes):
        print(f"  [{label}] ECHO {line}")
    for line in dict.fromkeys(result.warnings):
        print(f"  [{label}] WARNING {line}")
    for line in dict.fromkeys(result.errors):
        print(f"  [{label}] ERROR {line}")
    if result.returncode != 0 and not result.errors:
        tail = "\n".join(result.log.strip().splitlines()[-5:])
        print(f"  [{label}] OpenSCAD exited {result.returncode}:\n{tail}")


def list_parts(scad_path: Path) -> list[str]:
    """Options of the `part = "...";  // [a, b, c]` Customizer selector, or [] if there is none."""
    match = PART_LINE.search(scad_path.read_text(encoding="utf-8", errors="replace"))
    if not match:
        return []
    options = [opt.split(":", 1)[0].strip() for opt in match.group(2).split(",")]
    return [opt for opt in options if opt]


def printable_parts(scad_path: Path) -> list[str]:
    return [p for p in list_parts(scad_path) if p not in NON_PRINTABLE_PARTS]


def has_variable(scad_path: Path, name: str) -> bool:
    text = scad_path.read_text(encoding="utf-8", errors="replace")
    return re.search(rf"^\s*{re.escape(name)}\s*=", text, re.MULTILINE) is not None
