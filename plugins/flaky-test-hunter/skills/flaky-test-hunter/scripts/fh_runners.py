"""Runner adapters (pytest, generic JUnit command) and the process executor."""
from __future__ import annotations

import os
import random
import re
import shlex
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from typing import Optional

import fh_junit

DISPLAY_JUNIT = "junit.xml"
TAIL_BYTES = 1500
ARGV_LIMIT = 30000  # Windows caps a command line near 32k characters


class RunnerError(Exception):
    """The runner could not do what was asked (collection failed, bad flags)."""


@dataclass
class Run:
    index: int
    mode: str  # same | shuffled | isolated
    seed: Optional[int]
    command: str
    duration: float = 0.0
    returncode: Optional[int] = None
    results: dict = field(default_factory=dict)
    order: list = field(default_factory=list)
    error: Optional[str] = None
    target: Optional[str] = None


@dataclass
class Invocation:
    cmd: object  # list for pytest, str for generic (run through a shell)
    shell: bool
    env: dict
    junit: str
    display: str


def quote(text: str) -> str:
    if os.name == "nt":
        return subprocess.list2cmdline([text])
    return shlex.quote(text)


def display_cmd(parts, junit: str) -> str:
    text = " ".join(quote(p) for p in parts)
    return text.replace(junit, DISPLAY_JUNIT)


def shuffled(ids, seed: int) -> list:
    """Our own seeded shuffle. Same ids + same seed = same order, always."""
    out = list(ids)
    random.Random(seed).shuffle(out)
    return out


def detect_engine(help_text: str) -> str:
    if "--randomly-seed" in help_text:
        return "randomly"
    if "--random-order-seed" in help_text:
        return "random-order"
    return "builtin"


def split_targets(args, cwd: str):
    """Separate pytest option tokens from file/dir/node-id targets."""
    options, targets = [], []
    for token in args:
        path = token.split("::", 1)[0]
        if not token.startswith("-") and path and os.path.exists(os.path.join(cwd, path)):
            targets.append(token)
        else:
            options.append(token)
    return options, targets


def nodeid_key(nodeid: str):
    """pytest node id -> the (classname, name) pair its JUnit testcase gets."""
    head, bracket, params = nodeid.partition("[")
    parts = head.split("::")
    module = parts[0].replace("\\", "/")
    if module.endswith(".py"):
        module = module[:-3]
    classname = ".".join([module.replace("/", ".")] + parts[1:-1])
    return classname, parts[-1] + bracket + params


_NODEID_LINE = re.compile(r"^[^\s=:\[][^:\[]*::")


class PytestRunner:
    name = "pytest"

    def __init__(self, python, args, cwd, engine="auto", env=None):
        self.python = python
        self.args = list(args)
        self.cwd = cwd
        self.engine = engine
        self.env = dict(env if env is not None else os.environ)
        self.options, self.targets = split_targets(self.args, cwd)
        self.ids: list = []
        self._key_map: dict = {}
        self._engine_resolved: Optional[str] = None

    # -- preparation -------------------------------------------------------
    def prepare(self) -> list:
        cmd = [self.python, "-m", "pytest", "-p", "no:cacheprovider", "-p",
               "no:randomly", "--collect-only", "-q"] + self.args
        try:
            proc = subprocess.run(cmd, cwd=self.cwd, env=self.env, text=True,
                                  capture_output=True, errors="replace", timeout=300)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RunnerError(f"could not collect tests: {exc}") from exc
        ids = [line.strip() for line in proc.stdout.splitlines()
               if _NODEID_LINE.match(line)]
        if proc.returncode not in (0,) or not ids:
            tail = (proc.stdout + proc.stderr)[-TAIL_BYTES:]
            raise RunnerError(f"pytest collection failed (exit {proc.returncode}):\n{tail}")
        self.ids = ids
        self._key_map = {nodeid_key(i): i for i in ids}
        return ids

    def resolve_engine(self) -> str:
        if self._engine_resolved:
            return self._engine_resolved
        engine = self.engine
        if engine == "auto":
            try:
                proc = subprocess.run([self.python, "-m", "pytest", "--help"],
                                      cwd=self.cwd, env=self.env, text=True,
                                      capture_output=True, errors="replace", timeout=120)
                engine = detect_engine(proc.stdout)
            except (OSError, subprocess.TimeoutExpired):
                engine = "builtin"
        self._engine_resolved = engine
        return engine

    # -- command building --------------------------------------------------
    def _base(self, junit):
        return [self.python, "-m", "pytest", "-p", "no:cacheprovider", "-q",
                f"--junitxml={junit}", "-o", "junit_family=xunit2"]

    def _invocation(self, cmd, junit):
        env = dict(self.env)
        env["FH_JUNIT"] = junit
        return Invocation(cmd, False, env, junit, self._shown(cmd))

    def _shown(self, cmd):
        """Copy-paste form: no junit, quiet or cache flags."""
        skip = {"-q", "-o", "junit_family=xunit2", "no:cacheprovider"}
        parts, prev = [], None
        for token in cmd[3:]:
            drop = (token in skip and token != "-p") or token.startswith("--junitxml=")
            if prev == "-p" and token == "no:cacheprovider":
                parts.pop()
                drop = True
            if not drop:
                parts.append(token)
            prev = token
        head = "python" if self.python == sys.executable else quote(self.python)
        return " ".join([head, "-m", "pytest"] + [quote(p) for p in parts])

    def build_all(self, junit, is_shuffled, seed):
        base = self._base(junit)
        if not is_shuffled:
            return self._invocation(base + ["-p", "no:randomly"] + self.args, junit)
        engine = self.resolve_engine()
        if engine == "randomly":
            return self._invocation(base + self.args + [f"--randomly-seed={seed}"], junit)
        if engine == "random-order":
            extra = ["--random-order", "--random-order-bucket=global",
                     f"--random-order-seed={seed}"]
            return self._invocation(base + ["-p", "no:randomly"] + self.args + extra, junit)
        return self.build_ordered(junit, shuffled(self.ids, seed))

    def build_ordered(self, junit, ids):
        cmd = self._base(junit) + ["-p", "no:randomly"] + self.options + list(ids)
        if sum(len(c) + 1 for c in cmd) > ARGV_LIMIT:
            raise RunnerError("too many tests to pass as explicit node ids on one command "
                              "line; narrow the selection or use an installed shuffle plugin "
                              "(--engine randomly | random-order)")
        return self._invocation(cmd, junit)

    def build_single(self, junit, result):
        return self.build_ordered(junit, [result.id if hasattr(result, "id") else result])

    # -- results -----------------------------------------------------------
    def map_results(self, results):
        mapped = {}
        for res in results:
            nodeid = self._key_map.get((res.classname, res.name))
            if nodeid:
                res.id = nodeid
            mapped[res.id] = res
        return mapped


