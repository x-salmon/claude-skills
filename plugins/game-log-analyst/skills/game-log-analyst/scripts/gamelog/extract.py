"""Run a profile over a log: events with real timestamps, stack traces attached, mods attributed, plus one summary
per log file (a "run")."""
import fnmatch
import heapq
from collections import deque
import hashlib
import io
from pathlib import Path
from typing import List

from gamelog import clock
from gamelog.attrib import ModIndex, attribute
from gamelog.model import (
    CLOCK_DATETIME, CLOCK_NONE, CLOCK_TIME_OF_DAY, KIND_MOD_FAILED, KIND_MOD_LOADED, KIND_MOD_MISSING_DEP,
    KIND_MOD_SUSPECT, KIND_MOD_VERSION, KIND_SESSION, KIND_SHUTDOWN, KIND_TRACE, LOG_ID_BYTES, MAX_MESSAGE_CHARS,
    MAX_TRACE_CHARS, MAX_TRACE_LINES, NOTICE_KINDS, TRACE_KINDS, TS_ANCHORED, TS_HEADER, TS_INHERITED, TS_NONE,
    TS_STAMPED, Match,
)
from gamelog.output import write_json
from gamelog.profiles.base import unpack
from gamelog.snapshot import load_manifest

HEAD_LINES = 200
MAX_LINE_CHARS = 1_000_000   # longer lines are cut here; the rest of such a line is skipped
MAX_NOTICES = 20_000         # warning/error events kept per log; beyond this they are only counted


def read_lines(path):
    """(line number, text). Only a real "\\n" ends a line, so a stray "\\r" inside text cannot start a forged one;
    a line longer than MAX_LINE_CHARS is cut and its remainder skipped."""
    with open(str(path), "rb") as raw:
        with io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="\n") as f:
            line_no = 1
            while True:
                line = f.readline(MAX_LINE_CHARS)
                if not line:
                    return
                if len(line) >= MAX_LINE_CHARS and not line.endswith("\n"):
                    rest = line
                    while len(rest) >= MAX_LINE_CHARS and not rest.endswith("\n"):
                        rest = f.readline(MAX_LINE_CHARS)
                yield line_no, line.rstrip("\r\n")
                line_no += 1


def head_lines(path, n: int = HEAD_LINES) -> List[str]:
    out = []
    for _, text in read_lines(path):
        out.append(text)
        if len(out) >= n:
            break
    return out


def log_id(path) -> str:
    """sha1 of the log's first LOG_ID_BYTES bytes (16 hex): stable as the log grows and when it is renamed."""
    with open(str(path), "rb") as f:
        return hashlib.sha1(f.read(LOG_ID_BYTES)).hexdigest()[:16]


def spec_for(profile, filename: str):
    """The source whose patterns match this file name, else the profile's first source."""
    specs = profile.sources()
    for spec in specs:
        if any(fnmatch.fnmatch(filename.lower(), p.lower()) for p in spec.file_patterns):
            return spec
    return specs[0]


class _Rec:
    __slots__ = ("line", "match", "level", "session", "time", "inherited", "trace", "tags", "blame")

    def __init__(self, line, match, level, session, time, inherited):
        self.line, self.match, self.level, self.session = line, match, level, session
        self.time, self.inherited, self.trace, self.tags = time, inherited, [], []
        self.blame = ("", "")  # (mod, reason) named by a later trace line of the loader, e.g. SourceMod "Blaming:"


def parse_anchor_args(values) -> dict:
    """'client.log:8817=2026-11-25T13:34:30' -> {'client.log': (8817, '2026-11-25T13:34:30')}."""
    out = {}
    for text in values or ():
        try:
            where, when = text.split("=", 1)
            name, line = where.rsplit(":", 1)
            out[Path(name.strip()).name.lower()] = (int(line), when.strip())
        except ValueError:
            raise ValueError("bad --anchor '%s': use FILE:LINE=YYYY-MM-DDTHH:MM:SS[.mmm]" % text) from None
    return out


