"""Godot godot.log (user://logs). Lines carry no times; ERROR/WARNING lines are followed by an 'at:' location."""
import re
from typing import List, Optional

from gamelog.model import (
    CLOCK_NONE, KIND_CRASH, KIND_ERROR, KIND_EXCEPTION, KIND_SESSION, KIND_WARNING, LinePrefix, Match, SourceSpec,
)
from gamelog.profiles.base import GameProfile, clean

HEAD_RE = re.compile(r"^Godot Engine v(\S+)")
ERR_RE = re.compile(r"^(SCRIPT ERROR|USER ERROR|SHADER ERROR|ERROR): (.*)$")
WARN_RE = re.compile(r"^(SCRIPT WARNING|USER WARNING|WARNING): (.*)$")
FRAME_RE = re.compile(r"^(\s+at: |\s+\[\d+\] |\s+GDScript backtrace|\s*$)")
EXIT_NOISE_RE = re.compile(r"still in use at exit|instances leaked at exit|RIDs of type .* leaked")


class GodotProfile(GameProfile):
    name = "godot"
    title = "Godot Engine godot.log"
    infra_names = ("godot", "gdscript", "core", "scene", "servers", "modules", "main", "platform")

    def sources(self) -> list:
        return [SourceSpec(
            "game", ("godot.log", "godot*.log"),
            ("win:{appdata}/Godot/app_userdata/{game}/logs", "win:{appdata}/{game}/logs",
             "linux:{xdg_data}/godot/app_userdata/{game}/logs", "linux:{xdg_data}/{game}/logs",
             "mac:{mac_support}/Godot/app_userdata/{game}/logs", "mac:{mac_support}/{game}/logs"),
            CLOCK_NONE, description="file logging must be enabled in project settings; rotated as godot<date>.log")]

    def sniff(self, filename: str, head_lines: List[str]) -> int:
        if any(HEAD_RE.match(ln) for ln in head_lines[:10]):
            return 95
        low = filename.lower()
        return 60 if low.startswith("godot") and low.endswith(".log") else 0

    def split_line(self, spec, line: str) -> Optional[LinePrefix]:
        line = clean(line)
        return None if FRAME_RE.match(line) else LinePrefix("", line)

    def match(self, spec, level: str, message: str) -> Optional[Match]:
        head = HEAD_RE.match(message)
        if head:
            return Match(KIND_SESSION, message[:120], detail={"engine_version": head.group(1)})
        if "handle_crash: Program crashed" in message:
            return Match(KIND_CRASH, message[:300], "error")
        m = ERR_RE.match(message)
        if m:
            if EXIT_NOISE_RE.search(m.group(2)):
                return Match(KIND_ERROR, message[:500], "error", benign=True,
                             detail={"note": "reported while the game closes; harmless for the run itself"})
            kind = KIND_EXCEPTION if m.group(1) == "SCRIPT ERROR" else KIND_ERROR
            return Match(kind, message[:500], "error", detail={"class": m.group(1)})
        w = WARN_RE.match(message)
        if w:
            if EXIT_NOISE_RE.search(w.group(2)):
                return Match(KIND_WARNING, message[:500], "warning", benign=True,
                             detail={"note": "reported while the game closes; harmless for the run itself"})
            return Match(KIND_WARNING, message[:500], "warning", detail={"class": w.group(1)})
        return None
