# Pixel art rules that matter in practice

## Readability first
- Design for the size it is *displayed at*. A 16x16 item icon has about 100 meaningful pixels. Drop detail until the silhouette alone says what it is.
- Test the silhouette: fill it solid black. If you cannot tell a sword from a key, redraw the shape, not the shading.
- Use the 1x tiles in `preview`. If it only looks good at 8x, it is not done.
- Contrast between sprite and typical backgrounds matters more than palette purity. Check on both the light and dark tiles.
- Bigger canvases do not fix a weak design; they just take longer to draw.

## Canvas and grid
- Pick one native size per asset class (icons 16 or 32, characters 32 or 48, tiles 16 or 32) and keep every asset of that class the same.
- Keep a 1 px transparent margin unless the sprite is a tile that must touch the edges (`check --min-padding 1`).
- One pixel scale per scene. Never mix 1x art with 2x art in the same image ("mixels"); `check` reports non-integer or non-square scale as an error.
- Even-sized sprites cannot be centered on one pixel; if a sprite needs a center pixel (eyes, a gem facet), use an odd width.

## Outlines
- Choose one style and keep it: black outline, dark colored outline, selective outline (lighter where light hits), or none (needs strong value contrast).
- Outline thickness is 1 px. Keep it unbroken unless the break is deliberate (a highlight that "breaks" the outline reads as shine).
- A colored (hue-matched dark) outline looks softer than pure black and usually fits a limited palette better.
- Inner lines can be a darker shade of the fill instead of the outline color to avoid a coloring-book look.

## Color
- Limit the palette first (8-16 colors for a character, 3-5 per material). Reuse colors across materials so the whole sprite feels related.
- Build ramps of 3-5 steps per material and shift hue as you shift value: shadows lean cooler/more saturated (toward blue/purple), highlights lean warmer/lighter (toward yellow). Pure lightness changes look dead and muddy.
- Keep adjacent ramp steps clearly different. If two colors differ by only a few RGB units you cannot see the difference; `check` flags this as `near-duplicate`.
- Avoid pure black (`#000000`) and pure white as defaults; use very dark and very light tinted colors.
- Pick a light direction (top-left is conventional) and stay consistent across the whole set.

## Shading mistakes
- **Pillow shading**: light radiating from the center with shade all around. Shade from one direction instead.
- **Banding**: bands of shade that follow the outline in parallel stripes. Break them with a gap, a bevel, or a different contour.
- **Too many colors for the form**: a 16x16 apple does not need 12 shades.
- **Dithering overuse**: patterned noise at small sizes looks dirty; use it sparingly for gradients on large surfaces, and never as automatic output of a converter.
- **Noise / speckles**: single stray pixels inside a flat area read as dirt. Clean them or make them a deliberate texture.

## Lines and curves
- **Jaggies**: uneven stair-steps on diagonals and curves. Keep run lengths consistent or progressing smoothly (1-1-1, 2-2-2, or 1-2-3), never random (1-3-1-2).
- True 45 degree lines (1-1-1) and 2:1 lines (2-2-2) look cleanest. Curves: lengths grow or shrink gradually.
- Remove "doubles": an L-shaped corner pixel that makes a line two pixels thick at the bend.
- **Orphan pixels**: pixels detached from the shape (`check` finds them). Delete or connect, unless they are sparks.

## Anti-aliasing
- Resizing or exporting with smoothing produces semi-transparent edges and in-between colors. Pixel art needs none of that; the edge is exactly opaque or exactly transparent.
- Manual AA (one in-between pixel on a hard curve) is a legitimate technique but must use palette colors, never alpha. Keep it off outer silhouettes that will sit on unknown backgrounds.

## Animation
- Fewer frames with stronger poses beat many frames of small drift. Walk cycles: 4 or 6 frames; idle: 2 to 4 with 1 px of motion.
- Hold the palette and outline constant across frames; flicker usually means one frame used a slightly different color.
- Keep a fixed anchor (feet on the same row) so the sprite does not wobble; `fix --canvas WxH --anchor bottom` normalizes frames.
- Keep per-frame durations in the atlas; hold key poses longer than in-betweens.

## Icons and items
- Show the object from a consistent angle (front or 3/4) across a set.
- A 1 px highlight and 1 px shadow edge gives volume at tiny sizes.
- Reserve saturated colors for the thing that matters (the gem, the potion), neutral for the rest.

## Hand-off checklist
Native size right, palette named, binary alpha, 1 px margin, no orphans, no near-duplicate colors, preview looks right at 1x on light and dark, exported at native size with no smoothing.
