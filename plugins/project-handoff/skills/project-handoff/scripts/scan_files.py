"""Filesystem-only scanning shared by discover.py's git, folder and sweep modes.

Nothing here runs git or writes anything. Every walk is bounded and skips
dependency/build caches so it stays fast on big projects.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
from pathlib import Path

MAX_WALK_FILES = 20000
MAX_TEST_FILE_SAMPLE = 15
ARTIFACT_WALK_DEPTH = 4
MAX_ARTIFACTS = 20
MAX_TODO_FILE_BYTES = 1_000_000
BUILD_SCAN_LIMIT = 5000
MAX_RECENT_FILES = 12
TODO_WORDS = ("TODO", "FIXME", "HACK", "XXX")
TODO_RE = re.compile(r"\b(" + "|".join(TODO_WORDS) + r")\b")
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".next",
             "bin", "obj", "target", ".gradle", ".idea", ".vs", ".claude"}
TEST_FILE_RE = re.compile(
    r"(^|/)(tests?|__tests__|spec|e2e)/"
    r"|\.(test|spec)\.[cm]?[jt]sx?$"
    r"|(^|/)test_[^/]+\.py$|_test\.(py|go)$"
    r"|Tests?\.cs$|Test\.java$|_spec\.rb$",
    re.IGNORECASE)
TEST_DIR_NAMES = {"test", "tests", "__tests__", "spec", "e2e"}
TEST_WORD_RE = re.compile(r"\btest(s|ing)?\b", re.IGNORECASE)
DOC_RE = re.compile(
    r"^(STATUS|PLAN|PHASE\d*|TODO|ROADMAP|CHANGELOG|README|CLAUDE|HANDOFF|"
    r"NOTES|QA|TESTING|TEST[-_]?PLAN|AGENTS|DESIGN|PLAYTEST)[^/]*\.(md|txt)$", re.IGNORECASE)
ARTIFACT_NAMES = {"lastfailed", "lcov.info", "coverage-summary.json",
                  "coverage.xml", ".coverage", "results.json"}
ARTIFACT_DIRS = {"test-results", "TestResults", "playwright-report", "coverage",
                 "htmlcov", "allure-results", "qa", "screenshots"}
ARTIFACT_SUFFIXES = (".trx",)
ARTIFACT_PREFIXES = ("junit", "test-report", "test-results")
# Folders that hold built or packaged output rather than source.
BUILD_DIRS = ("dist", "release", "out", "build", "publish", "package")
SOURCE_EXTS = {".cs", ".fs", ".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".vue",
               ".svelte", ".go", ".rs", ".java", ".kt", ".c", ".cc", ".cpp", ".h", ".hpp",
               ".lua", ".gd", ".rb", ".php", ".swift", ".csproj", ".fsproj", ".sln",
               ".ps1", ".sh", ".toml", ".html", ".css", ".scss", ".scad"}
TODO_EXTS = SOURCE_EXTS | {".md", ".txt", ".json", ".yml", ".yaml", ".xml", ".csv", ".ini"}
PROJECT_MARKERS = ("package.json", "pyproject.toml", "setup.py", "Cargo.toml", "go.mod",
                   "build.ps1", "Makefile", "CMakeLists.txt", "manifest.xml")
PROJECT_MARKER_GLOBS = ("*.csproj", "*.sln", "*.scad", "src/*.csproj")


def iso(ts: float) -> str:
    return dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


def safe_read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def walk_files(root: Path, max_files: int = MAX_WALK_FILES) -> list[tuple[str, float]]:
    """(relative posix path, mtime) for files outside SKIP_DIRS, bounded."""
    out: list[tuple[str, float]] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            p = Path(dirpath) / name
            try:
                mtime = p.stat().st_mtime
            except OSError:
                continue
            out.append((p.relative_to(root).as_posix(), mtime))
            if len(out) >= max_files:
                return out
    return out


def is_source(rel: str) -> bool:
    top = rel.split("/", 1)[0]
    if top in BUILD_DIRS or top in ARTIFACT_DIRS:
        return False
    return Path(rel).suffix.lower() in SOURCE_EXTS


def newest_source(walked: list[tuple[str, float]]) -> tuple[str, float] | None:
    sources = [w for w in walked if is_source(w[0])]
    return max(sources, key=lambda w: w[1]) if sources else None


def recent_files(walked: list[tuple[str, float]], count: int = MAX_RECENT_FILES) -> list[str]:
    newest = sorted(walked, key=lambda w: -w[1])[:count]
    return [f"{iso(m)}  {rel}" for rel, m in newest]


def looks_like_project(path: Path) -> bool:
    if (path / ".git").exists():
        return True
    if any((path / m).exists() for m in PROJECT_MARKERS):
        return True
    return any(next(path.glob(g), None) is not None for g in PROJECT_MARKER_GLOBS)


def child_projects(path: Path) -> list[Path]:
    try:
        kids = sorted(p for p in path.iterdir() if p.is_dir() and not p.name.startswith("."))
    except OSError:
        return []
    return [k for k in kids if looks_like_project(k)]


# ---------------------------------------------------------------- tests

def test_commands(root: Path, files: list[str]) -> list[str]:
    cmds = []
    for pkg in [f for f in files if f.endswith("package.json") and f.count("/") <= 1 and "node_modules" not in f]:
        scripts = (read_json(root / pkg) or {}).get("scripts") or {}
        where = "" if pkg == "package.json" else f" (in {Path(pkg).parent.as_posix()})"
        for key, val in scripts.items():
            if re.search(r"test|e2e|spec|check|lint|typecheck|verify|qa", key, re.I):
                cmds.append(f"npm run {key}{where}  ->  {val}")
    names = {Path(f).name.lower() for f in files}
    if names & {"pytest.ini", "conftest.py", "tox.ini"} or any(
            f.endswith("pyproject.toml") and "pytest" in safe_read(root / f) for f in files if f.count("/") == 0):
        cmds.append("pytest  (pytest config found)")
    for proj in [f for f in files if f.endswith(".csproj")]:
        text = safe_read(root / proj)
        if re.search(r"Microsoft\.NET\.Test\.Sdk|xunit|nunit|MSTest", text, re.I):
            cmds.append(f"dotnet test {proj}")
        elif TEST_FILE_RE.search(proj) and re.search(r"<OutputType>\s*Exe", text, re.I):
            cmds.append(f"dotnet build {proj}, then run its exe  (console test runner, no test SDK)")
    if "cargo.toml" in names:
        cmds.append("cargo test")
    if "go.mod" in names:
        cmds.append("go test ./...")
    if "makefile" in names and re.search(r"^test:", safe_read(root / "Makefile"), re.M):
        cmds.append("make test")
    for f in files:
        if f.count("/") == 0 and re.search(r"\.(ps1|sh|cmd|bat)$|^(makefile|justfile)$", f, re.I):
            hits = [ln.strip() for ln in safe_read(root / f).splitlines() if TEST_WORD_RE.search(ln)]
            if hits:
                cmds.append(f"(build script runs tests) {f}: " + " | ".join(h[:80] for h in hits[:3]))
    cmds += [f"(script) {f}" for f in files
             if re.search(r"(^|/)[^/]*(test|verify|check|qa)[^/]*\.(ps1|sh|cmd|bat|py)$", f, re.I)
             and not TEST_FILE_RE.search(f)][:10]
    return cmds


def missing_test_projects(root: Path) -> list[str]:
    """Project files that a build left a record of (obj/project.assets.json) but
    that no longer exist. Tests built from them can't be re-run as-is."""
    out = []
    for assets in list(root.glob("*/obj/project.assets.json")) + list(root.glob("*/*/obj/project.assets.json")):
        proj = ((read_json(assets) or {}).get("project") or {}).get("restore", {}).get("projectPath")
        # Check next to obj/, not the recorded absolute path: the folder may have moved.
        local = assets.parent.parent / re.split(r"[\\/]", proj)[-1] if proj else None
        if local is not None and not local.exists():
            out.append(local.relative_to(root).as_posix())
    return sorted(set(out))


