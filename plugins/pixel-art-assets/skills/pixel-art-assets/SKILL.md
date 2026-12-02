---
name: pixel-art-assets
description: Make and check pixel art sprites, icons, tiles and animation frames for games and mods. Claude draws by authoring a character grid (each letter is a palette color), renders it to PNG at native size plus crisp 2x/4x/8x upscales, looks at a contact-sheet preview on checkerboard, light and dark backgrounds, then audits it for off-palette pixels, anti-aliased or semi-transparent edges, near-duplicate colors, mixed or non-integer scale, wrong canvas size, orphan pixels and broken outlines, and repairs them (quantize to a palette, snap back to the native grid, binary alpha, trim, pad). Also packs sprite sheets with a JSON atlas, unpacks them, builds GIF/APNG previews, and extracts or exports palettes (.gpl, .hex, .pal) with built-in openly usable palettes. Use whenever the user wants a sprite, icon, item, tileset, character frame or animation in pixel art, wants an existing PNG checked or cleaned ("is this pixel-perfect", "why is my sprite blurry in engine", "reduce this to the palette", "fix the edges"), or needs a sprite sheet or engine import settings for Unity, Godot, Unreal, GameMaker, Phaser or a game mod. Not for painterly or high-resolution art, 3D models or vector icons.
---

# Pixel art assets

An image model cannot reliably paint a 16x16 sprite, but you can author one exactly: write the grid, one character per pixel. The scripts turn the grid into a PNG, show you the result, and measure the things the eye misses (a stray off-palette pixel, a half-transparent edge, a 3.5x "upscale"). Work as a loop and look at every render.

Run everything through one CLI (Python 3.8+, Pillow; `pip install -r scripts/requirements.txt`):

```
python scripts/pixelart.py <make|check|fix|sheet|anim|preview|palette> ...
```

Paths below are relative to this skill's folder. Use `python3` where `python` is not available.

## Workflow

1. **Pin the brief down before drawing.** Native size (16, 32, 64; match the game's existing assets if there are any), palette (a named one, the game's own, or pick one), outline style, light direction (top-left unless the art already says otherwise), and whether it animates. If the user has existing sprites, run `palette extract` on one and `check` it to learn the house style, then match it.
2. **Author a grid** in a text spec (format below) in a scratch folder, not in the user's project. Use mnemonic letters (`o` outline, `h` highlight, `s` shadow). Keep one shape idea per sprite; fewer, bolder pixels read better. Read `references/pixel-art-rules.md` before a character or anything bigger than 16x16.
3. **Make it:** `python scripts/pixelart.py make gem.txt --out work/ --scales 1,8`
4. **Look at it.** Run `preview` and open the PNG with the image Read tool. Judge it at the small 1x tiles too, since that is what players see.
   `python scripts/pixelart.py preview work/gem.png --out work/preview.png --grid`
5. **Check it:** `python scripts/pixelart.py check work/gem.png --palette sweetie-16 --size 16x16 --min-padding 1`
   Exit code 1 means errors. Use `--strict` to fail on warnings, `--json` for machine-readable output.
6. **Iterate.** Edit the grid (coordinates in findings are native `x,y`, 0-based from top-left), re-make, re-preview. Do not stop at "it passes": passing checks means it is clean, not that it is good. Compare the preview against the brief.
7. **Deliver** the native PNG (what engines should import) and, if useful, an upscaled one for docs. Tell the user the palette used and the engine import settings (`references/engine-import.md`).

For animation: draw frames as `---`-separated grids in one spec (or separate specs), then `anim` for a GIF/APNG to inspect and `sheet pack` for the engine. View the animation's first frames as a preview and compare frames against each other for jitter (a pixel that moves for no reason).

## Spec format (text grid)

```
name: gem              # output file name
palette: sweetie-16    # optional; lets legend values be palette indexes
scales: 1,4            # optional; --scales overrides
. = transparent        # '.' is transparent by default
o = #1a1c2c            # #rgb, #rrggbb or #rrggbbaa
a = #41a6f6
b = 9                  # palette index (needs palette:) or name:index, e.g. pico-8:8
..oooo..
.oaaaao.
oabbbbao
```

- One character per pixel, all rows the same width. No spaces inside rows. `=` and `#` are not usable as pixel characters.
- `---` on its own line starts the next animation frame (same size). Output is `name_00.png`, `name_01.png`, ...
- JSON works too: `{"name":"gem","palette":{"o":"#1a1c2c"},"grid":["oo","oo"],"scales":"1,4"}` (use `"frames": [[...],[...]]` for animation). Pass `-` as the spec to read stdin.
- Errors name the row or the `x,y` of the bad character, so fix exactly what they point to.

