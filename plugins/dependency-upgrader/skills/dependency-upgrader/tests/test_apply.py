import json
import subprocess
from pathlib import Path

import pytest

import du_apply as ap
import du_common as common
import du_plan as plan_mod
from conftest import bad, fake_npm, git_init, git_out, ok, pkg_json, write


def make_plan(root, **kw):
    return plan_mod.build_plan(root, plan_mod.PlanOptions(**kw))


def run_apply(root, plan=None, log=None, **kw):
    plan = plan or make_plan(root)
    return ap.apply_plan(root, plan, ap.ApplyOptions(**kw), log=log or (lambda *_: None))


def status(res):
    return {s["packages"][0]["name"]: s["status"] for s in res["steps"]}


def branches(root):
    return git_out(root, "branch", "--format=%(refname:short)").split()


def subjects(root):
    return git_out(root, "log", "--format=%s", "main..HEAD").splitlines()


def clean(root):
    return git_out(root, "status", "--porcelain") == ""


def spec_is(name, value):
    return lambda cwd: pkg_json(cwd)["dependencies"].get(name) == value or pkg_json(cwd)["devDependencies"].get(name) == value


@pytest.fixture
def three(npm_project, fake):
    """A plan limited to three steps: mini-log (patch), tinytest (minor), widget-kit (0.x minor)."""
    fake_npm(fake)      # tests re-register handlers afterwards; the latest registration wins
    return make_plan(npm_project, only=["mini-log", "tinytest", "widget-kit"])


def test_success_commits_each_step_on_a_new_branch(npm_project, fake, three):
    fake_npm(fake)
    res = run_apply(npm_project, three)
    assert status(res) == {"mini-log": "upgraded", "tinytest": "upgraded", "widget-kit": "upgraded"}
    assert res["branch"].startswith("deps/upgrade-") and res["branch"] in branches(npm_project)
    subs = subjects(npm_project)
    assert len(subs) == 3 and all(s.startswith("chore(deps): bump ") for s in subs)
    assert "chore(deps): bump mini-log from 2.0.0 to 2.0.3" in subs
    assert pkg_json(npm_project)["dependencies"]["widget-kit"] == "^0.4.0"
    assert pkg_json(npm_project)["dependencies"]["mini-log"] == "2.0.3"        # stayed exact
    assert clean(npm_project)
    assert all(s["commit"] for s in res["steps"])


def test_results_and_state_written_inside_git_dir(npm_project, fake, three):
    fake_npm(fake)
    run_apply(npm_project, three)
    saved = json.loads((npm_project / ".git" / "dependency-upgrader" / "results.json").read_text(encoding="utf-8"))
    assert saved["version"] == 1 and len(saved["steps"]) == 3 and saved["finished"]
    assert clean(npm_project)                  # state never dirties the worktree


def test_test_failure_rolls_back_only_that_step_and_continues(npm_project, fake, three):
    def tests(cmd, cwd):
        return bad("FAIL widget-kit spec: expected ok") if pkg_json(cwd)["dependencies"]["widget-kit"] == "^0.4.0" else ok()
    fake_npm(fake, test=tests)
    res = run_apply(npm_project, three)
    assert status(res) == {"mini-log": "upgraded", "tinytest": "upgraded", "widget-kit": "failed"}
    failed = next(s for s in res["steps"] if s["status"] == "failed")
    assert failed["phase"] == "test" and "FAIL widget-kit" in failed["output_tail"]
    assert pkg_json(npm_project)["dependencies"]["widget-kit"] == "^0.3.1"       # restored
    assert json.loads((npm_project / "package-lock.json").read_text())["packages"].get("widget-kit") is None
    assert clean(npm_project) and len(subjects(npm_project)) == 2
    log = (npm_project / ".git" / "dependency-upgrader" / failed["log"]).read_text(encoding="utf-8")
    assert "FAIL widget-kit" in log