class GenericRunner:
    name = "generic"

    def __init__(self, cmd, single_cmd, junit_file, cwd, env=None):
        self.cmd = cmd
        self.single_cmd = single_cmd
        self.junit_file = junit_file
        self.cwd = cwd
        self.env = dict(env if env is not None else os.environ)
        self.ids: list = []

    @property
    def supports_shuffle(self):
        return "{seed}" in self.cmd

    def prepare(self):
        return []

    def _fill(self, template, junit, seed=None, result=None):
        out = template.replace("{junit}", quote(junit))
        if seed is not None:
            out = out.replace("{seed}", str(seed))
        if result is not None:
            out = (out.replace("{test}", quote(result.id))
                      .replace("{name}", quote(result.name))
                      .replace("{classname}", quote(result.classname)))
        return out

    def _invocation(self, text, junit):
        env = dict(self.env)
        env["FH_JUNIT"] = junit
        where = self.junit_file or junit
        return Invocation(text, True, env, where, text.replace(junit, DISPLAY_JUNIT))

    def build_all(self, junit, is_shuffled, seed):
        if is_shuffled and not self.supports_shuffle:
            raise RunnerError("the generic adapter can only shuffle when --cmd contains "
                              "{seed} (e.g. 'go test -shuffle={seed}'); use --mode same")
        env_seed = seed if is_shuffled else None
        inv = self._invocation(self._fill(self.cmd, junit, env_seed), junit)
        if env_seed is not None:
            inv.env["FH_SEED"] = str(env_seed)
        return inv

    def build_single(self, junit, result):
        if not self.single_cmd:
            return None
        return self._invocation(self._fill(self.single_cmd, junit, None, result), junit)

    def map_results(self, results):
        return {r.id: r for r in results}


def _kill_tree(proc):
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                           capture_output=True)
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except (OSError, ProcessLookupError):
        pass
    try:
        proc.kill()
    except OSError:
        pass


def _tail(path) -> str:
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            handle.seek(max(0, handle.tell() - TAIL_BYTES))
            return handle.read().decode("utf-8", errors="replace").strip()
    except OSError:
        return ""


def execute(runner, inv, cwd, timeout, workdir, index, mode, seed=None, target=None):
    """Run one invocation, parse its JUnit XML, and return a Run."""
    run = Run(index, mode, seed, inv.display, target=target)
    fh_junit.remove_stale(inv.junit)
    log_path = os.path.join(workdir, f"run-{mode}-{index}.log")
    kwargs = {"start_new_session": True} if os.name != "nt" else {}
    started = time.monotonic()
    with open(log_path, "wb") as log:
        try:
            proc = subprocess.Popen(inv.cmd, shell=inv.shell, cwd=cwd, env=inv.env,
                                    stdout=log, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, **kwargs)
        except OSError as exc:
            run.error = f"could not start: {exc}"
            return run
        try:
            run.returncode = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            _kill_tree(proc)
            proc.wait()
            run.error = f"timeout after {timeout:g}s"
    run.duration = time.monotonic() - started
    if run.error:
        return run
    try:
        parsed = fh_junit.parse_pattern(inv.junit)
    except fh_junit.JUnitError as exc:
        run.error = f"{exc} (exit {run.returncode}); output tail: {_tail(log_path)}"
        return run
    run.results = runner.map_results(parsed)
    run.order = list(run.results)
    return run
