"""Report building and rendering for git-bisect-driver."""
from __future__ import annotations

import json

EXIT_FOUND = 0
EXIT_AMBIGUOUS = 1
EXIT_REFUSED = 2
EXIT_ENDS = 3
EXIT_VERIFY = 4
EXIT_ERROR = 5
EXIT_INTERRUPTED = 130


def to_json(report: dict) -> str:
    return json.dumps(report, indent=2, sort_keys=False)


def _commit_lines(c: dict) -> list[str]:
    lines = [f"Culprit:  {c['sha']}", f"Date:     {c['author_date']}",
             f"Subject:  {c['subject']}"]
    if c["is_merge"]:
        lines.append(f"Merge:    yes, parents {' '.join(p[:10] for p in c['parents'])} "
                     "(first-parent result; rerun on the merged branch to drill in)")
    lines.append(f"Files changed ({len(c['files'])}):")
    lines += [f"  {f['status']:<4}{f['path']}" for f in c["files"]] or ["  (none)"]
    if c["diffstat"]:
        lines += ["Diffstat:", *(f"  {ln}" for ln in c["diffstat"].splitlines())]
    return lines


def to_text(report: dict) -> str:
    status = report["status"]
    heads = {"found": "RESULT: first bad commit found",
             "ambiguous": "RESULT: ambiguous, skipped commits hide the first bad commit",
             "refused": "REFUSED", "error": "ERROR", "interrupted": "INTERRUPTED"}
    lines = [heads.get(status, status.upper())]
    if report.get("message"):
        lines.append(report["message"])
    if report.get("culprit"):
        lines += _commit_lines(report["culprit"])
    if status == "ambiguous":
        lines.append("Candidate range (any of these may be the first bad commit):")
        lines += [f"  {c['sha'][:10]}  {c['subject']}" for c in report["candidates"]]
    if "steps" in report:
        lines.append(f"Steps:    {report['steps']} commits tested")
        skipped = report.get("skipped", [])
        lines.append(f"Skipped:  {len(skipped)}" + (f" ({', '.join(s[:10] for s in skipped)})" if skipped else ""))
    if report.get("verified") is not None:
        lines.append(f"Verified: {'yes, parent passes and culprit fails' if report['verified'] else 'NO'}")
    for warning in report.get("warnings", []):
        lines.append(f"Warning:  {warning}")
    rest = report.get("restored")
    if rest:
        where = f"branch {rest['branch']}" if rest["branch"] else "detached HEAD"
        lines.append(f"Restored: {where} at {rest['head'][:10]}" + ("" if rest["ok"] else "  (PROBLEM)"))
        lines += [f"          {n}" for n in rest["notes"]]
    return "\n".join(lines)
