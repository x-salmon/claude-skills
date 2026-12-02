import json
import struct
import sys
import zlib
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "scripts"))


def make_png(w, h):
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + b"\x00\x00\x00" * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def make_jpeg(w, h):
    sof = b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, h, w, 1) + b"\x01\x11\x00"
    app = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    return b"\xff\xd8" + app + sof + b"\xff\xd9"


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8", newline="")
    return path


CHANGELOG = """# Changelog

## [Unreleased]

## [1.2.3] - 2026-01-01
### Added
- First lantern.

[Unreleased]: https://example.invalid/glow/compare/v1.2.3...HEAD
[1.2.3]: https://example.invalid/glow/releases/tag/v1.2.3
"""

CSPROJ = """<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <AssemblyName>GlowLanterns</AssemblyName>
    <Version>1.2.3</Version>
    <AssemblyVersion>1.2.3.0</AssemblyVersion>
  </PropertyGroup>
</Project>
"""

PLUGIN_CS = """using BepInEx;
namespace GlowLanterns {
  [BepInPlugin("com.exampleauthor.glowlanterns", "GlowLanterns", PluginVersion)]
  public class Plugin : BaseUnityPlugin {
    public const string PluginVersion = "1.2.3";
  }
}
"""


def ts_manifest(**over):
    d = {"name": "GlowLanterns", "version_number": "1.2.3", "website_url": "https://example.invalid/glow",
         "description": "Lanterns that glow.", "dependencies": ["BepInEx-BepInExPack-5.4.2100"]}
    d.update(over)
    return json.dumps(d, indent=2)


@pytest.fixture
def ts_mod(tmp_path):
    """Thunderstore + BepInEx mod, all versions consistent at 1.2.3."""
    r = tmp_path / "GlowLanterns"
    write(r / "manifest.json", ts_manifest())
    write(r / "icon.png", make_png(256, 256))
    write(r / "README.md", "# GlowLanterns\n\nLanterns that glow. Version: 1.2.3\n")
    write(r / "CHANGELOG.md", CHANGELOG)
    write(r / "GlowLanterns.csproj", CSPROJ)
    write(r / "src" / "Plugin.cs", PLUGIN_CS)
    write(r / "plugins" / "GlowLanterns.dll", b"MZ\x00fake")
    return r


@pytest.fixture
def smapi_mod(tmp_path):
    r = tmp_path / "GlowLanterns"
    write(r / "manifest.json", json.dumps({
        "Name": "Glow Lanterns", "Author": "ExampleAuthor", "Version": "2.0.0",
        "Description": "Glowing lanterns.", "UniqueID": "ExampleAuthor.GlowLanterns",
        "EntryDll": "GlowLanterns.dll", "MinimumApiVersion": "4.0.0",
        "UpdateKeys": ["Nexus:1234"]}, indent=2))
    write(r / "GlowLanterns.dll", b"MZ\x00fake")
    write(r / "assets" / "lantern.png", make_png(16, 16))
    write(r / "README.md", "# Glow Lanterns\n")
    return r
