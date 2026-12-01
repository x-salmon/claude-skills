"""Fallback for any log no profile claims. Detects the timestamp format from the first lines, flags ERROR/WARN/
Exception lines, notices crash markers, and keeps stack traces with their exception."""
import re
from datetime import datetime
from typing import List, Optional

from gamelog.model import (
    CLOCK_NONE, KIND_CRASH, KIND_ERROR, KIND_EXCEPTION, KIND_SHUTDOWN, KIND_WARNING, LinePrefix, Match, SourceSpec,
)
from gamelog.clock import parse_tz
from gamelog.profiles.base import GameProfile, clean, tod_ms

OPEN, CLOSE = r"[\[(]?", r"[\])]?"
ISO_RE = re.compile(OPEN + r"(\d{4})-(\d\d)-(\d\d)[T ](\d\d):(\d\d):(\d\d)(?:[.,](\d{1,6}))?\s*(Z|[+-]\d\d:?\d\d)?"
                    + CLOSE + r"[\s:|-]*(.*)$")
US_RE = re.compile(OPEN + r"(\d\d)/(\d\d)/(\d{4})(?:\s*-\s*|\s+)(\d\d):(\d\d):(\d\d)(?:[.,](\d{1,6}))?" + CLOSE
                   + r"[\s:|-]*(.*)$")
TOD_RE = re.compile(OPEN + r"(\d\d):(\d\d):(\d\d)(?:[.,](\d{1,6}))?" + CLOSE + r"[\s:|-]*(.*)$")
FORMATS = ("iso", "us", "tod")

LEVEL_RE = re.compile(r"\b(FATAL|CRITICAL|SEVERE|ERROR|WARNING|WARN)\b")
LEVEL_BRACKET_RE = re.compile(r"(?i)[\[(<](fatal|critical|severe|error|warning|warn)[\])>:]")
LEVEL_LEAD_RE = re.compile(r"^\s*(?i:(error|warning|fatal|exception))\b\s*[:!]")
EXC_RE = re.compile(r"\b(?:[A-Za-z_][\w$]*\.)*[A-Z][\w$]*(?:Exception|Error)\b(?=[:\s(]|$)")
FRAME_RE = re.compile(r"^(\s+\S|\.\.\. \d+ more|Caused by:|at \S)")
UNSTAMPED_STARTS = re.compile(r"^(Traceback \(most recent call last\)|Exception in thread|Unhandled [Ee]xception)")
CRASH_RE = re.compile(
    r"(?i)segmentation fault|fatal error|unhandled exception|access violation|core dumped|has crashed|"
    r"crash!!!|stack overflow|out of memory|sigsegv|sigabrt|fatal signal|\bpanic:|\bkernel panic")
SHUTDOWN_RE = re.compile(r"(?i)\b(shutting down|shutdown complete|exiting normally|clean shutdown|application quit)\b")
LEVELS = {"fatal": "error", "critical": "error", "severe": "error", "error": "error", "exception": "error",
          "warn": "warning", "warning": "warning"}


class GenericProfile(GameProfile):
    name = "generic"
    title = "Any log (timestamp detection plus ERROR/WARN/Exception lines)"

    def __init__(self):
        self._fmt = None

    def sources(self) -> list:
        return [SourceSpec("log", ("*.log", "*.txt", "*.out", "*.log.*"), (), CLOCK_NONE,
                           description="Any text log; the timestamp format is detected from its first lines")]

    def sniff(self, filename: str, head_lines: List[str]) -> int:
        return 1  # the last resort: any profile that recognizes the file scores higher

    def start_file(self) -> None:
        self._fmt = None

    def prepare(self, spec, head_lines: List[str]) -> None:
        sample = [ln for ln in head_lines if ln.strip()]
        best, best_n = None, 0
        for fmt, rx in (("iso", ISO_RE), ("us", US_RE), ("tod", TOD_RE)):
            n = sum(1 for ln in sample if rx.match(ln))
            if n > best_n:
                best, best_n = fmt, n
        self._fmt = best if best_n >= 3 or (best_n >= 1 and best_n >= len(sample) * 0.5) else None

    @property
    def detected_format(self) -> Optional[str]:
        return self._fmt

    def _stamp(self, line: str):
        """(LinePrefix pieces) or None when the line carries no stamp of the detected format."""
        if self._fmt == "iso":
            m = ISO_RE.match(line)
            if not m:
                return None
            y, mo, d, h, mi, s, frac, zone, rest = m.groups()
            dt = datetime(int(y), int(mo), int(d), int(h), int(mi), int(s), int((frac or "0").ljust(6, "0")[:6]))
            if zone:
                dt = dt.replace(tzinfo=parse_tz(zone))
            return None, dt, rest
        if self._fmt == "us":
            m = US_RE.match(line)
            if not m:
                return None
            mo, d, y, h, mi, s, frac, rest = m.groups()
            return None, datetime(int(y), int(mo), int(d), int(h), int(mi), int(s),
                                  int((frac or "0").ljust(6, "0")[:6])), rest
        if self._fmt == "tod":
            m = TOD_RE.match(line)
            if not m:
                return None
            h, mi, s, frac, rest = m.groups()
            return tod_ms(h, mi, s, frac or "0"), None, rest
        return None

    def split_line(self, spec, line: str) -> Optional[LinePrefix]:
        line = clean(line)
        if not line.strip():
            return None
        if self._fmt is None:  # no times in this log: only frames and indented text continue an event
            if UNSTAMPED_STARTS.match(line):
                return LinePrefix(self._level(line), line)
            if FRAME_RE.match(line):
                return None
            return LinePrefix(self._level(line), line)
        try:
            parts = self._stamp(line)
        except ValueError:  # an impossible date such as month 13: not a stamp
            parts = None
        if parts is None:
            return LinePrefix(self._level(line), line) if UNSTAMPED_STARTS.match(line) else None
        tod, dt, rest = parts
        return LinePrefix(self._level(rest), rest, tod, dt)

    @staticmethod
    def _level(text: str) -> str:
        m = LEVEL_RE.search(text) or LEVEL_BRACKET_RE.search(text) or LEVEL_LEAD_RE.match(text)
        return LEVELS.get(m.group(1).lower(), "") if m else ""

    def match(self, spec, level: str, message: str) -> Optional[Match]:
        text = message[:500]
        if CRASH_RE.search(text):
            return Match(KIND_CRASH, text, level or "error")
        if SHUTDOWN_RE.search(text):
            return Match(KIND_SHUTDOWN, text)
        exc = EXC_RE.search(text)
        if exc and (level == "error" or text.lstrip().startswith(exc.group(0)) or UNSTAMPED_STARTS.match(text)):
            return Match(KIND_EXCEPTION, text, "error", detail={"exception": exc.group(0)})
        if UNSTAMPED_STARTS.match(text):
            return Match(KIND_EXCEPTION, text, "error")
        if level == "error":
            return Match(KIND_ERROR, text, level)
        if level == "warning":
            return Match(KIND_WARNING, text, level)
        return None