def _scan(profile, spec, path, user_tz, wanted_anchor):
    """First pass over the lines: records plus the clock facts the second pass needs."""
    day = clock.DayClock()
    recs, notices, dropped = [], 0, {}
    head_cap = MAX_NOTICES // 2
    tail = deque()  # newest notices once the head is full; oldest are evicted and only counted
    session, open_rec, last_time, timed, lines = 0, None, None, 0, 0
    abs_first = abs_last = None
    sess_last, sess_shutdown, anchor_ms = {}, {}, {}

    def add(m: Match, line_no, level, time, inherited, tags=()):
        nonlocal notices, open_rec
        rec = _Rec(line_no, m, level, session, time, inherited)
        rec.tags = list(tags)
        if m.kind in NOTICE_KINDS and notices >= head_cap:
            tail.append(rec)
            if len(tail) > MAX_NOTICES - head_cap:
                old = tail.popleft()
                dropped[old.match.kind] = dropped.get(old.match.kind, 0) + 1
        else:
            if m.kind in NOTICE_KINDS:
                notices += 1
            recs.append(rec)
        open_rec = rec if m.kind in TRACE_KINDS else None

    for line_no, line in read_lines(path):
        lines = line_no
        prefix = profile.split_line(spec, line)
        if prefix is None:
            m = profile.continuation(spec, line)
            if m is not None:
                add(m, line_no, m.level, last_time, last_time is not None)
            elif open_rec is not None and line.strip() and len(open_rec.trace) < MAX_TRACE_LINES:
                open_rec.trace.append(line.strip()[:MAX_TRACE_CHARS])
            continue
        if prefix.tod_ms is not None:
            cur = ("tod", day.feed(prefix.tod_ms))
        elif prefix.dt is not None:
            cur = ("abs", clock.naive_to_epoch_ms(prefix.dt, spec.tz, user_tz))
        else:
            cur = None
        if cur is not None:
            timed += 1
            last_time = cur
            if cur[0] == "abs":
                abs_first = cur[1] if abs_first is None else abs_first
                abs_last = cur[1] if abs_last is None else max(abs_last, cur[1])
            if wanted_anchor is not None and line_no == wanted_anchor and cur[0] == "tod":
                anchor_ms["ms"] = cur[1]
            sess_last[session] = cur
        m = profile.match(spec, prefix.level, prefix.message)
        if m is None:
            open_rec = None
            continue
        if m.kind == KIND_TRACE:
            text = (m.message or unpack(prefix.message)[1]).strip()
            if open_rec is not None and len(open_rec.trace) < MAX_TRACE_LINES:
                open_rec.trace.append(text[:MAX_TRACE_CHARS])
            if open_rec is not None and m.mod and not open_rec.blame[0]:
                open_rec.blame = (m.mod, m.mod_reason)
            continue
        if m.kind == KIND_SESSION:
            session += 1
        if m.kind == KIND_SHUTDOWN:
            sess_shutdown[session] = True
        add(m, line_no, m.level or prefix.level, cur if cur is not None else last_time, cur is None and last_time is not None,
            m.detail.get("hints") or ())
        if m.kind == KIND_SESSION and cur is not None:
            sess_last[session] = cur
    if tail:
        recs = list(heapq.merge(recs, tail, key=lambda r: r.line))
    return {"recs": recs, "day": day, "lines": lines, "timed": timed, "abs_first": abs_first, "abs_last": abs_last,
            "sessions": session, "sess_last": sess_last, "sess_shutdown": sess_shutdown, "dropped": dropped,
            "anchor_ms": anchor_ms.get("ms"), "last_time": last_time}


def _build_index(recs, extra_mods) -> ModIndex:
    index = ModIndex()
    for r in recs:
        m = r.match
        if m.kind == KIND_MOD_LOADED and m.mod:
            index.add(m.mod, m.detail.get("id", ""), m.detail.get("version", ""))
        elif m.kind in (KIND_MOD_FAILED, KIND_MOD_MISSING_DEP, KIND_MOD_VERSION, KIND_MOD_SUSPECT) and m.mod:
            index.add(m.mod, "")
            for name in m.detail.get("suspects", ()):
                index.add(name)
    for name in extra_mods:  # last, so the names the log itself uses win
        index.add(name)
    return index


def _canonical(index: ModIndex, name: str) -> str:
    return index.lookup(name) or name


