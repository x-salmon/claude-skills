"""End-to-end through flaky.main() with the generic adapter and a fake JUnit
runner (fast). All "flaky" behaviour is a counter, so results are exact."""
import json
import random
import sys

import pytest

import fh_report
import flaky
from fixture_projects import fake_cmds, write_fake

MIXED = [
    {"name": "t_pass"},
    {"name": "t_pollute"},
    {"name": "t_victim", "kind": "polluted", "polluter": "t_pollute", "msg": "state leaked 5"},
    {"name": "t_flaky", "kind": "flaky", "fail_on": [2, 4], "alone_fail_on": [2],
     "msg": "ConnectionError: Max retries exceeded"},
    {"name": "t_broken", "kind": "fail", "msg": "boom 1"},
]


@pytest.fixture
def fake(tmp_path, monkeypatch):
    def make(tests=MIXED, **extra):
        env = write_fake(tmp_path, tests, **extra)
        monkeypatch.setenv("FH_SPEC", env["FH_SPEC"])
        monkeypatch.setenv("FH_STATE", env["FH_STATE"])
        return fake_cmds(env["script"])
    return make


def hunt(capsys, *argv):
    code = flaky.main(["run", "--runner", "generic", "--quiet", *argv])
    out = capsys.readouterr().out
    return code, out


def jhunt(capsys, *argv):
    code, out = hunt(capsys, "--json", *argv)
    return code, json.loads(out)


def verdicts(report):
    return {t["id"].split("::")[-1]: t["verdict"] for t in report["tests"]}


def test_classifies_every_kind(fake, capsys):
    cmd, single = fake()
    code, report = jhunt(capsys, "--cmd", cmd, "--single-cmd", single, "--runs", "4",
                         "--isolation-runs", "2")
    assert verdicts(report) == {
        "t_pass": "always-pass", "t_pollute": "always-pass",
        "t_victim": "order-dependent", "t_flaky": "flaky", "t_broken": "always-fail"}
    by_id = {t["id"].split("::")[-1]: t for t in report["tests"]}
    assert by_id["t_flaky"]["pass_rate"] == 0.5
    assert by_id["t_flaky"]["alone"] == {"pass": 1, "fail": 1}
    assert by_id["t_victim"]["alone"] == {"pass": 2, "fail": 0}
    assert by_id["t_victim"]["confidence"] == "confirmed"
    assert code == flaky.EXIT_FLAKY


def test_json_has_runs_seeds_causes_and_repro(fake, capsys):
    cmd, single = fake()
    _, report = jhunt(capsys, "--cmd", cmd, "--single-cmd", single, "--runs", "4",
                      "--seed", "5", "--isolation-runs", "1")
    assert report["tool"] == "flaky-test-hunter" and report["base_seed"] == 5
    assert len(report["runs"]) == 4 and all(r["seed"] is None for r in report["runs"])
    by_id = {t["id"].split("::")[-1]: t for t in report["tests"]}
    flaky_causes = [c["id"] for c in by_id["t_flaky"]["causes"]]
    assert "network" in flaky_causes
    assert by_id["t_victim"]["causes"][0]["id"] == "test-order"
    assert "alone_command" in by_id["t_flaky"]["repro"]
    assert "--only t_flaky" in by_id["t_flaky"]["repro"]["alone_command"]
    assert "junit.xml" in by_id["t_flaky"]["repro"]["alone_command"]
    assert "failing_run_command" in by_id["t_broken"]["repro"]


def test_errors_are_deduplicated(fake, capsys):
    cmd, single = fake([
        {"name": "t_a", "kind": "fail", "msg": "value 10 is wrong"},
        {"name": "t_b", "kind": "fail", "msg": "value 77 is wrong"},
        {"name": "t_c", "kind": "fail", "msg": "something else"}])
    _, report = jhunt(capsys, "--cmd", cmd, "--runs", "2", "--isolate", "none")
    counts = sorted(g["count"] for g in report["error_groups"])
    assert counts == [1, 2]


def test_text_report_sections(fake, capsys):
    cmd, single = fake()
    code, out = hunt(capsys, "--cmd", cmd, "--single-cmd", single, "--runs", "4",
                     "--isolation-runs", "2")
    for needle in ("VERDICT", "PASSED", "ALONE", "t_flaky", "50%", "1/2",
                   "First error per test", "Likely causes:", "Reproduce:", "bisect:",
                   "1 flaky", "1 order-dependent", "1 always-fail"):
        assert needle in out, needle
    assert "t_pass\n" not in out  # always-pass hidden by default


