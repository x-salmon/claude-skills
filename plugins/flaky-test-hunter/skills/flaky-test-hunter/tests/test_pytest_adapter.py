"""Real pytest runs against an invented project. Counters live in FH_STATE so
every outcome is exact."""
import json

import pytest

import flaky
import fh_runners
from fixture_projects import write_pytest_project

PREFIX = "tests/"
FLAKY_ID = "tests/test_flaky.py::test_every_other_call"
VICTIM = "tests/test_chain.py::test_victim"
POLLUTER = "tests/test_chain.py::test_p2_polluter"
BROKEN = "tests/test_broken.py::test_always_broken"


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    root = tmp_path_factory.mktemp("proj")
    write_pytest_project(root)
    (root / "state").mkdir()
    return root


@pytest.fixture
def env(project, monkeypatch):
    monkeypatch.setenv("FH_STATE", str(project / "state"))
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")


def run_cli(capsys, project, *argv):
    code = flaky.main(["run", "--quiet", "--json", "--engine", "builtin", "--cwd", str(project), *argv])
    return code, json.loads(capsys.readouterr().out)


@pytest.fixture(scope="module")
def same_order_report(project, tmp_path_factory):
    """One shared hunt: collect + 4 runs + isolation of the 3 failing tests."""
    import os
    import contextlib
    import io
    os.environ["FH_STATE"] = str(project / "state-a")
    os.makedirs(os.environ["FH_STATE"], exist_ok=True)
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = flaky.main(["run", "--quiet", "--engine", "builtin", "--cwd", str(project),
                           "--runs", "4", "--isolation-runs", "2", "--json"])
    report = json.loads(buf.getvalue())
    return code, report


def test_hunt_classifies_real_pytest_tests(same_order_report):
    code, report = same_order_report
    verdicts = {t["id"]: t["verdict"] for t in report["tests"]}
    assert verdicts[FLAKY_ID] == "flaky"
    assert verdicts[VICTIM] == "order-dependent"
    assert verdicts[BROKEN] == "always-fail"
    assert verdicts["tests/test_stable.py::test_ok"] == "always-pass"
    assert verdicts["tests/test_stable.py::TestGroup::test_method"] == "always-pass"
    assert verdicts["tests/test_stable.py::test_param[1]"] == "always-pass"
    assert code == flaky.EXIT_FLAKY


def test_hunt_numbers_are_exact(same_order_report):
    _, report = same_order_report
    by_id = {t["id"]: t for t in report["tests"]}
    flaky_t = by_id[FLAKY_ID]
    assert (flaky_t["passes"], flaky_t["fails"], flaky_t["pass_rate"]) == (2, 2, 0.5)
    assert flaky_t["alone"] == {"pass": 1, "fail": 1}  # calls 5 (pass) and 6 (fail)
    assert by_id[VICTIM]["alone"] == {"pass": 2, "fail": 0}
    assert by_id[BROKEN]["error"].startswith("AssertionError: boom 42")
    assert by_id[VICTIM]["error"].startswith("AssertionError: state leaked")
    assert "bisect" in by_id[VICTIM]["repro"]["bisect_command"]
    assert by_id[BROKEN]["repro"]["alone_command"].endswith(BROKEN)


def test_shuffled_run_uses_exact_seeded_order(project, env, capsys, monkeypatch):
    monkeypatch.setenv("FH_STATE", str(project / "state-b"))
    (project / "state-b").mkdir(exist_ok=True)
    code, report = run_cli(capsys, project, "--runs", "2", "--mode", "shuffle", "--seed", "7",
                           "--isolate", "none")
    ids = [t["id"] for t in report["tests"]]
    collected = runner_ids(project)
    assert sorted(ids) == sorted(collected)
    for run, seed in zip(report["runs"], (7, 8)):
        assert run["seed"] == seed and run["mode"] == "shuffled"
        assert run["order"] == fh_runners.shuffled(collected, seed)
    assert report["base_seed"] == 7


def runner_ids(project):
    r = fh_runners.PytestRunner(__import__("sys").executable, [], str(project))
    return r.prepare()


