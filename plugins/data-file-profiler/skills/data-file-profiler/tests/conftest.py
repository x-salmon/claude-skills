import json
import subprocess
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parent.parent
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(SCRIPTS))

from dfprof.common import Options  # noqa: E402
from dfprof.profile import profile_file  # noqa: E402

PEOPLE_CSV = (
    "id,name,age,joined,email,phone,score\n"
    "1,Ana,30,2024-01-05,ana@example.com,555-0101,1.5\n"
    "2,Bo,,2024-02-10,bo@example.com,555-0102,2.5\n"
    "3,Cy,41,2024-03-15,cy@example.com,555-0103,3.5\n"
    "4,Di,29,2024-04-20,di@example.com,555-0104,4.5\n"
)


@pytest.fixture
def skill_dir():
    return SKILL


@pytest.fixture
def write(tmp_path):
    """write(name, text_or_bytes, encoding='utf-8') -> path string. Text is written without newline translation."""
    def _write(name, content, encoding="utf-8"):
        p = tmp_path / name
        if isinstance(content, bytes):
            p.write_bytes(content)
        else:
            p.write_bytes(content.encode(encoding))
        return str(p)
    return _write


@pytest.fixture
def prof():
    """prof(path, **options) -> profile dict for the whole file."""
    def _prof(path, **kw):
        return profile_file(path, Options(**kw))
    return _prof


@pytest.fixture
def table(prof):
    """table(path, **options) -> the first table's profile dict."""
    def _table(path, **kw):
        return prof(path, **kw)["tables"][0]
    return _table


@pytest.fixture
def col():
    """col(table_dict, name) -> column dict."""
    def _col(t, name):
        return next(c for c in t["columns"] if c["name"] == name)
    return _col


@pytest.fixture
def problems():
    """problems(table_dict) -> {(column, code), ...}"""
    def _problems(t):
        return {(p["column"], p["code"]) for p in t["problems"]}
    return _problems


@pytest.fixture
def people(write):
    return write("people.csv", PEOPLE_CSV)


@pytest.fixture
def cli():
    """cli(*args) -> CompletedProcess from `python -I scripts/dfp.py`."""
    def _cli(*args):
        return subprocess.run([sys.executable, "-I", str(SCRIPTS / "dfp.py"), *map(str, args)],
                              capture_output=True, text=True, encoding="utf-8", timeout=120)
    return _cli


@pytest.fixture
def cli_json(cli):
    def _run(*args):
        r = cli(*args)
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout)
    return _run
