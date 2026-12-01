# Unreal Engine (`--profile unreal`)

## Where the logs are

| OS | Folder |
|---|---|
| Windows | `%LOCALAPPDATA%\<Game>\Saved\Logs\<Game>.log` (older runs: `<Game>-backup-<date>.log`) |
| Windows (crashes) | `%LOCALAPPDATA%\<Game>\Saved\Crashes\<crash-folder>\*.log` |
| Linux | `~/.config/Epic/<Game>/Saved/Logs`, or inside the Steam install |
| macOS | `~/Library/Logs/<Game>` |
| Packaged on Steam | `<steam library>/steamapps/common/<Folder>/<Game>/Saved/Logs` (pass `--steam-name`) |

Pass `--game` with the project name as the folders spell it.

## What it matches

Line shape: `[2026.11.30-12.00.00:123][ 12]LogCategory: Warning: message`. Stamps are **UTC**, so they are
converted to local time directly (no anchoring).

- `LogInit: Engine Version:`: session start.
- `LogExit: Exiting.`: normal shutdown.
- `Error`/`Fatal` level: error; `Warning` level: warning. The log category is kept in `detail.category`.
- `appError called`, `Fatal error!`, `=== Critical error: ===`, `Unhandled Exception:`, `EXCEPTION_ACCESS_VIOLATION`:
  crash. The `[Callstack]` lines that follow are attached as the crash's trace.
- `Mounting pak file .../~mods/Name_P.pak` and `Mounting Project plugin Name`: mod loaded (paks in a mods folder,
  and project plugins).

## Limits

Unreal logs are chatty: expect many `LogStreaming` and `LogTemp` warnings. Triage treats a warning repeated 20+
times while the game kept running as noise. Pak mods rarely appear in stack traces by name (the callstack
shows engine and game symbols), so crash blame for a pak mod usually rests on timing, not attribution.
