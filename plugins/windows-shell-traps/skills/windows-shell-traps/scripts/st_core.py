"""Shared types and the rule registry for windows-shell-traps. Pure stdlib."""
from dataclasses import dataclass, asdict
from typing import Callable, Dict, List, Tuple

SHELLS = ("bash", "powershell5", "pwsh", "cmd")
SEVERITY = {"low": 0, "medium": 1, "high": 2}


@dataclass
class Hit:
    """What a rule function yields: where, what to show, and the corrected text."""
    line: int
    snippet: str
    fix: str = ""
    detail: str = ""


@dataclass
class Rule:
    id: str
    shells: Tuple[str, ...]
    severity: str
    title: str
    why: str
    evidence: str
    func: Callable
    strict: bool = False


@dataclass
class Finding:
    rule: str
    severity: str
    shell: str
    line: int
    snippet: str
    title: str
    message: str
    fix: str
    evidence: str

    def to_dict(self):
        return asdict(self)


RULES: Dict[str, Rule] = {}


def rule(rid, shells, severity, title, why, evidence, strict=False):
    """Register a rule. `strict` rules only run with --strict (advice, not bugs)."""
    shells = SHELLS if shells == "all" else tuple(shells)

    def deco(fn):
        if rid in RULES:
            raise ValueError("duplicate rule id " + rid)
        RULES[rid] = Rule(rid, shells, severity, title, why, evidence, fn, strict)
        return fn
    return deco


def run_rules(ctx) -> List[Finding]:
    out: List[Finding] = []
    for r in RULES.values():
        if ctx.shell not in r.shells or (r.strict and not ctx.strict):
            continue
        for hit in r.func(ctx) or ():
            msg = r.why + ((" " + hit.detail) if hit.detail else "")
            out.append(Finding(r.id, r.severity, ctx.shell, hit.line, hit.snippet.strip(),
                               r.title, msg, hit.fix, r.evidence))
    seen, uniq = set(), []
    for f in sorted(out, key=lambda f: (f.line, -SEVERITY[f.severity], f.rule)):
        key = (f.rule, f.line, f.snippet)
        if key not in seen:
            seen.add(key)
            uniq.append(f)
    return uniq
