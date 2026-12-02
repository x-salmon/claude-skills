"""A small line-oriented scanner shared by all rules.

It is not a full shell parser. It splits a line into segments (commands joined
by ; && || | &), tokenises words with quote awareness, pulls out redirections,
masks string contents, and tracks bash heredocs and PowerShell here-strings.
Good enough to avoid matching inside strings; honest about being a heuristic.
"""
import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

MASK = "\x01"
RE_REDIR = re.compile(r"(?:\d|&|\*)?(?:<<<|<<-?|>>|>|<)(?:&\d|&-)?")
RE_ENV_ASSIGN = re.compile(r"^[A-Za-z_]\w*=")


@dataclass
class Tok:
    text: str
    raw: str
    start: int
    end: int
    quoted: bool = False
    single: bool = False
    kind: str = "word"  # word | redir


@dataclass
class Seg:
    line: int
    sep: str
    toks: List[Tok]
    start: int
    end: int
    raw: str
    env: List[Tok] = field(default_factory=list)
    words: List[Tok] = field(default_factory=list)
    redirs: List[Tuple[Tok, Optional[Tok]]] = field(default_factory=list)

    @property
    def head(self) -> str:
        if not self.words:
            return ""
        return norm_head(self.words[0].text)

    @property
    def head_tok(self) -> Optional[Tok]:
        return self.words[0] if self.words else None

    @property
    def args(self) -> List[Tok]:
        return self.words[1:]

    def arg_texts(self) -> List[str]:
        return [t.text for t in self.args]


def norm_head(text: str) -> str:
    name = re.split(r"[\\/]", text)[-1].lower()
    for ext in (".exe", ".cmd", ".bat", ".com"):
        if name.endswith(ext):
            return name[: -len(ext)]
    return name


class _Scanner:
    def __init__(self, line: str, lineno: int, shell: str):
        self.line, self.lineno, self.shell = line, lineno, shell
        self.n = len(line)
        self.masked = list(line)
        self.segs: List[Seg] = []
        self.toks: List[Tok] = []
        self.seg_start = 0
        self.sep = ""
        self._reset_word()

    def _reset_word(self):
        self.buf, self.rawbuf = [], []
        self.wstart, self.quoted, self.single, self.started = 0, False, False, False

    def _begin(self, i):
        if not self.started:
            self.started, self.wstart = True, i

    def _end_word(self, i):
        if self.started:
            self.toks.append(Tok("".join(self.buf), "".join(self.rawbuf), self.wstart, i,
                                 self.quoted, self.single))
        self._reset_word()

    def _end_seg(self, i, next_sep):
        self._end_word(i)
        if self.toks:
            self.segs.append(_finish_seg(self.lineno, self.sep, self.toks, self.seg_start, i,
                                         self.line, self.shell))
        self.toks = []
        self.sep = next_sep
        self.seg_start = i + len(next_sep)

    def _quote(self, i, q):
        """Consume a quoted run starting at i; return index after it."""
        self._begin(i)
        self.quoted = True
        self.single = self.single or q == "'"
        shell, line, n = self.shell, self.line, self.n
        self.rawbuf.append(q)
        j = i + 1
        while j < n:
            c = line[j]
            if c == q:
                if shell in ("powershell5", "pwsh") and j + 1 < n and line[j + 1] == q:
                    self.buf.append(q); self.rawbuf.append(q + q)
                    self.masked[j] = self.masked[j + 1] = MASK
                    j += 2
                    continue
                self.rawbuf.append(q)
                return j + 1
            if shell == "bash" and q == '"' and c == "\\" and j + 1 < n and line[j + 1] in '$`"\\':
                self.buf.append(line[j + 1]); self.rawbuf.append(line[j:j + 2])
                self.masked[j] = self.masked[j + 1] = MASK
                j += 2
                continue
            if shell in ("powershell5", "pwsh") and q == '"' and c == "`" and j + 1 < n:
                self.buf.append(line[j + 1]); self.rawbuf.append(line[j:j + 2])
                self.masked[j] = self.masked[j + 1] = MASK
                j += 2
                continue
            self.buf.append(c); self.rawbuf.append(c)
            self.masked[j] = MASK
            j += 1
        return n

    def run(self):
        line, n, shell = self.line, self.n, self.shell
        i = 0
        while i < n:
            c = line[i]
            if c in " \t":
                self._end_word(i); i += 1; continue
            if not self.started and c == "#" and shell != "cmd":
                for k in range(i, n):
                    self.masked[k] = MASK
                break
            if not self.started:
                m = RE_REDIR.match(line, i)
                if m and m.group(0):
                    self._end_word(i)
                    self.toks.append(Tok(m.group(0), m.group(0), i, m.end(), kind="redir"))
                    i = m.end(); continue
            if c == "'" and shell != "cmd" or c == '"':
                i = self._quote(i, c); continue
            esc = {"bash": "\\", "powershell5": "`", "pwsh": "`", "cmd": "^"}[shell]
            if c == esc and i + 1 < n:
                self._begin(i)
                self.buf.append(line[i + 1]); self.rawbuf.append(line[i:i + 2])
                i += 2; continue
            if c in "|&;" and not (shell == "cmd" and c == ";"):
                if c == "&" and shell in ("powershell5", "pwsh") and not self.started and not self.toks:
                    self._begin(i); self.buf.append(c); self.rawbuf.append(c); i += 1
                    self._end_word(i); continue
                if c == ";" and shell == "cmd":
                    pass
                else:
                    op = line[i:i + 2] if line[i:i + 2] in ("&&", "||") else c
                    self._end_seg(i, op); i += len(op); continue
            self._begin(i)
            self.buf.append(c); self.rawbuf.append(c)
            i += 1
        self._end_seg(n, "")
        return self.segs, "".join(self.masked)