def test_failure_in_the_middle_does_not_block_later_steps(npm_project, fake):
    fake_npm(fake)
    plan = make_plan(npm_project, only=["mini-log", "tinytest", "widget-kit"])
    order = [s["items"][0]["name"] for s in plan["steps"]]
    fake_npm(fake, test=lambda c, cwd: bad("red") if pkg_json(cwd)["devDependencies"]["tinytest"] == "^3.1.0" else ok())
    res = run_apply(npm_project, plan)
    assert [s["status"] for s in res["steps"]] == ["failed" if n == "tinytest" else "upgraded" for n in order]


def test_build_failure_is_reported_as_build_phase(npm_project, fake, three):
    fake_npm(fake, build=lambda c, cwd: bad("tsc: error TS2345") if pkg_json(cwd)["dependencies"]["mini-log"] == "2.0.3" else ok())
    res = run_apply(npm_project, three)
    f = next(s for s in res["steps"] if s["status"] == "failed")
    assert f["phase"] == "build" and "TS2345" in f["output_tail"]
    assert pkg_json(npm_project)["dependencies"]["mini-log"] == "2.0.0"


def test_upgrade_command_failure_restores_partial_edits(npm_project, fake, three):
    install = fake_npm(fake)

    def flaky(cmd, cwd):
        install(cmd, cwd)
        return bad("npm ERR! ERESOLVE unable to resolve dependency tree") if "widget-kit@0.4.0" in cmd else ok()
    fake.on(["npm", "install"], handler=flaky)
    res = run_apply(npm_project, three)
    f = next(s for s in res["steps"] if s["status"] == "failed")
    assert f["phase"] == "upgrade" and "ERESOLVE" in f["output_tail"]
    assert pkg_json(npm_project)["dependencies"]["widget-kit"] == "^0.3.1" and clean(npm_project)


def test_upgrade_that_changes_nothing_is_a_noop_not_a_commit(npm_project, fake, three):
    fake_npm(fake)
    fake.on(["npm", "install"], result=ok())
    res = run_apply(npm_project, three)
    assert {s["status"] for s in res["steps"]} == {"skipped"} and subjects(npm_project) == []
    assert not [c for c in fake.calls if c[:2] == ["npm", "test"]][1:]    # only the baseline run


def test_dirty_worktree_is_refused(npm_project, fake, three):
    fake_npm(fake)
    (npm_project / "src" / "index.js").write_text("changed\n", encoding="utf-8")
    with pytest.raises(common.DuError, match="not clean"):
        run_apply(npm_project, three)
    assert branches(npm_project) == ["main"] and not fake.ran("npm", "install")


def test_untracked_file_refused_unless_allowed(npm_project, fake, three):
    fake_npm(fake)
    write(npm_project / "notes.txt", "scratch\n")
    with pytest.raises(common.DuError, match="notes.txt"):
        run_apply(npm_project, three)
    res = run_apply(npm_project, three, allow_untracked=True)
    assert status(res)["mini-log"] == "upgraded"
    assert (npm_project / "notes.txt").read_text() == "scratch\n"
    assert "notes.txt" not in git_out(npm_project, "show", "--stat", "--format=", "HEAD")


def test_not_a_git_repo_refused_but_dry_run_works(tmp_path, fake):
    r = tmp_path / "nogit"
    write(r / "package.json", json.dumps({"scripts": {"test": "t"}, "dependencies": {"mini-log": "2.0.0"}}))
    fake_npm(fake)
    plan = make_plan(r, only=["mini-log"])
    with pytest.raises(common.DuError, match="not a git repository"):
        run_apply(r, plan)
    res = run_apply(r, plan, dry_run=True)
    assert res["steps"][0]["status"] == "dry-run"


def test_dry_run_changes_nothing_and_prints_commands(npm_project, fake, three):
    fake_npm(fake)
    lines = []
    before = (npm_project / "package.json").read_text()
    res = run_apply(npm_project, three, dry_run=True, log=lines.append)
    assert (npm_project / "package.json").read_text() == before
    assert branches(npm_project) == ["main"] and not fake.ran("npm", "install") and not fake.ran("npm", "test")
    text = "\n".join(lines)
    assert "npm install" in text and "test: npm test" in text
    assert [s["status"] for s in res["steps"]] == ["dry-run"] * 3 and res["steps"][0]["commands"]


