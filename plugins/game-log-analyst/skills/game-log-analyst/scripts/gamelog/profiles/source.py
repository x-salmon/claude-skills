"""Source engine console.log (-condebug) and dedicated-server L*.log files, including SourceMod plugin failures and
Garry's Mod style Lua errors."""
import re
from datetime import datetime
from typing import List, Optional

from gamelog.model import (
    CLOCK_DATETIME, KIND_CRASH, KIND_ERROR, KIND_EXCEPTION, KIND_MOD_FAILED, KIND_MOD_MISSING_DEP, KIND_SESSION,
    KIND_SHUTDOWN, KIND_TRACE, KIND_WARNING, LinePrefix, Match, SourceSpec,
)
from gamelog.profiles.base import GameProfile, clean

STAMP_RE = re.compile(r"^L (\d\d)/(\d\d)/(\d{4}) - (\d\d):(\d\d):(\d\d): (.*)$")
FRAME_RE = re.compile(r"^(\s+\S|\s*\d+\. )")
CRASH_RE = re.compile(r"Segmentation fault|\bSys_Error\b|CUtlRBTree overflow|Engine Error: ")
SM_FAIL_RE = re.compile(r'\[SM\] (?:Plugin "?([^"]+?)(?:\.smx)?"? (?:failed to load|could not be loaded)|'
                        r'Unable to load plugin "?([^"]+?)(?:\.smx)?")(?:: ?(.*))?$')
SM_EXT_RE = re.compile(r'\[SM\] Unable to load extension "([^"]+?)(?:\.ext)?"(?:: ?(.*))?$')
SM_BLAME_RE = re.compile(r"\[SM\] Blaming: (.+?)(?:\.smx)?$")
SM_TRACE_RE = re.compile(r"\[SM\] (?:Call stack trace:|\s+\[\d+\] )")
SM_ERROR_RE = re.compile(r"\[SM\] (?:Fatal error|Error)\b")
DEPENDENCY_WORDS_RE = re.compile(r"(?i)extension|native|not found|dependency|required")
SRCDS_STDOUT_RE = re.compile(r"srcds_run|Server restart in \d+ seconds|^\[S_API FAIL\]|^Initializing Steam libraries|"
                             r"^Connection to Steam servers successful|^Network: IP \d")
LUA_RE = re.compile(r"^\[ERROR\] ")
BENIGN = ((re.compile(r"^Unknown command: "), "a console command the game does not know; ignored"),)


def _plugin_name(raw: str) -> str:
    """A plugin printed with its subfolder ("folder/name") -> "name"."""
    return re.split(r"[\\/]", raw.strip())[-1].strip()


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
        if any(SRCDS_STDOUT_RE.search(ln) for ln in head_lines[:40]):
            return 60  # a captured srcds_run console: no 'L' stamps, but the startup and wrapper lines are telling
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
        if message.startswith("SourceMod error session started"):
            return Match(KIND_SESSION, "SourceMod error log started")
        if message.startswith("Error log file session closed"):
            return Match(KIND_SHUTDOWN, message[:100])
        sm = SM_FAIL_RE.search(message)
        if sm:
            mod, why = _plugin_name(sm.group(1) or sm.group(2)), (sm.group(3) or "")
            kind = KIND_MOD_MISSING_DEP if DEPENDENCY_WORDS_RE.search(why) else KIND_MOD_FAILED
            return Match(kind, message[:400], "error", mod=mod, mod_reason="SourceMod names it", detail={"why": why})
        ext = SM_EXT_RE.search(message)
        if ext:
            return Match(KIND_MOD_FAILED, message[:400], "error", mod=ext.group(1), mod_reason="SourceMod names it",
                         detail={"why": ext.group(2) or "", "extension": True})
        blame = SM_BLAME_RE.search(message)
        if blame:  # follows "Exception reported"; the plugin SourceMod itself blames
            return Match(KIND_TRACE, message[:200], mod=_plugin_name(blame.group(1)),
                         mod_reason="SourceMod 'Blaming:' line")
        if SM_TRACE_RE.match(message):
            return Match(KIND_TRACE, message[:300])
        if SM_ERROR_RE.match(message):
            return Match(KIND_ERROR, message[:400], "error")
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
