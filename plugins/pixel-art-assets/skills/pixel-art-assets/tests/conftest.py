import sys
from pathlib import Path

import pytest
from PIL import Image

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "scripts"))

# An invented 8x8 gem. Every fixture below is generated here; no real art.
GEM = [
    "..oooo..",
    ".oaaaao.",
    "oabbbbao",
    "oabwwbao",
    "oabbbbao",
    ".oaaaao.",
    "..oooo..",
    "........",
]
LEGEND = {"o": "#1a1c2c", "a": "#41a6f6", "b": "#3b5dc9", "w": "#f4f4f4", ".": "transparent"}
TEXT_SPEC = """name: gem
scales: 1,4
. = transparent
o = #1a1c2c
a = #41a6f6
b = #3b5dc9
w = #f4f4f4
""" + "\n".join(GEM) + "\n"


@pytest.fixture
def skill_dir():
    return SKILL


@pytest.fixture
def gem_spec():
    return {"name": "gem", "legend": dict(LEGEND), "frames": [list(GEM)]}


@pytest.fixture
def gem_png(tmp_path, gem_spec):
    from px_make import make
    make(gem_spec, tmp_path)
    return tmp_path / "gem.png"


@pytest.fixture
def make_image(tmp_path):
    """Factory: make_image(name, size, {(x, y): rgba}, fill=rgba) -> path."""
    def _make(name, size, pixels=None, fill=(0, 0, 0, 0)):
        img = Image.new("RGBA", size, fill)
        for xy, color in (pixels or {}).items():
            img.putpixel(xy, color)
        path = tmp_path / name
        img.save(path)
        return path
    return _make
