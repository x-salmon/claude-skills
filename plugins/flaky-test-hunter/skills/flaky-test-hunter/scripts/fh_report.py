"""Build the report dict (the JSON shape) and render it as text."""
from __future__ import annotations

import json
import re

import fh_causes
from fh_classify import (ALWAYS_FAIL, ALWAYS_PASS, FLAKY, ORDER_DEPENDENT, SKIPPED,
                         VERDICTS, classify)

VERSION = "1.0.0"
MESSAGE_LIMIT = 300

_NORMALIZERS = [
    (re.compile(r"0x[0-9a-fA-F]+"), "0xN"),
    (re.compile(r"\d+"), "N"),
    (re.compile(r"\s+"), " "),
]


def normalize(message: str) -> str:
    """Collapse numbers and addresses so repeats of one error group together."""
    text = message.strip()
    for pattern, repl in _NORMALIZERS:
        text = pattern.sub(repl, text)
    return text


def clip(message: str, limit: int = MESSAGE_LIMIT, max_lines: int = 3) -> str:
    text = "\n".join(message.strip().splitlines()[:max_lines])
    return text if len(text) <= limit else text[: limit - 3] + "..."


ORDER_LIMIT = 500


def _runs_summary(runs, with_order=False):
    out = []
    for run in runs:
        statuses = [r.status for r in run.results.values()]
        extra = {"order": run.order} if with_order and len(run.order) <= ORDER_LIMIT else {}
        out.append({**extra, 
            "index": run.index, "mode": run.mode, "seed": run.seed,
            "command": run.command, "duration": round(run.duration, 3),
            "returncode": run.returncode, "passed": statuses.count("pass"),
            "failed": statuses.count("fail"), "skipped": statuses.count("skip"),
            "error": run.error,
        })
    return out


def build_report(meta, full_runs, alone_runs, stats, alone_cmd_fn=None,
                 bisect_cmd_fn=None, notes=None):
    run_by_index = {r.index: r for r in full_runs}
    groups: dict = {}
    tests = []
    for test_id, item in stats.items():
        verdict, confidence = classify(item)
        first = item.errors[0] if item.errors else None
        entry = {
            "id": test_id, "verdict": verdict, "confidence": confidence,
            "passes": item.passes, "fails": item.fails, "skips": item.skips,
            "pass_rate": None if item.pass_rate is None else round(item.pass_rate, 4),
            "by_order": {
                "same": {"pass": item.same_pass, "fail": item.same_fail},
                "shuffled": {"pass": item.shuf_pass, "fail": item.shuf_fail},
            },
            "alone": {"pass": item.alone_pass, "fail": item.alone_fail},
            "failing_runs": list(item.failing_runs),
            "failing_seeds": sorted({run_by_index[i].seed for i in item.failing_runs
                                     if i in run_by_index and run_by_index[i].seed is not None}),
            "error": clip(first[1] or first[2]) if first else None,
            "error_group": None, "causes": [], "repro": {},
        }
        if first:
            key = normalize(first[1] or first[2])
            group = groups.setdefault(key, {"message": entry["error"], "tests": []})
            group["tests"].append(test_id)
            entry["error_group"] = list(groups).index(key) + 1
        if verdict in (FLAKY, ORDER_DEPENDENT, ALWAYS_FAIL):
            texts = [e[2] for e in item.errors[:5]]
            entry["causes"] = fh_causes.diagnose(test_id, texts, verdict)
            entry["repro"] = _repro(test_id, entry, run_by_index, alone_runs,
                                    alone_cmd_fn, bisect_cmd_fn)
        tests.append(entry)
    rank = {FLAKY: 0, ORDER_DEPENDENT: 1, ALWAYS_FAIL: 2, SKIPPED: 3, ALWAYS_PASS: 4}
    tests.sort(key=lambda t: (rank[t["verdict"]], t["id"]))
    summary = {v: sum(1 for t in tests if t["verdict"] == v) for v in VERDICTS}
    summary["tests"] = len(tests)
    return {
        "tool": "flaky-test-hunter", "version": VERSION, **meta,
        "runs": _runs_summary(full_runs, with_order=True),
        "isolation_runs": _runs_summary(alone_runs),
        "summary": summary, "tests": tests,
        "error_groups": [
            {"group": i + 1, "message": g["message"], "count": len(g["tests"]), "tests": g["tests"]}
            for i, g in enumerate(groups.values())
        ],
        "notes": list(notes or []),
    }


