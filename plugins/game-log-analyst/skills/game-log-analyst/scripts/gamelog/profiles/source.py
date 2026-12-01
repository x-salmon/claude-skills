"""Source engine console.log (-condebug) and dedicated-server L*.log files, including SourceMod plugin failures and
Garry's Mod style Lua errors."""
import re
from datetime import datetime
from typing import List, Optional

from gamelog.model import (
    CLOCK_DATETIME, KIND_CRASH, KIND_ERROR, KIND_EXCEPTION, KIND_MOD_FAILED, KIND_MOD_MISSING_DEP, KIND_SESSION,
    KIND_SHUTDOWN, KIND_WARNING, LinePrefix, Match, SourceSpec,
)
from gamelog.profiles.base import GameProfile, clean

STAMP_RE = re.compile(r"^L (\d\d)/(\d\d)/(\d{4}) - (\d\d):(\d\d):(\d\d): (.*)$")
FRAME_RE = re.compile(r"^(\s+\S|\s*\d+\. )")
CRASH_RE = re.compile(r"Segmentation fault|\bSys_Error\b|CUtlRBTree overflow|Engine Error: ")
SM_FAIL_RE = re.compile(r'\[SM\] (?:Plugin "?([\w.\-]+?)(?:\.smx)?"? (?:failed to load|could not be loaded)|'
                        r'Unable to load plugin "([\w.\-]+?)(?:\.smx)?")(?:: ?(.*))?$')
LUA_RE = re.compile(r"^\[ERROR\] ")
BENIGN = ((re.compile(r"^Unknown command: "), "a console command the game does not know; ignored"),)


class SourceProfile(GameProfile):
    name = "source"
    title = "Source engine console.log / server logs (SourceMod, Lua addons)"
    infra_names = ("sm", "meta", "engine", "game")

    def sources(self) -> list:
        return [
            SourceSpec("console", ("console.log",), ("game:{game_dir}/*", "game:{game_dir}"), CLOCK_DATETIME,
                       description="client console output written by -condebug (often has no times)"),
            SourceSpec("server", ("L*.log",), ("game:{game_dir}/*/logs", "game:{game_dir}/logs"), CLOCK_DATETIME,
                       description="dedicated server log, every line stamped 'L MM/DD/YYYY - HH:MM:SS:'"),
        ]

    def sniff(self, filename: str, head_lines: List[str]) -> int:
        if any(STAMP_RE.match(ln) for ln in head_lines[:30]):
            return 95
        return 40 if filename.lower() == "console.log" else 0

    def split_line(self, spec, line: str) -> Optional[LinePrefix]:
        line = clean(line)
        m = STAMP_RE.match(line)
        if m:
            mo, d, y, h, mi, s, rest = m.groups()
            try:
                dt = datetime(int(y), int(mo), int(d), int(h), int(mi), int(s))
            except ValueError:
                return None
            return LinePrefix(self._level(rest), rest, dt=dt)
        if not line.strip() or FRAME_RE.match(line):
            return None
        return LinePrefix(self._level(line), line)

    @staticmethod
    def _level(text: str) -> str:
        if re.match(r"^(?:\[ERROR\]|Error\b|ERROR\b)", text):
            return "error"
        return "warning" if re.match(r"^(?:Warning\b|WARNING\b|\[WARNING\])", text) else ""

    def match(self, spec, level: str, message: str) -> Optional[Match]:
        if message.startswith("Log file started"):
            return Match(KIND_SESSION, "server log started")
        if message.startswith("Log file closed"):
            return Match(KIND_SHUTDOWN, message)
        if CRASH_RE.search(message):
            return Match(KIND_CRASH, message[:400], "error")
        sm = SM_FAIL_RE.search(message)
        if sm:
            mod, why = (sm.group(1) or sm.group(2)), (sm.group(3) or "")
            kind = KIND_MOD_MISSING_DEP if re.search(r"(?i)extension|native|not found|dependency", why) else KIND_MOD_FAILED
            return Match(kind, message[:400], "error", mod=mod, mod_reason="SourceMod names it", detail={"why": why})
        if message.startswith("[SM] Exception reported"):
            return Match(KIND_EXCEPTION, message[:400], "error")
        if LUA_RE.match(message):
            return Match(KIND_EXCEPTION, message[:500], "error", detail={"lua": True})
        for rx, note in BENIGN:
            if rx.match(message):
                return Match(KIND_WARNING, message[:300], "warning", benign=True, detail={"note": note})
        if level == "error":
            return Match(KIND_ERROR, message[:500], "error")
        if level == "warning":
            return Match(KIND_WARNING, message[:500], "warning")
        return None
