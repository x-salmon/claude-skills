#!/usr/bin/env python3
"""depup.py: upgrade a project's dependencies one at a time, safely. Standard library only.

  depup.py detect  [project] [--json]
  depup.py plan    [project] [filters] [--audit-file F | --audit] [--out plan.json] [--json]
  depup.py notes   PKG FROM TO [--ecosystem E] [--project DIR] [--offline] [--changelog-file F] [--json]
  depup.py apply   [project] [filters] [--plan plan.json] [--dry-run] [--branch NAME]
                   [--test-cmd CMD] [--build-cmd CMD] [--no-tests] [--no-build] [--stop-on-failure] ...
  depup.py report  [project] [--results F] [--format md|json] [--out F] [--notes]

filters: --ecosystem E  --only PKGS  --exclude PKGS  --max-level patch|minor|major
         --include-prerelease  --literal-semver  --group A,B  --no-security-first  --python PATH

Exit codes: 0 ok, 1 a step or the baseline failed, 2 usage or precondition problem.
"""
import argparse
import json
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import du_apply  # noqa: E402
import du_common as common  # noqa: E402
import du_declared as declared  # noqa: E402
import du_detect as detect  # noqa: E402
import du_notes  # noqa: E402
import du_plan  # noqa: E402
import du_report  # noqa: E402

LEVELS = ["patch", "minor", "major"]
ECOSYSTEMS = ["npm", "pip", "cargo", "go", "dotnet"]


def add_filters(p):
    p.add_argument("--ecosystem", action="append", choices=ECOSYSTEMS, help="limit to an ecosystem (repeatable)")
    p.add_argument("--only", action="append", default=[], help="package names or globs, comma separated (repeatable)")
    p.add_argument("--exclude", action="append", default=[], help="package names or globs to skip")
    p.add_argument("--max-level", choices=LEVELS, default="major", help="highest bump to allow (default major)")
    p.add_argument("--include-prerelease", action="store_true")
    p.add_argument("--literal-semver", action="store_true",
                   help="do not treat 0.y.z minor bumps as breaking")
    p.add_argument("--include-indirect", action="store_true", help="go: include indirect modules")
    p.add_argument("--group", action="append", default=[], metavar="A,B,C",
                   help="extra lockstep group: packages that must move together (repeatable)")
    p.add_argument("--audit-file", help="npm audit / pip-audit / cargo audit JSON; vulnerable packages go first")
    p.add_argument("--audit", action="store_true", help="run the audit tool now (npm audit, pip-audit, cargo audit)")
    p.add_argument("--no-security-first", action="store_true")
    p.add_argument("--python", help="python used for pip (default: project .venv, else python)")


def plan_options(a):
    return du_plan.PlanOptions(
        ecosystems=a.ecosystem, only=du_plan.split_patterns(a.only), exclude=du_plan.split_patterns(a.exclude),
        max_level=a.max_level, include_prerelease=a.include_prerelease, literal_semver=a.literal_semver,
        include_indirect=a.include_indirect, audit_file=a.audit_file, run_audit=a.audit,
        security_first=not a.no_security_first, custom_groups=a.group, python=a.python)


def cmd_detect(a):
    found = detect.detect(a.project)
    if a.json:
        print(json.dumps(found, indent=2))
        return 0
    if not found:
        print("No supported project found.")
        return 0
    for f in found:
        print(f"{f['ecosystem']} ({f['manager']})")
        print(f"  files: {', '.join(f['files'])}")
        print(f"  test:  {common.fmt_cmd(f['test']) if f['test'] else '(none found)'}")
        print(f"  build: {common.fmt_cmd(f['build']) if f['build'] else '(none found)'}")
        for n in f["notes"]:
            print(f"  note:  {n}")
    return 0


def cmd_plan(a):
    plan = du_plan.build_plan(a.project, plan_options(a))
    if a.out:
        Path(a.out).write_text(json.dumps(plan, indent=2), encoding="utf-8")
    print(json.dumps(plan, indent=2) if a.json else du_plan.render_text(plan))
    return 0


def guess_ecosystem(root, pkg):
    found = detect.detect(root)
    if len(found) == 1:
        return found[0]["ecosystem"]
    for f in found:
        if f["ecosystem"] == "npm" and pkg in declared.npm_declared(root):
            return "npm"
        if f["ecosystem"] == "pip" and declared.norm_py(pkg) in declared.pip_declared(root, f["files"]):
            return "pip"
        if f["ecosystem"] == "cargo" and pkg in declared.cargo_declared(root):
            return "cargo"
    raise common.DuError("cannot tell the ecosystem of this package; pass --ecosystem")


def cmd_notes(a):
    eco = a.ecosystem or guess_ecosystem(a.project, a.pkg)
    res = du_notes.fetch_notes(eco, a.pkg, a.frm, a.to, a.project, a.offline, a.changelog_file)
    if a.json:
        print(json.dumps(res, indent=2))
        return 0
    print(f"{a.pkg} {a.frm} -> {a.to}   [{res['status']}]")
    if res["repo"]:
        print(f"repo: {res['repo']}")
    for s in res["sources"]:
        print("source: " + (s.get("url") or s.get("name") or s.get("tag") or s["type"]))
    if res["message"]:
        print(res["message"])
    if res["flagged"]:
        print("\nLines mentioning breaking / deprecated / removed / renamed:")
        for f in res["flagged"]:
            print(f"  - {f['line']}   ({f['source']})")
    elif res["status"] == "ok":
        print("\nNo lines mention breaking, deprecated, removed or renamed. Still skim the full notes for majors.")
    for link in res["links"]:
        print("link: " + link)
    return 0


