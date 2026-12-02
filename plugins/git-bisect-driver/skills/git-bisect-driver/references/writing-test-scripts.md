# Writing test scripts for bisect

## The contract

The script runs with the repository root as its working directory, at the commit
being tested. Its exit status is the verdict:

| Exit | Meaning |
|---|---|
| 0 | good: the bug is absent |
| 125 | skip: this commit cannot be tested (build broken, dependency missing) |
| anything else | bad: the bug is present |

The tool also handles: `--skip-code N` for extra skip codes, `--timeout`, and
`--match REGEX` (output that matches is bad even on exit 0, except after a skip
code). Environment variable `GIT_BISECT_DRIVER=1` is set so scripts can tell.

## Rules

1. **Test one symptom.** Assert the exact failure the user saw. "Suite is green"
   makes any older unrelated failure look like the culprit.
2. **Fast.** The number of runs is about log2(commits) plus two, times `--repeat`.
   Use the narrowest check. Cache nothing in the repo.
3. **Quiet.** One line on failure, nothing on success. The last 1500 characters are
   shown if an end-point check refuses.
4. **Deterministic.** Seed random generators, freeze or inject time, use free ports
   or none, no network. See flaky-tests.md.
5. **Distinguish "broken" from "cannot tell".** A commit that does not compile is
   not the regression. Exit 125 before judging.
6. **Keep it outside the repo.** Checkouts replace tracked files. `--script` copies
   the file to a temp directory automatically; `--cmd` does not.
7. **Absolute paths for helpers.** If the script needs fixtures or helper modules,
   keep them beside the copy source and refer to them by absolute path, or inline
   them. The copy is only the one script file.
8. **No side effects on tracked files.** The probe runs `git reset --hard` after each
   run, but build into a temp or ignored directory (untracked files are not cleaned).

## Templates

Python, with a build step and a specific assertion:

```python
import subprocess, sys

build = subprocess.run(["make", "-s"], capture_output=True, text=True)
if build.returncode != 0:
    sys.exit(125)                      # cannot build: skip

run = subprocess.run(["./app", "--parse", "sample.json"], capture_output=True, text=True, timeout=20)
if "invalid token" in run.stderr:
    print("parser rejects sample.json")
    sys.exit(1)                        # the symptom: bad
sys.exit(0)
```

POSIX shell:

```sh
#!/bin/sh
make -s >/dev/null 2>&1 || exit 125
./app --parse sample.json 2>&1 | grep -q "invalid token" && { echo "parser rejects sample"; exit 1; }
exit 0
```

PowerShell (`.ps1`, run through `powershell -NoProfile -File`):

```powershell
dotnet build -v q 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) { exit 125 }
$out = & .\bin\app.exe --parse sample.json 2>&1
if ($out -match 'invalid token') { Write-Output 'parser rejects sample'; exit 1 }
exit 0
```

Single command with `--cmd` (exit status of the last command is the verdict):

```bash
--cmd "python -m pytest -q -x tests/test_parser.py::test_sample"
```

Note pytest exit codes: 0 passed, 1 failed, 2 interrupted, 5 no tests collected. A
commit where the test does not exist yet reports 5, which counts as bad. Add
`--skip-code 5` when the test was added after the good commit.

## Fixtures

Create fixtures inside the script (a temp dir from `tempfile`/`mktemp`), not by
reading files that only exist in newer commits. If an input exists only in newer
commits, skip: `if not os.path.exists("sample.json"): sys.exit(125)`.

## Checking your script before bisecting

Run it by hand at both ends: `git checkout <good>`, run, expect exit 0;
`git checkout <bad>`, run, expect non-zero. The driver repeats exactly this and
refuses (exit 3) if either is wrong, printing the last output of the failing run.
