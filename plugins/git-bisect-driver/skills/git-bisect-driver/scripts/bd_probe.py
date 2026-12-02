"""Probe: run the test at the current checkout and map the outcome to a verdict.

Used two ways: in-process by the driver (end-point and verification checks)
and as the program that `git bisect run` executes (main(), exit 0/1/125).
Stdlib only.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

GOOD, BAD, SKIP = "good", "bad", "skip"
VERDICT_EXIT = {GOOD: 0, BAD: 1, SKIP: 125}
SKIP_EXIT = 125
INTERNAL_ERROR_EXIT = 255  # >=128 makes `git bisect run` abort instead of guessing
TAIL_CHARS = 1500
KILL_GRACE_SECONDS = 5


def _kill_tree(proc: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                       capture_output=True, check=False)
    else:
        try:
            os.killpg(proc.pid, 9)
        except OSError:
            proc.kill()


def run_once(cfg: dict) -> tuple[int | None, str]:
    """Run the test once. Returns (returncode, output); returncode None = timed out."""
    env = dict(os.environ, GIT_BISECT_DRIVER="1")
    shell = "shell_command" in cfg
    popen_kwargs = {} if os.name == "nt" else {"start_new_session": True}
    proc = subprocess.Popen(
        cfg["shell_command"] if shell else cfg["command"],
        shell=shell, cwd=cfg["cwd"], env=env,
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        **popen_kwargs,
    )
    try:
        out, _ = proc.communicate(timeout=cfg.get("timeout"))
        return proc.returncode, out.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        try:
            out, _ = proc.communicate(timeout=KILL_GRACE_SECONDS)
        except subprocess.TimeoutExpired:
            out = b""
        return None, out.decode("utf-8", "replace")


def judge(cfg: dict, returncode: int | None, output: str) -> str:
    """Order matters: timeout, then skip codes, then --match, then exit status."""
    if returncode is None:
        return cfg.get("on_timeout", SKIP)
    skip_codes = {SKIP_EXIT, *cfg.get("skip_codes", [])}
    if returncode in skip_codes:
        return SKIP
    match = cfg.get("match")
    if match and re.search(match, output, re.MULTILINE):
        return BAD
    return GOOD if returncode == 0 else BAD


def combine(verdicts: list[str], flaky: str) -> str:
    """Fold N repeated runs into one verdict.

    any-fail: one bad run makes it bad; good needs every run good.
    skip-mixed: unanimous verdicts stand; any disagreement is skip.
    """
    seen = set(verdicts)
    if flaky == "skip-mixed":
        return seen.pop() if len(seen) == 1 else SKIP
    if BAD in seen:
        return BAD
    return GOOD if seen == {GOOD} else SKIP


def probe(cfg: dict) -> dict:
    """Run the test cfg['repeat'] times; returns verdict, run verdicts, output tail."""
    flaky = cfg.get("flaky", "any-fail")
    verdicts: list[str] = []
    tail = ""
    for _ in range(max(1, cfg.get("repeat", 1))):
        rc, output = run_once(cfg)
        verdict = judge(cfg, rc, output)
        verdicts.append(verdict)
        if verdict != GOOD or not tail:
            tail = output[-TAIL_CHARS:]
        if flaky == "any-fail" and verdict == BAD:
            break
        if flaky == "skip-mixed" and len(set(verdicts)) > 1:
            break
    return {"verdict": combine(verdicts, flaky), "runs": verdicts, "tail": tail}


def _git_out(cwd: str, *args: str) -> str:
    done = subprocess.run(["git", "-c", "core.fsmonitor=false", "-C", cwd, *args],
                          capture_output=True, text=True, check=False)
    return done.stdout.strip()


def main(argv: list[str]) -> int:
    """Entry point for `git bisect run`: argv[0] is the config JSON path."""
    try:
        with open(argv[0], encoding="utf-8") as fh:
            cfg = json.load(fh)
        result = probe(cfg)
        sha = _git_out(cfg["cwd"], "rev-parse", "HEAD")
        # The test must not leave tracked changes behind or the next checkout fails.
        _git_out(cfg["cwd"], "reset", "--hard", "-q")
        if cfg.get("log"):
            entry = {"sha": sha, "verdict": result["verdict"], "runs": result["runs"]}
            with open(cfg["log"], "a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry) + "\n")
        return VERDICT_EXIT[result["verdict"]]
    except Exception as exc:  # noqa: BLE001 - must never look like a verdict
        print(f"git-bisect-driver probe error: {exc}", file=sys.stderr)
        return INTERNAL_ERROR_EXIT


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
