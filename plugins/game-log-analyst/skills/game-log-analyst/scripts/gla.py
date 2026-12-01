"""game-log-analyst command line. Run with `python -I scripts/gla.py <command> ...` (Python 3.8+, stdlib only).

Commands:
  profiles                       list the games and loaders this skill knows
  locate    [--profile P]        find logs in the known places (Windows/Linux/macOS, Steam, Proton, LocalLow)
  snapshot  --out D              copy logs safely into D (D/logs + D/manifest.json)
  parse     [--snapshot D]       D/events.json, D/events.csv, D/runs.json
  triage    [--snapshot D]       D/triage.md, D/triage.json: dedupe, crash check, likely cause vs probably harmless
  timeline  [--snapshot D]       D/timeline.md, D/timeline.json

snapshot, parse, triage and timeline take --file / --log-dir / --profile to pick logs (profile defaults to auto,
which recognizes each file). parse, triage and timeline use an existing --snapshot, or snapshot first into --out.

Times are written in this PC's local time zone unless --tz says otherwise; epoch_ms in events is UTC milliseconds.
Exit codes: 0 ok, 1 nothing found, 2 error, 3 some logs could not be copied (the rest were processed).
"""
import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path


def _add_scripts_dir(path: str) -> None:
    """`python -I` leaves the script's folder off sys.path. Put it after the stdlib (so no file here can shadow
    the stdlib) but before site-packages (so no installed package named `gamelog` can shadow this one)."""
    if path in sys.path:
        return
    site = [i for i, p in enumerate(sys.path) if p.endswith(("site-packages", "dist-packages"))]
    sys.path.insert(site[0] if site else len(sys.path), path)


_add_scripts_dir(str(Path(__file__).resolve().parent))

from gamelog import clock, extract, locator, output, snapshot, timeline, triage  # noqa: E402
from gamelog.model import FoundLog  # noqa: E402
from gamelog.profiles import AUTO, PROFILES, SPECIFIC, detect_profile, get_profile, list_profiles  # noqa: E402

EXIT_OK, EXIT_NOTHING, EXIT_ERROR, EXIT_PARTIAL = 0, 1, 2, 3
PEEK_BYTES = 64 * 1024
LOG_SUFFIXES = (".log", ".txt")


def _default_out(label: str) -> Path:
    base = Path(tempfile.gettempdir()) / "game-log-analyst"
    base.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return Path(tempfile.mkdtemp(prefix="%s-%s-" % (label, stamp), dir=str(base)))  # unpredictable, owner-only


def _peek(path: Path) -> list:
    """The first lines of a file, read the way a snapshot reads it (works on a log the game has open)."""
    with snapshot.open_shared(path) as f:
        return f.read(PEEK_BYTES).decode("utf-8", errors="replace").split("\n")[:extract.HEAD_LINES]


def _found_for_file(path: Path, profile_name: str) -> FoundLog:
    if not path.is_file():
        raise FileNotFoundError("%s is not a file" % path)
    profile = detect_profile(path.name, _peek(path)) if profile_name == AUTO else get_profile(profile_name)
    spec = extract.spec_for(profile, path.name)
    st = os.stat(str(path))
    return FoundLog(profile.name, spec.role, path, st.st_size, st.st_mtime_ns)


def _context(args) -> locator.LocateContext:
    return locator.LocateContext(
        os_name=getattr(args, "os", "") or "", game=getattr(args, "game", "") or "",
        company=getattr(args, "company", "") or "", game_dirs=list(getattr(args, "game_dir", None) or []),
        steam_name=getattr(args, "steam_name", "") or "", app_id=getattr(args, "app_id", "") or "")


def _collect(args) -> list:
    """The logs the options point at: --file, else --log-dir, else the profile's known locations."""
    name = args.profile
    if args.file:
        return [_found_for_file(Path(f), name) for f in args.file]
    if args.log_dir:
        out = []
        for d in args.log_dir:
            if name == AUTO:
                for p in sorted(Path(d).iterdir()):
                    if p.is_file() and p.suffix.lower() in LOG_SUFFIXES:
                        out.append(_found_for_file(p, AUTO))
            else:
                out += locator.find_in_dirs(get_profile(name), [d])
        return out
    ctx = _context(args)
    profiles = [cls() for cls in SPECIFIC] if name == AUTO else [get_profile(name)]
    out = []
    for p in profiles:
        out += locator.locate(p, ctx)["found"]
    return out