def test_builds(root: Path, ref_ts: float | None) -> list[dict]:
    """Compiled test binaries (tests/**/bin). Built is not the same as run."""
    result = []
    for d in sorted(root.glob("*/bin")) + sorted(root.glob("*/*/bin")):
        rel = d.relative_to(root).as_posix()
        if not any(part.lower() in TEST_DIR_NAMES or part.lower().endswith((".tests", ".test"))
                   for part in Path(rel).parts[:-1]):
            continue
        newest = newest_file(d)
        if newest:
            result.append({"dir": rel, "newest_file": newest[0].relative_to(root).as_posix(),
                           "modified": iso(newest[1]),
                           "after_ref": ref_ts is not None and newest[1] >= ref_ts})
    return result


def ci_configs(root: Path, files: list[str]) -> list[dict]:
    out = []
    for f in files:
        if f.startswith(".github/workflows/") or f in (".gitlab-ci.yml", "azure-pipelines.yml", ".circleci/config.yml"):
            out.append({"file": f, "mentions_tests": bool(re.search(r"\btest", safe_read(root / f), re.I))})
    return out


def artifacts(root: Path, ref_ts: float | None) -> list[dict]:
    """Recorded test results on disk (usually gitignored), fresh or stale vs ref_ts."""
    found = []
    base_depth = len(root.parts)
    for dirpath, dirnames, filenames in os.walk(root):
        depth = len(Path(dirpath).parts) - base_depth
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and depth < ARTIFACT_WALK_DEPTH]
        here = Path(dirpath)
        found += [here / d for d in dirnames if d in ARTIFACT_DIRS]
        for name in filenames:
            low = name.lower()
            if name in ARTIFACT_NAMES or low.endswith(ARTIFACT_SUFFIXES) or (
                    low.startswith(ARTIFACT_PREFIXES) and low.endswith((".xml", ".json"))):
                if name == "results.json" and "test" not in dirpath.lower():
                    continue
                found.append(here / name)
    result = []
    for p in found[:MAX_ARTIFACTS]:
        try:
            mtime = p.stat().st_mtime
        except OSError:
            continue
        item = {"path": p.relative_to(root).as_posix(), "modified": iso(mtime),
                "after_ref": ref_ts is not None and mtime >= ref_ts}
        if p.name == "lastfailed":
            data = read_json(p)
            item["note"] = ("pytest cache: last run had no failures" if data == {}
                            else f"pytest cache: {len(data or {})} test(s) failed last run")
        result.append(item)
    return result


