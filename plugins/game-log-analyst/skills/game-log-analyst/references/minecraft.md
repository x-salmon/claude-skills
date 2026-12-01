# Minecraft: Java Edition (`--profile minecraft`)

Covers the client or server `latest.log`, crash reports (`crash-*.txt`) and the JVM's `hs_err_pid*.log`, with
Fabric, Quilt and Forge mod detection.

## Where the logs are

| OS | Folder |
|---|---|
| Windows | `%APPDATA%\.minecraft\logs\latest.log`, `...\crash-reports\` |
| Linux | `~/.minecraft/logs`, `~/.minecraft/crash-reports` |
| macOS | `~/Library/Application Support/minecraft/logs` |
| Prism launcher | `<data>/PrismLauncher/instances/<name>/minecraft/logs` (or `.minecraft/logs`) |
| Other launchers | pass `--log-dir` or `--game-dir <instance folder>` |

`latest.log` is rewritten on each launch; the previous run is gzipped by date (`2026-11-30-1.log.gz`): gunzip it
and pass it with `--file`.

## What it matches

Line shapes: `[12:00:00] [Render thread/INFO]: message` (time of day, anchored on the last write),
`[30Nov2026 12:00:00.123] [main/INFO] [logger/]: message` (Forge, full date), and Fabric's
`(FabricLoader) message`.

- `Setting user:`, `Loading Minecraft X with Fabric Loader`, `Starting minecraft server version`: session start
  (once per file; the account name is never kept).
- `Stopping!`, `Stopping server`: normal shutdown.
- `#@!@# Game crashed! Crash report saved to: ...`: crash, with the report path.
- Fabric `Loading N mods:` then `\t- id version` lines, Forge `Found mod file x-1.0.jar of type MOD`: mods loaded.
- Fabric `Mod 'Name' (id) 1.0 requires ... of 'dep', which is missing!`: missing dependency.
  `... but only the wrong version is present: 2.1.0!`: version mismatch. Forge
  `Mod ID: 'dep', Requested by: 'mod', Expected range: '[1.0,)', Actual version: '[MISSING]'`: the same two.
- `Mixin apply for mod X failed X.mixins.json:...`: mod failed to load (a patch could not be applied).
- `ERROR` level: error, or exception when the line names a Java exception. `WARN`: warning.
  Mods are attributed from the logger name and from stack frames (`at com.author.modid.Class.method(...)`).
- Crash reports: `Description:` is the crash, dated by the `Time:` header; the first exception line and its
  trace are kept; `Suspected Mods:` marks mods the game itself suspects; `Fabric Mods:` lists mods.
- `hs_err_pid*.log`: `A fatal error has been detected by the Java Runtime Environment` is a crash.
- Known harmless: Brigadier `Ambiguity between arguments`, `Unable to play unknown soundEvent`.

## Limits

Forge crash reports list mods in a pipe-separated table that is not parsed; rely on `Suspected Mods` and the
stack trace. Fabric/Forge wording changes between versions, so the dependency patterns are loose. A server log
has the same format as the client log.