def cmd_profiles(args):
    for name, title in list_profiles():
        print("%-12s %s" % (name, title))
    return EXIT_OK


def cmd_locate(args):
    ctx = _context(args)
    names = [cls.name for cls in SPECIFIC] if args.profile == AUTO else [args.profile]
    report, any_found = [], False
    for name in names:
        res = locator.locate(get_profile(name), ctx)
        any_found = any_found or bool(res["found"])
        report.append((name, res))
    if args.json:
        print(json.dumps([{"profile": n, "found": [{"path": str(f.path), "role": f.role, "bytes": f.size,
                                                    "last_write": datetime.fromtimestamp(f.mtime_ns / 1e9).astimezone()
                                                    .isoformat(timespec="seconds")} for f in r["found"]],
                           "searched": [d for _, d in r["searched"]],
                           "skipped": [{"template": t, "why": w} for t, w in r["skipped"]]} for n, r in report],
                         indent=2))
        return EXIT_OK if any_found else EXIT_NOTHING
    for name, res in report:
        if not res["found"] and args.profile == AUTO:
            continue
        print("[%s]" % name)
        for f in res["found"]:
            when = datetime.fromtimestamp(f.mtime_ns / 1e9).astimezone().isoformat(timespec="seconds")
            print("  %-12s %13s B  last write %s  %s" % (f.role, "{:,}".format(f.size), when, f.path))
        if not res["found"] or args.verbose:
            for origin, d in res["searched"]:
                print("  searched (%s): %s" % (origin, d))
            for tpl, why in res["skipped"]:
                print("  skipped %s: %s" % (tpl, why))
    if not any_found:
        print("No logs found. Say which game it is (--game NAME, --company NAME for Unity, --steam-name FOLDER, "
              "--game-dir DIR) or pass --file / --log-dir.")
        return EXIT_NOTHING
    return EXIT_OK


def _snapshot(args):
    logs = _collect(args)
    if not logs:
        raise FileNotFoundError("no logs found; run `locate`, or pass --file / --log-dir")
    out = Path(args.out) if args.out else _default_out("logs")
    manifest = snapshot.snapshot(logs, out, args.profile)
    for e in manifest["logs"]:
        live = " (live: the game is still writing it)" if e["live"] else ""
        print("copied [%s] %s -> %s (%s B, last write %s)%s" % (
            e["profile"], e["source"], out / e["copy"], "{:,}".format(e["bytes"]), e["source_mtime"], live))
    for e in manifest["errors"]:
        print("NOT COPIED %s: %s" % (e["source"], e["error"]), file=sys.stderr)
    return out, bool(manifest["errors"])


def cmd_snapshot(args):
    out, partial = _snapshot(args)
    print("snapshot: %s" % out)
    return EXIT_PARTIAL if partial else EXIT_OK


def _time_arg(text, flag, tz, end_of_day=False):
    if not text:
        return None
    try:
        dt = clock.parse_local(text, tz)
        if end_of_day and len(text.strip()) == 10:
            dt += timedelta(days=1) - timedelta(milliseconds=1)
        return int(dt.timestamp() * 1000)
    except (ValueError, OverflowError, OSError):
        raise ValueError("bad %s '%s': use a local time like 2026-11-25T18:00 or 2026-11-25" % (flag, text)) from None


def _load(args):
    """(snapshot dir, partial, events, runs, tz): use --snapshot, or take one first."""
    tz = clock.parse_tz(args.tz)
    partial = False
    if args.snapshot:
        snap = Path(args.snapshot)
    else:
        snap, partial = _snapshot(args)
    events, runs = extract.extract_snapshot(snap, extract.parse_anchor_args(args.anchor), tz, args.mod or ())
    return snap, partial, events, runs, tz


def cmd_parse(args):
    snap, partial, events, runs, tz = _load(args)
    kept = extract.filter_events(events, args.kinds.split(",") if args.kinds else None,
                                 _time_arg(args.since, "--since", tz), _time_arg(args.until, "--until", tz, True))
    paths = output.write_events(kept, snap)
    output.write_json(runs, snap / "runs.json")
    for r in runs:
        skew = ", log clock %s vs local" % r["skew"] if r.get("skew") else ""
        print("%s [%s]: %s -> %s%s" % (r["source"], r["profile"], r.get("start"), r.get("end"), skew))
        if r.get("warning"):
            print("  warning: " + r["warning"])
    counts = {}
    for e in kept:
        counts[e["kind"]] = counts.get(e["kind"], 0) + 1
    print("events: " + (", ".join("%s %d" % (k, v) for k, v in sorted(counts.items())) or "none"))
    print("wrote %s and %s" % (paths["events_json"], paths["events_csv"]))
    return EXIT_PARTIAL if partial else EXIT_OK


