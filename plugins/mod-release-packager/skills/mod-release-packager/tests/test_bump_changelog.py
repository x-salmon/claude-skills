import json
import shutil
import subprocess

import pytest

import mrp
import mrp_bump
import mrp_changelog as cl
import mrp_project as mp
from conftest import write


def snapshot(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_next_version_math():
    assert mrp_bump.next_version("1.2.3", "patch") == "1.2.4"
    assert mrp_bump.next_version("1.2.3", "minor") == "1.3.0"
    assert mrp_bump.next_version("1.2.3", "major") == "2.0.0"
    assert mrp_bump.next_version("1.2.3-beta", "patch") == "1.2.4"
    assert mrp_bump.next_version("1.2.3", "v3.0.1") == "3.0.1"
    with pytest.raises(ValueError):
        mrp_bump.next_version("1.2.3", "huge")
    with pytest.raises(ValueError):
        mrp_bump.next_version("one", "patch")


def test_bump_updates_every_location(ts_mod):
    assert mrp.main(["bump", str(ts_mod), "minor", "--date", "2026-02-02"]) == 0
    assert json.loads((ts_mod / "manifest.json").read_text())["version_number"] == "1.3.0"
    csproj = (ts_mod / "GlowLanterns.csproj").read_text()
    assert "<Version>1.3.0</Version>" in csproj and "<AssemblyVersion>1.3.0.0</AssemblyVersion>" in csproj
    assert 'PluginVersion = "1.3.0"' in (ts_mod / "src/Plugin.cs").read_text()
    assert "Version: 1.3.0" in (ts_mod / "README.md").read_text()
    log = (ts_mod / "CHANGELOG.md").read_text()
    assert "## [Unreleased]\n\n## [1.3.0] - 2026-02-02\n" in log
    assert "[Unreleased]: https://example.invalid/glow/compare/v1.3.0...HEAD" in log
    assert "[1.3.0]: https://example.invalid/glow/compare/v1.2.3...v1.3.0" in log


def test_bump_then_check_is_consistent(ts_mod):
    mrp.main(["bump", str(ts_mod), "patch"])
    import mrp_check
    codes = {f.code for f in mrp_check.check_project(mp.detect(ts_mod)) if f.severity == "error"}
    assert "version-mismatch" not in codes


def test_dry_run_changes_nothing(ts_mod, capsys):
    before = snapshot(ts_mod)
    assert mrp.main(["bump", str(ts_mod), "major", "--dry-run"]) == 0
    assert snapshot(ts_mod) == before
    out = capsys.readouterr().out
    assert "1.2.3 -> 2.0.0" in out and "+++ b/manifest.json" in out


def test_bump_preserves_crlf_and_bom(ts_mod):
    p = ts_mod / "GlowLanterns.csproj"
    p.write_bytes(b"\xef\xbb\xbf" + p.read_text().replace("\n", "\r\n").encode())
    mrp.main(["bump", str(ts_mod), "patch"])
    raw = p.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and b"\r\n" in raw and b"1.2.4" in raw


def test_bump_aligns_mismatched_locations(ts_mod, capsys):
    cs = ts_mod / "src/Plugin.cs"
    cs.write_text(cs.read_text().replace("1.2.3", "1.0.0"))
    mrp.main(["bump", str(ts_mod), "patch"])
    assert 'PluginVersion = "1.2.4"' in cs.read_text()
    assert "was 1.0.0" in capsys.readouterr().out


def test_bump_failure_rolls_back(ts_mod, monkeypatch):
    import os
    before = snapshot(ts_mod)
    real = os.replace
    calls = {"n": 0}

    def flaky(a, b):
        calls["n"] += 1
        if calls["n"] == 3:
            raise OSError("disk full")
        return real(a, b)
    monkeypatch.setattr(os, "replace", flaky)
    project = mp.detect(ts_mod)
    _, _, changes, boms, _ = mrp_bump.plan_bump(project, "patch")
    assert len(changes) >= 3
    with pytest.raises(OSError):
        mrp_bump.commit_changes(changes, boms)
    assert snapshot(ts_mod) == before


def test_bump_smapi_with_placeholder_untouched(smapi_mod):
    mrp.main(["bump", str(smapi_mod), "patch"])
    assert json.loads((smapi_mod / "manifest.json").read_text())["Version"] == "2.0.1"
    assert json.loads((smapi_mod / "manifest.json").read_text())["MinimumApiVersion"] == "4.0.0"


def test_bump_toml_and_gradle(tmp_path):
    r = tmp_path / "g"
    write(r / "src/main/resources/META-INF/mods.toml",
          'modLoader="javafml"\nloaderVersion="[1,)"\n[[mods]]\nmodId="glow"\nversion="1.0.0"\n[[dependencies.glow]]\nversionRange="[1.0.0,)"\n')
    write(r / "gradle.properties", "mod_version=1.0.0\nminecraft_version=1.20.1\n")
    mrp.main(["bump", str(r), "patch"])
    assert 'version="1.0.1"' in (r / "src/main/resources/META-INF/mods.toml").read_text()
    assert 'versionRange="[1.0.0,)"' in (r / "src/main/resources/META-INF/mods.toml").read_text()
    g = (r / "gradle.properties").read_text()
    assert "mod_version=1.0.1" in g and "minecraft_version=1.20.1" in g


# ---------------- changelog

def test_classify_conventional():
    assert cl.classify("feat(lamp): add dimmer") == ("Added", "**lamp**: Add dimmer")
    assert cl.classify("fix: crash on load") == ("Fixed", "Crash on load")
    assert cl.classify("chore: bump deps") is None
    assert cl.classify("docs: typo") is None
    assert cl.classify("feat!: new config format") == ("Changed", "**BREAKING** New config format")
    assert cl.classify("perf: faster scan")[0] == "Changed"
    assert cl.classify("Remove old lantern")[0] == "Removed"
    assert cl.classify("Merge branch x") is None
    assert cl.classify("chore: x", include_all=True)[0] == "Changed"


def test_render_entry_groups_and_dedupes():
    e = cl.render_entry("1.3.0", [("Fixed", "A"), ("Added", "B"), ("Fixed", "A")], "2026-03-03")
    assert e.startswith("## [1.3.0] - 2026-03-03")
    assert e.index("### Added") < e.index("### Fixed") and e.count("- A") == 1


def test_manual_changelog_without_git(tmp_path, capsys):
    r = tmp_path / "m"
    write(r / "x.txt", "x")
    code = mrp.main(["changelog", str(r), "--version", "0.2.0", "--entry", "feat: lanterns",
                     "--entry", "Fixed: flicker", "--date", "2026-04-04"])
    out = capsys.readouterr().out
    assert code == 0 and "### Added\n- Lanterns" in out and "### Fixed\n- Flicker" in out


def test_write_creates_and_inserts(tmp_path):
    r = tmp_path / "m"
    r.mkdir()
    mrp.main(["changelog", str(r), "--version", "0.1.0", "--entry", "feat: first", "--write", "--date", "2026-01-01"])
    text = (r / "CHANGELOG.md").read_text()
    assert text.startswith("# Changelog") and "## [0.1.0] - 2026-01-01" in text
    mrp.main(["changelog", str(r), "--version", "0.2.0", "--entry", "fix: second", "--write", "--date", "2026-02-01"])
    text = (r / "CHANGELOG.md").read_text()
    assert text.index("[0.2.0]") < text.index("[0.1.0]")
    assert mrp.main(["changelog", str(r), "--version", "0.2.0", "--entry", "fix: again", "--write"]) == 2


def test_insert_after_unreleased():
    existing = "# Changelog\n\n## [Unreleased]\n\n## [1.0.0] - 2026-01-01\n- x\n"
    out = cl.insert_entry(existing, "## [1.1.0] - 2026-02-01\n- y\n", "1.1.0")
    assert out.index("[Unreleased]") < out.index("[1.1.0]") < out.index("[1.0.0]")


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_changelog_from_git_since_tag(tmp_path, capsys):
    r = tmp_path / "repo"
    r.mkdir()

    def git(*a):
        subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.invalid",
                        "-c", "commit.gpgsign=false", "-C", str(r), *a], check=True, capture_output=True)
    git("init", "-q")
    write(r / "a.txt", "1")
    git("add", "."); git("commit", "-q", "-m", "feat: old thing")
    git("tag", "v1.0.0")
    write(r / "a.txt", "2")
    git("commit", "-aq", "-m", "fix(core): crash when dim")
    write(r / "a.txt", "3")
    git("commit", "-aq", "-m", "feat: new glow")
    write(r / "a.txt", "4")
    git("commit", "-aq", "-m", "chore: tidy")
    assert mrp.main(["changelog", str(r), "--version", "1.1.0", "--date", "2026-05-05"]) == 0
    out = capsys.readouterr().out
    assert "New glow" in out and "Crash when dim" in out
    assert "old thing" not in out and "tidy" not in out


def test_changelog_no_git_no_entries_errors(tmp_path, capsys):
    r = tmp_path / "plain"
    r.mkdir()
    assert mrp.main(["changelog", str(r)]) == 2
    assert "--entry" in capsys.readouterr().err


def test_section_for_version():
    text = "## [Unreleased]\n\n## [1.1.0] - d\n### Added\n- a\n\n## [1.0.0] - d\n- b\n"
    assert cl.section_for_version(text, "1.1.0") == "### Added\n- a"