# ---------------------------------------------------------------- build output, docs, TODOs

def newest_file(path: Path, max_files: int = BUILD_SCAN_LIMIT) -> tuple[Path, float] | None:
    """Newest file under path (bounded walk), or None if empty/unreadable."""
    best: tuple[Path, float] | None = None
    seen = 0
    for dirpath, _dirs, filenames in os.walk(path):
        for name in filenames:
            seen += 1
            if seen > max_files:
                return best
            p = Path(dirpath) / name
            try:
                mtime = p.stat().st_mtime
            except OSError:
                continue
            if best is None or mtime > best[1]:
                best = (p, mtime)
    return best


def build_outputs(root: Path, ref_ts: float | None) -> list[dict]:
    """Top-level build/package folders with their newest file, fresh or stale vs ref_ts."""
    result = []
    for name in BUILD_DIRS:
        d = root / name
        newest = newest_file(d) if d.is_dir() else None
        if newest is None:
            continue
        p, mtime = newest
        result.append({"dir": name, "newest_file": p.relative_to(root).as_posix(),
                       "modified": iso(mtime), "after_ref": ref_ts is not None and mtime >= ref_ts})
    return result


def doc_files(root: Path, files: list[str]) -> list[tuple[str, str]]:
    """(path, modified) for status/plan/design docs at depth <= 1."""
    out = []
    for f in files:
        if f.count("/") > 1 or not DOC_RE.match(Path(f).name):
            continue
        try:
            out.append((f, iso((root / f).stat().st_mtime)))
        except OSError:
            continue
    return out


def walk_todos(root: Path, walked: list[tuple[str, float]], max_items: int) -> dict:
    """TODO markers for folders without git (git repos use git grep instead)."""
    hits = []
    for rel, _m in walked:
        p = root / rel
        top = rel.split("/", 1)[0]
        if top in BUILD_DIRS or Path(rel).suffix.lower() not in TODO_EXTS or Path(rel).name == "STATUS.md":
            continue
        try:
            if p.stat().st_size > MAX_TODO_FILE_BYTES:
                continue
        except OSError:
            continue
        for n, ln in enumerate(safe_read(p).splitlines(), 1):
            if TODO_RE.search(ln):
                hits.append(f"{rel}:{n}:{ln.strip()}"[:180])
    return summarize_todos(hits, max_items)


def summarize_todos(hits: list[str], max_items: int) -> dict:
    by_file: dict[str, int] = {}
    for h in hits:
        f = h.split(":", 1)[0]
        by_file[f] = by_file.get(f, 0) + 1
    top = sorted(by_file.items(), key=lambda kv: -kv[1])[:10]
    return {"total": len(hits), "top_files": top, "items": hits[:max_items]}


def tests_summary(root: Path, files: list[str], ref_ts: float | None) -> dict:
    test_files = [f for f in files if TEST_FILE_RE.search(f)]
    return {"file_count": len(test_files), "sample": test_files[:MAX_TEST_FILE_SAMPLE],
            "commands": test_commands(root, files), "ci": ci_configs(root, files),
            "artifacts": artifacts(root, ref_ts), "test_builds": test_builds(root, ref_ts),
            "missing_projects": missing_test_projects(root)}
