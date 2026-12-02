import du_report as r


def results():
    pkg = lambda n, a, b, lvl="minor", sec=None: {"name": n, "current": a, "target": b, "level": lvl, "effective": lvl,
                                                  "security": sec, "project": None}
    return {"version": 1, "project": "sample-shop", "branch": "deps/upgrade-20260101", "base_commit": "abc1234",
            "started": "2026-01-01T00:00:00Z", "finished": "2026-01-01T00:05:00Z", "dry_run": False, "baseline": [],
            "steps": [
                {"id": 1, "ecosystem": "npm", "status": "upgraded", "commit": "d34db33", "packages": [pkg("mini-log", "2.0.0", "2.0.3", "patch", "high")],
                 "unrelated_changes": ["coverage.txt"], "phase": None, "reason": None},
                {"id": 2, "ecosystem": "npm", "status": "failed", "phase": "test", "reason": "npm test exited 1",
                 "log": "logs/step-02-widget-kit-test.log", "output_tail": "line1\nFAIL widget", "packages": [pkg("widget-kit", "0.3.1", "0.4.0")]},
                {"id": 3, "ecosystem": "npm", "status": "skipped", "reason": "upgrade changed no manifest or lockfile",
                 "packages": [pkg("noop", "1.0.0", "1.0.1", "patch")]},
            ],
            "skipped": [{"name": "react", "current": "18.2.0", "target": "19.0.0", "reason": "major exceeds --max-level minor"}],
            "warnings": ["cargo-outdated is not installed"]}


def test_markdown_sections_and_links():
    md = r.render_markdown(results())
    assert "# Dependency upgrade report: sample-shop" in md
    assert "1 upgraded, 1 failed and rolled back, 1 no-ops, 1 skipped by the plan" in md
    assert "## Upgraded" in md and "[high severity advisory]" in md and "commit `d34db33`" in md
    assert "https://www.npmjs.com/package/mini-log/v/2.0.3" in md
    assert "failed during **test**" in md and "FAIL widget" in md and "logs/step-02-widget-kit-test.log" in md
    assert "react` 18.2.0 -> 19.0.0: major exceeds --max-level minor" in md
    assert "coverage.txt" in md and "cargo-outdated is not installed" in md


def test_summary_counts():
    g = r.summarize(results())
    assert [len(g[k]) for k in ("upgraded", "failed", "skipped_in_apply", "skipped_in_plan")] == [1, 1, 1, 1]


def test_baseline_failure_section():
    res = results()
    res.update(steps=[], baseline_failed=True, baseline=[{"phase": "test", "cmd": "npm test", "ok": False, "output_tail": "red"}])
    md = r.render_markdown(res)
    assert "## Baseline failed" in md and "`npm test` fails before any upgrade" in md


def test_dry_run_section():
    res = results()
    res.update(dry_run=True, steps=[{"id": 1, "ecosystem": "go", "status": "dry-run", "commands": ["go get x@v1"],
                                    "packages": [{"name": "x", "current": "v1.0.0", "target": "v1.1.0", "level": "minor", "security": None}]}])
    md = r.render_markdown(res)
    assert "Dry run: nothing was changed." in md and "## Planned (dry run)" in md and "`go get x@v1`" in md
    assert "pkg.go.dev/x@v1.1.0" in md


def test_attach_notes_adds_flagged_lines():
    res = results()
    calls = []

    def fetch(eco, name, frm, to):
        calls.append(name)
        return {"status": "ok", "message": "", "links": ["a", "https://github.com/o/r/releases"],
                "flagged": [{"line": "BREAKING: x", "source": "s"}]}
    r.attach_notes(res, fetch)
    assert calls == ["mini-log", "widget-kit"]                 # no-op steps are not looked up
    md = r.render_markdown(res)
    assert "BREAKING: x" in md and "https://github.com/o/r/releases" in md


def test_notes_failures_are_shown_not_raised():
    res = results()
    r.attach_notes(res, lambda *a: {"status": "offline", "message": "network skipped", "links": ["a"], "flagged": []})
    assert "offline (network skipped)" in r.render_markdown(res)
