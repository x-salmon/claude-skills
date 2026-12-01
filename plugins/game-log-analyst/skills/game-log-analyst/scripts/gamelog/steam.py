"""Find Steam library folders, so the locator can reach a game's install dir and Proton prefixes on any drive."""
import os
import re
from pathlib import Path

_PATH_RE = re.compile(r'^\s*"path"\s+"((?:[^"\\]|\\.)*)"', re.MULTILINE)


def parse_library_folders(vdf_text: str) -> list:
    """The library paths listed in steamapps/libraryfolders.vdf (backslashes are escaped there)."""
    return [Path(m.group(1).replace("\\\\", "\\")) for m in _PATH_RE.finditer(vdf_text)]


def _steam_roots() -> list:
    roots = []
    try:
        import winreg  # Windows only
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            roots.append(Path(winreg.QueryValueEx(key, "SteamPath")[0]))
    except (OSError, ImportError):
        pass  # not Windows, or Steam is not installed for this user
    for var in ("ProgramFiles(x86)", "ProgramFiles"):
        if os.environ.get(var):
            roots.append(Path(os.environ[var]) / "Steam")
    home = Path.home()
    roots += [home / ".steam" / "steam", home / ".local" / "share" / "Steam",
              home / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam",
              home / "Library" / "Application Support" / "Steam"]
    return roots


def library_dirs() -> list:
    """Every Steam library folder that exists on this PC, the main install first."""
    seen, out = set(), []
    for root in _steam_roots():
        candidates = [root]
        try:
            vdf = root / "steamapps" / "libraryfolders.vdf"
            candidates += parse_library_folders(vdf.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            pass  # no vdf at this root
        for lib in candidates:
            key = os.path.normcase(str(lib))
            if key not in seen and (lib / "steamapps").is_dir():
                seen.add(key)
                out.append(lib)
    return out
