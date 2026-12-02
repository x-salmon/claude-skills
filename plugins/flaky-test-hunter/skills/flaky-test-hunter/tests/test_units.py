"""Pure-function tests: JUnit parsing, classification, causes, ddmin, reports."""
import json
import random

import pytest

import fh_bisect
import fh_causes
import fh_classify
import fh_junit
import fh_report
import fh_runners
from fh_classify import (ALWAYS_FAIL, ALWAYS_PASS, FLAKY, ORDER_DEPENDENT, SKIPPED,
                         TestStats, classify)

PYTEST_XML = """<?xml version="1.0" encoding="utf-8"?>
<testsuites><testsuite name="pytest" tests="4">
<testcase classname="tests.test_a" name="test_ok" time="0.01"/>
<testcase classname="tests.test_a.TestC" name="test_bad[x-1]" time="0.02">
  <failure message="assert 1 == 2">trace line one
trace line two</failure></testcase>
<testcase classname="tests.test_a" name="test_err" time="0"><error message="setup blew up">tb</error></testcase>
<testcase classname="tests.test_a" name="test_skip"><skipped type="pytest.skip" message="nope"/></testcase>
</testsuite></testsuites>"""


# -- JUnit -----------------------------------------------------------------
def test_junit_parses_pass_fail_error_skip():
    res = {r.id: r for r in fh_junit.parse_string(PYTEST_XML)}
    assert res["tests.test_a::test_ok"].status == "pass"
    bad = res["tests.test_a.TestC::test_bad[x-1]"]
    assert bad.status == "fail" and bad.message == "assert 1 == 2"
    assert "trace line two" in bad.detail
    assert res["tests.test_a::test_err"].status == "fail"
    assert res["tests.test_a::test_skip"].status == "skip"


def test_junit_accepts_bare_testsuite_root_and_no_classname():
    xml = '<testsuite><testcase name="Suite does a thing"><failure>plain text body</failure></testcase></testsuite>'
    (res,) = fh_junit.parse_string(xml)
    assert res.id == "Suite does a thing" and res.message == "plain text body"


def test_junit_merges_duplicates_failure_wins():
    xml = ('<testsuite><testcase classname="a" name="t"/>'
           '<testcase classname="a" name="t"><failure message="m"/></testcase></testsuite>')
    (res,) = fh_junit.parse_string(xml)
    assert res.status == "fail"


def test_junit_malformed_raises():
    with pytest.raises(fh_junit.JUnitError):
        fh_junit.parse_string("<testsuite><testcase")


def test_junit_glob_merges_files(tmp_path):
    for i in range(2):
        (tmp_path / f"TEST-{i}.xml").write_text(
            f'<testsuite><testcase classname="c{i}" name="t"/></testsuite>')
    results = fh_junit.parse_pattern(str(tmp_path / "TEST-*.xml"))
    assert sorted(r.id for r in results) == ["c0::t", "c1::t"]
    fh_junit.remove_stale(str(tmp_path / "TEST-*.xml"))
    with pytest.raises(fh_junit.JUnitError):
        fh_junit.parse_pattern(str(tmp_path / "TEST-*.xml"))


# -- runner helpers ----------------------------------------------------------
@pytest.mark.parametrize("nodeid,key", [
    ("tests/test_a.py::test_x", ("tests.test_a", "test_x")),
    ("tests/test_a.py::TestC::test_x[p-1]", ("tests.test_a.TestC", "test_x[p-1]")),
    ("test_top.py::test_y[a::b]", ("test_top", "test_y[a::b]")),
    ("pkg/sub/test_m.py::A::B::test_z", ("pkg.sub.test_m.A.B", "test_z")),
])
def test_nodeid_key(nodeid, key):
    assert fh_runners.nodeid_key(nodeid) == key