def parse_log(profile, spec, path, source: str, mtime_ms: int, tz=None, anchor_arg=None, extra_mods=(),
              live: bool = False):
    """One log -> (events, run). anchor_arg: (line, local time text) pinning a time-of-day log."""
    path = Path(path)
    head = head_lines(path)
    profile.start_file()
    profile.prepare(spec, head)
    header = None if anchor_arg else profile.header_anchor(spec, head)  # an explicit --anchor wins over the header
    wanted = anchor_arg[0] if anchor_arg else (header.line if header else None)
    scan = _scan(profile, spec, path, tz, wanted)
    recs, day = scan["recs"], scan["day"]
    run = {"source": source, "profile": profile.name, "role": spec.role, "lines": scan["lines"],
           "timed_lines": scan["timed"], "live": bool(live), "log_id": log_id(path) if path.stat().st_size else ""}
    if scan["dropped"]:
        run["dropped"] = dict(scan["dropped"])

    shift = None
    if day.last_ms is not None:
        if anchor_arg:
            when = clock.parse_local(anchor_arg[1], tz)
            anchor = clock.Anchor(clock.ANCHOR_EXPLICIT, int(when.timestamp() * 1000), anchor_arg[0])
            if scan["anchor_ms"] is None:
                raise ValueError("--anchor %s:%d: that is not a line with a time of day" % (source, anchor_arg[0]))
        elif header is not None and scan["anchor_ms"] is not None:
            anchor = clock.Anchor(clock.ANCHOR_HEADER, int(header.when.timestamp() * 1000), header.line)
        else:
            anchor = clock.Anchor(clock.ANCHOR_MTIME, mtime_ms)
        shift = clock.shift_for(anchor, day.last_ms, scan["anchor_ms"])
        ref = day.last_ms if anchor.line is None else scan["anchor_ms"]
        skew = clock.clock_skew_ms(shift, ref, tz)
        run.update(skew_ms=skew, skew=clock.format_skew(skew),
                   anchor={"kind": anchor.kind, "line": anchor.line, "at": clock.iso(anchor.epoch_ms, tz)})
        if abs(skew) >= clock.SKEW_WARN_MS:
            if anchor.kind == clock.ANCHOR_HEADER:
                run["warning"] = ("the log's clock differs from local time by %s at the header's date: the log was "
                                  "written in another time zone than this PC (or than --tz). The dates come from "
                                  "the header and are right; only the time of day reads differently." % run["skew"])
            else:
                run["warning"] = ("the log's clock differs from local time by %s at the anchor: either the PC and "
                                  "the game were in different time zones, or the file's last-write time is not "
                                  "when the log ended (copied, restored). Pass --anchor FILE:LINE=TIME if you "
                                  "know a real time." % run["skew"])

    def to_epoch(time):
        if time is None:
            return None
        return time[1] + shift if time[0] == "tod" else time[1]

    start_ms = end_ms = None
    if day.first_ms is not None:
        start_ms, end_ms = day.first_ms + shift, day.last_ms + shift
    if scan["abs_first"] is not None:
        start_ms = scan["abs_first"] if start_ms is None else min(start_ms, scan["abs_first"])
        end_ms = scan["abs_last"] if end_ms is None else max(end_ms, scan["abs_last"])
    header_dt = profile.file_start(spec, head)
    header_ms = clock.naive_to_epoch_ms(header_dt, spec.tz, tz) if header_dt else None
    if start_ms is None:
        start_ms, end_ms = header_ms, mtime_ms
        run["clock"] = CLOCK_NONE
        run["window_note"] = "lines carry no times; start comes from the log's header (if any), end is the last write"
    else:
        run["clock"] = CLOCK_TIME_OF_DAY if day.last_ms is not None else CLOCK_DATETIME
    run.update(start_ms=start_ms, end_ms=end_ms, start=clock.iso(start_ms, tz) if start_ms is not None else None,
               end=clock.iso(end_ms, tz) if end_ms is not None else None)

    index = _build_index(recs, extra_mods)
    infra = profile.infra_names
    events = []
    for r in recs:
        m = r.match
        detail = {k: v for k, v in m.detail.items() if k not in ("hints", "at_file_start")}
        mod, reason = _canonical(index, m.mod) if m.mod else "", m.mod_reason
        if not mod and r.blame[0]:
            mod, reason = _canonical(index, r.blame[0]), r.blame[1]
        if not mod and m.kind in TRACE_KINDS:
            mod, reason = attribute(m.message, r.trace, index, infra, r.tags)
        if r.trace:
            detail["trace"] = r.trace
        message = m.message
        if m.kind == KIND_MOD_LOADED:
            message = ("%s %s" % (m.mod, detail.get("version", ""))).strip()
        epoch, quality = to_epoch(r.time), TS_STAMPED
        if r.time is not None and r.time[0] == "tod":
            quality = TS_ANCHORED
        if r.inherited and epoch is not None:
            quality = TS_INHERITED
        if m.detail.get("at_file_start") and header_ms is not None:
            epoch, quality = header_ms, TS_HEADER
        if epoch is None:
            quality = TS_NONE
        if mod and m.kind != KIND_MOD_LOADED:
            detail["mod_reason"] = reason
        events.append({
            "ts": clock.iso(epoch, tz) if epoch is not None else None, "epoch_ms": epoch, "ts_quality": quality,
            "game": profile.name, "source": source, "line": r.line, "log_id": run["log_id"], "session": r.session,
            "kind": m.kind, "level": r.level or m.level, "mod": mod, "benign": m.benign,
            "message": message[:MAX_MESSAGE_CHARS], "detail": detail,
        })
    sessions = []
    for i in range(scan["sessions"] + 1):
        last = scan["sess_last"].get(i)
        end = to_epoch(last) if last is not None else None
        sessions.append({"index": i, "end_ms": end,
                         "ended_by": "next_session" if i < scan["sessions"] else "log_end",
                         "shutdown": bool(scan["sess_shutdown"].get(i))})
    run.update(sessions=scan["sessions"], session_info=sessions, mods=index.names(),
               shutdown_seen=bool(scan["sess_shutdown"].get(scan["sessions"])))
    if scan["lines"] and day.last_ms is None and scan["abs_first"] is None:
        run["last_event_line"] = recs[-1].line if recs else None
    if profile.name == "generic":
        run["detected_format"] = getattr(profile, "detected_format", None) or "none"
    return events, run