def test_dry_run_allowed_on_dirty_tree(npm_project, fake, three):
    fake_npm(fake)
    (npm_project / "src" / "index.js").write_text("changed\n", encoding="utf-8")
    assert run_apply(npm_project, three, dry_run=True)["dry_run"] is True


def test_red_baseline_aborts_before_any_change(npm_project, fake, three):
    fake_npm(fake, test=lambda c, cwd: bad("already broken"))
    res = run_apply(npm_project, three)
    assert res["baseline_failed"] and res["steps"] == []
    assert branches(npm_project) == ["main"] and not fake.ran("npm", "install")
    assert "already broken" in res["baseline"][0]["output_tail"]


def test_skip_baseline(npm_project, fake, three):
    fake_npm(fake, test=lambda c, cwd: bad("red") if pkg_json(cwd)["dependencies"]["mini-log"] == "2.0.3" else ok())
    res = run_apply(npm_project, three, skip_baseline=True)
    assert "baseline_failed" not in res and status(res)["mini-log"] == "failed"


def test_unrelated_changes_are_neither_committed_nor_reverted(npm_project, fake, three):
    def tests(cmd, cwd):
        write(cwd / "coverage.txt", "98%\n")                          # a test side effect
        return ok()
    fake_npm(fake, test=tests)
    res = run_apply(npm_project, three, skip_baseline=True)
    assert all(s["status"] == "upgraded" for s in res["steps"])
    assert res["steps"][0]["unrelated_changes"] == ["coverage.txt"]
    assert res["steps"][1]["unrelated_changes"] == []                 # already reported once
    assert (npm_project / "coverage.txt").exists()
    assert "coverage.txt" not in git_out(npm_project, "log", "--name-only", "--format=")


def test_rollback_does_not_touch_unrelated_edits(npm_project, fake):
    fake_npm(fake)
    plan = make_plan(npm_project, only=["mini-log"])

    def tests(cmd, cwd):
        (cwd / "src" / "index.js").write_text("generated\n", encoding="utf-8")
        return bad("red") if pkg_json(cwd)["dependencies"]["mini-log"] == "2.0.3" else ok()
    fake_npm(fake, test=tests)
    res = run_apply(npm_project, plan, skip_baseline=True)
    assert res["steps"][0]["status"] == "failed"
    assert (npm_project / "src" / "index.js").read_text() == "generated\n"
    assert pkg_json(npm_project)["dependencies"]["mini-log"] == "2.0.0"


def test_rollback_deletes_a_lockfile_the_step_created(tmp_path, fake):
    r = tmp_path / "nolock"
    write(r / "package.json", json.dumps({"scripts": {"test": "t"}, "dependencies": {"mini-log": "2.0.0"}}))
    git_init(r)
    fake.on(["npm", "outdated"], result=common.Result(1, out=json.dumps({"mini-log": {"current": "2.0.0", "wanted": "2.0.0", "latest": "2.0.3"}})))

    def install(cmd, cwd):
        write(cwd / "package-lock.json", "{}")
        write(cwd / "package.json", json.dumps({"scripts": {"test": "t"}, "dependencies": {"mini-log": "2.0.3"}}))
        return ok()
    fake.on(["npm", "install"], handler=install)
    fake.on(["npm", "test"], handler=lambda c, cwd: bad("red") if (cwd / "package-lock.json").exists() else ok())
    res = run_apply(r, make_plan(r))
    assert res["steps"][0]["status"] == "failed"
    assert not (r / "package-lock.json").exists() and clean(r)


def test_reinstall_on_rollback_runs_ci(npm_project, fake, three):
    fake_npm(fake, test=lambda c, cwd: bad("red") if pkg_json(cwd)["dependencies"]["widget-kit"] == "^0.4.0" else ok())
    run_apply(npm_project, three, reinstall_on_rollback=True)
    assert fake.ran("npm", "ci")


