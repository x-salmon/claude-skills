import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "scripts"))

from shelltraps import check  # noqa: E402


def rule_ids(text, shell, strict=False, is_file=False):
    """Set of rule ids that fire for `text`."""
    return {f.rule for f in check(text, shell, is_file=is_file, strict=strict)}


@pytest.fixture
def skill_dir():
    return SKILL