def _repro(test_id, entry, run_by_index, alone_runs, alone_cmd_fn, bisect_cmd_fn):
    repro = {}
    first_index = entry["failing_runs"][0] if entry["failing_runs"] else None
    if first_index is not None and first_index in run_by_index:
        run = run_by_index[first_index]
        repro["failing_run_command"] = run.command
        repro["failing_run_seed"] = run.seed
    alone = next((r.command for r in alone_runs if r.target == test_id), None)
    if alone is None and alone_cmd_fn:
        alone = alone_cmd_fn(test_id)
    if alone:
        repro["alone_command"] = alone
    if entry["verdict"] == ORDER_DEPENDENT and bisect_cmd_fn:
        seed = repro.get("failing_run_seed")
        repro["bisect_command"] = bisect_cmd_fn(test_id, seed)
    return repro


# -- text ----------------------------------------------------------------
def _rate(entry):
    if entry["pass_rate"] is None:
        return "-"
    return f"{entry['pass_rate'] * 100:.0f}%"


def render_text(report, show_all=False) -> str:
    lines = []
    runs = report["runs"]
    shuffled = sum(1 for r in runs if r["mode"] == "shuffled")
    lines.append(
        f"flaky-test-hunter {report['version']}  runner={report['runner']}  "
        f"runs={len(runs)} ({len(runs) - shuffled} same-order, {shuffled} shuffled)  "
        f"elapsed={report['elapsed']:.1f}s  stopped: {report['stopped']}")
    if report.get("base_seed") is not None and shuffled:
        lines.append(f"base seed: {report['base_seed']}  (shuffled run seed = base seed + run index)")
    s = report["summary"]
    lines.append(
        f"{s['tests']} tests: {s[ALWAYS_PASS]} always-pass, {s[FLAKY]} flaky, "
        f"{s[ORDER_DEPENDENT]} order-dependent, {s[ALWAYS_FAIL]} always-fail, {s[SKIPPED]} skipped")
    for note in report["notes"]:
        lines.append(f"note: {note}")
    for run in report["runs"] + report["isolation_runs"]:
        if run["error"]:
            lines.append(f"run {run['index']} ({run['mode']}) problem: {clip(run['error'], 400)}")
    shown = [t for t in report["tests"] if show_all or t["verdict"] != ALWAYS_PASS]
    lines.append("")
    if not shown:
        lines.append("No flaky, order-dependent or failing tests found.")
    else:
        lines.append(f"{'VERDICT':<16} {'PASSED':<8} {'RATE':<5} {'ALONE':<7} TEST")
        for t in shown:
            ran = t["passes"] + t["fails"]
            alone_n = t["alone"]["pass"] + t["alone"]["fail"]
            alone = f"{t['alone']['pass']}/{alone_n}" if alone_n else "-"
            verdict = t["verdict"] + ("?" if t["confidence"] == "suspected" else "")
            lines.append(f"{verdict:<16} {t['passes']}/{ran:<6} {_rate(t):<5} {alone:<7} {t['id']}")
        lines.append("")
        lines.append("('?' = suspected: not confirmed by isolation reruns. ALONE = passes/reruns in isolation.)")
    if report["error_groups"]:
        lines += ["", "First error per test (deduplicated):"]
        for g in report["error_groups"]:
            if not show_all and not any(_verdict(report, tid) != ALWAYS_PASS for tid in g["tests"]):
                continue
            who = g["tests"][0] if g["count"] == 1 else f"{g['tests'][0]} and {g['count'] - 1} more"
            lines.append(f"  [{g['group']}] {who}")
            lines.append(f"      {g['message']}".replace("\n", "\n      "))
    diagnosed = [t for t in report["tests"] if t["causes"]]
    if diagnosed:
        lines += ["", "Likely causes:"]
        for t in diagnosed:
            lines.append(f"  {t['id']}")
            for cause in t["causes"]:
                hint = f" ({', '.join(cause['signals'])})" if cause["signals"] else ""
                lines.append(f"    - {cause['title']}{hint}: {cause['fix']}  [{cause['reference']}]")
    seeded = [r for r in report["runs"] if r["mode"] == "shuffled"]
    if seeded:
        lines += ["", "Seeds:"]
        for r in seeded:
            lines.append(f"  run {r['index']}: seed={r['seed']} failed={r['failed']} passed={r['passed']}")
    repros = [t for t in report["tests"] if t["repro"]]
    if repros:
        lines += ["", "Reproduce:"]
        for t in repros:
            lines.append(f"  {t['id']}")
            for label, key in (("failing run", "failing_run_command"),
                               ("alone", "alone_command"), ("bisect", "bisect_command")):
                if t["repro"].get(key):
                    lines.append(f"    {label}: {t['repro'][key]}")
    return "\n".join(lines) + "\n"


def _verdict(report, test_id):
    for t in report["tests"]:
        if t["id"] == test_id:
            return t["verdict"]
    return ALWAYS_PASS


def render_json(report) -> str:
    return json.dumps(report, indent=2, sort_keys=False) + "\n"
