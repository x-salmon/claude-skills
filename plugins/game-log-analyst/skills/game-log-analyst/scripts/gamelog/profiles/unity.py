"""Unity Player.log / Player-prev.log (and Editor.log). Lines carry no times; exceptions come with their stack."""
import re
from typing import List, Optional

from gamelog.model import (
    CLOCK_NONE, KIND_CRASH, KIND_ERROR, KIND_EXCEPTION, KIND_SESSION, KIND_WARNING, LinePrefix, Match, SourceSpec,
)
from gamelog.profiles.base import GameProfile, clean, tod_ms

ENGINE_RE = re.compile(r"^Initialize engine version: (\S+)")
EXC_RE = re.compile(r"^(?:[A-Za-z_][\w]*\.)*[A-Z]\w*Exception\b(?=[:\s(]|$)")
FRAME_RE = re.compile(r"^(\s+at |\(Filename:|\s+--- End of|[\w.`<>+]+:[\w.<>+`]+ ?\(.*\)$|\s+\.\.\. )")
# Many games wrap Debug.Log: "[16:33:33] [0] [1.93] [Exception] [Unity | Error] msg" or "[Error  : Source] msg".
LEAD_TIME_RE = re.compile(r"^\[(\d{1,2}):(\d{2}):(\d{2})(?:[.,:](\d{1,3}))?\]\s*")
BRACKET_LEVEL_RE = re.compile(
    r"\[(?:[^\]|]*\|\s*)?(Exception|Error|Fatal|Assert|Warning|Warn)\s*(?:[:|][^\]]*)?\]", re.I)
CRASH_RE = re.compile(r"^(?:Crash!!!|Caught fatal signal|Unhandled Exception:|=* ?Unity crash|Fatal Error)", re.I)
BENIGN = ((re.compile(r"^Fallback handler could not load library"),
           "Unity probes optional native libraries at startup; the game does not need them"),)


class UnityProfile(GameProfile):
    name = "unity"
    title = "Unity Player.log / Editor.log"
    infra_names = ("unityengine", "unity", "assemblycsharp", "mono")

    def sources(self) -> list:
        return [
            SourceSpec("player", ("Player.log", "Player-prev.log"),
                       ("win:{locallow}/{company}/{game}", "linux:{xdg_config}/unity3d/{company}/{game}",
                        "mac:{mac_logs}/{company}/{game}"), CLOCK_NONE,
                       description="player log; rewritten each launch, the previous run becomes Player-prev.log"),
            SourceSpec("editor", ("Editor.log", "Editor-prev.log"),
                       ("win:{localappdata}/Unity/Editor", "linux:{xdg_config}/unity3d/Editor",
                        "mac:{mac_logs}/Unity"), CLOCK_NONE, description="Unity editor log"),
        ]

    def sniff(self, filename: str, head_lines: List[str]) -> int:
        if any(ENGINE_RE.match(ln) for ln in head_lines[:60]):
            return 95
        return 60 if filename.lower() in ("player.log", "player-prev.log") else 0

    def split_line(self, spec, line: str) -> Optional[LinePrefix]:
        line = clean(line)
        if not line.strip() or FRAME_RE.match(line):
            return None
        t = LEAD_TIME_RE.match(line)
        if t:
            h, mi, s, ms = t.groups()
            if int(h) < 24 and int(mi) < 60 and int(s) < 60:
                return LinePrefix("", line[t.end():], tod_ms(h, mi, s, ms or "0"))
        return LinePrefix("", line)

    def match(self, spec, level: str, message: str) -> Optional[Match]:
        m = ENGINE_RE.match(message)
        if m:
            return Match(KIND_SESSION, "Unity " + m.group(1), detail={"engine_version": m.group(1)})
        for rx, note in BENIGN:
            if rx.match(message):
                return Match(KIND_WARNING, message[:300], "warning", benign=True, detail={"note": note})
        if CRASH_RE.match(message):
            return Match(KIND_CRASH, message[:400], "error")
        if EXC_RE.match(message):
            return Match(KIND_EXCEPTION, message[:500], "error", detail={"exception": re.split(r"[:\s(]", message)[0]})
        tag = BRACKET_LEVEL_RE.search(message[:120])
        if tag:
            level = tag.group(1).lower()
            if level in ("exception", "error", "fatal", "assert"):
                kind = KIND_EXCEPTION if level == "exception" else KIND_ERROR
                return Match(kind, message[:500], "error")
            return Match(KIND_WARNING, message[:500], "warning")
        if re.match(r"^(?:ERROR|Error)\b[: ]", message):
            return Match(KIND_ERROR, message[:500], "error")
        if re.match(r"^(?:WARNING|Warning)\b[: ]", message):
            return Match(KIND_WARNING, message[:500], "warning")
        return None
