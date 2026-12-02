#!/usr/bin/env python3
"""flaky-test-hunter: run a suite repeatedly, classify every test, bisect
order dependence. Python 3.8+, stdlib only.

  flaky.py run    [options] [-- runner args]    hunt for flaky tests
  flaky.py bisect [options] [-- runner args]    find the test that pollutes a victim
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import fh_bisect  # noqa: E402
import fh_classify  # noqa: E402
import fh_report  # noqa: E402
import fh_runners  # noqa: E402
from fh_classify import ALWAYS_FAIL, FLAKY, ORDER_DEPENDENT  # noqa: E402

EXIT_CLEAN, EXIT_FLAKY, EXIT_USAGE, EXIT_BROKEN, EXIT_RUNNER = 0, 1, 2, 3, 4
DEFAULT_RUNS = 10
DEFAULT_TIMEOUT = 900.0
DEFAULT_ISOLATION_RUNS = 3
DEFAULT_MAX_ISOLATE = 25
DEFAULT_MAX_PROBES = 60
SEED_LIMIT = 2 ** 31


def split_argv(argv):
    """Everything after the first bare `--` belongs to the test runner."""
    if "--" in argv:
        cut = argv.index("--")
        return argv[:cut], argv[cut + 1:]
    return list(argv), []


def add_runner_options(parser):
    parser.add_argument("--runner", choices=("pytest", "generic"), default="pytest")
    parser.add_argument("--cwd", default=".", help="directory to run the tests from")
    parser.add_argument("--python", default=sys.executable, help="python used for pytest")
    parser.add_argument("--engine", choices=("auto", "builtin", "randomly", "random-order"),
                        default="auto", help="how shuffled pytest runs are ordered")
    parser.add_argument("--cmd", help="generic: command that writes JUnit XML ({junit}, {seed})")
    parser.add_argument("--single-cmd", help="generic: command for one test ({test} {name} {classname} {junit})")
    parser.add_argument("--junit-file", help="generic: fixed path or glob the command writes to")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="seconds per run")
    parser.add_argument("--seed", type=int, help="base seed (default: random, recorded)")


def build_parser():
    parser = argparse.ArgumentParser(
        prog="flaky.py", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Pass runner arguments after `--`, e.g.  flaky.py run --runs 20 -- tests/ -k api")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run the suite N times and classify every test")
    add_runner_options(run)
    run.add_argument("--runs", type=int, default=DEFAULT_RUNS, help="number of full runs (run budget)")
    run.add_argument("--mode", choices=("same", "shuffle", "mixed"), default="same",
                     help="same order, shuffled, or alternate (mixed)")
    run.add_argument("--until-fail", action="store_true", help="stop after the first run with a failure")
    run.add_argument("--max-time", type=float, help="stop starting new runs after this many seconds")
    run.add_argument("--isolate", choices=("failing", "all", "none"), default="failing",
                     help="which tests to rerun alone")
    run.add_argument("--isolation-runs", type=int, default=DEFAULT_ISOLATION_RUNS)
    run.add_argument("--max-isolate", type=int, default=DEFAULT_MAX_ISOLATE)
    run.add_argument("--json", action="store_true", help="print the report as JSON")
    run.add_argument("--all", action="store_true", help="also list always-pass tests")
    run.add_argument("--output", help="also write the rendered report to this file")
    run.add_argument("--keep-junit", help="copy each run's JUnit XML into this directory")
    run.add_argument("--quiet", action="store_true", help="no per-run progress on stderr")

    bis = sub.add_parser("bisect", help="find the test(s) that make a target fail (ddmin)")
    add_runner_options(bis)
    bis.add_argument("--target", required=True, help="test id (or a unique substring)")
    bis.add_argument("--order-file", help="file with one test id per line: the failing order")
    bis.add_argument("--find", choices=("polluter", "setup"), default="polluter",
                     help="polluter: tests that make the target fail; setup: tests it needs to pass")
    bis.add_argument("--repeat", type=int, default=1, help="runs per probe (any hit counts)")
    bis.add_argument("--max-probes", type=int, default=DEFAULT_MAX_PROBES)
    bis.add_argument("--json", action="store_true")
    bis.add_argument("--quiet", action="store_true")
    return parser


def make_runner(args, runner_args, parser):
    cwd = os.path.abspath(args.cwd)
    if not os.path.isdir(cwd):
        parser.error(f"--cwd is not a directory: {cwd}")
    if args.runner == "pytest":
        return fh_runners.PytestRunner(args.python, runner_args, cwd, args.engine)
    if not args.cmd:
        parser.error("--runner generic needs --cmd")
    if "{junit}" not in args.cmd and not args.junit_file:
        parser.error("--cmd must contain {junit} (or pass --junit-file)")
    if runner_args:
        parser.error("the generic runner takes no `--` arguments; put them inside --cmd")
    return fh_runners.GenericRunner(args.cmd, args.single_cmd, args.junit_file, cwd)


def log(args, text):
    if not args.quiet:
        print(text, file=sys.stderr, flush=True)


def script_cmd(*parts):
    return " ".join(["python", fh_runners.quote(str(Path(__file__).resolve()))]
                    + [fh_runners.quote(p) for p in parts])


def run_mode_for(mode, index):
    if mode == "same":
        return "same"
    if mode == "shuffle":
        return "shuffled"
    return "same" if index % 2 == 0 else "shuffled"


# -- run -------------------------------------------------------------------
def cmd_run(args, runner_args, parser):
    runner = make_runner(args, runner_args, parser)
    if args.runs < 1:
        parser.error("--runs must be at least 1")
    if args.mode != "same" and args.runner == "generic" and not runner.supports_shuffle:
        parser.error("generic shuffling needs {seed} in --cmd; use --mode same")
    base_seed = args.seed if args.seed is not None else random.SystemRandom().randrange(1, SEED_LIMIT)
    workdir = tempfile.mkdtemp(prefix="fh-")
    started = time.monotonic()
    try:
        try:
            runner.prepare()
        except fh_runners.RunnerError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_RUNNER
        full_runs, stopped = hunt(args, runner, workdir, base_seed, started)
        if stopped == "runner error":
            report_runner_error(full_runs)
            return EXIT_RUNNER
        alone_runs, notes = isolate(args, runner, full_runs, workdir)
        stats = fh_classify.build_stats(full_runs, alone_runs)
        meta = {"runner": runner.name, "mode": args.mode, "base_seed": base_seed,
                "engine": getattr(runner, "_engine_resolved", None) or args.engine,
                "stopped": stopped, "elapsed": time.monotonic() - started,
                "args": runner_args}
        report = fh_report.build_report(
            meta, full_runs, alone_runs, stats,
            alone_cmd_fn=lambda tid: alone_display(runner, tid),
            bisect_cmd_fn=lambda tid, seed: bisect_display(args, runner_args, tid, seed),
            notes=notes)
        text = (fh_report.render_json(report) if args.json
                else fh_report.render_text(report, args.all))
        sys.stdout.write(text)
        if args.output:
            Path(args.output).write_text(text, encoding="utf-8")
        if args.keep_junit:
            keep_junit(args.keep_junit, workdir)
        return exit_code(report)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def hunt(args, runner, workdir, base_seed, started):
    runs = []
    stopped = "run budget reached"
    for index in range(args.runs):
        if index > 0 and args.max_time is not None and time.monotonic() - started >= args.max_time:
            stopped = "time budget reached"
            break
        mode = run_mode_for(args.mode, index)
        seed = base_seed + index if mode == "shuffled" else None
        junit = os.path.join(workdir, f"junit-{index}.xml")
        try:
            inv = runner.build_all(junit, mode == "shuffled", seed)
        except fh_runners.RunnerError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return runs, "runner error"
        run = fh_runners.execute(runner, inv, runner.cwd, args.timeout, workdir,
                                 index, mode, seed)
        runs.append(run)
        failed = sum(1 for r in run.results.values() if r.status == "fail")
        log(args, f"run {index + 1}/{args.runs} {mode}"
                  + (f" seed={seed}" if seed is not None else "")
                  + (f": {run.error[:100]}" if run.error else f": {failed} failing"))
        if args.until_fail and (failed or run.error):
            stopped = "first failure (--until-fail)"
            break
    if runs and all(r.error for r in runs):
        return runs, "runner error"
    return runs, stopped


def report_runner_error(runs):
    for run in runs[:1]:
        print(f"error: runner produced no usable results: {run.error}", file=sys.stderr)


def isolate(args, runner, full_runs, workdir):
    notes = []
    if args.isolate == "none":
        return [], notes
    seen: dict = {}
    for run in full_runs:
        for tid, res in run.results.items():
            seen.setdefault(tid, res)
    failing = {tid for run in full_runs for tid, r in run.results.items() if r.status == "fail"}
    targets = [t for t in seen if args.isolate == "all" or t in failing]
    if not targets:
        return [], notes
    if len(targets) > args.max_isolate:
        notes.append(f"isolation limited to the first {args.max_isolate} of {len(targets)} tests (--max-isolate)")
        targets = targets[: args.max_isolate]
    probe = runner.build_single(os.path.join(workdir, "probe.xml"), seen[targets[0]])
    if probe is None:
        notes.append("isolation skipped: the generic runner needs --single-cmd to rerun one test")
        return [], notes
    alone = []
    counter = 0
    for tid in targets:
        for _ in range(args.isolation_runs):
            junit = os.path.join(workdir, f"alone-{counter}.xml")
            inv = runner.build_single(junit, seen[tid])
            alone.append(fh_runners.execute(runner, inv, runner.cwd, args.timeout, workdir,
                                            counter, "isolated", target=tid))
            counter += 1
        log(args, f"isolated {tid}")
    return alone, notes


def alone_display(runner, test_id):
    try:
        res = type("R", (), {"id": test_id, "name": test_id, "classname": ""})()
        inv = runner.build_single("junit.xml", res)
    except fh_runners.RunnerError:
        return None
    return inv.display if inv else None


def bisect_display(args, runner_args, test_id, seed):
    parts = ["bisect", "--target", test_id]
    if seed is not None:
        parts += ["--seed", str(seed), "--engine", "builtin"]
    if args.cwd != ".":
        parts += ["--cwd", args.cwd]
    text = script_cmd(*parts)
    if runner_args:
        text += " -- " + " ".join(fh_runners.quote(a) for a in runner_args)
    return text


def keep_junit(dest, workdir):
    """Copy every JUnit XML the runs wrote (workdir is deleted afterwards)."""
    os.makedirs(dest, exist_ok=True)
    for name in sorted(os.listdir(workdir)):
        if name.endswith(".xml"):
            shutil.copy(os.path.join(workdir, name), os.path.join(dest, name))


def exit_code(report):
    summary = report["summary"]
    if summary[FLAKY] or summary[ORDER_DEPENDENT]:
        return EXIT_FLAKY
    if summary[ALWAYS_FAIL]:
        return EXIT_BROKEN
    return EXIT_CLEAN


# -- bisect ----------------------------------------------------------------
def resolve_target(ids, wanted):
    if wanted in ids:
        return wanted
    matches = [i for i in ids if wanted in i]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise fh_runners.RunnerError(f"target {wanted!r} matches no collected test")
    raise fh_runners.RunnerError(f"target {wanted!r} is ambiguous: " + ", ".join(matches[:5]))


def cmd_bisect(args, runner_args, parser):
    if args.runner != "pytest":
        parser.error("bisect needs explicit test ordering, which only the pytest runner supports")
    runner = make_runner(args, runner_args, parser)
    workdir = tempfile.mkdtemp(prefix="fh-")
    counter = [0]
    try:
        try:
            ids = runner.prepare()
            target = resolve_target(ids, args.target)
            order = pick_order(args, ids)
        except (fh_runners.RunnerError, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_RUNNER
        if target not in order:
            print("error: target is not in the chosen order", file=sys.stderr)
            return EXIT_RUNNER
        predecessors = order[: order.index(target)]

        def probe(subset):
            """True when the target shows the behaviour we are hunting."""
            for _ in range(max(1, args.repeat)):
                counter[0] += 1
                junit = os.path.join(workdir, f"probe-{counter[0]}.xml")
                inv = runner.build_ordered(junit, list(subset) + [target])
                run = fh_runners.execute(runner, inv, runner.cwd, args.timeout, workdir,
                                         counter[0], "probe")
                res = run.results.get(target)
                if res is None:
                    raise fh_runners.RunnerError(
                        f"probe produced no result for the target: {run.error or 'not reported'}")
                hit = res.status == "fail" if args.find == "polluter" else res.status == "pass"
                if hit:
                    return True
            return False

        try:
            result = bisect_flow(args, target, predecessors, probe)
        except fh_runners.RunnerError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_RUNNER
        out = json.dumps(result, indent=2) + "\n" if args.json else render_bisect(result)
        sys.stdout.write(out)
        return EXIT_FLAKY if result["status"] == "found" else EXIT_CLEAN
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def pick_order(args, ids):
    if args.order_file:
        lines = Path(args.order_file).read_text(encoding="utf-8").splitlines()
        return [line.strip() for line in lines if line.strip()]
    if args.seed is not None:
        return fh_runners.shuffled(ids, args.seed)
    return list(ids)


def bisect_flow(args, target, predecessors, probe):
    want = "fails" if args.find == "polluter" else "passes"
    result = {"target": target, "find": args.find, "predecessors": len(predecessors),
              "seed": args.seed, "minimal": [], "probes": 0, "complete": True}
    alone_hit = probe([])
    result["probes"] += 1
    if alone_hit:
        result["status"] = "not-order-dependent"
        result["message"] = f"the target already {want} when run alone, so no other test is involved"
        return result
    full_hit = probe(predecessors)
    result["probes"] += 1
    if not full_hit:
        result["status"] = "not-reproduced"
        result["message"] = (f"the target does not behave that way after all {len(predecessors)} "
                             "preceding tests in this order; try --seed, --order-file or --repeat")
        return result
    found = fh_bisect.ddmin(predecessors, probe, args.max_probes)
    result.update(status="found", minimal=found.minimal, complete=found.complete,
                  probes=result["probes"] + found.probes)
    result["repro_command"] = " ".join(
        fh_runners.quote(p) for p in
        ["python", "-m", "pytest", "-p", "no:randomly", *found.minimal, target])
    return result


def render_bisect(r):
    lines = [f"bisect target: {r['target']}  ({r['find']} search, {r['predecessors']} preceding tests)"]
    if r["status"] != "found":
        lines.append(f"{r['status']}: {r['message']}")
    else:
        word = "pollutes the target" if r["find"] == "polluter" else "is needed by the target"
        lines.append(f"{len(r['minimal'])} test(s) {word} (1-minimal, {r['probes']} probes"
                     + ("" if r["complete"] else ", PROBE BUDGET HIT - set may not be minimal") + "):")
        lines += [f"  {t}" for t in r["minimal"]]
        lines.append(f"reproduce: {r['repro_command']}")
    return "\n".join(lines) + "\n"


def main(argv=None):
    own, runner_args = split_argv(sys.argv[1:] if argv is None else list(argv))
    parser = build_parser()
    args = parser.parse_args(own)
    if args.command == "run":
        return cmd_run(args, runner_args, parser)
    return cmd_bisect(args, runner_args, parser)


if __name__ == "__main__":
    sys.exit(main())
