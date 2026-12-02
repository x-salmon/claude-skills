"""Apply a plan: upgrade, test, build, commit; roll back and record on failure.

Guard rails: clean worktree required, new branch, only manifests and lockfiles of the
step's ecosystem are ever restored or committed, everything else is left alone.
"""
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import du_common as common
import du_detect as detect
import du_upgrade as upgrade

RESULTS_VERSION = 1


@dataclass
class ApplyOptions:
    dry_run: bool = False
    branch: str = None
    test_cmd: list = None
    build_cmd: list = None
    no_tests: bool = False
    no_build: bool = False
    skip_baseline: bool = False
    stop_on_failure: bool = False
    allow_untracked: bool = False
    reinstall_on_rollback: bool = False
    timeout: int = 900
    python: str = None
    state_dir: str = None


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def commit_message(step):
    items = step["items"]
    if len(items) == 1:
        i = items[0]
        subject = f"chore(deps): bump {i['name']} from {i['current']} to {i['target']}"
    elif len({i["target"] for i in items}) == 1:
        subject = f"chore(deps): bump {', '.join(i['name'] for i in items)} to {items[0]['target']}"
    else:
        subject = "chore(deps): bump " + ", ".join(f"{i['name']} to {i['target']}" for i in items)
    body = [f"- {i['name']}: {i['current']} -> {i['target']} ({i['level']})" for i in items]
    if step.get("security"):
        body.append(f"Security: addresses an audit finding ({step['security']}).")
    return subject + "\n\n" + "\n".join(body) + "\n\nApplied by dependency-upgrader."


def validate_plan(plan):
    if not isinstance(plan, dict) or plan.get("version") != 1 or not isinstance(plan.get("steps"), list):
        raise common.DuError("not a dependency-upgrader plan (expected version 1 with a steps list)")
    for s in plan["steps"]:
        if s.get("ecosystem") not in detect.MANAGED_PATTERNS or not s.get("items"):
            raise common.DuError(f"plan step {s.get('id')} is malformed")
        for it in s["items"]:
            common.check_name(it.get("name"))
            common.check_version(it.get("target"))
            common.check_version(str(it.get("current")))
            if it.get("project"):
                common.check_name(it["project"])


def _eco_map(plan, opts):
    out = {}
    for e in plan["ecosystems"]:
        e = dict(e)
        if opts.test_cmd:
            e["test"] = opts.test_cmd
        if opts.build_cmd:
            e["build"] = opts.build_cmd
        if opts.no_tests:
            e["test"] = None
        if opts.no_build:
            e["build"] = None
        out[e["ecosystem"]] = e
    return out


class Session:
    def __init__(self, root, plan, opts, log):
        self.root = Path(root)
        self.plan, self.opts, self.log = plan, opts, log
        self.eco = _eco_map(plan, opts)
        self.python = opts.python or detect.default_python(self.root)
        self.top, self.prefix = (None, "")
        self.state = None
        self.results = {"version": RESULTS_VERSION, "project": self.root.resolve().name, "started": now(),
                        "finished": None, "branch": None, "base_commit": None, "dry_run": opts.dry_run,
                        "baseline": [], "steps": [], "skipped": plan.get("skipped", []),
                        "warnings": list(plan.get("warnings", []))}

    # -- git helpers --
    def git(self, *args):
        return common.git(self.top, *args)

    def changes(self):
        r = self.git("status", "--porcelain=v1", "-z", "--untracked-files=all")
        return common.parse_status(r.out) if r.ok else []

    def in_project(self, path):
        return path.startswith(self.prefix)

    def split_changes(self, ecosystem):
        managed, other = [], []
        for code, path in self.changes():
            (managed if self.in_project(path) and detect.is_managed(ecosystem, path) else other).append((code, path))
        return managed, other

    def rollback(self, ecosystem):
        managed, _ = self.split_changes(ecosystem)
        for code, path in managed:
            if code == "??":
                try:
                    (self.top / path).unlink()
                except OSError:
                    pass
        tracked = [p for c, p in managed if c != "??"]
        if tracked:
            self.git("restore", "--source=HEAD", "--staged", "--worktree", "--", *tracked)
        left, _ = self.split_changes(ecosystem)
        return [p for _, p in left]

    def save(self):
        if self.state:
            self.state.mkdir(parents=True, exist_ok=True)
            (self.state / "results.json").write_text(json.dumps(self.results, indent=2), encoding="utf-8")

    # -- commands --
    def run(self, cmd):
        return common.run_command(cmd, self.root, self.opts.timeout)

    def checks(self, info):
        """Run test then build. Returns (phase, Result) of the first failure, or None."""
        for phase in ("test", "build"):
            cmd = info.get(phase)
            if cmd:
                r = self.run(cmd)
                if not r.ok:
                    return phase, r, cmd
        return None


