# Git Bash (MSYS2) on Windows

Git Bash is an MSYS2 `bash`. MSYS programs (ls, grep, sed, git's own helpers) see a
POSIX tree (`/tmp`, `/c/Users/...`). Native Windows programs (python.exe, node.exe,
cmd.exe, docker.exe, powershell.exe) do not. The shell bridges the two by **rewriting
command-line arguments** when it starts a native program. Most surprises come from that.

Legend: **[live]** reproduced on the test machine (Windows 10 22H2, Git for Windows 2.52,
MSYS2 bash, Python 3.13, npm 11.7). **[docs]** taken from MSYS2 / Git for Windows
documentation, not run. **[?]** uncertain or only partly reproduced.

## Symptom -> cause -> fix

| Symptom | Cause | Fix |
|---|---|---|
| `cmd /c dir` prints the Windows banner and hangs at a prompt | `/c` is rewritten to the drive path `C:/`, so cmd gets no `/c` and starts interactively **[live]** | `cmd //c dir`, or `MSYS_NO_PATHCONV=1 cmd /c dir` **[live]** |
| `taskkill /F /PID 12` says invalid argument | `/F` becomes `F:/` (single-letter flags are treated as drive roots) **[live for /c, /d]** | `taskkill //F //PID 12` |
| `docker run -v /c/x:/app` mounts the wrong path or fails | `/c/x:/app` is converted as a path list, `/app` becomes `C:/Program Files/Git/app` **[docs; conversion itself live]** | `MSYS_NO_PATHCONV=1 docker run ...` or `-v //c/x://app` |
| `docker exec c ls /tmp` lists the wrong dir | `/tmp` becomes the Windows temp dir before docker sees it **[live: argv showed `C:/Users/.../Temp`]** | `MSYS_NO_PATHCONV=1` or `//tmp` |
| `python script.py --out=/tmp/x` gets `C:/Users/.../Temp/x` | `--opt=/path` and `-I:/path` forms are converted too **[live]** | Intended? fine. Otherwise `MSYS2_ARG_CONV_EXCL='--out='` **[docs]** |
| `python -c "open('/tmp/f','w')"` writes `C:\tmp\f` | Inline code is **not** converted; Python resolves `/tmp` against the current drive root **[live]** | `tempfile.gettempdir()` or pass the path as an argument |
| `python -c "open('/dev/null')"` -> FileNotFoundError | `/dev/null` exists only inside MSYS **[live]** | `os.devnull` |
| `echo x > NUL` leaves a file called `NUL` | NUL is a cmd/Win32 device name, not an MSYS one **[live]** | `> /dev/null`. Remove strays with `rm NUL` (worked here) or `del \\?\C:\path\NUL` **[docs]** |
| `cd C:\Users\example\proj` -> "No such file" | Unquoted `\` is an escape: path became `C:Usersexampleproj` **[live]** | `cd C:/Users/example/proj` or `cd 'C:\Users\example\proj'` |
| `powershell -Command "$x=1; $x"` prints nothing/garbage | bash expands `$x`, `$(...)` and backticks inside double quotes first **[live]** | Single-quote the snippet, or write a `.ps1` and use `-File` |
| Heredoc passed to `python -` has `/tmp` paths that do not work | Heredoc bodies are never converted **[live]** | Use `C:/...`, `os.devnull`, or `$(cygpath -m /tmp)` in an argument |
| Script from Windows checkout fails with `$'\r': command not found` | CRLF line endings (autocrlf=true) **[docs; NOT reproduced: this Git Bash ran CRLF scripts fine, Linux/WSL/Docker will not]** | `*.sh text eol=lf` in `.gitattributes`; `sed -i 's/\r$//' f.sh` |

## The conversion rules, as observed

Tested by running `python -c "import sys; print(sys.argv[1:])" ARGS` **[live]**:

| Argument | Result |
|---|---|
| `/tmp` | `C:/Users/<you>/AppData/Local/Temp` |
| `/c/Users/example` | `C:/Users/example` |
| `/d` | `D:/` |
| `--flag=/tmp` | `--flag=C:/Users/.../Temp` |
| `-I:/tmp` | `-I:C:/Users/.../Temp` |
| `/tmp:/var` | `C:\...\Temp;C:\Program Files\Git\var` (a path list becomes `;`-separated) |
| `"/tmp"` or `'/tmp'` | converted: quoting does **not** protect it |
| `//tmp`, `//d` | `/tmp`, `/d`: a leading double slash is the escape hatch |
| anything inside `python -c "..."`, scripts, heredocs | untouched |

Only arguments to **non-MSYS** executables are converted. `ls /c` and `grep x /tmp/a` never
are.

## Controlling it

- `MSYS_NO_PATHCONV=1` disables conversion for that process tree. Git for Windows' own
  switch **[live: `/tmp /c/Users/example /d` passed unchanged]**. Set per call:
  `MSYS_NO_PATHCONV=1 docker run ...`.
- `MSYS2_ARG_CONV_EXCL` is a `;`-separated list of argument **prefixes** to leave alone;
  `*` means everything **[live: `*` left `/tmp` and `/c/x` alone; the value `/tmp` excluded
  only `/tmp`, while `/c/x` was still converted]**. `MSYS2_ENV_CONV_EXCL` is the same for
  environment variables **[docs]**.
- `//` prefix: `cmd //c`, `//tmp` **[live]**.
- `cygpath -w /tmp` / `cygpath -m /tmp` produce a Windows path you can pass safely **[live: -w gave `C:\Users\...\Temp`]**.

## cmd, PowerShell, Python from Git Bash

- `cmd //c "dir C:\\x"` works. For anything with quotes, write a `.cmd` file instead.
- Never inline a long PowerShell snippet in double quotes. `powershell -NoProfile -File x.ps1`
  avoids both bash expansion and PowerShell 5.1 argument-quoting bugs (see
  `powershell-5.1.md`).
- Python resolves to whatever is first on PATH; see `git-python-files.md`.

## Other facts verified on this machine

- `$MSYSTEM` was `MINGW64`; `/tmp` maps to the Windows temp dir.
- `which -a python` lists real installs before the `WindowsApps` Store stub here, but order
  depends on the machine **[live, machine specific]**.
- Backgrounded long commands in some agent harnesses time out; an accidental interactive
  `cmd` (see first row) will do exactly that.
