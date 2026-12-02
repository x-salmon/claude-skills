# windows-shell-traps

A Claude Code skill that stops shell commands failing on Windows. It has two halves:

- **A checker** (`scripts/shelltraps.py`, Python 3.8+, standard library only, pure text
  analysis so it runs on any OS). Give it a command or a `.sh`/`.ps1`/`.cmd`/`.bat` file and a
  shell (`bash`, `powershell5`, `pwsh`, `cmd`). It reports each known trap with a rule id,
  severity, an explanation, a corrected command and the evidence behind the rule.
- **References** with symptom -> cause -> fix tables per shell, a bash to PowerShell 5.1
  translation table, and a log of which claims were run on a real Windows machine and which
  were not.

## Traps covered

| Area | Rules |
|---|---|
| Git Bash / MSYS | `MSYS-01..05` (flag and path rewriting, inline code and heredocs, backslashes, `$` in `powershell -Command "..."`), `NULL-01`, `FILE-CRLF-01` |
| PowerShell 5.1 | `PS-AND-01`, `PS-TERNARY-01`, `PS-COALESCE-01`, `PS-NULLCOND-01`, `PS-STDERR-01`, `PS-ENC-01..04`, `PS-JSON-01..02`, `PS-ALIAS-01..04`, `PS-HERE-01`, `PS-BASH-01..07`, `PS-QUOTE-01..03`, `PS-TILDE-01`, `PS-CWD-01`, `NULL-02` |
| cmd / batch | `CMD-AMP-01`, `CMD-CARET-01`, `CMD-PCT-01..02`, `CMD-SET-01`, `CMD-BASH-01`, `NULL-03` |
| Git | `GIT-FSMON-01..02`, `GIT-CRLF-01`, `GIT-LONG-01` |
| Python | `PY-STORE-01`, `PY-ENC-01..02` |
| Files and paths | `LOCK-01..02`, `NAME-01..03`, `PATH-LEN-01`, `PATH-AMP-01` |

`python scripts/shelltraps.py --list-rules` prints them all; `--explain ID` shows one.

## Use

```
python scripts/shelltraps.py --shell bash -c "taskkill /F /PID 12"
python scripts/shelltraps.py deploy.ps1 --json
python scripts/shelltraps.py - --shell cmd < commands.txt
```

| Option | Meaning |
|---|---|
| `-c COMMAND` / file / `-` | what to check (file shell inferred from extension; UTF-16 and BOM files are decoded) |
| `--shell` | `bash`, `powershell5`, `pwsh` or `cmd` |
| `--json` | machine-readable output |
| `--strict` | also run advisory rules (fsmonitor, long paths, `.log` reads, UTF-8 BOM, ...) |
| `--min-severity` | `low` (default), `medium`, `high` |
| `--list-rules`, `--explain ID` | rule catalogue and detail |

Exit code: `0` clean, `1` findings, `2` usage error.

## Limits

The scanner is heuristic: it understands quotes, comments, heredocs and here-strings, but it
does not follow variables, functions or `eval`, and it guesses which PowerShell commands are
native programs. A clean result means "no known trap matched". PowerShell 7 rules are based
on documentation; only Windows PowerShell 5.1, Git Bash and cmd were tested live. See
`references/verification-log.md`.

## Install

As a plugin from the marketplace, or copy `skills/windows-shell-traps` to
`~/.claude/skills/windows-shell-traps`.

## Tests

```
python -m pytest tests -q -p no:cacheprovider
```

Runs on Linux and Windows with no dependencies beyond pytest.
