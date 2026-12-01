"""Shared test setup: put scripts/ on the path and give every test the invented fixture logs."""
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parent.parent
SCRIPTS = str(SKILL / "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

from gamelog import extract  # noqa: E402
from gamelog.profiles import detect_profile, get_profile  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"
UTC = timezone.utc
# the last-write time every time-of-day fixture is given: its newest line is anchored here
END = datetime(2026, 11, 30, 12, 0, 0, tzinfo=UTC)


def ms(year, month, day, hour, minute, second, milli=0) -> int:
    return int(datetime(year, month, day, hour, minute, second, tzinfo=UTC).timestamp() * 1000) + milli


@pytest.fixture
def run_fixture():
    """parse(relative path, profile=None, mods=()) -> (events, run). profile None = auto-detect."""
    def go(rel: str, profile: str = None, mods=(), mtime=END):
        path = FIXTURES / rel
        name = path.name
        prof = get_profile(profile) if profile else detect_profile(name, extract.head_lines(path))
        spec = extract.spec_for(prof, name)
        return extract.parse_log(prof, spec, path, name, int(mtime.timestamp() * 1000), UTC, None, mods)
    return go


def kinds(events, kind):
    return [e for e in events if e["kind"] == kind]


def stamp_mtime(path, when=END):
    os.utime(str(path), (when.timestamp(), when.timestamp()))
