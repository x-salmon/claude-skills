#!/usr/bin/env python3
"""git-bisect-driver: find the first bad commit automatically.

    python bisect_driver.py --good v1.2 --bad HEAD --script check.py

Stdlib only. Exit codes: 0 found, 1 ambiguous, 2 refused, 3 end-point check
failed, 4 verification failed, 5 git/internal error, 130 interrupted.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bd_git as bg  # noqa: E402
import bd_probe as bp  # noqa: E402
import bd_report as br  # noqa: E402

PROBE_PY = Path(bp.__file__).resolve()
FIRST_BAD_RE = re.compile(r"^([0-9a-f]{40}) is the first bad commit", re.MULTILINE)
FOUND_WORDING_RE = re.compile(r"first '?bad'? commit", re.IGNORECASE)
CANDIDATES_RE =re.compile(r"could be any of:\n(.*?)\nWe cannot bisect more", re.DOTALL)
INTERPRETERS = {".py": [sys.executable], ".sh": ["bash"], ".ps1": ["powershell", "-NoProfile", "-File"]}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="bisect_driver.py",
                                description="Find the first bad commit automatically.")
    p.add_argument("--repo", default=".", help="repository path (default: current directory)")
    p.add_argument("--good", required=True, help="a commit where the test passes")
    p.add_argument("--bad", default="HEAD", help="a commit where the test fails (default HEAD)")
    what = p.add_mutually_exclusive_group(required=True)
    what.add_argument("--script", help="test script file; copied outside the repo before use")
    what.add_argument("--cmd", help="shell command to run at each commit (not copied)")
    p.add_argument("--timeout", type=float, help="seconds per test run before it is killed")
    p.add_argument("--on-timeout", choices=["skip", "bad"], default="skip")
    p.add_argument("--match", help="regex; output matching it counts as bad even on exit 0")
    p.add_argument("--repeat", type=int, default=1, help="run the test N times per commit")
    p.add_argument("--flaky", choices=["any-fail", "skip-mixed"], default="any-fail",
                   help="any-fail: one failing run is bad; skip-mixed: disagreement is skip")
    p.add_argument("--skip-code", type=int, action="append", default=[],
                   help="extra exit code meaning skip (125 always does)")
    p.add_argument("--stash", action="store_true", help="stash tracked changes (consent) and restore after")
    p.add_argument("--verify", action="store_true", help="re-check culprit fails and its parent passes")
    p.add_argument("--first-parent", action="store_true", help="follow only first parents (merge-level result)")
    p.add_argument("--path", action="append", default=[], help="limit to commits touching PATH (repeatable)")
    p.add_argument("--json", action="store_true", help="print the report as JSON")
    p.add_argument("--quiet", action="store_true", help="no progress on stderr")
    return p


def _say(args, msg: str) -> None:
    if not args.quiet:
        print(f"[bisect-driver] {msg}", file=sys.stderr, flush=True)


def _test_command(args, workdir: Path, warnings: list[str], repo: str) -> dict:
    cfg: dict = {"cwd": repo, "timeout": args.timeout, "on_timeout": args.on_timeout,
                 "match": args.match, "repeat": args.repeat, "flaky": args.flaky,
                 "skip_codes": args.skip_code, "log": str(workdir / "probes.jsonl")}
    if args.script:
        src = Path(args.script).resolve()
        if not src.is_file():
            raise bg.Refusal(2, f"test script not found: {args.script}")
        copy = workdir / src.name
        shutil.copy2(src, copy)  # outside the repo so checkouts cannot swap it
        interp = INTERPRETERS.get(src.suffix.lower(), [])
        cfg["command"] = [*interp, str(copy)]
    else:
        first = (shlex.split(args.cmd, posix=os.name != "nt") or [""])[0].strip("\"'")
        if first and (Path(repo) / first).exists():
            warnings.append(f"'{first}' lives inside the repo and changes with each checkout; "
                            "use --script so it is copied out")
        cfg["shell_command"] = args.cmd
    return cfg


def _end_check(args, repo, cfg, sha, label, expect) -> None:
    bg.checkout_detached(repo, sha)
    result = bp.probe(cfg)
    _say(args, f"{label} {sha[:10]}: {result['verdict']}")
    if result["verdict"] != expect:
        hint = {"good": "the test must pass at the good commit",
                "bad": "the test must fail at the bad commit"}[label]
        raise bg.Refusal(br.EXIT_ENDS, f"refusing: {label} commit {sha[:10]} gave "
                         f"'{result['verdict']}' (runs: {', '.join(result['runs'])}); {hint}.\n"
                         f"Last output:\n{result['tail'].strip() or '(none)'}")


def bisect_run(repo: str, cfg_path: Path, args, good: str, bad: str) -> str:
    start = ["bisect", "start"] + (["--first-parent"] if args.first_parent else []) + [bad, good]
    if args.path:
        start += ["--", *args.path]
    bg.git(repo, *start)
    run = ["bisect", "run", sys.executable.replace("\\", "/"), PROBE_PY.as_posix(),
           Path(cfg_path).as_posix()]
    done = bg.git(repo, *run, check=False)
    output = done.stdout + "\n" + done.stderr
    ambiguous = "could be any of" in output
    if not ambiguous and not FIRST_BAD_RE.search(output) and FOUND_WORDING_RE.search(output):
        # Newer git (seen on 2.5x CI runners) prints "bisect found first 'bad'
        # commit" without the "<sha> is the first bad commit" line. The
        # bisect is still active here, so refs/bisect/bad names the culprit.
        ref = bg.git(repo, "rev-parse", "refs/bisect/bad", check=False)
        sha = ref.stdout.strip()
        if ref.returncode == 0 and re.fullmatch(r"[0-9a-f]{40}", sha):
            output += f"\n{sha} is the first bad commit\n"
    return output


def _read_probes(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]


def _execute(args, repo, good, bad, workdir, warnings) -> dict:
    cfg = _test_command(args, workdir, warnings, repo)
    _end_check(args, repo, cfg, good, "good", bp.GOOD)
    _end_check(args, repo, cfg, bad, "bad", bp.BAD)
    cfg_path = workdir / "probe.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    _say(args, "bisecting...")
    output = bisect_run(repo, cfg_path, args, good, bad)
    probes = _read_probes(workdir / "probes.jsonl")
    tested = {p["sha"] for p in probes if p["verdict"] != bp.SKIP}
    skipped = sorted({p["sha"] for p in probes if p["verdict"] == bp.SKIP})
    report: dict = {"good": good, "bad": bad, "first_parent": args.first_parent,
                    "paths": args.path, "steps": len(tested), "skipped": skipped,
                    "warnings": warnings}
    found = FIRST_BAD_RE.search(output)
    many = CANDIDATES_RE.search(output)
    if found:
        sha = found.group(1)
        report.update(status="found", culprit=bg.commit_info(repo, sha), verified=None)
        if args.verify:
            report["verified"] = _verify(args, repo, cfg, report["culprit"])
            if not report["verified"]:
                report["message"] = "verification failed: culprit did not behave as expected"
    elif many:
        shas = re.findall(r"[0-9a-f]{40}", many.group(1))
        report.update(status="ambiguous", candidates=[{"sha": s, "subject": bg.subject(repo, s)}
                      for s in shas], message="Too many commits could not be tested to pinpoint one.")
    else:
        tail = "\n".join(output.strip().splitlines()[-8:])
        raise bg.Refusal(br.EXIT_ERROR, f"git bisect did not reach a result:\n{tail}")
    return report


def _verify(args, repo, cfg, culprit: dict) -> bool:
    if not culprit["parents"]:
        _say(args, "culprit is a root commit; nothing to compare against")
        return True
    bg.checkout_detached(repo, culprit["parents"][0])
    parent_ok = bp.probe(cfg)["verdict"] == bp.GOOD
    bg.checkout_detached(repo, culprit["sha"])
    culprit_bad = bp.probe(cfg)["verdict"] == bp.BAD
    _say(args, f"verify: parent passes={parent_ok}, culprit fails={culprit_bad}")
    return parent_ok and culprit_bad


def run(args) -> tuple[int, dict]:
    warnings: list[str] = []
    workdir = Path(tempfile.mkdtemp(prefix="bisect-driver-"))
    repo = None
    original = None
    stashed = False
    report: dict | None = None
    code = br.EXIT_ERROR
    try:
        repo = bg.toplevel(args.repo)
        if Path(workdir).resolve().is_relative_to(Path(repo).resolve()):
            raise bg.Refusal(2, "temporary directory is inside the repo; set TMPDIR elsewhere")
        if args.repeat < 1:
            raise bg.Refusal(2, "--repeat must be at least 1")
        if args.match:
            try:
                re.compile(args.match)
            except re.error as exc:
                raise bg.Refusal(2, f"invalid --match regex: {exc}")
        if bg.bisect_in_progress(repo):
            raise bg.Refusal(2, "a bisect is already in progress; run `git bisect reset` first")
        good, bad = bg.resolve(repo, args.good), bg.resolve(repo, args.bad)
        if good == bad:
            raise bg.Refusal(2, "good and bad are the same commit")
        if not bg.is_ancestor(repo, good, bad):
            raise bg.Refusal(2, f"good ({good[:10]}) is not an ancestor of bad ({bad[:10]})")
        head = bg.current_head(repo)
        if bg.is_dirty(repo):
            if not args.stash:
                # Refuse before `original` is set: restore() force-checks-out and
                # must never run over a tree the user has local edits in.
                raise bg.Refusal(2, "working tree has uncommitted changes; commit them or pass --stash")
            stashed = bg.stash_changes(repo)
        original = head
        report = _execute(args, repo, good, bad, workdir, warnings)
        code = {"found": br.EXIT_FOUND, "ambiguous": br.EXIT_AMBIGUOUS}[report["status"]]
        if report.get("verified") is False:
            code = br.EXIT_VERIFY
    except bg.Refusal as exc:
        report = {"status": "refused" if exc.code in (2, 3, 4) else "error",
                  "message": exc.message, "warnings": warnings}
        code = exc.code
    except KeyboardInterrupt:
        report = {"status": "interrupted", "message": "interrupted; repository restored", "warnings": warnings}
        code = br.EXIT_INTERRUPTED
    finally:
        if original is not None:
            restored = bg.restore(repo, original, stashed)
            if report is not None:
                report["restored"] = restored
        shutil.rmtree(workdir, ignore_errors=True)
    report["exit_code"] = code
    return code, report


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    code, report = run(args)
    if args.json:
        print(br.to_json(report))
    else:
        print(br.to_text(report), file=sys.stderr if code in (2, 3, 5) else sys.stdout)
    return code


if __name__ == "__main__":
    sys.exit(main())