def test_stop_on_failure(npm_project, fake):
    fake_npm(fake)
    plan = make_plan(npm_project, only=["mini-log", "tinytest", "widget-kit"])
    assert plan["steps"][0]["items"][0]["name"] == "mini-log"
    fake_npm(fake, test=lambda c, cwd: bad("red") if pkg_json(cwd)["dependencies"]["mini-log"] == "2.0.3" else ok())
    res = run_apply(npm_project, plan, skip_baseline=True, stop_on_failure=True)
    assert [s["status"] for s in res["steps"]] == ["failed"]


def test_branch_naming_and_collisions(npm_project, fake, three):
    fake_npm(fake)
    res = run_apply(npm_project, three, branch="deps/batch")
    assert res["branch"] == "deps/batch"
    subprocess.run(["git", "-c", "core.fsmonitor=false", "switch", "-q", "main"], cwd=npm_project, check=True)
    with pytest.raises(common.DuError, match="already exists"):
        run_apply(npm_project, three, branch="deps/batch")
    subprocess.run(["git", "-c", "core.fsmonitor=false", "switch", "-q", "main"], cwd=npm_project, check=True)
    a = run_apply(npm_project, three)["branch"]
    subprocess.run(["git", "-c", "core.fsmonitor=false", "switch", "-q", "main"], cwd=npm_project, check=True)
    b = run_apply(npm_project, three)["branch"]
    assert a != b and b.endswith("-2")


def test_unsafe_branch_name_rejected(npm_project, fake, three):
    fake_npm(fake)
    with pytest.raises(common.DuError, match="unsafe branch"):
        run_apply(npm_project, three, branch="--detach")


def test_group_commit_message_and_single_step(npm_project, fake):
    fake_npm(fake)
    plan = make_plan(npm_project, only=["react"])
    res = run_apply(npm_project, plan)
    assert len(res["steps"]) == 1 and res["steps"][0]["status"] == "upgraded"
    msg = git_out(npm_project, "log", "-1", "--format=%B")
    assert msg.startswith("chore(deps): bump @types/react to 19.0.1, react to 19.0.0, react-dom to 19.0.0")
    assert "- react-dom: 18.2.0 -> 19.0.0 (major)" in msg and "Applied by dependency-upgrader" in msg


def test_commit_message_shapes():
    one = {"items": [{"name": "a", "current": "1.0.0", "target": "1.0.1", "level": "patch"}]}
    assert ap.commit_message(one).startswith("chore(deps): bump a from 1.0.0 to 1.0.1\n")
    same = {"items": [{"name": "a", "current": "1", "target": "2.0.0", "level": "major"},
                      {"name": "b", "current": "1", "target": "2.0.0", "level": "major"}], "security": "high"}
    assert ap.commit_message(same).startswith("chore(deps): bump a, b to 2.0.0\n")
    assert "Security:" in ap.commit_message(same)


def test_no_test_command_refuses_unless_allowed(tmp_path, fake):
    r = tmp_path / "notest"
    write(r / "package.json", json.dumps({"dependencies": {"mini-log": "2.0.0"}}))
    write(r / "package-lock.json", "{}")
    git_init(r)
    fake.on(["npm", "outdated"], result=common.Result(1, out=json.dumps({"mini-log": {"current": "2.0.0", "wanted": "2.0.0", "latest": "2.0.3"}})))
    plan = make_plan(r)
    with pytest.raises(common.DuError, match="--test-cmd or --no-tests"):
        run_apply(r, plan)
    fake.on(["npm", "install"], handler=lambda c, cwd: (write(cwd / "package.json", json.dumps({"dependencies": {"mini-log": "2.0.3"}})), ok())[1])
    res = run_apply(r, plan, no_tests=True)
    assert res["steps"][0]["status"] == "upgraded"


def test_test_and_build_overrides(npm_project, fake, three):
    fake_npm(fake)
    fake.on(["make", "check"], result=ok())
    fake.on(["make", "all"], result=ok())
    run_apply(npm_project, three, test_cmd=["make", "check"], build_cmd=["make", "all"])
    assert fake.ran("make", "check") and fake.ran("make", "all")
    assert not fake.ran("npm", "test")


