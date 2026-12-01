"""Triage: dedupe repeated problems, say when each first happened, detect crashes, and sort every problem into
"likely cause", "unclear" or "probably harmless" with the reasoning stated.

The rules are heuristics over what the log shows, so each verdict carries its reason and the report says what the
log cannot prove."""
from gamelog.clock import iso
from gamelog.model import (
    KIND_CRASH, KIND_ERROR, KIND_EXCEPTION, KIND_MOD_FAILED, KIND_MOD_LOADED, KIND_MOD_MISSING_DEP, KIND_MOD_SUSPECT,
    KIND_MOD_VERSION, KIND_WARNING,
)
from gamelog.timeline import KIND_TEXT, md_name, md_text, normalize

NOISE_COUNT = 20          # a problem repeated this often while the game kept running is background noise
FINAL_LINES = 40          # "the end of the log" = this many lines before the crash or the last line
FINAL_MS = 30_000         # ... and, where lines are timed, this long before it
TRACE_SAMPLE = 8
MOD_FAILURES = (KIND_MOD_FAILED, KIND_MOD_MISSING_DEP, KIND_MOD_VERSION)
PROBLEM_KINDS = (KIND_ERROR, KIND_EXCEPTION, KIND_WARNING, KIND_CRASH, KIND_MOD_SUSPECT) + MOD_FAILURES

LIKELY, UNCLEAR, HARMLESS = "likely_cause", "unclear", "probably_harmless"
VERDICT_TEXT = {
    "crash": "A crash is recorded in this log.",
    "possible_crash": "The log ends right after an error with no shutdown line. That fits a crash, but a game "
                      "that was simply closed or killed looks the same.",
    "none_detected": "No crash marker, and the log does not end on an error.",
}
# Logs that by design never record the game ending: an error at the end of one says nothing about a crash.
CANNOT_SHOW_CRASH = {"bethesda": "Papyrus logs are script logs only and cannot show a crash or a normal exit, so "
                                 "a crash cannot be ruled in or out from this file (look for a crash log from "
                                 "the script extender or the game instead)."}


def _family(kind: str) -> str:
    return "error" if kind in (KIND_ERROR, KIND_EXCEPTION) else kind


def _signature(e: dict) -> tuple:
    trace = (e.get("detail") or {}).get("trace") or []
    return _family(e["kind"]), normalize(e["message"])[:200], e["mod"]


def _run_verdict(run: dict, evs: list) -> dict:
    """crash / possible_crash / none_detected for one log, plus where the end of the log is."""
    problems = [e for e in evs if e["kind"] in PROBLEM_KINDS and not e["benign"]]
    crash = [e for e in problems if e["kind"] in (KIND_CRASH, KIND_MOD_SUSPECT)]
    last_line = run.get("lines", 0)
    verdict, anchor = "none_detected", None
    if crash:
        verdict, anchor = "crash", crash[-1]
    elif run.get("profile") in CANNOT_SHOW_CRASH:
        pass
    elif problems and not run.get("shutdown_seen"):
        tail = problems[-1]
        if tail["kind"] in (KIND_ERROR, KIND_EXCEPTION) and last_line - tail["line"] <= FINAL_LINES:
            verdict, anchor = "possible_crash", tail
    end_line = anchor["line"] if anchor else last_line
    text = VERDICT_TEXT[verdict]
    if verdict == "none_detected" and run["profile"] in CANNOT_SHOW_CRASH:
        text = CANNOT_SHOW_CRASH[run["profile"]]
    return {"source": run["source"], "profile": run["profile"], "verdict": verdict, "text": text,
            "at": anchor["ts"] if anchor else None, "at_line": anchor["line"] if anchor else None,
            "end_line": max(end_line, 1), "dropped": run.get("dropped") or {}, "end_ms": anchor["epoch_ms"] if anchor and anchor["epoch_ms"] else run.get("end_ms")}


