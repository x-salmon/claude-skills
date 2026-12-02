"""Shared data types for skill-linter: findings, severities and the report."""
from dataclasses import dataclass, field, asdict

ERROR = "error"
WARN = "warn"
INFO = "info"
SEVERITIES = (ERROR, WARN, INFO)
SEVERITY_RANK = {ERROR: 2, WARN: 1, INFO: 0}


@dataclass
class Finding:
    rule: str
    severity: str
    message: str
    path: str = ""          # path relative to the lint root, forward slashes
    line: int = 0           # 1-based, 0 when not applicable
    hint: str = ""

    def to_dict(self):
        return asdict(self)


@dataclass
class Report:
    root: str
    kind: str
    findings: list = field(default_factory=list)
    budget: dict = field(default_factory=dict)
    skills: list = field(default_factory=list)   # names of linted skills

    def add(self, rule, severity, message, path="", line=0, hint=""):
        self.findings.append(Finding(rule, severity, message, path, line, hint))

    def counts(self):
        out = {s: 0 for s in SEVERITIES}
        for f in self.findings:
            out[f.severity] += 1
        return out

    def sort(self):
        self.findings.sort(key=lambda f: (f.path, -SEVERITY_RANK[f.severity], f.line, f.rule))

    def to_dict(self):
        return {
            "root": self.root,
            "kind": self.kind,
            "skills": self.skills,
            "summary": self.counts(),
            "budget": self.budget,
            "findings": [f.to_dict() for f in self.findings],
        }