def test_split_targets_separates_paths_from_options(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text("")
    options, targets = fh_runners.split_targets(
        ["tests", "-k", "slow and not db", "tests/test_a.py::test_x", "-x"], str(tmp_path))
    assert targets == ["tests", "tests/test_a.py::test_x"]
    assert options == ["-k", "slow and not db", "-x"]


def test_shuffle_is_deterministic_and_complete():
    ids = [f"t{i}" for i in range(20)]
    a, b = fh_runners.shuffled(ids, 99), fh_runners.shuffled(ids, 99)
    assert a == b and sorted(a) == sorted(ids) and a != ids
    assert fh_runners.shuffled(ids, 100) != a
    assert ids == [f"t{i}" for i in range(20)]  # input untouched


def test_detect_engine():
    assert fh_runners.detect_engine("  --randomly-seed=N  ") == "randomly"
    assert fh_runners.detect_engine("--random-order-seed=SEED") == "random-order"
    assert fh_runners.detect_engine("plain help") == "builtin"
    both = "--randomly-seed --random-order-seed"
    assert fh_runners.detect_engine(both) == "randomly"


def _pytest_runner(engine):
    runner = fh_runners.PytestRunner("python", ["-x"], ".", engine=engine, env={})
    runner.ids = ["a.py::t1", "a.py::t2", "b.py::t3"]
    return runner


def test_pytest_commands_per_engine():
    builtin = _pytest_runner("builtin").build_all("j.xml", True, 5).cmd
    assert builtin[-3:] == fh_runners.shuffled(["a.py::t1", "a.py::t2", "b.py::t3"], 5)
    assert "no:randomly" in builtin and "-x" in builtin
    randomly = _pytest_runner("randomly").build_all("j.xml", True, 5).cmd
    assert "--randomly-seed=5" in randomly and "no:randomly" not in randomly
    rorder = _pytest_runner("random-order").build_all("j.xml", True, 5).cmd
    assert "--random-order-seed=5" in rorder and "--random-order" in rorder
    same = _pytest_runner("randomly").build_all("j.xml", False, None).cmd
    assert "no:randomly" in same and not any("seed" in t for t in same)


def test_pytest_display_is_copy_pasteable():
    shown = _pytest_runner("builtin").build_all("j.xml", False, None).display
    assert "junitxml" not in shown and "cacheprovider" not in shown
    assert shown.startswith("python -m pytest")


def test_generic_runner_fills_placeholders():
    runner = fh_runners.GenericRunner("go test -shuffle={seed} > {junit}", "t {name} {classname}",
                                      None, ".", env={})
    inv = runner.build_all("out.xml", True, 7)
    assert "-shuffle=7" in inv.cmd and inv.env["FH_SEED"] == "7" and inv.shell
    res = fh_junit.TestResult("c::n", "c", "n", "pass")
    assert runner.build_single("o.xml", res).cmd == "t n c"
    plain = fh_runners.GenericRunner("run {junit}", None, None, ".", env={})
    assert plain.build_single("o.xml", res) is None
    with pytest.raises(fh_runners.RunnerError):
        plain.build_all("o.xml", True, 1)


# -- classification ------------------------------------------------------------
def stats(**kw):
    return TestStats("t", **kw)


@pytest.mark.parametrize("kw,verdict,conf", [
    (dict(same_pass=5), ALWAYS_PASS, "confirmed"),
    (dict(skips=3), SKIPPED, "confirmed"),
    (dict(same_fail=5), ALWAYS_FAIL, "suspected"),
    (dict(same_fail=5, alone_fail=3), ALWAYS_FAIL, "confirmed"),
    (dict(same_fail=5, alone_pass=3), ORDER_DEPENDENT, "confirmed"),
    (dict(same_pass=3, same_fail=2), FLAKY, "confirmed"),
    (dict(same_pass=3, same_fail=2, alone_pass=3), FLAKY, "confirmed"),
    (dict(same_pass=3, shuf_pass=1, shuf_fail=2, alone_pass=4), ORDER_DEPENDENT, "confirmed"),
    (dict(same_pass=3, shuf_pass=1, shuf_fail=2, alone_pass=2, alone_fail=1), FLAKY, "confirmed"),
    (dict(same_pass=2, shuf_fail=2), ORDER_DEPENDENT, "suspected"),
    (dict(same_pass=2, shuf_pass=1, shuf_fail=2), FLAKY, "suspected"),
    (dict(same_pass=1, shuf_fail=1, alone_fail=3), ORDER_DEPENDENT, "confirmed"),
])
def test_classify(kw, verdict, conf):
    assert classify(stats(**kw)) == (verdict, conf)


def test_pass_rate():
    assert stats(same_pass=3, same_fail=1).pass_rate == 0.75
    assert stats(skips=2).pass_rate is None


def _run(index, mode, results, seed=None):
    run = fh_runners.Run(index, mode, seed, f"cmd {index}")
    run.results = {r.id: r for r in results}
    run.order = list(run.results)
    return run


def _res(test_id, status, msg=""):
    return fh_junit.TestResult(test_id, "", test_id, status, msg, "")


def test_build_stats_counts_modes_and_alone():
    full = [_run(0, "same", [_res("a", "fail", "x")]),
            _run(1, "shuffled", [_res("a", "pass")], seed=11)]
    alone = [_run(0, "isolated", [_res("a", "pass")])]
    alone[0].target = "a"
    item = fh_classify.build_stats(full, alone)["a"]
    assert (item.same_fail, item.shuf_pass, item.alone_pass) == (1, 1, 1)
    assert item.failing_runs == [0] and item.errors[0][1] == "x"


# -- ddmin -----------------------------------------------------------------------
def oracle(*required):
    return lambda subset: all(r in subset for r in required)


def test_ddmin_single_culprit():
    items = list("abcdefghij")
    res = fh_bisect.ddmin(items, oracle("g"))
    assert res.minimal == ["g"] and res.complete


def test_ddmin_two_joint_culprits_keep_order():
    res = fh_bisect.ddmin(list("abcdefghij"), oracle("c", "i"))
    assert res.minimal == ["c", "i"]


def test_ddmin_is_logarithmic_for_one_culprit():
    items = [f"t{i}" for i in range(128)]
    res = fh_bisect.ddmin(items, oracle("t77"))
    assert res.minimal == ["t77"] and res.probes <= 16


def test_ddmin_respects_probe_budget():
    res = fh_bisect.ddmin(list("abcdefgh"), oracle("e"), max_probes=1)
    assert not res.complete and res.probes == 1 and "e" in res.minimal


def test_ddmin_never_reorders_or_invents():
    seen = []

    def test(subset):
        seen.append(list(subset))
        return "d" in subset

    fh_bisect.ddmin(list("abcdef"), test)
    for subset in seen:
        assert subset == [x for x in "abcdef" if x in subset]


def test_ddmin_single_item_needs_no_probe():
    assert fh_bisect.ddmin(["only"], lambda s: True).minimal == ["only"]


@pytest.mark.parametrize("seed", range(5))
def test_ddmin_random_oracles_find_exact_set(seed):
    rng = random.Random(seed)
    items = [f"t{i}" for i in range(30)]
    need = sorted(rng.sample(items, rng.randint(1, 3)), key=items.index)
    assert fh_bisect.ddmin(items, oracle(*need)).minimal == need


# -- causes ----------------------------------------------------------------------------
@pytest.mark.parametrize("text,cause", [
    ("requests.exceptions.ConnectionError: Max retries exceeded", "network"),
    ("FileExistsError: /tmp/out.lock", "shared-files"),
    ("OSError: [Errno 98] Address already in use", "ports"),
    ("TimeoutError: timed out after 5s", "timeouts"),
    ("RuntimeError: Event loop is closed", "async-race"),
    ("assert 0.5 < 0.2 after sleep", "time"),
    ("Falsifying example: test(x=3)", "randomness"),
    ("AssertionError: expected mock to have been called, call_count 0", "global-state"),
])
def test_causes_match_error_text(text, cause):
    ids = [c["id"] for c in fh_causes.diagnose("tests/t.py::test_x", [text], FLAKY)]
    assert cause in ids


def test_causes_order_dependent_always_lists_test_order_first():
    found = fh_causes.diagnose("t::victim", ["assert x"], ORDER_DEPENDENT)
    assert found[0]["id"] == "test-order" and "references/" in found[0]["reference"]


def test_causes_unknown_fallback_and_limit():
    assert fh_causes.diagnose("t::x", ["nothing useful"], FLAKY)[0]["id"] == "unknown"
    noisy = "timeout connection refused sleep random asyncio /tmp/ already exists"
    assert len(fh_causes.diagnose("t::x", [noisy], FLAKY)) == 3
    assert fh_causes.diagnose("t::x", ["whatever"], ALWAYS_PASS) == []


def test_every_cause_has_reference_anchor_in_docs(skill_dir):
    doc = (skill_dir / "references" / "flakiness-taxonomy.md").read_text(encoding="utf-8").lower()
    import re
    headings = {re.sub(r"[^a-z0-9 -]", "", h.lower()).strip().replace(" ", "-")
                for h in re.findall(r"^#+\s+(.*)$", doc, re.M)}
    for cause in fh_causes.CAUSES + [fh_causes.ORDER_CAUSE, fh_causes.UNKNOWN_CAUSE]:
        assert cause["anchor"] in headings, cause["id"]


# -- report ------------------------------------------------------------------------------
def test_normalize_groups_numbers_and_addresses():
    a = fh_report.normalize("boom at 0xDEADBEEF after 12 ms")
    b = fh_report.normalize("boom at 0x1234 after  907 ms")
    assert a == b


def _sample_report(show=False):
    full = [_run(0, "same", [_res("a", "fail", "got 3"), _res("b", "fail", "got 99"),
                             _res("c", "pass")]),
            _run(1, "shuffled", [_res("a", "pass"), _res("b", "fail", "got 7"),
                                 _res("c", "pass")], seed=21)]
    st = fh_classify.build_stats(full, [])
    meta = {"runner": "pytest", "mode": "mixed", "base_seed": 20, "engine": "builtin",
            "stopped": "run budget reached", "elapsed": 1.25, "args": []}
    return fh_report.build_report(meta, full, [], st)


def test_report_dedupes_errors_and_records_seeds():
    report = _sample_report()
    assert len(report["error_groups"]) == 1
    assert report["error_groups"][0]["count"] == 2
    by_id = {t["id"]: t for t in report["tests"]}
    assert by_id["a"]["failing_seeds"] == [] and by_id["b"]["failing_seeds"] == [21]
    assert by_id["b"]["verdict"] == ALWAYS_FAIL and by_id["a"]["verdict"] == ORDER_DEPENDENT
    assert report["runs"][1]["seed"] == 21 and report["runs"][1]["order"] == ["a", "b", "c"]
    json.loads(fh_report.render_json(report))


def test_text_report_hides_passing_unless_all():
    report = _sample_report()
    assert "\nalways-pass" not in fh_report.render_text(report)
    text = fh_report.render_text(report, show_all=True)
    assert "VERDICT" in text and "Seeds:" in text and "seed=21" in text
    assert "order-dependent?" in text