def test_all_flag_lists_passing_tests(fake, capsys):
    cmd, _ = fake()
    _, out = hunt(capsys, "--cmd", cmd, "--runs", "1", "--isolate", "none", "--all")
    assert "always-pass" in out and "t_pass" in out


def test_run_budget_is_exact(fake, capsys):
    cmd, _ = fake()
    _, report = jhunt(capsys, "--cmd", cmd, "--runs", "3", "--isolate", "none")
    assert len(report["runs"]) == 3 and report["stopped"] == "run budget reached"


def test_until_fail_stops_at_first_failing_run(fake, capsys):
    cmd, single = fake([{"name": "t_a"},
                        {"name": "t_flaky", "kind": "flaky", "fail_on": [3], "alone_fail_on": []}])
    _, report = jhunt(capsys, "--cmd", cmd, "--single-cmd", single, "--runs", "10",
                      "--until-fail", "--isolation-runs", "1")
    assert len(report["runs"]) == 3
    assert "until-fail" in report["stopped"]
    assert verdicts(report)["t_flaky"] == "flaky"


def test_until_fail_runs_to_budget_when_nothing_fails(fake, capsys):
    cmd, _ = fake([{"name": "t_a"}])
    code, report = jhunt(capsys, "--cmd", cmd, "--runs", "3", "--until-fail")
    assert len(report["runs"]) == 3 and code == flaky.EXIT_CLEAN


def test_time_budget_stops_after_at_least_one_run(fake, capsys):
    cmd, _ = fake([{"name": "t_a"}])
    _, report = jhunt(capsys, "--cmd", cmd, "--runs", "50", "--max-time", "0")
    assert len(report["runs"]) == 1 and report["stopped"] == "time budget reached"


def test_hung_run_is_killed_and_recorded(fake, capsys):
    cmd, _ = fake([{"name": "t_a"}], hang_on_run=2)
    code, report = jhunt(capsys, "--cmd", cmd, "--runs", "3", "--timeout", "2",
                         "--isolate", "none")
    errors = [r["error"] for r in report["runs"]]
    assert errors[0] is None and "timeout" in errors[1] and errors[2] is None
    assert verdicts(report) == {"t_a": "always-pass"} and code == flaky.EXIT_CLEAN


def test_shuffled_generic_records_seeds_and_matches_fake_order(fake, capsys):
    names = [t["name"] for t in MIXED]

    def polluter_first(seed):
        order = list(names)
        random.Random(seed).shuffle(order)
        return order.index("t_pollute") < order.index("t_victim")

    base = next(s for s in range(1, 200)
                if any(polluter_first(s + i) for i in range(3)))
    cmd, single = fake()
    _, report = jhunt(capsys, "--cmd", cmd + " --seed {seed}", "--single-cmd", single,
                      "--mode", "shuffle", "--runs", "3", "--seed", str(base),
                      "--isolation-runs", "1")
    assert [r["seed"] for r in report["runs"]] == [base, base + 1, base + 2]
    for run in report["runs"]:
        assert f"--seed {run['seed']}" in run["command"]
        order = list(names)
        random.Random(run["seed"]).shuffle(order)
        assert [t.split("::")[-1] for t in run["order"]] == order
        # t_broken always fails; t_victim fails exactly when the polluter ran first.
        assert run["failed"] >= 1 + polluter_first(run["seed"])
    victim = next(t for t in report["tests"] if t["id"].endswith("t_victim"))
    assert victim["verdict"] == "order-dependent"
    assert victim["repro"]["bisect_command"].count("--seed") == 1
    assert "Seeds:" in fh_report.render_text(report)


def test_mixed_mode_alternates(fake, capsys):
    cmd, _ = fake([{"name": "t_a"}])
    _, report = jhunt(capsys, "--cmd", cmd + " --seed {seed}", "--mode", "mixed",
                      "--runs", "4", "--seed", "40", "--isolate", "none")
    assert [r["mode"] for r in report["runs"]] == ["same", "shuffled", "same", "shuffled"]
    assert [r["seed"] for r in report["runs"]] == [None, 41, None, 43]


