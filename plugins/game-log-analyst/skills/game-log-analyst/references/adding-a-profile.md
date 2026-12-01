# Adding a profile

A profile teaches the analyzer one game's or loader's log format. Start with the `generic` profile: if it already
gives useful events, you may not need one. Add a profile when you need per-game knowledge: where the log lives,
which lines are known harmless, how mods are listed, or what a crash looks like.

## Steps

1. Collect a short real log (keep it private) and write an **invented** fixture from its shapes: fake player names
   ("Player1"), fake paths (`C:\Users\player`), fake mod names. Never commit a real log.
2. Create `scripts/gamelog/profiles/<name>.py` with a `GameProfile` subclass (see `profiles/base.py`).
3. Register it in `scripts/gamelog/profiles/__init__.py` (add the class to `SPECIFIC`).
4. Add the fixture under `tests/fixtures/<name>/`, a test in `tests/test_profiles.py`, and a locator test in
   `tests/test_locator.py` if you added search folders.
5. Add `references/<name>.md` and a row in the table in `SKILL.md`.

## The contract

```python
class MyProfile(GameProfile):
    name = "mygame"                     # --profile mygame
    title = "My Game (output_log.txt)"
    infra_names = ("mygame", "engine")  # tags that are the game, never a mod

    def sources(self):
        return [SourceSpec("game", ("output_log.txt",),
                           ("win:{appdata}/{game}/logs", "game:{game_dir}/logs"),
                           clock=CLOCK_TIME_OF_DAY)]

    def sniff(self, filename, head_lines):   # 0 = not mine .. 100 = certain; used by --profile auto
        ...

    def split_line(self, spec, line):        # LinePrefix(level, message, tod_ms=..., dt=...) or None
        ...                                  # None = continuation line (stack frame, wrapped text)

    def match(self, spec, level, message):   # Match(kind, message, level, mod=..., benign=..., detail=...) or None
        ...
```

- **split_line** returns the line's time (`tod_ms` for a time of day, `dt` for a datetime, neither for logs with
  no times), its level and the message. Return `None` for continuation lines: they are attached to the event
  before them as `detail.trace`, and never matched on their own. This keeps pasted chat or script text out of the
  events. To carry a loader tag or logger name into `match`, use `pack(tag, msg)` / `unpack(message)`.
- **match** returns an event or `None`. Use the shared kinds (`KIND_ERROR`, `KIND_EXCEPTION`, `KIND_CRASH`,
  `KIND_MOD_LOADED`, `KIND_MOD_FAILED`, `KIND_MOD_MISSING_DEP`, `KIND_MOD_VERSION`, `KIND_SESSION`,
  `KIND_SHUTDOWN` ...) so triage and timelines work across games. Return `Match(KIND_TRACE)` for a stack line that
  `split_line` could not tell apart (Unreal's `[Callstack]` lines). Set `benign=True` with `detail["note"]` for a
  line you are sure is harmless; say why in the note. Keep it cheap, it runs on every line.
- **mod** on a `Match`: only set it when the line itself names the mod (a loader tag, a crash report's suspect
  list, a "failed to load [X]" message). Stack-trace and file-path attribution is done for you against the mods
  the log lists (`KIND_MOD_LOADED`) and any `--mod` names.
- **continuation(spec, line)** may turn an indented line into an event (a mod listed under "Loaded 3 mods:").
- **file_start(spec, head_lines)** gives a start time for logs with no per-line times (a header date).
- **header_anchor(spec, head_lines)** for time-of-day logs whose header states a real date for one timed line
  (SMAPI's `Log started at ... UTC`): return `HeaderAnchor(line, when)` with the 1-based line number (its
  `split_line` must give a time of day) and a timezone-aware datetime. The extractor prefers it over the file's
  last-write time, records anchor kind `header`, and an explicit `--anchor` still wins. Return `None` when the
  header has no usable date (MelonLoader, Minecraft and BepInEx banners carry none or are handled by `file_start`).
- **prepare / start_file** reset or set up per-file state. Keep state on the instance, and never carry it across
  files.
- Search templates (`SourceSpec.search_dirs`): `win:`, `linux:`, `mac:` prefixes, `game:` for paths relative to
  the install folder. Variables: `{appdata} {localappdata} {locallow} {documents} {home} {xdg_config} {xdg_data}
  {mac_support} {mac_logs} {game_dir} {company} {game}`. Windows templates are also tried inside Proton prefixes.
- Time zone: stamps are the PC's local time unless the source says `tz=TZ_UTC`.

## Rules

- Whitelist line shapes; do not extract free text, chat or account names.
- Truncate messages (the extractor caps them at 500 characters).
- Do not claim certainty you do not have: if you are unsure of a loader's exact wording, match loosely and note
  it in the reference file.

## Check against real logs

Invented fixtures only prove the shapes you remembered. Before trusting a profile, run it on two or three real public
logs (for example attachments in a mod's issue tracker), kept outside the repo, and compare by hand: recognised as the
right profile (users paste header-less excerpts and rename files, so `sniff` must not depend on the first line or the
file name alone), error and warning counts, crash verdict, blamed mod, timestamps. Then copy only the *format* into a
short invented fixture and a test. Never commit the real log or a line from it.
