"""Unreal Engine Saved/Logs/<Game>.log (and Saved/Crashes). Stamps are UTC: [2026.11.30-12.00.00:123][ 12]LogX: ..."""
import re
from datetime import datetime
from typing import List, Optional

from gamelog.model import (
    CLOCK_DATETIME, KIND_CRASH, KIND_ERROR, KIND_MOD_LOADED, KIND_SESSION, KIND_SHUTDOWN, KIND_TRACE, KIND_WARNING,
    TZ_UTC, LinePrefix, Match, SourceSpec,
)
from gamelog.profiles.base import GameProfile, clean, pack, unpack

STAMP_RE = re.compile(r"^\[(\d{4})\.(\d\d)\.(\d\d)-(\d\d)\.(\d\d)\.(\d\d):(\d{3})\]\[\s*\d+\](.*)$")
CAT_RE = re.compile(r"^(\w+): (?:(Error|Warning|Fatal|Display|Verbose|VeryVerbose|Log): )?(.*)$")
CRASH_RE = re.compile(r"appError called|Fatal error!|=== Critical error: ===|Unhandled Exception: |"
                      r"EXCEPTION_ACCESS_VIOLATION")
PAK_RE = re.compile(r"Mounting pak file .*?[\\/]~?[Mm]ods?[\\/](?:[^\\/]+[\\/])*([^\\/]+?)(?:_P)?\.pak")
PLUGIN_RE = re.compile(r"Mounting Project plugin (\S+)")
LEVELS = {"Error": "error", "Fatal": "error", "Warning": "warning"}


class UnrealProfile(GameProfile):
    name = "unreal"
    title = "Unreal Engine (Saved/Logs/*.log)"
    infra_names = ("unreal", "engine", "core")

    def sources(self) -> list:
        return [SourceSpec(
            "game", ("*.log",),
            ("win:{localappdata}/{game}/Saved/Logs", "win:{localappdata}/{game}/Saved/Crashes/*",
             "linux:{home}/.config/Epic/{game}/Saved/Logs", "mac:{mac_logs}/{game}",
             "game:{game_dir}/{game}/Saved/Logs", "game:{game_dir}/*/Saved/Logs"),
            CLOCK_DATETIME, TZ_UTC, "game log; older runs are kept as <Game>-backup-<date>.log")]

    def sniff(self, filename: str, head_lines: List[str]) -> int:
        head = head_lines[:40]
        if any(STAMP_RE.match(ln) for ln in head):
            return 95
        return 90 if any(ln.startswith("Log file open,") for ln in head) else 0

    def split_line(self, spec, line: str) -> Optional[LinePrefix]:
        m = STAMP_RE.match(clean(line))
        if not m:
            return None
        y, mo, d, h, mi, s, ms, rest = m.groups()
        try:
            dt = datetime(int(y), int(mo), int(d), int(h), int(mi), int(s), int(ms) * 1000)
        except ValueError:
            return None
        c = CAT_RE.match(rest)
        if not c:
            return LinePrefix("", rest, dt=dt)
        cat, lvl, text = c.groups()
        return LinePrefix(LEVELS.get(lvl or "", ""), pack(cat, text), dt=dt)

    def match(self, spec, level: str, message: str) -> Optional[Match]:
        cat, text = unpack(message)
        if "[Callstack]" in text and level == "error":
            return Match(KIND_TRACE, text)
        if CRASH_RE.search(text):
            return Match(KIND_CRASH, (cat + ": " + text)[:500], "error")
        if cat == "LogInit" and text.startswith("Engine Version:"):
            version = text.split(":", 1)[1].strip()
            return Match(KIND_SESSION, "Unreal " + version, detail={"engine_version": version})
        if cat == "LogExit" and text.startswith("Exiting"):
            return Match(KIND_SHUTDOWN, text)
        pak = PAK_RE.search(text)
        if pak:
            return Match(KIND_MOD_LOADED, "", mod=pak.group(1), detail={"kind": "pak"})
        plugin = PLUGIN_RE.search(text)
        if plugin:
            return Match(KIND_MOD_LOADED, "", mod=plugin.group(1), detail={"kind": "project plugin"})
        full = (cat + ": " + text)[:500]
        if level == "error":
            return Match(KIND_ERROR, full, "error", detail={"category": cat})
        if level == "warning":
            return Match(KIND_WARNING, full, "warning", detail={"category": cat})
        return None
