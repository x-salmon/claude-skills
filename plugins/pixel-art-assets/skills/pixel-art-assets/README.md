# pixel-art-assets

A Claude Code skill for making and checking pixel art sprites and icons for
games and mods. Claude draws by writing a character grid (each letter is a
palette color), the scripts render it, show it on checkerboard, light and dark
backgrounds so Claude can look at it, and audit it for the problems the eye
misses.

- **make**: text grid or JSON spec to PNG at native size plus nearest-neighbor
  upscales (2x, 4x, 8x). Multi-frame specs for animation.
- **check**: palette compliance with pixel coordinates, anti-aliased or
  semi-transparent edges, near-duplicate colors, mixed or non-integer scale
  (detects the native scale of an upscaled export), canvas size and power of
  two, padding and bounds, orphan pixels, outline consistency.
- **fix**: quantize to a palette (no dithering), snap back to the native grid,
  binary alpha, merge near-duplicate colors, trim, pad, canvas, power of two.
- **sheet / anim**: pack frames into a grid or tight sprite sheet with a JSON
  atlas (rects, durations, trim offsets), unpack, and GIF/APNG previews.
- **preview**: contact sheet on checker, light and dark backgrounds with 1x
  tiles to judge readability.
- **palette**: extract from an image, built-in openly usable palettes
  (Sweetie 16, PICO-8 values, Game Boy style, CGA16, grays), export `.gpl`,
  `.hex`, `.pal`.

## Install

As a plugin from the marketplace, or copy `skills/pixel-art-assets` to
`~/.claude/skills/pixel-art-assets`. Needs Python 3.8+ and Pillow:

```
pip install -r scripts/requirements.txt
```

## Try it

```
cat > gem.txt <<'SPEC'
name: gem
palette: sweetie-16
scales: 1,8
. = transparent
o = #1a1c2c
a = 10
b = 9
w = 12
..oooo..
.oaaaao.
oabbbbao
oabwwbao
oabbbbao
.oaaaao.
..oooo..
........
SPEC
python scripts/pixelart.py make gem.txt --out work
python scripts/pixelart.py check work/gem.png --palette sweetie-16 --size 8x8
python scripts/pixelart.py preview work/gem.png --out work/preview.png --grid
```

Then open `work/preview.png`. `check` exits 1 on errors (2 on bad usage).

## Tests

```
python -m pytest tests -q -p no:cacheprovider
```

Fixtures are generated inside the tests from invented sprites; no real game art
is included.

## Limits

- Checks are heuristics: deliberate colored outlines, glows and sparks can trip
  warnings, and scale detection can be fooled by art whose every run is a
  multiple of a number (use `--scale 1` to force native).
- GIF output has 255 colors plus 1-bit transparency; use APNG for more.
- It does not generate art by itself; Claude authors the grids. Large or
  organic sprites are slow to draw this way and benefit from a human pass.
