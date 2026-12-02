# Built-in palettes

List them with `pixelart.py palette list`. Export with `palette export NAME --out file.gpl` (also `.hex`, `.pal`).

Colors are factual values (a list of RGB triples). The notes below record where each list comes from. If you ship a game that uses a palette, you are responsible for confirming the terms yourself; when in doubt use `mono`, `gray4`, `gray8`, `rgb332`, or one you extracted from your own art.

| Name | Colors | Source and terms |
|---|---|---|
| `sweetie-16` | 16 | Sweetie 16 by GrafxKid, published under CC0 (public domain) on the Lospec palette list. Recommended default for new work. |
| `pico-8` | 16 | The fixed 16-color screen palette of the PICO-8 fantasy console (Lexaloffle). Only the color values are included; this tool is not affiliated with or endorsed by Lexaloffle. Widely reused in games; the name is their trademark. |
| `gameboy` | 4 | Generic four-shade green LCD look (dark green to pale green). Not a specific vendor spec; the values are a common convention. |
| `cga16` | 16 | The standard 16-color RGBI text-mode palette (CGA/EGA/VGA hardware colors, with brown at `#aa5500`). Hardware color values, not creative work. |
| `mono` | 2 | Generated here: black and white. |
| `gray4` | 4 | Generated here: four evenly spaced grays. |
| `gray8` | 8 | Generated here: eight evenly spaced grays. |
| `rgb332` | 256 | Generated here: every 3-3-2 bit RGB combination. Useful as a loose limit rather than a style. |

## Not included (and why)
Popular palettes such as DawnBringer's, Endesga's, Resurrect 64 and Apollo have their own authors and terms that vary or are not clearly stated, so they are not bundled. To use one, download it from its source (for example Lospec as `.hex` or `.gpl`) and pass the file: `check --palette path/to/file.hex`.

## File formats
- `.hex`: one `rrggbb` per line (an optional `#` prefix, `#` or `//` comment lines, commas or spaces also accepted).
- `.gpl`: GIMP/Aseprite/Krita palette, `R G B name` per line.
- `.pal`: JASC-PAL text palette.
- A `.png` can be passed as a palette; its opaque colors are used (`palette extract` does the same and can cap with `--max`).
