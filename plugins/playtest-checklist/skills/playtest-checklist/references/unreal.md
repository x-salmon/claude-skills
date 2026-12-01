# Unreal Engine

Confirm paths and flags against the engine version under test.

## Logs
- Packaged or editor project: `<Project>/Saved/Logs/<Project>.log`; earlier runs are kept beside it with timestamps. Packaged builds on Windows often write under `%LOCALAPPDATA%\<Project>\Saved\Logs`.
- Launch with `-log` to open a live log window.
- Log lines carry a category (`LogTemp`, `LogNet`, ...) and a verbosity. A custom category is the best "bad:" anchor because it names the project.
- UE4SS-based mods write their own log (`UE4SS.log`) next to the injector.

## Debug access
- Console: the tilde key, if the build allows it. Useful: `stat fps`, `stat unit`, `stat memory`, `open <map>`.
- Cheats and project-specific commands are defined in source (`UFUNCTION(Exec)`); scaffold lists registered names it can see.

## Load check
- Packaged mods usually go in `Content/Paks/~mods` (or the game's documented folder). Check the pak is mounted: the log prints mounted pak files.
- Version: pak and game build must match; a mismatch often shows as missing assets, not an error.

## Traps
- Test the packaged build, not Play-In-Editor: cooking removes unreferenced assets and changes timing.
- Dedicated server, listen server and standalone behave differently; say which one each check uses.
- Check hitches (frame spikes) as well as average FPS: use `stat unit` and note the worst frame time.
