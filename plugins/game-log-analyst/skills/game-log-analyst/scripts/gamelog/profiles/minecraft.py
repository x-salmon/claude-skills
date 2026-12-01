"""Minecraft: Java Edition (client or server) latest.log, crash reports and JVM crash files, with Fabric, Quilt and
Forge mod detection. See references/minecraft.md."""
import re
from datetime import datetime
from typing import List, Optional

from gamelog.model import (
    CLOCK_DATETIME, CLOCK_NONE, CLOCK_TIME_OF_DAY, KIND_CRASH, KIND_ERROR, KIND_EXCEPTION, KIND_MOD_FAILED,
    KIND_MOD_LOADED, KIND_MOD_MISSING_DEP, KIND_MOD_SUSPECT, KIND_MOD_VERSION, KIND_SESSION, KIND_SHUTDOWN,
    KIND_WARNING, TZ_LOCAL, LinePrefix, Match, SourceSpec,
)
from gamelog.profiles.base import MONTHS, GameProfile, clean, tod_ms

TAIL = r"\[([^/\]]{1,64})/(\w+)\](?: \[([^\]]*)\])?:? ?(.*)$"
TOD_RE = re.compile(r"^\[(\d\d):(\d\d):(\d\d)(?:\.(\d{1,3}))?\] " + TAIL)
DT_RE = re.compile(r"^\[(\d\d)([A-Z][a-z]{2})(\d{4}) (\d\d):(\d\d):(\d\d)(?:\.(\d{1,3}))?\] " + TAIL)
FABRIC_LOGGER_RE = re.compile(r"^\(([^)]{1,64})\) (.*)$")
LEVELS = {"warn": "warning", "error": "error", "fatal": "error"}

SESSION_RE = re.compile(r"^(?:Setting user: |Starting minecraft server version |Loading Minecraft \S+ with )")
CRASHED_RE = re.compile(r"#@!@# Game crashed! Crash report saved to: #@!@# (.+)$")
MODLIST_HEADER_RE = re.compile(r"^(?:Loading \d+ mods?:|Fabric Mods:|Quilt Mods:|Mod List:|Forge Mods:)")
FABRIC_MOD_RE = re.compile(r"^\t+- ([\w.\-]+) (\S+)$")
CRASH_MOD_RE = re.compile(r"^\t{2,}(?:[\w.\-]+\|)?([\w.\-]+): ([^\t]+?) (\d[\w.+\-]*)(?: \(.*\))?$")
FORGE_FILE_RE = re.compile(r"Found mod file (\S+?)\.jar of type MOD")
JAR_VERSION_RE = re.compile(r"^(.+?)-(\d[\w.+\-]*)$")
FABRIC_DEP_RE = re.compile(
    r"Mod '(?P<name>[^']+)' \((?P<id>[^)]+)\) (?P<ver>\S+) requires (?P<req>.+?) of '?(?P<dep>[^',]+?)'?, "
    r"(?P<why>which is missing|but only the wrong version is present: (?P<actual>\S+?))!?$")
FORGE_DEP_RE = re.compile(r"Mod ID: '(?P<dep>[^']+)', Requested by: '(?P<name>[^']+)', "
                          r"Expected range: '(?P<req>[^']*)', Actual version: '(?P<actual>[^']*)'")
MIXIN_RE = re.compile(r"(?i)mixin apply (?:for mod (\S+) )?failed ([\w.\-]+?)\.mixins?\.json")
EXC_RE = re.compile(r"\b(?:[a-z_][\w$]*\.)+[A-Z][\w$]*(?:Exception|Error)\b")
CRASH_FRAME_RE = re.compile(r"^(\s+at |\s+\.\.\. \d+ more|\s+\.\.\. \d+ common|Caused by:)")
CRASH_EXC_RE = re.compile(r"^[\w.$]+(?:Exception|Error)\b(?::.*)?$")
BENIGN = (
    (re.compile(r"^Ambiguity between arguments"), "Brigadier command-tree warning that mods trigger routinely; "
                                                  "the commands still work"),
    (re.compile(r"^Unable to play unknown soundEvent"), "a mod or pack references a sound that does not exist; "
                                                        "only that sound is silent"),
)


