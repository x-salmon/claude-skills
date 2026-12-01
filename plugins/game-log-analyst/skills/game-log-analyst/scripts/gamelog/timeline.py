"""Summarize events into a timeline: per log, per session, plus a chronological list of what mattered."""
import re
import unicodedata
from collections import Counter
from datetime import datetime, timezone

from gamelog.clock import iso
from gamelog.model import (
    KIND_CRASH, KIND_ERROR, KIND_EXCEPTION, KIND_MOD_FAILED, KIND_MOD_LOADED, KIND_MOD_MISSING_DEP, KIND_MOD_SUSPECT,
    KIND_MOD_VERSION, KIND_SESSION, KIND_SHUTDOWN, KIND_WARNING,
)

TOP_MESSAGES = 5
MAX_HIGHLIGHTS = 200
ERROR_KINDS = (KIND_ERROR, KIND_EXCEPTION)
MOD_PROBLEMS = (KIND_MOD_FAILED, KIND_MOD_MISSING_DEP, KIND_MOD_VERSION, KIND_MOD_SUSPECT)
KIND_TEXT = {KIND_MOD_FAILED: "mod failed to load", KIND_MOD_MISSING_DEP: "mod is missing a dependency",
             KIND_MOD_VERSION: "mod version mismatch", KIND_MOD_SUSPECT: "mod suspected by the game",
             KIND_CRASH: "crash"}
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
_MARKUP_RE = re.compile(r"[`|*\\\[\]<>#!~]|(?<![A-Za-z0-9])_|_(?![A-Za-z0-9])")  # an _ inside a word is no markup
_NORMALIZE_RE = re.compile(r"0x[0-9a-fA-F]+|[0-9a-fA-F]{8}-[0-9a-fA-F-]{27}"
                           r"|\b(?=[0-9a-fA-F]*\d)[0-9a-fA-F]{6,}\b|-?\d+(?:\.\d+)?")
_QUOTED_RE = re.compile(r"'[^'\n]{1,120}'|\"[^\"\n]{1,120}\"")


def normalize(message: str) -> str:
    """'no body with net id 9013' -> 'no body with net id N' so repeats group together."""
    return _NORMALIZE_RE.sub("N", _QUOTED_RE.sub("'S'", message))


def _visible(text) -> str:
    """Control characters become spaces; invisible format characters (zero-width, bidi overrides) are dropped, so
    nothing hidden in log text reaches a reader, human or model."""
    text = _CONTROL_RE.sub(" ", str(text))
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cf")


def md_text(text: str, limit: int = 160) -> str:
    """Log text (which servers and other players can write) as an inert one-line code span for markdown."""
    clean = _visible(text).replace("`", "'").replace("|", "\\|")[:limit]
    return "`%s`" % clean


def md_name(text, limit: int = 64) -> str:
    """A name (mod, source) as plain markdown text: no markup, links, table breaks or hidden text."""
    return _MARKUP_RE.sub("", _visible(text))[:limit].strip() or "?"


