"""Parquet and XLSX need optional libraries. These tests skip cleanly when they are missing."""
import datetime as dt
import sys

import pytest

from dfprof.common import MissingDependency


def test_missing_openpyxl_gives_an_install_hint(prof, write, monkeypatch):
    monkeypatch.setitem(sys.modules, "openpyxl", None)
    with pytest.raises(MissingDependency) as e:
        prof(write("x.xlsx", b"PK\x03\x04junk"))
    assert "pip install openpyxl" in str(e.value)


def test_missing_pyarrow_gives_an_install_hint(prof, write, monkeypatch):
    monkeypatch.setitem(sys.modules, "pyarrow", None)
    monkeypatch.setitem(sys.modules, "pyarrow.parquet", None)
    with pytest.raises(MissingDependency) as e:
        prof(write("x.parquet", b"PAR1junkPAR1"))
    assert "pip install pyarrow" in str(e.value)


def test_cli_reports_missing_dependency_with_exit_code_3(cli, write, tmp_path):
    try:
        import pyarrow  # noqa: F401
        pytest.skip("pyarrow is installed")
    except ImportError:
        pass
    r = cli("profile", write("x.parquet", b"PAR1junkPAR1"))
    assert r.returncode == 3 and "pyarrow" in r.stderr


@pytest.fixture
def xlsx(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "People"
    ws.append(["id", "name", "joined", "score", "email"])
    ws.append([1, "Ana", dt.datetime(2024, 1, 5), 1.5, "ana@example.com"])
    ws.append([2, "Bo", dt.datetime(2024, 2, 6), None, "bo@example.com"])
    ws.append([None, None, None, None, None])
    ws.append([3, "Cy", dt.datetime(2024, 3, 7), 3.5, "cy@example.com"])
    ws2 = wb.create_sheet("Empty")
    ws2.append(["only", "header"])
    path = tmp_path / "book.xlsx"
    wb.save(path)
    return str(path)


def test_xlsx_sheets_are_tables(prof, xlsx):
    p = prof(xlsx)
    assert p["file"]["format"] == "xlsx"
    assert [t["name"] for t in p["tables"]] == ["People", "Empty"]
    people = p["tables"][0]
    assert people["rows"] == 3 and people["meta"]["blank_lines"] == 1


def test_xlsx_native_types(prof, xlsx, col):
    t = prof(xlsx, table="People")["tables"][0]
    assert col(t, "id")["type"] == "int" and col(t, "joined")["type"] == "datetime"
    assert col(t, "score")["nulls"] == 1 and col(t, "email")["pii"]["kinds"] == {"email": 3}


def test_xlsx_no_header_option(prof, xlsx):
    t = prof(xlsx, table="People", header=False)["tables"][0]
    assert t["columns"][0]["name"] == "col1" and t["rows"] == 4


def test_xlsx_header_only_sheet(prof, xlsx):
    t = prof(xlsx, table="Empty")["tables"][0]
    assert t["rows"] == 0 and t["columns_count"] == 2


@pytest.fixture
def parquet(tmp_path):
    pa = pytest.importorskip("pyarrow")
    pq = pytest.importorskip("pyarrow.parquet")
    table = pa.table({
        "id": [1, 2, 3, 4],
        "name": ["Ana", "Bo", None, "Di"],
        "joined": [dt.date(2024, 1, 5), dt.date(2024, 2, 6), dt.date(2024, 3, 7), dt.date(2024, 4, 8)],
        "score": [1.5, None, 3.5, 4.5],
        "tags": [["a"], [], ["b", "c"], None],
    })
    path = tmp_path / "data.parquet"
    pq.write_table(table, path, row_group_size=2)
    return str(path)


def test_parquet_profile(prof, parquet, col):
    p = prof(parquet)
    t = p["tables"][0]
    assert p["file"]["format"] == "parquet" and t["rows"] == 4 and t["rows_exact"]
    assert t["meta"]["row_groups"] == 2 and t["meta"]["declared_types"]["id"] == "int64"
    assert col(t, "id")["type"] == "int" and col(t, "joined")["type"] == "date"
    assert col(t, "name")["nulls"] == 1 and col(t, "score")["numeric"]["max"] == 4.5
    assert col(t, "tags")["type"] == "array"


def test_parquet_max_rows(prof, parquet):
    t = prof(parquet, max_rows=3)["tables"][0]
    assert t["rows"] == 4 and t["rows_read"] == 3 and t["sampling"]["mode"] == "first_rows"