class MinecraftProfile(GameProfile):
    name = "minecraft"
    title = "Minecraft: Java Edition (latest.log, crash reports; Fabric, Quilt, Forge)"
    infra_names = ("minecraft", "fabricloader", "fabric", "forge", "neoforge", "quilt", "mixin", "modlauncher")

    def __init__(self):
        self._session = False
        self._modlist = False

    def sources(self) -> list:
        logs = ("win:{appdata}/.minecraft/logs", "linux:{home}/.minecraft/logs", "mac:{mac_support}/minecraft/logs",
                "win:{appdata}/PrismLauncher/instances/*/minecraft/logs",
                "win:{appdata}/PrismLauncher/instances/*/.minecraft/logs",
                "linux:{xdg_data}/PrismLauncher/instances/*/minecraft/logs",
                "linux:{xdg_data}/PrismLauncher/instances/*/.minecraft/logs",
                "mac:{mac_support}/PrismLauncher/instances/*/minecraft/logs",
                "game:{game_dir}/logs", "game:{game_dir}/minecraft/logs", "game:{game_dir}/.minecraft/logs")
        crashes = tuple(d.replace("/logs", "/crash-reports") for d in logs)
        return [
            SourceSpec("game", ("latest.log", "debug.log"), logs, CLOCK_TIME_OF_DAY, TZ_LOCAL,
                       "client or server log; rewritten each launch, the previous run is gzipped by date"),
            SourceSpec("crash_report", ("crash-*.txt",), crashes, CLOCK_NONE, TZ_LOCAL,
                       "crash report written when the game crashes; its Time: header dates it"),
            SourceSpec("jvm_crash", ("hs_err_pid*.log",), ("game:{game_dir}", "game:{game_dir}/.minecraft"),
                       CLOCK_NONE, TZ_LOCAL, "the Java runtime's own crash file"),
        ]

    def sniff(self, filename: str, head_lines: List[str]) -> int:
        low = filename.lower()
        head = "\n".join(head_lines[:40])
        if low.startswith("hs_err_pid"):
            return 90
        if "---- Minecraft Crash Report ----" in head:
            return 100
        if re.search(r"/(?:INFO|WARN)\] .*(?:Minecraft|Fabric|Forge|Quilt)|Setting user:", head) \
                and (TOD_RE.match(head_lines[0]) if head_lines else False):
            return 90
        if low == "latest.log" and head_lines and TOD_RE.match(head_lines[0]):
            return 40
        return 0

    def start_file(self) -> None:
        self._session = False
        self._modlist = False

    def file_start(self, spec, head_lines: List[str]) -> Optional[datetime]:
        for line in head_lines[:20]:
            m = re.match(r"^Time: (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\s*$", line)
            if m:
                return datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")
        return None

    def split_line(self, spec, line: str) -> Optional[LinePrefix]:
        line = clean(line)
        if spec.role != "game":
            if not line.strip() or CRASH_FRAME_RE.match(line) or line.startswith("\t"):
                return None
            return LinePrefix("", line)
        m = TOD_RE.match(line)
        if m:
            h, mi, s, ms, _thread, level, logger, msg = m.groups()
            return LinePrefix(LEVELS.get(level.lower(), ""), self._pack(logger, msg, level),
                              tod_ms(h, mi, s, ms or "0"))
        m = DT_RE.match(line)
        if m:
            d, mon, y, h, mi, s, ms, _thread, level, logger, msg = m.groups()
            if mon not in MONTHS:
                return None
            dt = datetime(int(y), MONTHS[mon], int(d), int(h), int(mi), int(s), int((ms or "0").ljust(3, "0")) * 1000)
            return LinePrefix(LEVELS.get(level.lower(), ""), self._pack(logger, msg, level), dt=dt)
        return None  # stack-trace and mod-list lines carry no time

    @staticmethod
    def _pack(logger, msg: str, level: str) -> str:
        """Keep the logger with the message (after a marker, so match() can read it)."""
        fabric = FABRIC_LOGGER_RE.match(msg)
        if fabric:
            logger, msg = fabric.group(1), fabric.group(2)
        name = (logger or "").split("/")[0]
        return ("\x00%s\x00%s" % (name, msg)) if name else msg

    def match(self, spec, level: str, message: str) -> Optional[Match]:
        if spec.role == "crash_report":
            return self._crash_report_line(message)
        if spec.role == "jvm_crash":
            if message.startswith("# A fatal error has been detected"):
                return Match(KIND_CRASH, "Java runtime fatal error", "error", detail={"at_file_start": True})
            return None
        logger = ""
        if message.startswith("\x00"):
            _, logger, message = message.split("\x00", 2)
        self._modlist = False
        hints = [logger] if logger else []
        if MODLIST_HEADER_RE.match(message):
            self._modlist = True
            return None
        for rx, note in BENIGN:
            if rx.match(message):
                return Match(KIND_WARNING, message[:300], "warning", benign=True, detail={"note": note})
        crashed = CRASHED_RE.search(message)
        if crashed:
            return Match(KIND_CRASH, "Game crashed; report: " + crashed.group(1), "error",
                         detail={"report": crashed.group(1)})
        if message in ("Stopping!", "Stopping server") or message.startswith("Stopping server"):
            return Match(KIND_SHUTDOWN, message)
        if not self._session and SESSION_RE.match(message):
            self._session = True
            return Match(KIND_SESSION, "game started")  # never keeps the account name
        mixin = MIXIN_RE.search(message)
        if mixin:
            mod = mixin.group(1) or mixin.group(2)
            return Match(KIND_MOD_FAILED, message[:400], "error", mod=mod, mod_reason="mixin config",
                         detail={"why": "a mixin patch could not be applied"})
        dep = self._dependency(message)
        if dep:
            return dep
        forge = FORGE_FILE_RE.search(message)
        if forge:
            stem = forge.group(1)
            jar = JAR_VERSION_RE.match(stem)
            return Match(KIND_MOD_LOADED, "", mod=jar.group(1) if jar else stem,
                         detail={"version": jar.group(2) if jar else "", "file": stem + ".jar"})
        if level == "error":
            kind = KIND_EXCEPTION if EXC_RE.search(message) else KIND_ERROR
            return Match(kind, message[:500], "error", detail={"hints": hints})
        if level == "warning":
            return Match(KIND_WARNING, message[:500], "warning", detail={"hints": hints})
        return None

    def _dependency(self, text: str) -> Optional[Match]:
        m = FABRIC_DEP_RE.search(text)
        if m:
            kind = KIND_MOD_MISSING_DEP if m.group("why") == "which is missing" else KIND_MOD_VERSION
            detail = {"dependency": m.group("dep"), "required": m.group("req"), "mod_version": m.group("ver")}
            if m.group("actual"):
                detail["actual"] = m.group("actual")
            return Match(kind, text.strip()[:400], "error", mod=m.group("name"), mod_reason="dependency error names it",
                         detail=detail)
        m = FORGE_DEP_RE.search(text)
        if m:
            missing = "MISSING" in m.group("actual").upper()
            detail = {"dependency": m.group("dep"), "required": m.group("req"), "actual": m.group("actual")}
            return Match(KIND_MOD_MISSING_DEP if missing else KIND_MOD_VERSION, text.strip()[:400], "error",
                         mod=m.group("name"), mod_reason="dependency error names it", detail=detail)
        return None

    def continuation(self, spec, line: str) -> Optional[Match]:
        line = clean(line)
        dep = self._dependency(line)
        if dep:
            return dep
        if MODLIST_HEADER_RE.match(line.strip()):
            self._modlist = True
            return None
        if spec.role == "crash_report":
            suspect = self._suspect(line.strip())
            if suspect:
                return suspect
        if not self._modlist:
            return None
        m = FABRIC_MOD_RE.match(line)
        if m:
            return Match(KIND_MOD_LOADED, "", mod=m.group(1), detail={"version": m.group(2)})
        m = CRASH_MOD_RE.match(line)
        if m:
            return Match(KIND_MOD_LOADED, "", mod=m.group(2).strip(), detail={"id": m.group(1), "version": m.group(3)})
        return None

    def _crash_report_line(self, text: str) -> Optional[Match]:
        self._modlist = False
        m = re.match(r"^Description: (.+)$", text)
        if m:
            return Match(KIND_CRASH, "Crash report: " + m.group(1), "error", detail={"at_file_start": True})
        suspect = self._suspect(text)
        if suspect:
            return suspect
        if CRASH_EXC_RE.match(text):
            return Match(KIND_EXCEPTION, text[:500], "error", detail={"at_file_start": True})
        return None

    @staticmethod
    def _suspect(text: str) -> Optional[Match]:
        m = re.match(r"^Suspected Mods?: (.+)$", text)
        if not m or m.group(1).strip().lower() == "none":
            return None
        names = [re.sub(r"\s*\(.*?\)\s*$", "", p).strip() for p in m.group(1).split(", ")]
        ids = re.findall(r"\(([^)]+)\)", m.group(1))
        return Match(KIND_MOD_SUSPECT, "Suspected mods: " + m.group(1), "error", mod=names[0],
                     mod_reason="listed under Suspected Mods in the crash report",
                     detail={"suspects": names, "ids": ids, "at_file_start": True})
