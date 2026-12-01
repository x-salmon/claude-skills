"""Bethesda Papyrus logs (Papyrus.0.log ...): Skyrim, Fallout 4, Starfield and friends.
Lines look like '[11/30/2026 - 12:00:00AM] error: text'; stack lines under 'stack:' are indented and unstamped."""
import re
from datetime import datetime
from typing import List, Optional

from gamelog.model import (
    CLOCK_DATETIME, KIND_ERROR, KIND_SESSION, KIND_TRACE, KIND_WARNING, LinePrefix, Match, SourceSpec,
)
from gamelog.profiles.base import GameProfile, clean

STAMP_RE = re.compile(r"^\[(\d\d)/(\d\d)/(\d{4}) - (\d\d?):(\d\d):(\d\d)(AM|PM)\] ?(.*)$")
LEVEL_RE = re.compile(r"^(error|warning): (.*)$", re.IGNORECASE)
SCRIPT_RE = re.compile(r"""(?:"|\b)([A-Za-z_]\w*)\.psc|\b(?:script|class|type) "?([A-Za-z_][\w:]*)"?""")
STALE_PROPERTY_RE = re.compile(r"Property .* on script .* attached to .* cannot be initialized because the "
                               r"script no longer contains that property")


class BethesdaProfile(GameProfile):
    name = "bethesda"
    title = "Bethesda Papyrus log (Skyrim, Fallout 4, Starfield)"
    infra_names = ("papyrus",)

    def sources(self) -> list:
        return [SourceSpec("papyrus", ("Papyrus.*.log", "Papyrus.log"),
                           ("win:{documents}/My Games/{game}/Logs/Script", "win:{documents}/My Games/{game}/Logs"),
                           CLOCK_DATETIME, description="needs bEnableLogging=1 in the game's ini; Papyrus.0.log is newest")]

    def sniff(self, filename: str, head_lines: List[str]) -> int:
        if any("Papyrus log opened" in ln for ln in head_lines[:10]):
            return 100
        return 80 if re.match(r"papyrus\.\d*\.?log$", filename.lower()) else 0

    def split_line(self, spec, line: str) -> Optional[LinePrefix]:
        m = STAMP_RE.match(clean(line))
        if not m:
            return None
        mo, d, y, h, mi, s, ampm, rest = m.groups()
        hour = int(h) % 12 + (12 if ampm == "PM" else 0)
        try:
            dt = datetime(int(y), int(mo), int(d), hour, int(mi), int(s))
        except ValueError:
            return None
        lv = LEVEL_RE.match(rest)
        if lv:
            return LinePrefix(lv.group(1).lower().replace("warning", "warning"), lv.group(2), dt=dt)
        return LinePrefix("", rest, dt=dt)

    def match(self, spec, level: str, message: str) -> Optional[Match]:
        if message.startswith("Papyrus log opened"):
            return Match(KIND_SESSION, message[:80])
        if message.strip().lower() in ("stack:", "dumping stack"):
            return Match(KIND_TRACE, message)
        if level not in ("error", "warning"):
            return None
        scripts = sorted({a or b for a, b in SCRIPT_RE.findall(message)})
        detail = {"scripts": scripts} if scripts else {}
        if level == "warning" and STALE_PROPERTY_RE.search(message):
            detail["note"] = ("a saved game still holds a property that a removed or updated mod script no longer "
                              "has; harmless unless that mod is still installed")
            return Match(KIND_WARNING, message[:500], "warning", benign=True, detail=detail)
        kind = KIND_ERROR if level == "error" else KIND_WARNING
        return Match(kind, message[:500], level, detail=detail)