def _in_final_stretch(e: dict, v: dict) -> bool:
    if e["line"] < v["end_line"] - FINAL_LINES or e["line"] > v["end_line"] + FINAL_LINES * 4:
        return False
    if e["epoch_ms"] is not None and v["end_ms"] is not None and e["ts_quality"] != "inherited":
        return e["epoch_ms"] >= v["end_ms"] - FINAL_MS
    return True


def _span_text(g: dict) -> str:
    if g["first_ts"] and g["last_ts"] and g["first_ts"] != g["last_ts"]:
        return "%s to %s" % (g["first_ts"][11:19], g["last_ts"][11:19])
    return "at line %d" % g["first_line"]


def _classify(g: dict, crashed: bool) -> None:
    kind, n, mod = g["kind"], g["count"], g["mod"]
    who = " (%s)" % mod if mod else ""
    if g["benign_note"]:
        g.update(verdict=HARMLESS, rank=90, reason="Known harmless: %s." % g["benign_note"])
    elif kind == KIND_CRASH:
        g.update(verdict=LIKELY, rank=0, reason="The game or engine reported a crash here.")
    elif kind == KIND_MOD_SUSPECT:
        g.update(verdict=LIKELY, rank=1, reason="The game's own crash report lists this mod as a suspect%s." % who)
    elif kind in MOD_FAILURES:
        g.update(verdict=LIKELY, rank=3, reason=(
            "%s. That explains why this mod's features are missing%s; it only explains a crash if the game or "
            "another mod needs it." % (KIND_TEXT[kind].capitalize(), who)))
    elif g["final"] and crashed and kind in ("error", KIND_WARNING):
        if kind == "error":
            extra = " and the stack trace runs through mod %s" % mod if mod else ""
            g.update(verdict=LIKELY, rank=2 if mod else 4,
                     reason="Occurs in the last moments before the crash or the end of the log%s." % extra)
        else:
            g.update(verdict=UNCLEAR, rank=40, reason="A warning right before the end of the log; worth a look, "
                                                      "but warnings rarely end a game on their own.")
    elif n >= NOISE_COUNT:
        g.update(verdict=HARMLESS, rank=80, reason=(
            "Repeated %d times (%s) and the game kept running afterwards, which is what background noise "
            "looks like. If it floods the log it can still cost performance." % (n, _span_text(g))))
    elif kind == KIND_WARNING:
        g.update(verdict=HARMLESS, rank=70, reason="A warning seen %d time(s); the game kept running past it." % n)
    else:
        g.update(verdict=UNCLEAR, rank=30, reason=(
            "An error that did not end the session%s. It may have broken one feature%s." % (
                who, "; nothing in the log ties it to the crash" if crashed else "")))


def _group(events: list, verdicts: dict) -> list:
    groups = {}
    for e in events:
        if e["kind"] not in PROBLEM_KINDS:
            continue
        key = _signature(e)
        g = groups.get(key)
        d = e.get("detail") or {}
        if g is None:
            g = groups[key] = {
                "kind": _family(e["kind"]), "level": e["level"], "message": e["message"], "mod": e["mod"],
                "mod_reason": d.get("mod_reason", ""), "count": 0, "first_ts": e["ts"], "last_ts": e["ts"],
                "first_line": e["line"], "last_line": e["line"], "sources": [], "sessions": [],
                "trace": (d.get("trace") or [])[:TRACE_SAMPLE], "benign_note": d.get("note", "") if e["benign"] else "",
                "final": False, "call_sites": [], "first_epoch": e["epoch_ms"] if e["epoch_ms"] is not None else 0,
                "last_epoch": e["epoch_ms"] if e["epoch_ms"] is not None else 0}
        g["count"] += 1
        site = ((d.get("trace") or [""])[0] or "")[:160]
        if site and site not in g["call_sites"] and len(g["call_sites"]) < 50:
            g["call_sites"].append(site)
        g["last_ts"], g["last_line"] = e["ts"] or g["last_ts"], e["line"]
        if e["epoch_ms"] is not None:
            g["last_epoch"] = e["epoch_ms"]
        if e["source"] not in g["sources"]:
            g["sources"].append(e["source"])
        if e["session"] not in g["sessions"]:
            g["sessions"].append(e["session"])
        v = verdicts[e["source"]]
        if v["verdict"] != "none_detected" and _in_final_stretch(e, v):
            g["final"] = True
    return list(groups.values())


