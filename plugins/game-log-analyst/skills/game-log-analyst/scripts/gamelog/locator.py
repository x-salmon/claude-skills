"""Where do this game's logs live? Per-engine known paths on Windows, Linux and macOS, Steam libraries and
Proton prefixes, plus Unity's AppData/LocalLow/<Company>/<Game>.

A profile's SourceSpec.search_dirs are templates with an optional OS prefix:
  win:{locallow}/{company}/{game}     Windows (and, through Proton prefixes, Linux Steam installs)
  linux:{xdg_config}/unity3d/{company}/{game}
  mac:{mac_logs}/{company}/{game}
  game:{game_dir}/BepInEx             relative to the game's install folder, on every OS
Variables: appdata, localappdata, locallow, documents, home, xdg_config, xdg_data, mac_support, mac_logs,
game_dir, company, game. A template whose variable is unknown is skipped and reported, never guessed.
A `*` in a path is a glob.
"""
import fnmatch
import glob
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from gamelog.model import FoundLog

VAR_RE = re.compile(r"\{(\w+)\}")
OS_PREFIXES = ("win", "linux", "mac", "game")


@dataclass
class LocateContext:
    os_name: str = ""                      # "windows" | "linux" | "mac"; "" = this machine
    home: Optional[Path] = None
    env: Optional[dict] = None
    steam_libs: Optional[list] = None      # None = look for them
    game: str = ""                         # the game's folder / product name, e.g. "Cool Game"
    company: str = ""                      # Unity company name
    game_dirs: list = field(default_factory=list)   # explicit install folders
    steam_name: str = ""                   # folder name under steamapps/common
    app_id: str = ""                       # narrows Proton prefixes

    def resolved_os(self) -> str:
        if self.os_name:
            return self.os_name
        return {"win32": "windows", "darwin": "mac"}.get(sys.platform, "linux")

    def resolved_home(self) -> Path:
        return Path(self.home) if self.home else Path.home()

    def resolved_env(self) -> dict:
        return os.environ if self.env is None else self.env

    def libs(self) -> list:
        if self.steam_libs is None:
            from gamelog import steam
            self.steam_libs = steam.library_dirs()
        return [Path(p) for p in self.steam_libs]


def _windows_vars(base: Path, env: Optional[dict] = None) -> dict:
    env = env or {}
    return {
        "appdata": Path(env["APPDATA"]) if env.get("APPDATA") else base / "AppData" / "Roaming",
        "localappdata": Path(env["LOCALAPPDATA"]) if env.get("LOCALAPPDATA") else base / "AppData" / "Local",
        "locallow": base / "AppData" / "LocalLow",
        "documents": base / "Documents",
        "home": base,
    }


def _vars_for(ctx: LocateContext, kind: str, prefix: Optional[Path] = None) -> dict:
    """Variable values for a native OS ('windows'|'linux'|'mac') or a Proton prefix user folder."""
    home, env = ctx.resolved_home(), ctx.resolved_env()
    if prefix is not None:
        v = _windows_vars(prefix)
    elif kind == "windows":
        v = _windows_vars(home, env)
    elif kind == "mac":
        v = {"home": home, "mac_support": home / "Library" / "Application Support",
             "mac_logs": home / "Library" / "Logs", "documents": home / "Documents"}
    else:
        v = {"home": home, "documents": home / "Documents",
             "xdg_config": Path(env["XDG_CONFIG_HOME"]) if env.get("XDG_CONFIG_HOME") else home / ".config",
             "xdg_data": Path(env["XDG_DATA_HOME"]) if env.get("XDG_DATA_HOME") else home / ".local" / "share"}
    # Unknown company/game become a glob, so a bare `locate` sweeps every game
    # instead of skipping the per-game folders.
    return {**v, "company": ctx.company or "*", "game": ctx.game or "*"}


def _game_dirs(ctx: LocateContext) -> list:
    dirs = [Path(d) for d in ctx.game_dirs]
    if ctx.steam_name:
        dirs += [lib / "steamapps" / "common" / ctx.steam_name for lib in ctx.libs()]
    if not dirs:  # no game named: look in every installed Steam game
        dirs = [lib / "steamapps" / "common" / "*" for lib in ctx.libs()]
    return dirs


