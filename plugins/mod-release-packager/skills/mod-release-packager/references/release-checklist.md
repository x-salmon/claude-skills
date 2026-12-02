# Release checklist

Steps a script cannot do. Tick them before uploading.

## Before packaging

- [ ] Playtest on a clean install of the game with only this mod and its dependencies (a manual test plan helps; see the playtest-checklist skill if installed).
- [ ] `mrp.py check` has no errors; warnings read and decided on.
- [ ] Version bumped once (`bump`), changelog entry written for players, not copied commit subjects.
- [ ] Compatible game/loader versions stated in the README.
- [ ] README has: what it does, install steps, config options, known issues, how to report bugs, credits and licence.
- [ ] No personal names, paths, emails or tokens in any shipped file, including config defaults and logs.
- [ ] Third-party assets (art, audio, code) allow redistribution; credit them.

## Package

- [ ] Release configuration build, DLL present in the zip.
- [ ] `mrp.py package ...` finished; `check --zip` on the result is clean.
- [ ] Unzip the result somewhere new and run the game from it (extract like a player would, or install it with the manager).
- [ ] Record the sha256 next to the release.

## Upload

- [ ] Tag the commit (`v1.3.0`) so the next changelog starts from it.
- [ ] Upload to each platform with its own notes file; paste, then preview.
- [ ] Screenshots or short clip; icon/preview from the checked file.
- [ ] Dependencies and "requires" fields set on the site.
- [ ] After publishing: install from the site's own download once.
- [ ] Update `UpdateKeys`/page ids in the manifest if the site just assigned them (next release).