def require_clean(s):
    r = s.git("status", "--porcelain=v1", "-z", "--untracked-files=" + ("no" if s.opts.allow_untracked else "all"))
    if not r.ok:
        raise common.DuError(f"git status failed: {common.tail(r.text, 300)}")
    entries = common.parse_status(r.out)
    if entries:
        shown = ", ".join(p for _, p in entries[:5]) + (" ..." if len(entries) > 5 else "")
        raise common.DuError("worktree is not clean (commit or stash first): " + shown)


def make_branch(s):
    base = s.opts.branch or "deps/upgrade-" + datetime.now().strftime("%Y%m%d")
    if not re.match(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$", base):
        raise common.DuError(f"unsafe branch name: {base!r}")
    name, n = base, 1
    while s.git("rev-parse", "--verify", "--quiet", f"refs/heads/{name}").ok:
        n += 1
        name = f"{base}-{n}"
        if s.opts.branch and n == 2:
            raise common.DuError(f"branch {base} already exists; pick another with --branch")
    r = s.git("switch", "-c", name)
    if not r.ok:
        raise common.DuError(f"could not create branch {name}: {common.tail(r.text, 300)}")
    return name


def dry_run(root, plan, opts, log):
    s = Session(root, plan, opts, log)
    for step in plan["steps"]:
        info = s.eco[step["ecosystem"]]
        try:
            cmds = upgrade.upgrade_commands(info, step, s.root, s.python)
        except common.DuError as e:
            cmds, err = [], str(e)
        else:
            err = None
        log(f"[dry-run] step {step['id']}: " + ", ".join(f"{i['name']} {i['current']} -> {i['target']}" for i in step["items"]))
        if step["ecosystem"] == "pip" and info["manager"] == "pip":
            log("    edit pinned versions in requirements/pyproject, then:")
        for c in cmds:
            log("    " + common.fmt_cmd(c))
        for phase in ("test", "build"):
            if info.get(phase):
                log(f"    {phase}: {common.fmt_cmd(info[phase])}")
        s.results["steps"].append({"id": step["id"], "ecosystem": step["ecosystem"], "status": "dry-run",
                                   "packages": _packages(step), "commands": [common.fmt_cmd(c) for c in cmds],
                                   "reason": err})
    s.results["finished"] = now()
    return s.results


def _packages(step):
    return [{k: i.get(k) for k in ("name", "current", "target", "level", "effective", "security", "project")}
            for i in step["items"]]


def apply_plan(root, plan, opts, log=print):
    validate_plan(plan)
    s = Session(root, plan, opts, log)
    for e in plan["ecosystems"]:
        if any(st["ecosystem"] == e["ecosystem"] for st in plan["steps"]) and not s.eco[e["ecosystem"]].get("test") \
                and not opts.no_tests:
            raise common.DuError(f"no test command known for {e['ecosystem']}; pass --test-cmd or --no-tests "
                                 "(upgrading without tests is not recommended)")
    if opts.dry_run:
        return dry_run(root, plan, opts, log)
    top = common.git_top(root)
    if not top:
        raise common.DuError("not a git repository; apply needs git to commit and roll back (use --dry-run to preview)")
    s.top, s.prefix = top
    require_clean(s)
    s.state = Path(opts.state_dir) if opts.state_dir else Path(s.git("rev-parse", "--absolute-git-dir").out.strip()) / "dependency-upgrader"
    if not plan["steps"]:
        log("Nothing to apply.")
        s.results["finished"] = now()
        s.save()
        return s.results
    if not opts.skip_baseline and not baseline(s):
        s.results["finished"] = now()
        s.save()
        return s.results
    s.results["branch"] = make_branch(s)
    s.results["base_commit"] = s.git("rev-parse", "--short", "HEAD").out.strip()
    log(f"Branch {s.results['branch']} at {s.results['base_commit']}")
    for step in plan["steps"]:
        rec = run_step(s, step)
        s.results["steps"].append(rec)
        s.save()
        log(f"  step {step['id']}: {rec['status']}" + (f" ({rec['phase']}: {rec['reason']})" if rec["status"] != "upgraded" else
                                                        f" {rec['commit']}"))
        if rec["status"] == "failed" and opts.stop_on_failure:
            break
    s.results["finished"] = now()
    s.save()
    return s.results


def baseline(s):
    """Run tests/build once before touching anything; a red baseline makes every step look failed."""
    seen = set()
    for e in s.eco.values():
        if not any(st["ecosystem"] == e["ecosystem"] for st in s.plan["steps"]):
            continue
        for phase in ("test", "build"):
            cmd = e.get(phase)
            if not cmd or tuple(cmd) in seen:
                continue
            seen.add(tuple(cmd))
            r = s.run(cmd)
            s.results["baseline"].append({"phase": phase, "cmd": common.fmt_cmd(cmd), "ok": r.ok,
                                          "output_tail": "" if r.ok else common.tail(r.text)})
            if not r.ok:
                s.log(f"Baseline {phase} fails before any upgrade ({common.fmt_cmd(cmd)}); nothing changed. "
                      "Fix it or pass --skip-baseline.")
                s.results["baseline_failed"] = True
                return False
    return True


def run_step(s, step):
    eco = step["ecosystem"]
    info = dict(s.eco[eco])
    rec = {"id": step["id"], "ecosystem": eco, "packages": _packages(step), "status": "upgraded", "phase": None,
           "reason": None, "commit": None, "log": None, "output_tail": "", "unrelated_changes": [], "links": []}
    _, before_other = s.split_changes(eco)
    before_other = {p for _, p in before_other}

    def fail(phase, reason, text="", cmd=None):
        left = s.rollback(eco)
        rec.update(status="failed", phase=phase, reason=reason, output_tail=common.tail(text))
        rec["log"] = _write_log(s, step, phase, cmd, text)
        if left:
            rec["reason"] += f"; ROLLBACK INCOMPLETE, still modified: {', '.join(left)}"
        if s.opts.reinstall_on_rollback:
            for c in upgrade.restore_commands(info, s.root, s.python):
                s.run(c)
        return rec

    try:
        if eco == "pip" and info["manager"] == "pip":
            upgrade.edit_pip_files(s.root, step["items"], info)
        cmds = upgrade.upgrade_commands(info, step, s.root, s.python)
    except common.DuError as e:
        return fail("upgrade", str(e))
    for c in cmds:
        r = s.run(c)
        if not r.ok:
            return fail("upgrade", f"{common.fmt_cmd(c)} exited {r.rc}", r.text, c)
    managed, _ = s.split_changes(eco)
    if not managed:
        rec.update(status="skipped", phase="upgrade", reason="upgrade changed no manifest or lockfile")
        return rec
    bad = s.checks(info)
    if bad:
        phase, r, cmd = bad
        return fail(phase, f"{common.fmt_cmd(cmd)} exited {r.rc}", r.text, cmd)
    managed, other = s.split_changes(eco)
    rec["unrelated_changes"] = sorted({p for _, p in other} - before_other)
    paths = [p for _, p in managed]
    add = s.git("add", "--", *paths)
    if not add.ok:
        return fail("commit", "git add failed", add.text)
    commit = s.git("commit", "-m", commit_message(step))
    if not commit.ok:
        return fail("commit", "git commit failed (hook or identity?)", commit.text)
    rec["commit"] = s.git("rev-parse", "--short", "HEAD").out.strip()
    return rec


def _write_log(s, step, phase, cmd, text):
    if not s.state:
        return None
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", step["items"][0]["name"])[:40]
    rel = f"logs/step-{step['id']:02d}-{name}-{phase}.log"
    path = s.state / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"# {common.fmt_cmd(cmd) if cmd else phase}\n{text}\n", encoding="utf-8")
    return rel
