"""Unit tests for the probe: outcome mapping, timeout, match, repeat."""
from __future__ import annotations

import sys

import bd_probe as bp


def cfg_for(tmp_path, code: str, **extra) -> dict:
    script = tmp_path / "t.py"
    script.write_text(code)
    return {"command": [sys.executable, str(script)], "cwd": str(tmp_path), **extra}


def test_exit_zero_is_good(tmp_path):
    assert bp.probe(cfg_for(tmp_path, "pass"))["verdict"] == bp.GOOD


def test_exit_one_is_bad(tmp_path):
    assert bp.probe(cfg_for(tmp_path, "raise SystemExit(1)"))["verdict"] == bp.BAD


def test_exit_125_is_skip(tmp_path):
    assert bp.probe(cfg_for(tmp_path, "raise SystemExit(125)"))["verdict"] == bp.SKIP


def test_custom_skip_code(tmp_path):
    result = bp.probe(cfg_for(tmp_path, "raise SystemExit(77)", skip_codes=[77]))
    assert result["verdict"] == bp.SKIP


def test_unlisted_nonzero_codes_are_bad(tmp_path):
    assert bp.probe(cfg_for(tmp_path, "raise SystemExit(77)"))["verdict"] == bp.BAD


def test_match_turns_exit_zero_into_bad(tmp_path):
    cfg = cfg_for(tmp_path, "print('WARN: deprecated api')", match=r"WARN:\s+dep")
    assert bp.probe(cfg)["verdict"] == bp.BAD


def test_match_does_not_override_skip(tmp_path):
    cfg = cfg_for(tmp_path, "print('WARN'); raise SystemExit(125)", match="WARN")
    assert bp.probe(cfg)["verdict"] == bp.SKIP


def test_timeout_defaults_to_skip(tmp_path):
    cfg = cfg_for(tmp_path, "import time; time.sleep(30)", timeout=0.5)
    assert bp.probe(cfg)["verdict"] == bp.SKIP


def test_timeout_can_count_as_bad(tmp_path):
    cfg = cfg_for(tmp_path, "import time; time.sleep(30)", timeout=0.5, on_timeout="bad")
    assert bp.probe(cfg)["verdict"] == bp.BAD


def test_combine_any_fail():
    assert bp.combine([bp.GOOD, bp.BAD, bp.GOOD], "any-fail") == bp.BAD
    assert bp.combine([bp.GOOD, bp.GOOD], "any-fail") == bp.GOOD
    assert bp.combine([bp.GOOD, bp.SKIP], "any-fail") == bp.SKIP


def test_combine_skip_mixed():
    assert bp.combine([bp.GOOD, bp.BAD], "skip-mixed") == bp.SKIP
    assert bp.combine([bp.BAD, bp.BAD], "skip-mixed") == bp.BAD


def test_repeat_catches_intermittent_failure(tmp_path):
    counter = tmp_path / "count.txt"
    code = (f"p = {str(counter)!r}\n"
            "import os\nn = int(open(p).read()) if os.path.exists(p) else 0\n"
            "n += 1\nopen(p, 'w').write(str(n))\nraise SystemExit(1 if n % 3 == 0 else 0)\n")
    assert bp.probe(cfg_for(tmp_path, code, repeat=1))["verdict"] == bp.GOOD
    counter.unlink()
    assert bp.probe(cfg_for(tmp_path, code, repeat=3))["verdict"] == bp.BAD


def test_skip_mixed_policy_flags_flaky_test(tmp_path):
    counter = tmp_path / "count.txt"
    code = (f"p = {str(counter)!r}\n"
            "import os\nn = int(open(p).read()) if os.path.exists(p) else 0\n"
            "n += 1\nopen(p, 'w').write(str(n))\nraise SystemExit(n % 2)\n")
    result = bp.probe(cfg_for(tmp_path, code, repeat=4, flaky="skip-mixed"))
    assert result["verdict"] == bp.SKIP


def test_probe_main_returns_internal_error_for_bad_config(tmp_path):
    assert bp.main([str(tmp_path / "missing.json")]) == bp.INTERNAL_ERROR_EXIT


def test_found_wording_covers_old_and_new_git_output():
    import bisect_driver as bd
    assert bd.FOUND_WORDING_RE.search("abc is the first bad commit")
    assert bd.FOUND_WORDING_RE.search("bisect found first 'bad' commit")
    assert not bd.FOUND_WORDING_RE.search("Bisecting: 3 revisions left to test")