def cmd_triage(args):
    snap, partial, events, runs, tz = _load(args)
    result = triage.build_triage(events, runs, tz)
    output.write_json(result, snap / "triage.json")
    text = triage.render_markdown(result)
    output.write_atomic(snap / "triage.md", text)
    print(text)
    print("wrote %s and %s" % (snap / "triage.md", snap / "triage.json"))
    return EXIT_PARTIAL if partial else EXIT_OK


def cmd_timeline(args):
    snap, partial, events, runs, tz = _load(args)
    tl = timeline.build_timeline(events, runs, tz)
    output.write_json(tl, snap / "timeline.json")
    output.write_atomic(snap / "timeline.md", timeline.render_markdown(tl))
    print("wrote %s and %s" % (snap / "timeline.md", snap / "timeline.json"))
    return EXIT_PARTIAL if partial else EXIT_OK


def _add_locate_args(p):
    p.add_argument("--game", help="the game's name as its folders spell it (Unreal/Godot/Unity product name)")
    p.add_argument("--company", help="Unity company name (the folder under AppData/LocalLow)")
    p.add_argument("--game-dir", action="append", help="the game's install folder (repeatable)")
    p.add_argument("--steam-name", help="folder name under steamapps/common, searched in every Steam library")
    p.add_argument("--app-id", help="Steam app id, to narrow Proton prefixes on Linux")
    p.add_argument("--os", choices=("windows", "linux", "mac"), help="pretend to be this OS (default: this one)")


def _add_pick_args(p):
    p.add_argument("--profile", default=AUTO, help="game profile (see `profiles`); default auto = recognize each file")
    p.add_argument("--file", action="append", help="read exactly this log file (repeatable)")
    p.add_argument("--log-dir", action="append", help="read the logs in this directory (repeatable)")
    _add_locate_args(p)
    p.add_argument("--out", help="output folder (default: a new folder under the temp dir)")


def _add_parse_args(p):
    p.add_argument("--snapshot", help="use an existing snapshot folder instead of taking a new one")
    p.add_argument("--tz", help="zone for stamps without one: utc, local (default) or an offset like +05:30")
    p.add_argument("--mod", action="append", help="a mod name to attribute errors to, when the log does not list it")
    p.add_argument("--anchor", action="append",
                   help="FILE:LINE=LOCAL_TIME pins a time-of-day line to a known local time instead of the last write")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="gla.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("profiles").set_defaults(fn=cmd_profiles)
    p = sub.add_parser("locate")
    p.add_argument("--profile", default=AUTO, choices=[AUTO] + sorted(PROFILES))
    p.add_argument("--json", action="store_true")
    p.add_argument("--verbose", action="store_true", help="also list the folders searched")
    _add_locate_args(p)
    p.set_defaults(fn=cmd_locate)
    p = sub.add_parser("snapshot")
    _add_pick_args(p)
    p.set_defaults(fn=cmd_snapshot)
    p = sub.add_parser("parse")
    _add_pick_args(p)
    _add_parse_args(p)
    p.add_argument("--kinds", help="comma list of event kinds to keep in events.json/csv")
    p.add_argument("--since", help="keep only events at or after this local time")
    p.add_argument("--until", help="keep only events at or before this local time")
    p.set_defaults(fn=cmd_parse)
    for name, fn in (("triage", cmd_triage), ("timeline", cmd_timeline)):
        p = sub.add_parser(name)
        _add_pick_args(p)
        _add_parse_args(p)
        p.set_defaults(fn=fn)
    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except FileNotFoundError as e:
        print("error: %s" % e, file=sys.stderr)
        return EXIT_NOTHING
    except (ValueError, KeyError, OSError, OverflowError) as e:
        print("error: %s" % e, file=sys.stderr)
        return EXIT_ERROR
    except Exception:  # noqa: BLE001 - a bug must exit 2 (error), never 1, which callers read as "no logs found"
        import traceback
        traceback.print_exc()
        print("error: internal error in gla.py (traceback above)", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