def _proton_users(ctx: LocateContext) -> list:
    pattern = ctx.app_id or "*"
    out = []
    for lib in ctx.libs():
        out += [Path(p) for p in sorted(glob.glob(
            str(lib / "steamapps" / "compatdata" / pattern / "pfx" / "drive_c" / "users" / "steamuser")))]
    return out


def _fill(template: str, values: dict):
    """(path, None) or (None, name of the first missing variable)."""
    missing = [n for n in VAR_RE.findall(template) if not values.get(n)]
    if missing:
        return None, missing[0]
    return VAR_RE.sub(lambda m: str(values[m.group(1)]), template), None


def _needs(missing: str) -> str:
    return "needs --company" if missing == "company" else "needs --game"


def candidate_dirs(templates, ctx: LocateContext):
    """(dirs, skipped): dirs = [(origin, path text)], skipped = [(template, why)]."""
    me = ctx.resolved_os()
    dirs, skipped, seen = [], [], set()

    def add(origin, text):
        key = os.path.normcase(os.path.normpath(text))
        if key not in seen:
            seen.add(key)
            dirs.append((origin, text))

    for tpl in templates:
        head, _, rest = tpl.partition(":")
        if head not in OS_PREFIXES:
            head, rest = "any", tpl
        if head == "game":
            roots = _game_dirs(ctx)
            if not roots:
                skipped.append((tpl, "needs --game-dir or --steam-name"))
                continue
            for root in roots:
                text, missing = _fill(rest, {"game_dir": root, "company": ctx.company or "*",
                                             "game": ctx.game or "*"})
                if text:
                    add("game folder", text)
                else:
                    skipped.append((tpl, _needs(missing)))
            continue
        kind = {"win": "windows", "linux": "linux", "mac": "mac"}.get(head, me)
        if kind == me:
            text, missing = _fill(rest, _vars_for(ctx, kind))
            if text:
                add("this PC", text)
            else:
                skipped.append((tpl, _needs(missing)))
        if head == "win" and me == "linux":  # Proton keeps a Windows home inside each Steam app's prefix
            for user in _proton_users(ctx):
                text, missing = _fill(rest, _vars_for(ctx, "windows", prefix=user))
                if text:
                    add("Proton prefix " + user.parent.parent.parent.parent.name, text)
    return dirs, skipped


def _expand(text: str) -> list:
    return sorted(glob.glob(text)) if "*" in text or "?" in text else [text]


SNIFF_BYTES = 64 * 1024
SNIFF_LINES = 200


def _content_matches(profile, path: Path) -> bool:
    """File names collide across games (debug.log, L*.log), so confirm by content.
    Empty or unreadable files (e.g. locked by the running game) are kept: we can't tell."""
    from gamelog.profiles import detect_profile
    try:
        with open(str(path), "rb") as fh:
            head = fh.read(SNIFF_BYTES).decode("utf-8", errors="replace").splitlines()[:SNIFF_LINES]
    except OSError:
        return True
    if not any(line.strip() for line in head):
        return True
    return detect_profile(path.name, head).name == profile.name


def find_in_dirs(profile, dirs) -> List[FoundLog]:
    """Files in the given directories that the profile's sources match."""
    found, seen = [], set()
    for spec in profile.sources():
        for d in dirs:
            for real in _expand(str(d)):
                try:
                    names = sorted(os.listdir(real))
                except OSError:
                    continue
                for name in names:
                    path = Path(real) / name
                    if (any(fnmatch.fnmatch(name.lower(), p.lower()) for p in spec.file_patterns)
                            and path.is_file()):
                        key = os.path.normcase(str(path.resolve()))
                        if key in seen:
                            continue
                        seen.add(key)
                        if not _content_matches(profile, path):
                            continue
                        st = os.stat(str(path))
                        found.append(FoundLog(profile.name, spec.role, path, st.st_size, st.st_mtime_ns))
    return found


def locate(profile, ctx: LocateContext) -> dict:
    """{"found": [FoundLog], "searched": [(origin, dir)], "skipped": [(template, why)]} for one profile."""
    templates = [t for spec in profile.sources() for t in spec.search_dirs]
    dirs, skipped = candidate_dirs(templates, ctx)
    found = find_in_dirs(profile, [d for _, d in dirs])
    found.sort(key=lambda f: f.mtime_ns)
    return {"found": found, "searched": dirs, "skipped": skipped}