def test_targets_and_options_pass_through(project, env, capsys, monkeypatch):
    monkeypatch.setenv("FH_STATE", str(project / "state-c"))
    (project / "state-c").mkdir(exist_ok=True)
    code, report = run_cli(capsys, project, "--runs", "1", "--isolate", "none",
                           "--", "tests/test_stable.py", "-k", "not test_ok")
    assert sorted(t["id"] for t in report["tests"]) == [
        "tests/test_stable.py::TestGroup::test_method",
        "tests/test_stable.py::test_param[1]",
        "tests/test_stable.py::test_param[2]"]
    assert code == flaky.EXIT_CLEAN


def test_collection_failure_is_a_runner_error(project, env, capsys):
    code = flaky.main(["run", "--quiet", "--cwd", str(project), "--", "tests/no_such_file.py"])
    assert code == flaky.EXIT_RUNNER
    assert "collection failed" in capsys.readouterr().err


def test_bisect_finds_the_polluter(project, env, capsys, monkeypatch):
    monkeypatch.setenv("FH_STATE", str(project / "state-d"))
    (project / "state-d").mkdir(exist_ok=True)
    code = flaky.main(["bisect", "--quiet", "--engine", "builtin", "--cwd", str(project),
                       "--target", "test_victim", "--json"])
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "found" and result["minimal"] == [POLLUTER]
    assert result["predecessors"] == 4 and result["complete"]
    assert result["probes"] <= 6
    assert result["repro_command"].endswith(f"{POLLUTER} {VICTIM}")
    assert code == flaky.EXIT_FLAKY


# -- bisect logic without spawning pytest (fake probes) -------------------------------
class Args:
    find = "polluter"
    seed = None
    max_probes = 60


def test_bisect_flow_not_order_dependent_when_alone_hits():
    result = flaky.bisect_flow(Args, "v", ["a", "b"], lambda subset: True)
    assert result["status"] == "not-order-dependent" and result["probes"] == 1


def test_bisect_flow_not_reproduced_when_full_order_passes():
    result = flaky.bisect_flow(Args, "v", ["a", "b"], lambda subset: False)
    assert result["status"] == "not-reproduced"


def test_bisect_flow_finds_pair_and_builds_repro():
    result = flaky.bisect_flow(Args, "v", list("abcdef"), lambda s: "b" in s and "e" in s)
    assert result["minimal"] == ["b", "e"] and result["repro_command"].endswith("b e v")
    assert "1-minimal" in flaky.render_bisect(result)


def test_bisect_flow_setup_mode_wording():
    class SetupArgs(Args):
        find = "setup"
    result = flaky.bisect_flow(SetupArgs, "v", ["a", "b"], lambda s: "a" in s)
    assert result["status"] == "found" and result["minimal"] == ["a"]


def test_resolve_target_exact_unique_ambiguous_missing():
    ids = ["t.py::test_one", "t.py::test_two", "u.py::test_two"]
    assert flaky.resolve_target(ids, "t.py::test_one") == "t.py::test_one"
    assert flaky.resolve_target(ids, "test_one") == "t.py::test_one"
    with pytest.raises(fh_runners.RunnerError, match="ambiguous"):
        flaky.resolve_target(ids, "test_two")
    with pytest.raises(fh_runners.RunnerError, match="matches no"):
        flaky.resolve_target(ids, "nope")


def test_pick_order_prefers_file_then_seed_then_collection(tmp_path):
    ids = ["a", "b", "c", "d"]
    order_file = tmp_path / "order.txt"
    order_file.write_text(chr(10).join(["c", "", "b"]), encoding="utf-8")

    path = str(order_file)

    class A:
        order_file = path
        seed = 3
    assert flaky.pick_order(A, ids) == ["c", "b"]

    class B:
        order_file = None
        seed = 3
    assert flaky.pick_order(B, ids) == fh_runners.shuffled(ids, 3)

    class C:
        order_file = None
        seed = None
    assert flaky.pick_order(C, ids) == ids