def build_triage(events: list, runs: list, tz=None) -> dict:
    by_source = {}
    for e in events:
        by_source.setdefault(e["source"], []).append(e)
    verdicts = {r["source"]: _run_verdict(r, sorted(by_source.get(r["source"], []), key=lambda e: e["line"]))
                for r in runs}
    crashed = any(v["verdict"] != "none_detected" for v in verdicts.values())
    groups = _group(events, verdicts)
    for g in groups:
        _classify(g, crashed)
    groups.sort(key=lambda g: (g["rank"], -g["count"], g["first_epoch"]))
    suspects = {}
    for g in groups:
        if g["verdict"] == LIKELY and g["mod"]:
            s = suspects.setdefault(g["mod"], {"mod": g["mod"], "groups": 0, "reasons": []})
            s["groups"] += 1
            if g["reason"] not in s["reasons"]:
                s["reasons"].append(g["reason"])
    loaded = sorted({e["message"] for e in events if e["kind"] == KIND_MOD_LOADED}, key=str.lower)
    return {
        "logs": list(verdicts.values()),
        "counts": {v: sum(1 for g in groups if g["verdict"] == v) for v in (LIKELY, UNCLEAR, HARMLESS)},
        "distinct_problems": len(groups), "total_problem_events": sum(g["count"] for g in groups),
        "suspect_mods": sorted(suspects.values(), key=lambda s: -s["groups"]),
        "mods_loaded": loaded, "groups": groups,
        "caveat": "Verdicts are heuristics over what the log shows. A log cannot prove who wrote a line or why "
                  "the game stopped; confirm a suspect by removing or updating it and re-testing.",
    }


def render_markdown(t: dict) -> str:
    out = ["# Log triage", ""]
    for v in t["logs"]:
        when = " at %s (line %d)" % (v["at"][11:19] if v["at"] else "an unknown time", v["at_line"]) if v["at_line"] else ""
        out.append("- **%s** (%s): %s%s" % (md_name(v["source"]), v["profile"], v["text"], when))
    c = t["counts"]
    skipped = sum(sum((v.get("dropped") or {}).values()) for v in t["logs"])
    if skipped:
        out += ["", "> %d warning/error lines in the middle of the log were counted but not analysed (the log is "
                "very large); the start and the end of the log are analysed in full." % skipped]
    out += ["", "%d distinct problem(s) from %d log line(s): %d likely cause, %d unclear, %d probably harmless." % (
        t["distinct_problems"], t["total_problem_events"], c[LIKELY], c[UNCLEAR], c[HARMLESS]), ""]
    if t["suspect_mods"]:
        out.append("## Suspect mods")
        for s in t["suspect_mods"]:
            out.append("- **%s**: %s" % (md_name(s["mod"]), " ".join(s["reasons"])))
        out.append("")
    for verdict, title in ((LIKELY, "Likely cause"), (UNCLEAR, "Unclear"), (HARMLESS, "Probably harmless")):
        rows = [g for g in t["groups"] if g["verdict"] == verdict]
        if not rows:
            continue
        out += ["## " + title, ""]
        for g in rows:
            mod = " [mod: %s via %s]" % (md_name(g["mod"]), md_name(g["mod_reason"], 120)) if g["mod"] else ""
            out.append("- x%d %s first %s%s: %s" % (g["count"], g["kind"], g["first_ts"] or "line %d" % g["first_line"],
                                                    mod, md_text(g["message"])))
            out.append("  - Why: " + g["reason"])
            if len(g.get("call_sites") or []) > 1:
                out.append("  - From %d places in the code, e.g. %s" % (
                    len(g["call_sites"]), ", ".join(md_text(c, 80) for c in g["call_sites"][:3])))
            if verdict == LIKELY and g["trace"]:
                out.append("  - Trace: " + md_text(" | ".join(g["trace"][:3]), 240))
        out.append("")
    out += ["---", t["caveat"], ""]
    return "\n".join(out)
