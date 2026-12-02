"""Parse JUnit XML written by pytest, jest-junit, go-junit-report, dotnet
loggers, cargo nextest, surefire and friends. Stdlib only."""
from __future__ import annotations

import glob
import os
import xml.etree.ElementTree as ET
from dataclasses import dataclass

PASS = "pass"
FAIL = "fail"
SKIP = "skip"

DETAIL_LIMIT = 4000


class JUnitError(Exception):
    """The XML is missing or unreadable."""


@dataclass
class TestResult:
    __test__ = False  # not a pytest class

    id: str
    classname: str
    name: str
    status: str
    message: str = ""
    detail: str = ""
    time: float = 0.0

    @property
    def text(self) -> str:
        """Message plus detail, for cause matching."""
        return (self.message + "\n" + self.detail).strip()


def make_id(classname: str, name: str) -> str:
    if classname and name and classname != name:
        return f"{classname}::{name}"
    return name or classname


def _first_line(text: str) -> str:
    for line in text.splitlines():
        if line.strip():
            return line.strip()
    return ""


def _parse_case(case) -> TestResult:
    classname = case.get("classname", "") or ""
    name = case.get("name", "") or ""
    try:
        seconds = float(case.get("time") or 0.0)
    except ValueError:
        seconds = 0.0
    status, message, detail = PASS, "", ""
    for child in case:
        tag = child.tag.lower()
        if tag in ("failure", "error"):
            status = FAIL
            body = (child.text or "").strip()
            message = (child.get("message") or "").strip() or _first_line(body)
            detail = body[:DETAIL_LIMIT]
            break
        if tag == "skipped":
            status = SKIP
            message = (child.get("message") or "").strip()
    return TestResult(make_id(classname, name), classname, name, status,
                      message, detail, seconds)


def parse_string(xml_text: str) -> list:
    """Return TestResults in document order. Duplicate ids are merged: any
    failure wins, then any pass, then skip."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise JUnitError(f"malformed JUnit XML: {exc}") from exc
    merged: dict = {}
    for case in root.iter("testcase"):
        result = _parse_case(case)
        old = merged.get(result.id)
        if old is None:
            merged[result.id] = result
        elif result.status == FAIL and old.status != FAIL:
            merged[result.id] = result
        elif result.status == PASS and old.status == SKIP:
            merged[result.id] = result
    return list(merged.values())


def parse_file(path: str) -> list:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return parse_string(handle.read())
    except OSError as exc:
        raise JUnitError(f"cannot read {path}: {exc}") from exc


def expand(pattern: str) -> list:
    """A path or a glob (surefire writes one file per class)."""
    if any(ch in pattern for ch in "*?["):
        return sorted(glob.glob(pattern))
    return [pattern] if os.path.exists(pattern) else []


def parse_pattern(pattern: str) -> list:
    files = expand(pattern)
    if not files:
        raise JUnitError(f"no JUnit XML found at {pattern}")
    merged: dict = {}
    for path in files:
        for result in parse_file(path):
            merged.setdefault(result.id, result)
    return list(merged.values())


def remove_stale(pattern: str) -> None:
    for path in expand(pattern):
        try:
            os.remove(path)
        except OSError:
            pass
