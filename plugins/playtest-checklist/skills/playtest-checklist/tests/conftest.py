import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "scripts"))

FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture
def fixtures():
    return FIXTURES


@pytest.fixture
def lantern_text():
    return (FIXTURES / "lantern_mod" / "PLAYTEST.md").read_text(encoding="utf-8")


@pytest.fixture
def skill_dir():
    return SKILL
