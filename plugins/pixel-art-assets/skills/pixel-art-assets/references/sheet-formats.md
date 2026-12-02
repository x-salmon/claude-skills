# Sprite sheet formats

## What `sheet pack` writes

`pixelart.py sheet pack f0.png f1.png ... --out sheet.png` writes the sheet and `sheet.json` next to it (or `--atlas path`).

```json
{
  "image": "sheet.png",
  "size": {"w": 24, "h": 16},
  "layout": "grid",
  "padding": 0,
  "frames": [
    {"name": "f0", "x": 0, "y": 0, "w": 8, "h": 8, "duration": 100,
     "trimmed": false, "offset": {"x": 0, "y": 0}, "source_size": {"w": 8, "h": 8}}
  ]
}
```

- `x, y, w, h`: the frame's rectangle inside the sheet, pixels from top-left.
- `duration`: milliseconds. `--duration` sets all; edit the JSON for per-frame timing.
- `offset` and `source_size`: where the (trimmed) rectangle sits inside the original frame. With `trimmed: false` the offset is 0,0 and the rect is the whole frame. Engines that support trimmed frames use these to put the sprite back in place.
- `name`: input file stem; frame order is input order.

## Layouts
- **grid** (default): every cell is the size of the largest frame, `--cols N` columns (default about the square root of the frame count). Easiest for engines that slice by cell size, so use this for animation strips and Godot/Unity "slice by cell size". Round trips exactly with `unpack --cell WxH`.
- **tight** (`--tight`): shelf packing of per-frame rectangles in input order; smaller sheet, needs the atlas to read. Add `--trim` to crop transparent margins (offset/source_size preserve placement). Use for many differently sized sprites.
- `--padding N` leaves N px gaps (use 1 when the engine filters or the sheet will be scaled). `--pot` pads the sheet to power-of-two dimensions.

## Unpack
`sheet unpack sheet.png --atlas sheet.json --out frames/` restores each frame (trimmed frames get their original canvas back). Without an atlas, `--cell WxH` slices a regular grid; sheet dimensions must be an exact multiple.

## Previews
`anim` writes an animated GIF (255 colors + 1-bit transparency, nearest-neighbor upscaled) or APNG (full color and alpha). GIF timing has 10 ms granularity and some viewers clamp very short durations; use APNG for exactness.

## Mapping to engines
- **Unity**: Sprite Mode Multiple + Slice by cell size (grid layout), or write an importer that reads the JSON rects (Unity's y axis starts at the bottom; convert `y_unity = sheet_h - y - h`).
- **Godot**: `Sprite2D` Hframes/Vframes for a grid sheet; `AtlasTexture` regions from the JSON for tight sheets; `SpriteFrames` from the grid, with per-frame durations as relative `duration` multipliers (animation FPS = 1000 / base duration).
- **Phaser**: `this.load.spritesheet(key, url, {frameWidth, frameHeight})` for grid sheets; for tight sheets convert the JSON to Phaser's atlas "hash" format (`frames: {name: {frame: {x,y,w,h}, ...}}`).
- **Aseprite, TexturePacker, LDtk, Tiled**: this atlas is simpler than their formats. Convert with a few lines of script, or import the grid sheet by cell size.

Keep source frames (one PNG each) in the project too. The sheet is a build artifact, not the source.