## Commands

| Command | Use it to |
|---|---|
| `make SPEC --out DIR [--scales 1,4,8] [--name N]` | render grid to PNG at native size and nearest-neighbor upscales (`name_x4.png`) |
| `check IMG... [--palette P] [--max-colors N] [--size WxH] [--pow2] [--square] [--min-padding N] [--near-dist D] [--orphan-size N] [--scale N] [--strict] [--json]` | audit; see below |
| `fix IMG --out OUT [--downscale auto\|N] [--alpha-threshold T] [--merge-near D] [--palette P] [--trim] [--pad N] [--canvas WxH] [--pot] [--anchor center\|bottom\|topleft] [--upscale N]` | repair; steps run in that order; never overwrites the input |
| `sheet pack F... --out SHEET.png [--cols N \| --tight] [--padding N] [--trim] [--pot] [--duration MS]` | pack frames, write `SHEET.json` atlas |
| `sheet unpack SHEET.png --atlas A.json --out DIR` (or `--cell WxH`) | split a sheet back into frames |
| `anim F... --out A.gif\|A.png [--scale 4] [--duration MS]` (or `--sheet S --atlas A`) | animated GIF or APNG preview |
| `preview IMG... --out P.png [--scale N] [--grid] [--cols N]` | contact sheet to open with the image Read tool |
| `palette list \| show NAME \| extract IMG [--max N] \| export NAME` `[--out F.gpl\|.hex\|.pal]` | built-in palettes, extract from an image, convert formats |

`check` always works on the native grid: if it detects a clean integer upscale it downsamples first and reports native coordinates, so you can check an 8x export directly.

## What `check` reports

| Code | Level | Meaning and usual fix |
|---|---|---|
| `off-palette` | error | pixel color not in the palette; lists hex, count, nearest palette color, coordinates. `fix --palette` or edit the grid |
| `too-many-colors`, `canvas-size`, `canvas-pow2`, `canvas-square` | error | constraint from the options given |
| `scale-irregular`, `scale-nonsquare` | error | image looks upscaled by a non-integer factor, or pixels are not square. Re-export from the native grid; `fix --downscale N` as a last resort |
| `empty` | error | fully transparent |
| `alpha-fringe` | warn | semi-transparent pixels (anti-aliased or blurred edge). `fix --alpha-threshold 128` |
| `near-duplicate` | warn | two colors differ by a few units; usually one color drawn twice. `fix --merge-near 16` |
| `orphan-pixels` | warn | pixels detached from the sprite (8-connected); delete or connect. Intentional sparkles: ignore, or raise `--orphan-size` to also catch 2 px specks |
| `outline-gaps` | warn | most of the silhouette has one outline color but some edge pixels do not |
| `padding`, `mostly-empty` | warn | too little padding for `--min-padding`; sprite fills under a quarter of the canvas |
| info lines | info | scale detected, native size, bounding box and padding, color count, outline state |

Heuristics, not law: a deliberate colored outline, glow, or an isolated spark will trip some warnings. Decide, then say so in your summary instead of silently "fixing" art.

## Rules that keep the output good

- Never let a tool paint for you: `fix --palette` snaps colors without dithering, which is fine for cleanup but will not make a bad drawing good. Fix the grid.
- Always keep the native-size PNG as the source of truth. Upscale only for display; never resize with a smoothing filter (all upscales here are nearest-neighbor).
- Transparent pixels are `alpha 0` and binary alpha is the default for sprites. Only keep soft alpha when the user explicitly wants glow or smoke, and say so.
- Use a named palette and say which one. If the game has a palette, extract it from its art and pass it to `check`.
- Never include real people's art or names; fixtures and examples are invented. Do not copy sprites from existing games.
- Write scratch files outside the user's project (a temp folder) and copy the final PNGs in once the user is happy.

## References

- `references/pixel-art-rules.md`: readability at size, outlines, hue-shifted ramps, anti-aliasing by hand, the classic mistakes (pillow shading, banding, jaggies, orphans, mixels).
- `references/engine-import.md`: Unity, Godot, Unreal, GameMaker, Phaser, LOVE, pygame and mod-loader import settings that keep pixels sharp.
- `references/sheet-formats.md`: the atlas JSON this tool writes, grid vs tight, and how it maps to engine formats.
- `references/palettes.md`: the built-in palettes, where each comes from, and licensing notes.
