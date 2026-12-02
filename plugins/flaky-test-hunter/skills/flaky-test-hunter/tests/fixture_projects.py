"""Invented fixture projects. Every "flaky" behaviour is driven by counters in
a state directory, so each fixture does exactly the same thing on every
invocation sequence: the tool's own tests are not flaky.

This file is not collected (see conftest.py) and the projects it writes only
ever exist in a pytest tmp dir."""
import json
import sys
from pathlib import Path

FAKE_RUNNER = r'''
import json, os, random, sys, time
from xml.sax.saxutils import quoteattr

junit = sys.argv[1]
rest = sys.argv[2:]
seed = int(rest[rest.index("--seed") + 1]) if "--seed" in rest else None
only = rest[rest.index("--only") + 1] if "--only" in rest else None
spec = json.load(open(os.environ["FH_SPEC"]))
state = os.environ["FH_STATE"]


def bump(name):
    path = os.path.join(state, name)
    n = int(open(path).read()) + 1 if os.path.exists(path) else 1
    open(path, "w").write(str(n))
    return n


tests = {t["name"]: t for t in spec["tests"]}
order = [t["name"] for t in spec["tests"]]
if seed is not None:
    random.Random(seed).shuffle(order)
if only:
    order = [only]
    count = bump("alone-" + only)
else:
    count = bump("full")
    if spec.get("hang_on_run") == count:
        time.sleep(60)
if spec.get("no_xml"):
    sys.exit(0)

cases = []
for idx, name in enumerate(order):
    t = tests[name]
    kind = t.get("kind", "pass")
    msg = t.get("msg", "assert False")
    failed = False
    if kind == "fail":
        failed = True
    elif kind == "flaky":
        failed = count in t["alone_fail_on" if only else "fail_on"]
    elif kind == "polluted":
        failed = t["polluter"] in order[:idx]
    if failed:
        body = "<failure message=%s>%s</failure>" % (quoteattr(msg), "trace " + msg.replace("<", ""))
    elif kind == "skip":
        body = "<skipped/>"
    else:
        body = ""
    cases.append('<testcase classname="fake.suite" name="%s" time="0.01">%s</testcase>' % (name, body))
open(junit, "w").write('<testsuites><testsuite name="fake">%s</testsuite></testsuites>' % "".join(cases))
'''

PYTEST_PROJECT = {
    "pytest.ini": "[pytest]\n",
    "tests/test_broken.py": "def test_always_broken():\n    assert False, 'boom 42'\n",
    "tests/test_chain.py": '''
STATE = {}


def test_p1():
    pass


def test_p2_polluter():
    STATE["dirty"] = True


def test_p3():
    pass


def test_victim():
    assert not STATE.get("dirty"), "state leaked from another test"
''',
    "tests/test_flaky.py": '''
import os


def bump(name):
    path = os.path.join(os.environ["FH_STATE"], name)
    n = int(open(path).read()) + 1 if os.path.exists(path) else 1
    open(path, "w").write(str(n))
    return n


def test_every_other_call():
    assert bump("flaky") % 2 == 1, "unlucky call"
''',
    "tests/test_stable.py": '''
import pytest


def test_ok():
    pass


@pytest.mark.parametrize("n", [1, 2])
def test_param(n):
    assert n


class TestGroup:
    def test_method(self):
        pass
''',
}


def write_files(root: Path, files: dict) -> Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def write_pytest_project(root: Path) -> Path:
    return write_files(root, PYTEST_PROJECT)


def write_fake(root: Path, tests: list, **extra) -> dict:
    """Write the fake JUnit runner + spec; return the env vars it needs."""
    script = root / "fake_runner.py"
    script.write_text(FAKE_RUNNER, encoding="utf-8")
    spec = root / "spec.json"
    spec.write_text(json.dumps({"tests": tests, **extra}), encoding="utf-8")
    state = root / "state"
    state.mkdir(exist_ok=True)
    return {"script": str(script), "FH_SPEC": str(spec), "FH_STATE": str(state)}


def fake_cmds(script: str) -> tuple:
    from fh_runners import quote
    base = f"{quote(sys.executable)} {quote(script)} {{junit}}"
    return base, base + " --only {name}"