def _finish_seg(lineno, sep, toks, start, end, line, shell) -> Seg:
    seg = Seg(lineno, sep, toks, start, end, line[start:end].strip())
    words, i = [], 0
    while i < len(toks):
        t = toks[i]
        if t.kind == "redir":
            tgt = None
            if not re.search(r"&[\d-]$", t.text) and i + 1 < len(toks) and toks[i + 1].kind == "word":
                tgt = toks[i + 1]
                i += 1
            seg.redirs.append((t, tgt))
        else:
            words.append(t)
        i += 1
    if shell == "bash":
        while words and RE_ENV_ASSIGN.match(words[0].text) and not words[0].quoted:
            seg.env.append(words.pop(0))
    if shell in ("powershell5", "pwsh") and words and words[0].text in ("&", ".") and len(words) > 1:
        words = words[1:]
    if shell in ("powershell5", "pwsh") and len(words) > 2 and words[0].text.startswith("$")             and words[1].text in ("=", "+=") and not words[0].quoted:
        words = words[2:]
    seg.words = words
    return seg


@dataclass
class Ctx:
    shell: str
    text: str
    lines: List[str]
    masked: List[str]
    segs: List[Seg]
    body: set
    heredocs: list  # (head, start_line, [(lineno, text)])
    here_issues: list  # (lineno, message)
    filename: str = ""
    is_file: bool = False
    strict: bool = False
    has_crlf: bool = False

    @property
    def lower(self) -> str:
        return self.text.lower()

    def code_lines(self):
        for i, (raw, m) in enumerate(zip(self.lines, self.masked), 1):
            if i not in self.body:
                yield i, raw, m


def _blank_block_comments(text: str) -> str:
    return re.sub(r"<#.*?#>", lambda m: re.sub(r"[^\n]", " ", m.group(0)), text, flags=re.S)


def build_ctx(text: str, shell: str, filename: str = "", is_file: bool = False,
              strict: bool = False) -> Ctx:
    has_crlf = "\r\n" in text or (text.count("\r") > 0 and "\n" not in text)
    clean = text.replace("\r\n", "\n").replace("\r", "\n")
    if shell in ("powershell5", "pwsh"):
        clean = _blank_block_comments(clean)
    lines = clean.split("\n")
    raw_lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    segs: List[Seg] = []
    masked: List[str] = []
    body: set = set()
    heredocs: list = []
    issues: list = []
    pending = None  # bash heredoc: [delim, dash, head, start, lines]
    here = None  # ps here-string: [start]
    for no, line in enumerate(lines, 1):
        if pending:
            delim, dash, head, start, blines = pending
            body.add(no); masked.append(MASK * len(line))
            if (line.lstrip("\t") if dash else line) == delim:
                heredocs.append((head, start, blines)); pending = None
            else:
                blines.append((no, raw_lines[no - 1]))
            continue
        if here is not None:
            body.add(no); masked.append(MASK * len(line))
            if re.match(r"^['\"]@", line):
                here = None
                rest = line[2:]
                if rest.strip():
                    s, _ = _Scanner("X" + rest, no, shell).run()
                    segs.extend(s)
            elif re.match(r"^\s+['\"]@", line):
                issues.append((no, "indented here-string terminator"))
            continue
        scan_line = line
        if shell in ("powershell5", "pwsh") and re.search(r"@['\"]\s*$", line):
            scan_line = re.sub(r"@['\"]\s*$", "@", line)
            here = no
        s, m = _Scanner(scan_line, no, shell).run()
        if shell == "cmd" and re.match(r"\s*(rem\b|::)", line, re.I):
            s, m = [], MASK * len(line)
        segs.extend(s)
        masked.append(m)
        if shell == "bash":
            for sg in s:
                for tok, tgt in sg.redirs:
                    if tok.text.startswith("<<") and not tok.text.startswith("<<<") and tgt:
                        pending = [tgt.text, tok.text.endswith("-"), sg.head, no, []]
    if here is not None:
        issues.append((here, "unterminated here-string (no closing at column 0)"))
    return Ctx(shell, text, raw_lines, masked, segs, body, heredocs, issues, filename,
               is_file, strict, has_crlf)
