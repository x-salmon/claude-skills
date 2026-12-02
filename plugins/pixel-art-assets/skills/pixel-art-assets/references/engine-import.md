# Importing pixel art without blur

Pixel art breaks in engines for the same few reasons: bilinear filtering, texture compression, mipmaps, and camera/rotation that lands sprites on half pixels. Set filtering to nearest, compression off, mipmaps off, and keep the camera aligned to the pixel grid. Always confirm in the engine version you are using, since menus move between versions.

## Unity
- Texture Type: Sprite (2D and UI). Sprite Mode: Single, or Multiple for a sheet (Sprite Editor > Slice > Grid By Cell Size, or import from the atlas values).
- Pixels Per Unit: set to the sprite's native height (or width) for a 1 unit tall sprite, or a project-wide number such as 16 or 32. Keep every sprite in the project on the same PPU.
- Filter Mode: **Point (no filter)**.
- Compression: **None** (compressed formats smear pixels and break flat colors). Generate Mip Maps: off.
- Mesh Type: Full Rect for crisp edges. Max Size: at least the sheet's longest side.
- Camera: use the 2D Pixel Perfect Camera component (Universal RP: `Pixel Perfect Camera`) with Assets PPU equal to your PPU and a reference resolution that is a whole multiple of your art scale.
- Sprite Atlas: set the atlas's own Filter Mode to Point and disable tight packing rotation if sprites distort.

## Godot
- Godot 4: Project Settings > Rendering > Textures > **Default Texture Filter = Nearest** (or set `Texture Filter` per node/CanvasItem).
- Import dock for each PNG: Compress > Mode **Lossless**, Mipmaps off, Fix Alpha Border on (avoids colored halos from premultiplied edges).
- Project Settings > Display > Window > Stretch: Mode `canvas_items` (or `viewport`) and Scale Mode `integer` for whole-number scaling. Enable Rendering > 2D > Snap 2D Transforms to Pixel for clean movement.
- Godot 3: select the image, Import > turn **Filter** off, Mipmaps off; Project Settings > Rendering > Quality > Use Pixel Snap.
- Sprite sheets: AnimatedSprite2D with SpriteFrames (add frames from sprite sheet by cell size) or Sprite2D `Hframes/Vframes`.

## Unreal Engine
- Texture: Texture Group **2D Pixels (unfiltered)**, or set Filter = Nearest manually.
- Compression Settings: **UserInterface2D (RGBA)** (or an uncompressed format). Mip Gen Settings: NoMipmaps. sRGB on for color art.
- Paper2D sprites: Sprite > Pixels Per Unreal Unit consistent across assets; flipbooks from sprite sheets.

## GameMaker
- Game Options > (platform) > Graphics: turn **Interpolate colours between pixels** off. Disable texture-page mipmapping, and keep sprites at integer positions (round x/y).
- Sprites imported as strips: set frame width/height or "Import as strip".

## Phaser / web canvas
- Phaser 3: game config `render: { pixelArt: true }` (nearest filtering, no antialias); keep `roundPixels: true`.
- Plain canvas: `ctx.imageSmoothingEnabled = false;` and CSS `image-rendering: pixelated;` on scaled `<img>`/`<canvas>`.

## LOVE2D, pygame
- LOVE: `love.graphics.setDefaultFilter("nearest", "nearest")` before loading images.
- pygame: scale with `pygame.transform.scale` (nearest), not `smoothscale`.

## Mods and fixed-size game assets
- Match the game's expected texture size exactly. A wrong size is the most common reason a replacement or custom icon does not show.
- Check whether the game wants power-of-two sizes, a specific format (PNG vs DDS/TGA), pre-multiplied alpha, or a specific color space; look at an existing asset of the same kind with `check` to learn its native size and palette.
- Some games scale UI icons non-uniformly or with bilinear filtering that you cannot change; design icons with a 1 px safe margin and slightly bolder shapes in that case.
- Keep the native PNG next to the exported file so the asset can be edited later.
- Check the game or mod loader's rules on distributing replacement art.

## Final-mile troubleshooting
| Symptom | Likely cause |
|---|---|
| Blurry sprite | filter mode bilinear/trilinear; non-integer camera zoom or window scale |
| Edges shimmer when moving | sub-pixel positions; enable pixel snapping or round positions |
| Colored halo around sprite | semi-transparent edge pixels or color bleed; use binary alpha (`fix --alpha-threshold`) and the engine's alpha-border fix |
| Colors slightly off or noisy | texture compression (DXT/ETC) or sRGB/linear mismatch |
| Gaps between tiles | filter bleed from atlas neighbors; add 1 px padding with edge extrusion, or use point filtering and integer positions |
| Sprite looks different sizes | mixed PPU or mixed pixel scale across assets |