def _duration(ms) -> str:
    if ms is None:
        return "?"
    minutes = round(ms / 60000)
    return "%dh%02dm" % (minutes // 60, minutes % 60) if minutes >= 60 else "%dm" % minutes


def _problem_stats(events: list) -> dict:
    real = [e for e in events if not e["benign"]]
    top = Counter(normalize(e["message"]) for e in real if e["message"]).most_common(TOP_MESSAGES)
    notes = Counter((e.get("detail") or {}).get("note", "known harmless") for e in events if e["benign"])
    return {"count": len(events), "benign": len(events) - len(real),
            "top": [{"message": m, "count": c} for m, c in top],
            "benign_notes": [{"note": n, "count": c} for n, c in notes.items()]}


def _session_summary(events: list, info: dict, tz) -> dict:
    timed = [e["epoch_ms"] for e in events if e["epoch_ms"] is not None]
    head = next((e for e in events if e["kind"] == KIND_SESSION), None)
    end_ms = info.get("end_ms") if info.get("end_ms") is not None else (max(timed) if timed else None)
    ended_by = info.get("ended_by")
    if ended_by == "log_end" and info.get("shutdown"):
        ended_by = "shutdown"
    loaded = [e for e in events if e["kind"] == KIND_MOD_LOADED]
    return {
        "index": info["index"],
        "banner": head["message"] if head else "",
        "start": iso(min(timed), tz) if timed else None,
        "end": iso(end_ms, tz) if end_ms is not None else None,
        "end_ms": end_ms,
        "ended_by": ended_by,
        "mods_loaded": [e["message"] for e in loaded],
        "mod_problems": [{"kind": e["kind"], "mod": e["mod"], "message": e["message"], "line": e["line"]}
                         for e in events if e["kind"] in MOD_PROBLEMS],
        "crashes": [e["message"] for e in events if e["kind"] == KIND_CRASH],
        "errors": _problem_stats([e for e in events if e["kind"] in ERROR_KINDS]),
        "warnings": _problem_stats([e for e in events if e["kind"] == KIND_WARNING]),
    }


def _highlights(events: list) -> list:
    """Session starts, shutdowns, crashes, mod problems, and the first time each distinct error shows up."""
    out, first = [], {}
    for e in events:
        k = e["kind"]
        if k == KIND_SESSION:
            what = "game started: " + md_name(e["message"], 120)
        elif k == KIND_SHUTDOWN:
            what = "game reports a normal shutdown"
        elif k in KIND_TEXT:
            what = KIND_TEXT[k] + (": " + md_name(e["mod"]) if e["mod"] else "")
        elif k in ERROR_KINDS and not e["benign"]:
            key = (e["source"], e["session"], normalize(e["message"]))
            if key in first:
                first[key]["count"] += 1
                continue
            what = "first error of its kind" + (" (mod %s)" % md_name(e["mod"]) if e["mod"] else "")
        else:
            continue
        row = {"ts": e["ts"], "epoch_ms": e["epoch_ms"], "source": e["source"], "line": e["line"], "kind": k,
               "what": what, "count": 1, "message": e["message"] if k in ERROR_KINDS + (KIND_CRASH,) + MOD_PROBLEMS else ""}
        if k in ERROR_KINDS:
            first[key] = row
        out.append(row)
    out.sort(key=lambda r: (r["epoch_ms"] is None, r["epoch_ms"] or 0, r["source"], r["line"]))
    return out[:MAX_HIGHLIGHTS]


def build_timeline(events: list, runs: list, tz=None) -> dict:
    by_source = {}
    for e in events:
        by_source.setdefault(e["source"], []).append(e)
    run_out = []
    for run in runs:
        evs = sorted(by_source.get(run["source"], []), key=lambda e: e["line"])
        entry = {k: run.get(k) for k in ("source", "profile", "role", "start", "end", "clock", "skew", "anchor", "live",
                                          "warning", "dropped", "window_note", "mods", "shutdown_seen")}
        entry["duration"] = _duration(run["end_ms"] - run["start_ms"]) if run.get("start_ms") and run.get("end_ms") else None
        groups = {}
        for e in evs:
            groups.setdefault(e["session"], []).append(e)
        entry["sessions"] = [_session_summary(groups.get(i["index"], []), i, tz) for i in run["session_info"]
                             if i["index"] > 0 or groups.get(0)]
        run_out.append(entry)
    return {"generated": datetime.now(timezone.utc).astimezone(tz).isoformat(timespec="seconds"),
            "runs": run_out, "highlights": _highlights(events)}


def _hhmm(ts) -> str:
    return ts[11:19] if ts else "?"


def _date_hhmm(ts) -> str:
    return "%s %s" % (ts[:10], ts[11:16]) if ts else "unknown"


def _problems_md(label: str, stats: dict) -> list:
    if not stats["count"]:
        return ["- %s: none" % label]
    real = stats["count"] - stats["benign"]
    lines = ["- %s: %d%s" % (label, stats["count"], " (%d known harmless)" % stats["benign"] if stats["benign"] else "")]
    for t in stats["top"] if real else []:
        lines.append("  - x%d %s" % (t["count"], md_text(t["message"])))
    for b in stats["benign_notes"]:
        lines.append("  - harmless x%d: %s" % (b["count"], md_name(b["note"], 200)))
    return lines


ENDED_TEXT = {"next_session": "until the game started again", "shutdown": "the game reported a normal shutdown",
              "log_end": "the log stops here (closed, crashed or still running; the log alone cannot say which)"}


def render_markdown(tl: dict) -> str:
    out = ["# Log timeline", "",
           "Times are local. Time-of-day logs are anchored on a date in their header, else on the file's last write "
           "(or an explicit anchor), "
           "so check the skew shown for each log.", ""]
    for run in tl["runs"]:
        out.append("## %s (%s, %s): %s to %s%s" % (
            md_name(run["source"]), run["profile"], run["role"], _date_hhmm(run["start"]), _date_hhmm(run["end"]),
            ", " + run["duration"] if run.get("duration") else ""))
        if run.get("live"):
            out.append("- The game was still writing this log; the copy ends at the moment it was taken.")
        if run.get("window_note"):
            out.append("- %s." % run["window_note"].capitalize())
        if run.get("skew"):
            out.append("- Log clock runs %s against local time (anchor: %s)." % (run["skew"], run["anchor"]["kind"]))
        if run.get("warning"):
            out.append("- Warning: %s" % md_name(run["warning"], 400))
        if run.get("dropped"):
            extra = ", ".join("%d more %ss" % (n, k) for k, n in sorted(run["dropped"].items()))
            out.append("- %s were counted but not kept (the per-log cap)." % extra)
        if run.get("mods"):
            out.append("- Mods seen: " + ", ".join(md_name(m) for m in run["mods"][:40])
                       + (" ..." if len(run["mods"]) > 40 else ""))
        for s in run["sessions"]:
            where = "Before the game started (header, loader startup)" if s["index"] == 0 and len(run["sessions"]) > 1 \
                else "Session %d" % s["index"] if len(run["sessions"]) > 1 else "Whole log"
            banner = ": " + md_name(s["banner"], 80) if s["banner"] else ""
            out.append("### %s%s, %s to %s" % (where, banner, _hhmm(s["start"]), _hhmm(s["end"])))
            if s.get("ended_by") and s["index"] > 0 or (s.get("ended_by") and len(run["sessions"]) == 1):
                out.append("- Ends: %s." % ENDED_TEXT[s["ended_by"]])
            for c in s["crashes"][:3]:
                out.append("- Crash marker: %s" % md_text(c))
            for p in s["mod_problems"][:20]:
                out.append("- %s (line %d): %s" % (KIND_TEXT[p["kind"]], p["line"], md_text(p["message"])))
            out += _problems_md("Errors", s["errors"]) + _problems_md("Warnings", s["warnings"])
            out.append("")
    out += ["## Highlights", "", "| Time | Log | Event |", "|---|---|---|"]
    for h in tl["highlights"]:
        what = h["what"].replace("|", "\\|") + (": %s" % md_text(h["message"]) if h.get("message") else "")
        what += " (x%d)" % h["count"] if h["count"] > 1 else ""
        when = "%s:%s" % (_date_hhmm(h["ts"]), h["ts"][17:19]) if h["ts"] else "line %d" % h["line"]
        out.append("| %s | %s | %s |" % (when, md_name(h["source"]), what))
    if not tl["highlights"]:
        out.append("| | | nothing notable |")
    return "\n".join(out) + "\n"