def test_isolation_skipped_without_single_cmd(fake, capsys):
    cmd, _ = fake()
    _, report = jhunt(capsys, "--cmd", cmd, "--runs", "2")
    assert any("--single-cmd" in n for n in report["notes"])
    victim = next(t for t in report["tests"] if t["id"].endswith("t_victim"))
    assert victim["verdict"] == "always-fail" and victim["confidence"] == "suspected"


def test_isolation_cap(fake, capsys):
    cmd, single = fake([{"name": f"t_{i}", "kind": "fail"} for i in range(4)])
    _, report = jhunt(capsys, "--cmd", cmd, "--single-cmd", single, "--runs", "1",
                      "--isolation-runs", "1", "--max-isolate", "2")
    assert len(report["isolation_runs"]) == 2
    assert any("--max-isolate" in n for n in report["notes"])


def test_isolate_all_reruns_passing_tests_too(fake, capsys):
    cmd, single = fake([{"name": "t_a"}, {"name": "t_b"}])
    _, report = jhunt(capsys, "--cmd", cmd, "--single-cmd", single, "--runs", "1",
                      "--isolate", "all", "--isolation-runs", "1")
    assert len(report["isolation_runs"]) == 2


def test_exit_codes(fake, capsys):
    cmd, _ = fake([{"name": "t_a"}])
    assert hunt(capsys, "--cmd", cmd, "--runs", "1")[0] == flaky.EXIT_CLEAN
    cmd, _ = fake([{"name": "t_a"}, {"name": "t_b", "kind": "fail"}])
    assert hunt(capsys, "--cmd", cmd, "--runs", "1")[0] == flaky.EXIT_BROKEN


def test_skipped_tests_are_reported_skipped(fake, capsys):
    cmd, _ = fake([{"name": "t_s", "kind": "skip"}])
    _, report = jhunt(capsys, "--cmd", cmd, "--runs", "2")
    assert verdicts(report) == {"t_s": "skipped"}


def test_runner_that_writes_no_xml_is_a_runner_error(fake, capsys):
    cmd, _ = fake([{"name": "t_a"}], no_xml=True)
    code = flaky.main(["run", "--runner", "generic", "--quiet", "--cmd", cmd, "--runs", "2"])
    assert code == flaky.EXIT_RUNNER
    assert "no usable results" in capsys.readouterr().err


def test_output_and_keep_junit(fake, capsys, tmp_path):
    cmd, _ = fake([{"name": "t_a"}])
    out_file, keep = tmp_path / "report.txt", tmp_path / "xml"
    _, text = hunt(capsys, "--cmd", cmd, "--runs", "2", "--output", str(out_file),
                   "--keep-junit", str(keep))
    assert out_file.read_text(encoding="utf-8") == text
    assert len(list(keep.glob("*.xml"))) == 2


def test_fixed_junit_file_option(tmp_path, monkeypatch, capsys):
    script = tmp_path / "w.py"
    script.write_text(
        "open('fixed.xml','w').write('<testsuite><testcase classname=\"c\" name=\"t\"/></testsuite>')",
        encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    cmd = f'"{sys.executable}" w.py'
    code, report = jhunt(capsys, "--cmd", cmd, "--junit-file", "fixed.xml",
                         "--cwd", str(tmp_path), "--runs", "2")
    assert report["summary"]["always-pass"] == 1 and code == 0


@pytest.mark.parametrize("argv", [
    ["run", "--runner", "generic"],
    ["run", "--runner", "generic", "--cmd", "echo hi"],
    ["run", "--runner", "generic", "--cmd", "x {junit}", "--mode", "shuffle"],
    ["run", "--runner", "generic", "--cmd", "x {junit}", "--runs", "0"],
    ["run", "--runner", "generic", "--cmd", "x {junit}", "--", "extra"],
    ["run", "--cwd", "definitely-not-a-dir-xyz"],
    ["bisect", "--runner", "generic", "--cmd", "x {junit}", "--target", "t"],
])
def test_usage_errors_exit_2(argv):
    with pytest.raises(SystemExit) as exc:
        flaky.main(argv)
    assert exc.value.code == 2


def test_cli_help_via_subprocess(skill_dir):
    import subprocess
    proc = subprocess.run([sys.executable, str(skill_dir / "scripts" / "flaky.py"), "run", "--help"],
                          capture_output=True, text=True)
    assert proc.returncode == 0
    for flag in ("--runs", "--mode", "--until-fail", "--max-time", "--isolate", "--json", "--seed"):
        assert flag in proc.stdout