def split_cmd(text):
    return shlex.split(text) if text else None


def cmd_apply(a):
    root = Path(a.project)
    if a.plan:
        if a.only or a.exclude or a.max_level != "major" or a.ecosystem or a.group:
            raise common.DuError("filters apply when the plan is made; remove them or drop --plan")
        try:
            plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise common.DuError(f"cannot read plan {a.plan}: {e}")
    else:
        plan = du_plan.build_plan(root, plan_options(a))
    opts = du_apply.ApplyOptions(
        dry_run=a.dry_run, branch=a.branch, test_cmd=split_cmd(a.test_cmd), build_cmd=split_cmd(a.build_cmd),
        no_tests=a.no_tests, no_build=a.no_build, skip_baseline=a.skip_baseline, stop_on_failure=a.stop_on_failure,
        allow_untracked=a.allow_untracked, reinstall_on_rollback=a.reinstall_on_rollback, timeout=a.timeout,
        python=a.python, state_dir=a.state_dir)
    results = du_apply.apply_plan(root, plan, opts)
    if a.json:
        print(json.dumps(results, indent=2))
    g = du_report.summarize(results)
    if not a.json:
        print(f"\n{len(g['upgraded'])} upgraded, {len(g['failed'])} failed (rolled back), "
              f"{len(g['skipped_in_apply'])} no-ops, {len(g['planned'])} planned (dry run)."
              + ("  Run `report` for details." if not results["dry_run"] else ""))
    return 1 if g["failed"] or results.get("baseline_failed") else 0


def results_path(a):
    if a.results:
        return Path(a.results)
    top = common.git_top(Path(a.project))
    if not top:
        raise common.DuError("not a git repository; pass --results")
    gd = common.git(top[0], "rev-parse", "--absolute-git-dir").out.strip()
    return Path(gd) / "dependency-upgrader" / "results.json"


def cmd_report(a):
    path = results_path(a)
    try:
        results = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise common.DuError(f"cannot read results {path.name}: {e}. Run `apply` first.")
    if a.notes:
        du_report.attach_notes(results, lambda eco, n, f, t: du_notes.fetch_notes(eco, n, f, t, a.project, a.offline))
    text = json.dumps({**results, "summary": {k: len(v) for k, v in du_report.summarize(results).items()}},
                      indent=2) if a.format == "json" else du_report.render_markdown(results)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
        print(f"wrote {a.out}")
    else:
        print(text)
    return 0


def build_parser():
    ap = argparse.ArgumentParser(prog="depup", description="Upgrade dependencies one at a time, safely.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("detect", help="find ecosystems and their test/build commands")
    p.add_argument("project", nargs="?", default=".")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_detect)

    p = sub.add_parser("plan", help="list outdated packages, classified and ordered safest-first")
    p.add_argument("project", nargs="?", default=".")
    add_filters(p)
    p.add_argument("--out", help="write the plan JSON here (feed it to apply --plan)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_plan)

    p = sub.add_parser("notes", help="fetch release notes and flag breaking changes (needs network, optional)")
    p.add_argument("pkg")
    p.add_argument("frm", metavar="from")
    p.add_argument("to")
    p.add_argument("--ecosystem", choices=ECOSYSTEMS)
    p.add_argument("--project", default=".")
    p.add_argument("--offline", action="store_true", help="skip the network; use only local files")
    p.add_argument("--changelog-file", help="read this CHANGELOG instead of fetching")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_notes)

    p = sub.add_parser("apply", help="upgrade each step, test, build, commit; roll back failures")
    p.add_argument("project", nargs="?", default=".")
    add_filters(p)
    p.add_argument("--plan", help="use a saved plan instead of computing one")
    p.add_argument("--dry-run", action="store_true", help="show what would run; change nothing")
    p.add_argument("--branch", help="branch to create (default deps/upgrade-YYYYMMDD)")
    p.add_argument("--test-cmd", help="override the test command for every step")
    p.add_argument("--build-cmd", help="override the build command for every step")
    p.add_argument("--no-tests", action="store_true", help="allow steps without a test command")
    p.add_argument("--no-build", action="store_true")
    p.add_argument("--skip-baseline", action="store_true", help="do not run tests/build before the first step")
    p.add_argument("--stop-on-failure", action="store_true", help="stop at the first failed step")
    p.add_argument("--allow-untracked", action="store_true", help="ignore untracked files in the clean check")
    p.add_argument("--reinstall-on-rollback", action="store_true",
                   help="after a rollback, reinstall from the restored lockfile (npm ci etc.)")
    p.add_argument("--timeout", type=int, default=900, help="seconds per command (default 900)")
    p.add_argument("--state-dir", help="where results and logs go (default .git/dependency-upgrader)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_apply)

    p = sub.add_parser("report", help="markdown or JSON summary of the last apply")
    p.add_argument("project", nargs="?", default=".")
    p.add_argument("--results", help="results.json (default .git/dependency-upgrader/results.json)")
    p.add_argument("--format", choices=["md", "json"], default="md")
    p.add_argument("--out")
    p.add_argument("--notes", action="store_true", help="also fetch release notes (network, optional)")
    p.add_argument("--offline", action="store_true")
    p.set_defaults(fn=cmd_report)
    return ap


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args)
    except common.DuError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
