# privacy-check

A Claude Code skill that checks a skill, plugin or repo for anything that
shouldn't go public, before you publish it.

It has two halves:

- **A scanner** (`scripts/privacy_check.py`, Python 3.8+, standard library only)
  that finds emails, real home paths, secrets, real-looking logs, public IPs,
  Steam/Discord IDs, phone numbers, committed binaries, GPS-tagged photos,
  eval/fixture folders, git author emails and secrets in git history.
- **A judgment pass** (in `SKILL.md`) for what a scanner can't see: employer or
  client work, fixtures derived from private data, personal project names,
  internal URLs. It ends with a publish / don't-publish verdict and fixes.

It never edits your files unless you ask.

## Use

Ask Claude "is this safe to publish?" in the folder, or run the scanner directly:

```
python scripts/privacy_check.py path/to/folder --git-history
python scripts/privacy_check.py path/to/folder --json
```

| Option | Meaning |
|---|---|
| `--git-history` | also scan commit author emails and `git log -p` for secrets |
| `--denylist FILE` | private terms, one per line, matched case-insensitively |
| `--no-default-denylist` | skip `~/.config/privacy-check/denylist.txt` |
| `--allow ENTRY` | accept a finding: `fp:HASH`, `rule:NAME`, `GLOB` or `GLOB:RULE` |
| `--json` | machine-readable output |

Exit code: `0` no high findings, `1` at least one high finding, `2` bad usage.

## Denylist

Put your own names, employers, clients, machine names and private project names
in `~/.config/privacy-check/denylist.txt`, one per line (`#` for comments). It
stays on your machine. The scanner prints only a masked snippet of a match,
never the list.

## Accepting findings

Each finding prints an `accept:` fingerprint. Put entries in a
`.privacy-check-allow` file in the scanned folder (one per line), or pass
`--allow`. Accepted findings are counted in the summary, not hidden.

## Safety

The scanner is read-only. For git it only runs `rev-parse`, `ls-files` and `log`,
with `core.fsmonitor=false` and `--no-optional-locks` (and `--no-textconv
--no-ext-diff` for history), so scanning an untrusted repo does not run its
filters.

## Tests

```
python -m pytest tests -q
```

Tests build temporary folders with invented findings (assembled by string
concatenation so this repo never contains a complete token) and clean controls
that must not be flagged.

See `references/patterns.md` and `references/judgment-checklist.md`.
