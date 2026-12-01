"""The contract every game or loader profile implements. See references/adding-a-profile.md."""
import re
from datetime import datetime
from typing import List, Optional

from gamelog.model import HeaderAnchor, LinePrefix, Match, SourceSpec

MONTHS = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}


def tod_ms(h, m, s, ms="0") -> int:
    """Milliseconds since midnight from the pieces of a stamp (ms may be 1-6 fraction digits)."""
    frac = int((str(ms) + "000")[:3])
    return ((int(h) * 60 + int(m)) * 60 + int(s)) * 1000 + frac


def clean(text: str) -> str:
    return re.sub(r"\x1b\[[0-9;]*m", "", text).lstrip("﻿").rstrip()  # strip colour codes some loaders write


def pack(tag: str, msg: str) -> str:
    """Carry a loader tag (a logger name, a mod name) from split_line to match inside the message string."""
    return "\x00%s\x00%s" % (tag, msg) if tag else msg


def unpack(message: str):
    """(tag, message) from pack()."""
    if message.startswith("\x00"):
        _, tag, msg = message.split("\x00", 2)
        return tag, msg
    return "", message


def is_infra_tag(tag: str, infra) -> bool:
    key = re.sub(r"[^a-z0-9]", "", tag.lower())
    return not key or key in {re.sub(r"[^a-z0-9]", "", i.lower()) for i in infra}


class GameProfile:
    name = ""     # short id used on the command line
    title = ""    # human name
    # Names that are the game or its loader, never a mod (matched after lowercasing and dropping punctuation).
    infra_names = ()

    def sources(self) -> List[SourceSpec]:
        raise NotImplementedError

    def sniff(self, filename: str, head_lines: List[str]) -> int:
        """How sure this profile is that a file is its kind of log: 0 = not mine, 100 = certain."""
        return 0

    def prepare(self, spec: SourceSpec, head_lines: List[str]) -> None:
        """Called once per file with its first lines, before parsing (the generic profile detects formats here)."""

    def start_file(self) -> None:
        """A new log begins: forget whatever the previous one taught."""

    def split_line(self, spec: SourceSpec, line: str) -> Optional[LinePrefix]:
        """The line's time, level and message; None for continuation lines (stack frames, wrapped text).

        Continuation lines are never matched on their own: they are attached to the event before them, which is
        how a stack trace stays with its exception and how free text dumped into logs stays out of events."""
        raise NotImplementedError

    def match(self, spec: SourceSpec, level: str, message: str) -> Optional[Match]:
        """The event in one primary line, or None. Keep it cheap: it runs on every line of 100+ MB files.
        Return Match(KIND_TRACE) to say the line is a stack-trace line that split_line could not tell apart."""
        raise NotImplementedError

    def continuation(self, spec: SourceSpec, line: str) -> Optional[Match]:
        """A continuation line that is itself an event (a mod listed under 'Loaded 3 mods:'). Stateful is fine."""
        return None

    def file_start(self, spec: SourceSpec, head_lines: List[str]) -> Optional[datetime]:
        """For logs without per-line times: the start time a header states (naive = local time), if any."""
        return None

    def header_anchor(self, spec: SourceSpec, head_lines: List[str]) -> Optional[HeaderAnchor]:
        """For time-of-day logs: a header that states a real date for one timed line ("Log started at <UTC time>").
        Preferred over the file's last-write time, so a copied or restored log still gets the right dates."""
        return None
