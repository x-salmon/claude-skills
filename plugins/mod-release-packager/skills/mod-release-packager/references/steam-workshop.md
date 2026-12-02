# Steam Workshop

Steam has no fixed mod file format; each game defines what the content folder holds. The skill only handles the part that is common: the content folder, preview image and text. Limits below are from memory and varied by game and over time; verify in the game's own uploader.

## Items

- **Content folder**: the mod files exactly as the game expects. `package --target workshop` stages them without the preview image and metadata files, with a sha256 list.
- **Preview image**: PNG/JPEG/GIF. The skill warns at 1 MB or more (older/in-game uploaders reject larger; the Steam site accepts bigger) and below 512x512. Keep it inside the folder root as `preview.png` for detection but outside the content folder for upload.
- **Title**: about 128 characters. **Description**: about 8000 characters, Steam markup. The skill warns beyond both.
- **Change note**: separate field per update; `-changenote.txt` is the latest changelog entry.
- **Visibility**: public, friends-only, private, unlisted (0-3 in SteamCMD).

## Steam markup produced

`[h1]-[h3]`, `[b]`, `[i]`, `[strike]`, `[url=...]`, `[list][*]`, `[code]`, `[quote]`, `[hr][/hr]`, `[img]`. Tables are not converted.

## Metadata files the skill reads

- `workshop.json` (convention of this skill, not a Steam format): `title`, `description`, `preview`, `visibility`, `tags`, `publishedfileid`.
- SteamCMD `workshopitem` VDF (`workshop_item.vdf`): `appid`, `publishedfileid`, `contentfolder`, `previewfile`, `visibility`, `title`, `description`, `changenote`. `package --appid N` writes one, with absolute local paths (do not commit it).

## Uncertain

Per-game rules (required tags, allowed extensions, size caps) and current preview-size/dimension limits.