def extract_snapshot(snapshot_dir, anchors=None, tz=None, extra_mods=()):
    """Every log in the snapshot -> (events sorted by time then file order, runs)."""
    from gamelog.profiles import get_profile
    snapshot_dir = Path(snapshot_dir)
    manifest = load_manifest(snapshot_dir)
    anchors = anchors or {}
    unused = set(anchors) - {Path(e["copy"]).name.lower() for e in manifest["logs"]}
    if unused:
        raise ValueError("--anchor names a file that is not in the snapshot: %s" % ", ".join(sorted(unused)))
    events, runs = [], []
    for entry in manifest["logs"]:
        profile = get_profile(entry["profile"])
        source = Path(entry["copy"]).name
        spec = next((s for s in profile.sources() if s.role == entry["role"]), None) or spec_for(profile, source)
        evs, run = parse_log(profile, spec, snapshot_dir / entry["copy"], source, entry["source_mtime_ms"], tz,
                             anchors.get(source.lower()), extra_mods, bool(entry.get("live")))
        run["original_path"] = entry.get("source", "")
        events += evs
        runs.append(run)
    events.sort(key=lambda e: (e["epoch_ms"] is None, e["epoch_ms"] or 0, e["source"], e["line"]))
    runs.sort(key=lambda r: r.get("start_ms") or r.get("end_ms") or 0)
    return events, runs


def filter_events(events: list, kinds=None, since_ms=None, until_ms=None) -> list:
    """Keep some kinds and/or a time window. Events without a time have nothing to test, so they stay."""
    kinds = {k.strip() for k in kinds} if kinds else None
    out = []
    for e in events:
        if kinds and e["kind"] not in kinds:
            continue
        if e["epoch_ms"] is not None:
            if since_ms is not None and e["epoch_ms"] < since_ms:
                continue
            if until_ms is not None and e["epoch_ms"] > until_ms:
                continue
        out.append(e)
    return out


def write_runs(runs: list, path) -> str:
    return write_json(runs, path)