def test_plan_with_unsafe_values_is_rejected(npm_project, fake, three):
    three["steps"][0]["items"][0]["name"] = "x; rm -rf /"
    with pytest.raises(common.DuError, match="unsafe"):
        run_apply(npm_project, three)
    with pytest.raises(common.DuError, match="not a dependency-upgrader plan"):
        run_apply(npm_project, {"nope": 1})
    three2 = json.loads(json.dumps(three))
    three2["steps"][0]["items"][0].update(name="ok", target="--bad")
    with pytest.raises(common.DuError, match="unsafe"):
        run_apply(npm_project, three2)


def test_nothing_to_apply(npm_project, fake):
    fake.on(["npm", "outdated"], result=ok("{}"))
    res = run_apply(npm_project, make_plan(npm_project))
    assert res["steps"] == [] and branches(npm_project) == ["main"]


def test_project_in_a_repo_subfolder(tmp_path, fake):
    top = tmp_path / "mono"
    sub = top / "web"
    write(sub / "package.json", json.dumps({"scripts": {"test": "t"}, "dependencies": {"mini-log": "2.0.0"}}))
    write(sub / "package-lock.json", json.dumps({"packages": {}}))
    write(top / "README.md", "x\n")
    git_init(top)
    fake.on(["npm", "outdated"], result=common.Result(1, out=json.dumps({"mini-log": {"current": "2.0.0", "wanted": "2.0.0", "latest": "2.0.3"}})))

    def install(cmd, cwd):
        write(cwd / "package.json", json.dumps({"scripts": {"test": "t"}, "dependencies": {"mini-log": "2.0.3"}}))
        write(cwd / "package-lock.json", json.dumps({"packages": {"mini-log": "2.0.3"}}))
        return ok()
    fake.on(["npm", "install"], handler=install)
    fake.on(["npm", "test"], result=ok())
    res = run_apply(sub, make_plan(sub))
    assert res["steps"][0]["status"] == "upgraded"
    assert git_out(top, "show", "--name-only", "--format=", "HEAD").split() == ["web/package-lock.json", "web/package.json"]


def test_pip_requirements_flow(tmp_path, fake):
    r = tmp_path / "pyapp"
    write(r / "requirements.txt", "requests==2.28.0  # http\nclick==8.0.0\n")
    write(r / "tests" / "test_a.py", "def test_a(): pass\n")
    git_init(r)
    listing = [{"name": "requests", "version": "2.28.0", "latest_version": "2.28.2", "latest_filetype": "wheel"}]
    fake.on(["python", "-m", "pip", "list"], result=ok(json.dumps(listing)))
    fake.on(["python", "-m", "pip", "install"], result=ok())
    fake.on(["python", "-m", "pytest"], result=ok())
    res = run_apply(r, make_plan(r))
    assert res["steps"][0]["status"] == "upgraded"
    assert (r / "requirements.txt").read_text() == "requests==2.28.2  # http\nclick==8.0.0\n"
    assert fake.ran("python", "-m", "pip", "install", "requests==2.28.2")
    assert git_out(r, "log", "-1", "--format=%s") == "chore(deps): bump requests from 2.28.0 to 2.28.2\n"


def test_pip_failure_restores_requirements(tmp_path, fake):
    r = tmp_path / "pyapp"
    write(r / "requirements.txt", "requests==2.28.0\n")
    write(r / "tests" / "test_a.py", "")
    git_init(r)
    fake.on(["python", "-m", "pip", "list"], result=ok(json.dumps([{"name": "requests", "version": "2.28.0", "latest_version": "2.32.3"}])))
    fake.on(["python", "-m", "pip", "install"], result=bad("ERROR: No matching distribution"))
    fake.on(["python", "-m", "pytest"], result=ok())
    res = run_apply(r, make_plan(r))
    assert res["steps"][0]["status"] == "failed" and res["steps"][0]["phase"] == "upgrade"
    assert (r / "requirements.txt").read_text() == "requests==2.28.0\n" and clean(r)


