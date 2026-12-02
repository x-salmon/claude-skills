import pytest

import du_semver as sv


@pytest.mark.parametrize("cur,new,level", [
    ("1.2.3", "1.2.4", "patch"), ("1.2.3", "1.3.0", "minor"), ("1.2.3", "2.0.0", "major"),
    ("v1.2.3", "v1.2.9", "patch"), ("1.2", "1.3", "minor"), ("1", "2", "major"),
    ("1.2.3", "1.2.3", "same"), ("1.2.3", "1.2.2", "downgrade"), ("2.0.0", "1.9.9", "downgrade"),
    ("1.0.0-rc.1", "1.0.0", "patch"),
    ("2.31.0", "2.32.0", "minor"), ("1.0.0+build5", "1.0.1+build9", "patch"),
    ("v0.0.0-20210101-abcdef", "v0.1.0", "minor"), ("1.2.3rc1", "1.2.3", "patch"),
])
def test_classify_levels(cur, new, level):
    assert sv.classify(cur, new)[0] == level


def test_four_part_nuget_versions_use_the_last_slot_as_patch():
    four = lambda *n: ".".join(str(x) for x in n)
    assert sv.classify(four(1, 2, 3, 4), four(1, 2, 3, 5))[0] == "patch"
    assert sv.classify(four(1, 2, 3, 4), four(1, 2, 4, 0))[0] == "patch"


@pytest.mark.parametrize("bad", ["latest", "", None, "abc", "x.y.z"])
def test_unparseable_is_unknown(bad):
    assert sv.classify(bad, "1.0.0")[0] == "unknown"
    assert sv.classify("1.0.0", bad)[0] == "unknown"


def test_prerelease_flag():
    assert sv.classify("1.0.0", "1.1.0-beta.1") == ("minor", True)
    assert sv.classify("1.0.0", "1.1.0")[1] is False
    assert sv.classify("1.0.0", "2.0.0rc1") == ("major", True)


def test_prerelease_orders_below_release_and_numerically():
    p = sv.parse
    assert sv.compare(p("1.0.0-rc.2"), p("1.0.0-rc.10")) < 0
    assert sv.compare(p("1.0.0-alpha"), p("1.0.0")) < 0
    assert sv.compare(p("1.0.0"), p("1.0.0.post1")) < 0
    assert sv.compare(p("1.10.0"), p("1.9.0")) > 0


def test_post_release_is_not_prerelease():
    assert sv.parse("1.0.post1").pre is None


@pytest.mark.parametrize("cur,new,level,expected", [
    ("0.3.1", "0.4.0", "minor", "major"),     # 0.y minor bump may break
    ("0.3.1", "0.3.2", "patch", "patch"),
    ("0.0.5", "0.0.6", "patch", "major"),     # 0.0.z: anything may break
    ("1.3.1", "1.4.0", "minor", "minor"),
    ("0.9.0", "1.0.0", "major", "major"),
])
def test_effective_level_pre_1_0(cur, new, level, expected):
    assert sv.effective_level(cur, new, level) == expected


def test_effective_level_literal_mode():
    assert sv.effective_level("0.3.1", "0.4.0", "minor", strict_zero=False) == "minor"


def test_within_and_max_level():
    assert sv.within("patch", "minor") and sv.within("minor", "minor")
    assert not sv.within("major", "minor")
    assert not sv.within("unknown", "major")
    assert sv.max_level(["patch", "major", "minor"]) == "major"
    assert sv.pre_1_0_risk("0.3.1", "minor") and not sv.pre_1_0_risk("1.0.0", "minor")
