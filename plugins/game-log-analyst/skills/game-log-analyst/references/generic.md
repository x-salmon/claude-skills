# Generic fallback (`--profile generic`)

Used by `--profile auto` when no specific profile recognizes a file, and available directly for any text log.

## Timestamp detection

The first 200 lines decide the format (at least 3 matching lines, or half of the sample):

| Format | Example | Handling |
|---|---|---|
| ISO date and time | `2026-11-30 12:00:00,123`, `2026-11-30T12:00:00Z`, with optional `[ ]` | exact; a `Z` or offset is honored, otherwise local time (or `--tz`) |
| US date and time | `11/30/2026 12:00:00` (month first) | exact, local time |
| Time of day only | `[12:00:00]`, `12:00:00.123` | midnights counted, anchored on the file's last write |
| none | | no times; only the window is known |

The detected format is shown in `runs.json` as `detected_format`.

## What it flags

- Level words in capitals (`ERROR`, `SEVERE`, `FATAL`, `CRITICAL`, `WARN`, `WARNING`), bracketed levels
  (`[error]`), and leading `Error:`/`Warning:`: error and warning events.
- Exceptions (`java.lang.NullPointerException:`, `SomeError(`), `Traceback (most recent call last):` and
  `Exception in thread`: exception events.
- Crash markers: `Segmentation fault`, `Fatal error`, `Unhandled exception`, `access violation`, `core dumped`,
  `has crashed`, `Crash!!!`, `stack overflow`, `out of memory`, `SIGSEGV`, `SIGABRT`, `kernel panic`.
- Shutdown hints: `shutting down`, `shutdown complete`, `exiting normally`, `clean shutdown`, `application quit`.

## Stack traces

In a timed log any line without a time is a continuation; in an untimed log, indented lines, `at ...`,
`Caused by:`, `... N more` and Python `File "...", line N` are. Continuations attach to the event before them.

## Mods

The generic profile does not know a game's mod loader. Mods are attributed from stack-frame namespaces and file
paths under `mods/`, `plugins/` or `addons/` folders, but only for names you pass with `--mod`.

## Limits

Day-first dates (`30/11/2026`) are not detected and the log is treated as untimed. A log mixing several formats
uses the dominant one. Level detection is word-based, so a message that merely contains `ERROR` is flagged.
