import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

# The invented projects with deliberately "flaky" tests are written to a temp
# dir by fixture_projects.py at test time. They never live as test files here,
# and this guards against anyone adding such a file by hand.
collect_ignore = ["fixture_projects.py"]
collect_ignore_glob = ["fixtures/*", "projects/*"]


@pytest.fixture
def skill_dir():
    return SKILL
