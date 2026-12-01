"""Turn log stamps into real moments.

Three kinds of log exist:
- full date and time on each line: converted directly (naive stamps are local time, UTC for engines that write
  UTC, or whatever --tz says);
- a time of day only ("[23:59:04]"): DayClock counts midnights into a steady "log time", and an Anchor pins one
  line to a real moment. A header that states a real date for a line ("Log started at ...") is preferred; otherwise
  the newest line = the file's last write time (taken before the copy);
- no times at all: only a window is known (start from a header if there is one, end = last write).
The shift is per file. Never apply one file's correction to another.
"""
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone, tzinfo
from typing import Optional

DAY_MS = 86_400_000
ROLLOVER_MS = DAY_MS // 2      # the clock going back more than 12 h is midnight, not threads writing out of order
SKEW_WARN_MS = 5 * 60_000      # a log clock this far from local time deserves a warning

ANCHOR_MTIME = "mtime"
ANCHOR_EXPLICIT = "explicit"
ANCHOR_HEADER = "header"      # a date the log's own header states for one line
TZ_RE = re.compile(r"^([+-])(\d\d):?(\d\d)$")


class DayClock:
    """Feed time-of-day stamps in file order; get log time back (ms since the log's day 0)."""

    def __init__(self):
        self.day = 0
        self.last_tod = None
        self.first_ms = None
        self.last_ms = None

    def feed(self, tod_ms: int) -> int:
        if self.last_tod is not None and tod_ms < self.last_tod - ROLLOVER_MS:
            self.day += 1
        self.last_tod = tod_ms
        log_ms = self.day * DAY_MS + tod_ms
        if self.first_ms is None:
            self.first_ms = log_ms
        self.last_ms = log_ms if self.last_ms is None else max(self.last_ms, log_ms)
        return log_ms


@dataclass(frozen=True)
class Anchor:
    """Pins a line's log time to a real moment. line=None means "the newest timed line"."""
    kind: str
    epoch_ms: int
    line: Optional[int] = None


def shift_for(anchor: Anchor, newest_log_ms: Optional[int], line_log_ms: Optional[int]) -> int:
    """epoch_ms = log_ms + shift."""
    ref = newest_log_ms if anchor.line is None else line_log_ms
    if ref is None:
        where = "a timed line" if anchor.line is None else f"a timed line at line {anchor.line}"
        raise ValueError(f"cannot anchor the log clock: the log has no {where}")
    shift = anchor.epoch_ms - ref
    # A log with whole-second stamps can't carry the file time's milliseconds; don't invent them.
    return shift - shift % 1000 if ref % 1000 == 0 else shift


def parse_tz(text: Optional[str]) -> Optional[tzinfo]:
    """'utc', 'Z', '+05:30', '-0800' -> a tzinfo; None or 'local' -> None (the PC's zone)."""
    if text is None or text.strip().lower() in ("", "local"):
        return None
    t = text.strip()
    if t.lower() in ("utc", "z"):
        return timezone.utc
    m = TZ_RE.match(t)
    if not m:
        raise ValueError(f"bad time zone '{text}': use utc, local or an offset like +05:30")
    delta = timedelta(hours=int(m.group(2)), minutes=int(m.group(3)))
    return timezone(delta if m.group(1) == "+" else -delta)


def naive_to_epoch_ms(dt: datetime, stamp_tz: str, user_tz: Optional[tzinfo] = None) -> int:
    """A parsed stamp -> UTC epoch ms. Aware stamps are exact; naive ones are UTC (stamp_tz 'utc'), else the
    user's zone, else the PC's."""
    if dt.tzinfo is not None:
        return int(round(dt.timestamp() * 1000))
    if stamp_tz == "utc":
        return int(round(dt.replace(tzinfo=timezone.utc).timestamp() * 1000))
    if user_tz is not None:
        return int(round(dt.replace(tzinfo=user_tz).timestamp() * 1000))
    return int(round(dt.timestamp() * 1000))  # naive: Python reads it as the PC's local time


def iso(epoch_ms: int, tz: Optional[tzinfo] = None) -> str:
    """ISO 8601 with milliseconds and the UTC offset (local time unless tz is given)."""
    dt = datetime.fromtimestamp(epoch_ms / 1000, tz=timezone.utc)
    dt = dt.astimezone(tz) if tz else dt.astimezone()
    return dt.isoformat(timespec="milliseconds")


def clock_skew_ms(shift_ms: int, ref_log_ms: int, tz: Optional[tzinfo] = None) -> int:
    """How far the log's clock runs ahead of local wall time at the reference line, in (-12 h, +12 h]."""
    real = datetime.fromtimestamp((ref_log_ms + shift_ms) / 1000, tz=timezone.utc)
    real = real.astimezone(tz) if tz else real.astimezone()
    local_tod = ((real.hour * 60 + real.minute) * 60 + real.second) * 1000 + real.microsecond // 1000
    skew = ((ref_log_ms % DAY_MS) - local_tod) % DAY_MS
    return skew - DAY_MS if skew > ROLLOVER_MS else skew


def format_skew(ms: int) -> str:
    sign = "+" if ms >= 0 else "-"
    total_s = abs(ms) // 1000
    h, rem = divmod(total_s, 3600)
    return f"{sign}{h}h{rem // 60:02d}m"


def parse_local(text: str, tz: Optional[tzinfo] = None) -> datetime:
    """Parse 'YYYY-MM-DD[ T]HH:MM[:SS[.fff]]' (optionally with Z or +hh:mm); naive means the PC's zone (or tz)."""
    t = text.strip().replace("T", " ", 1)
    zone = None
    m = re.search(r"(Z|[+-]\d\d:?\d\d)$", t)
    if m:
        zone = parse_tz(m.group(1))
        t = t[:m.start()].strip()
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(t, fmt)
            break
        except ValueError:
            continue
    else:
        raise ValueError(f"cannot read time '{text}': use YYYY-MM-DDTHH:MM:SS")
    if zone is not None:
        return dt.replace(tzinfo=zone)
    return dt.replace(tzinfo=tz) if tz else dt.astimezone()
