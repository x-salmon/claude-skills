"""Shared data types: what a profile declares, what it returns per line, what an event looks like."""
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import NamedTuple, Optional

# How a source's lines carry time.
CLOCK_TIME_OF_DAY = "time_of_day"  # lines start with a time of day and no date: "[23:59:04] ..."
CLOCK_DATETIME = "datetime"        # lines start with a full date and time
CLOCK_NONE = "none"                # lines carry no time; at most the file has a start header

TZ_LOCAL = "local"                 # naive stamps are the PC's local time (or the --tz given)
TZ_UTC = "utc"                     # naive stamps are UTC (Unreal writes UTC)

# Event kinds. Profiles use these so timelines and triage work across games.
KIND_SESSION = "session"                  # a run of the game begins (engine / loader banner)
KIND_SHUTDOWN = "shutdown"                # the game says it is closing normally
KIND_ERROR = "error"
KIND_WARNING = "warning"
KIND_EXCEPTION = "exception"              # an exception, with its stack trace in detail.trace
KIND_CRASH = "crash"                      # a marker that the game or engine went down
KIND_MOD_LOADED = "mod_loaded"            # detail: name, version
KIND_MOD_FAILED = "mod_load_failed"       # a mod or plugin did not load
KIND_MOD_MISSING_DEP = "missing_dependency"   # detail: dependency, required
KIND_MOD_VERSION = "version_mismatch"     # detail: dependency, required, actual
KIND_MOD_SUSPECT = "mod_suspected"        # the game itself names a suspect (crash report "Suspected Mods")
KIND_TRACE = "_trace"                     # internal: a line that belongs to the previous event's stack trace

NOTICE_KINDS = (KIND_ERROR, KIND_WARNING, KIND_EXCEPTION, KIND_CRASH)
MOD_PROBLEM_KINDS = (KIND_MOD_FAILED, KIND_MOD_MISSING_DEP, KIND_MOD_VERSION, KIND_MOD_SUSPECT)
TRACE_KINDS = NOTICE_KINDS + MOD_PROBLEM_KINDS

EVENT_FIELDS = (
    "ts", "epoch_ms", "ts_quality", "game", "source", "line", "log_id", "session",
    "kind", "level", "mod", "benign", "message",
)

# log_id: the log known by its first bytes (sha1 of the first 512, 16 hex). It stays the same while the log grows
# and when it is renamed, so (log_id, line) names one event across runs.
LOG_ID_BYTES = 512

TS_STAMPED = "stamped"        # the line carried its own time
TS_ANCHORED = "anchored"      # a time of day, with day counting, pinned to the file's last write (or an anchor)
TS_INHERITED = "inherited"    # the line has no time; it takes the time of the line before it
TS_HEADER = "header"          # dated from a header line (crash report "Time:")
TS_NONE = "none"              # no time at all (see the run's window)

MAX_MESSAGE_CHARS = 500
MAX_TRACE_LINES = 40
MAX_TRACE_CHARS = 300


@dataclass(frozen=True)
class SourceSpec:
    """One kind of log a game or loader writes. A profile lists these.

    search_dirs are templates, see locator.py: "win:{locallow}/{company}/{game}", "game:{game_dir}/BepInEx", ...
    """
    role: str
    file_patterns: tuple
    search_dirs: tuple = ()
    clock: str = CLOCK_NONE
    tz: str = TZ_LOCAL
    description: str = ""


class LinePrefix(NamedTuple):
    """A primary line split into its parts. Give tod_ms (time of day) or dt (a datetime), or neither."""
    level: str                      # "info", "warn", "error" ... or "" when the game has no levels
    message: str
    tod_ms: Optional[int] = None
    dt: Optional[datetime] = None


class HeaderAnchor(NamedTuple):
    """A header line that pins a time-of-day log to a real date: the file's line number (1-based, a line whose
    split_line gives a time of day) and the real moment it states, as a timezone-aware datetime."""
    line: int
    when: datetime


@dataclass(frozen=True)
class Match:
    """What a profile found in one line."""
    kind: str
    message: str = ""
    level: str = ""            # overrides the line's own level for the event
    mod: str = ""              # a mod this line names (loader tag, crash report, mixin config ...)
    mod_reason: str = ""       # how it was attributed
    benign: bool = False       # a known-harmless line (explain it in detail["note"])
    detail: dict = field(default_factory=dict)


@dataclass(frozen=True)
class FoundLog:
    profile: str
    role: str
    path: Path
    size: int
    mtime_ns: int