def test_pip_upper_bound_constraint_fails_cleanly(tmp_path, fake):
    r = tmp_path / "pyapp"
    write(r / "requirements.txt", "requests>=2,<3\n")
    write(r / "tests" / "t.py", "")
    git_init(r)
    fake.on(["python", "-m", "pip", "list"], result=ok(json.dumps([{"name": "requests", "version": "2.28.0", "latest_version": "3.0.0"}])))
    fake.on(["python", "-m", "pytest"], result=ok())
    res = run_apply(r, make_plan(r))
    s = res["steps"][0]
    assert s["status"] == "failed" and "upper bound" in s["reason"] and clean(r)


def test_cargo_flow_with_lockfile(tmp_path, fake):
    r = tmp_path / "crate"
    write(r / "Cargo.toml", '[package]\nname = "a"\n[dependencies]\nserde = "1.0.150"\n')
    write(r / "Cargo.lock", "# lock 1\n")
    write(r / ".gitignore", "target/\n")
    git_init(r)
    out = {"crate_name": "a", "dependencies": [{"name": "serde", "project": "1.0.150", "compat": "1.0.200", "latest": "1.0.210", "kind": "Normal"}]}
    fake.on(["cargo", "outdated"], result=ok(json.dumps(out)))

    def add(cmd, cwd):
        write(cwd / "Cargo.toml", '[package]\nname = "a"\n[dependencies]\nserde = "1.0.210"\n')
        return ok()
    fake.on(["cargo", "add"], handler=add)
    fake.on(["cargo", "test"], handler=lambda c, cwd: (write(cwd / "Cargo.lock", "# lock 2\n"), ok())[1])
    fake.on(["cargo", "build"], result=ok())
    res = run_apply(r, make_plan(r))
    assert res["steps"][0]["status"] == "upgraded"
    assert git_out(r, "show", "--name-only", "--format=", "HEAD").split() == ["Cargo.lock", "Cargo.toml"]


def test_go_flow(tmp_path, fake):
    r = tmp_path / "gomod"
    write(r / "go.mod", "module example.invalid/x\n\ngo 1.22\n\nrequire github.com/acme/router v1.8.0\n")
    write(r / "go.sum", "a\n")
    git_init(r)
    one = {"Path": "github.com/acme/router", "Version": "v1.8.0", "Update": {"Path": "github.com/acme/router", "Version": "v1.9.2"}}
    fake.on(["go", "list"], result=ok(json.dumps(one)))

    def get(cmd, cwd):
        write(cwd / "go.mod", "module example.invalid/x\n\ngo 1.22\n\nrequire github.com/acme/router v1.9.2\n")
        return ok()
    fake.on(["go", "get"], handler=get)
    fake.on(["go", "mod", "tidy"], result=ok())
    fake.on(["go", "test"], result=ok())
    fake.on(["go", "build"], result=ok())
    res = run_apply(r, make_plan(r))
    assert res["steps"][0]["status"] == "upgraded"
    assert fake.ran("go", "get", "github.com/acme/router@v1.9.2") and fake.ran("go", "mod", "tidy")


def test_dotnet_flow(tmp_path, fake):
    r = tmp_path / "net"
    write(r / "App.csproj", '<Project><ItemGroup><PackageReference Include="Newtonsoft.Json" Version="12.0.1" /></ItemGroup></Project>')
    write(r / ".gitignore", "bin/\nobj/\n")
    git_init(r)
    raw = (Path(__file__).parent / "fixtures" / "dotnet_outdated.json").read_text(encoding="utf-8")
    raw = raw.replace("/work/shop/src/Shop.Api/Shop.Api.csproj", r.resolve().as_posix() + "/App.csproj")
    fake.on(["dotnet", "list"], result=ok(raw))

    def add(cmd, cwd):
        p = cwd / "App.csproj"
        p.write_text(p.read_text().replace("12.0.1", "13.0.3"), encoding="utf-8")
        return ok()
    fake.on(["dotnet", "add"], handler=add)
    fake.on(["dotnet", "test"], result=ok())
    fake.on(["dotnet", "build"], result=ok())
    res = run_apply(r, make_plan(r, only=["Newtonsoft.Json"]))
    assert res["steps"][0]["status"] == "upgraded"
    assert fake.ran("dotnet", "add", "App.csproj", "package", "Newtonsoft.Json", "--version", "13.0.3")
