import json

import pytest

from dfprof.diff import diff_profiles, render_diff
from dfprof.common import ProfileError
from dfprof.head import render_head
from dfprof.common import Options

A = "id,name,age,joined\n1,Ana,30,2024-01-05\n2,Bo,41,2024-02-06\n3,Cy,29,2024-03-07\n"
B = ("id,name,age,joined,city\n1,Ana,31,2024-01-05,x\n2,Bo,,2024-02-06,y\n3,Cy,29,2024-03-07,z\n"
     "4,Di,300,2025-01-01,w\n")


def kinds(d):
    return {(x["column"], x["kind"]) for x in d["differences"]}


def test_identical_files_have_no_differences(prof, write):
    d = diff_profiles(prof(write("a.csv", A)), prof(write("b.csv", A)))
    assert d["differences"] == [] and d["schema_changed"] is False
    assert "no differences" in render_diff(d)


def test_schema_and_stat_differences(prof, write):
    b = B.replace("city\n1,Ana,31,2024-01-05", "city\n1,Ana,31,2024-01-05,x").replace(
        "\n2,Bo,,2024-02-06", "\n2,Bo,,2024-02-06,y")
    d = diff_profiles(prof(write("a.csv", A)), prof(write("b.csv", b)))
    k = kinds(d)
    assert d["schema_changed"] is True
    assert ("city", "added") in k and ("age", "nullable") in k
    assert (None, "rows") in k
    assert ("joined", "date_range") in k and ("age", "range") in k
    text = render_diff(d)
    assert "column added" in text and "rows: 3 -> 4 (+33.3%)" in text


def test_type_change_is_a_schema_change(prof, write):
    d = diff_profiles(prof(write("a.csv", "v\n1\n2\n")), prof(write("b.csv", "v\n1\nabc\n")))
    assert ("v", "type") in kinds(d) and d["schema_changed"]


def test_stats_only_change_is_not_a_schema_change(prof, write):
    d = diff_profiles(prof(write("a.csv", "v\n1\n2\n3\n")), prof(write("b.csv", "v\n10\n20\n30\n")))
    assert d["schema_changed"] is False and ("v", "mean") in kinds(d)


def test_format_and_encoding_changes_are_reported(prof, write):
    d = diff_profiles(prof(write("a.csv", "a;b\n1;2\n")), prof(write("b.csv", "a,b\n1,2\r\n".encode("utf-16"))))
    k = {x["kind"] for x in d["differences"]}
    assert {"encoding", "delimiter"} <= k


def test_multi_table_diff(prof, tmp_path):
    import sqlite3
    paths = []
    for name, extra in (("a.db", False), ("b.db", True)):
        con = sqlite3.connect(tmp_path / name)
        con.execute("CREATE TABLE t (a INTEGER)")
        if extra:
            con.execute("CREATE TABLE u (b TEXT)")
        con.commit()
        con.close()
        paths.append(str(tmp_path / name))
    d = diff_profiles(prof(paths[0]), prof(paths[1]))
    assert ("None", "added") in {(str(x["column"]), x["kind"]) for x in d["differences"]}
    assert d["schema_changed"]


# ------------------------------------------------------------- head

def head(path, **kw):
    n = kw.pop("n", 10)
    return render_head(path, Options(), n=n, **kw)


def test_head_shows_first_rows_only(write):
    out = head(write("a.csv", A), n=2)
    assert "first 2 rows" in out and "Ana" in out and "Bo" in out and "Cy" not in out


def test_head_truncates_long_cells_and_escapes_control_characters(write):
    long = "y" * 5000
    out = head(write("a.csv", f'id,txt\n1,"{long}"\n2,"a\nb\tc\u00a0d"\n'), max_cell=20)
    assert "y" * 5000 not in out and "(+4983 chars)" in out
    assert "a\\nb\\tc\\xa0d" in out
    assert len(out) < 600


def test_head_nulls_and_columns_selection(write):
    out = head(write("a.csv", "a,b\n1,\n,2\n"), select=["b"])
    assert "a " not in out.splitlines()[1] and "NULL" not in out.splitlines()[1]
    out2 = head(write("n.jsonl", '{"a": null}\n'))
    assert "NULL" in out2


def test_head_unknown_column(write):
    with pytest.raises(ProfileError):
        head(write("a.csv", A), select=["zzz"])


def test_head_mask_pii(write):
    out = head(write("p.csv", "name,email,contact\nAna,ana@example.com,call 555-0101\nBo,bo@example.com,555-0102\n"),
               mask=True)
    assert "ana@example.com" not in out and "<email withheld>" in out and "<phone withheld>" in out
    assert "call 555-0101" in out  # free text is not guessed at


def test_head_unmasked_shows_values(write):
    assert "ana@example.com" in head(write("p.csv", "email\nana@example.com\n"))


def test_head_json_and_nested_values(write):
    out = json.loads(head(write("n.json", json.dumps([{"a": 1, "b": {"c": 2}}, {"a": 2, "z": [1, 2]}])), as_json=True))
    assert out["columns"] == ["a", "b", "z"]
    assert out["rows"][0] == {"a": 1, "b": '{"c":2}', "z": None}


def test_head_multi_table_note(tmp_path):
    import sqlite3
    con = sqlite3.connect(tmp_path / "m.db")
    con.execute("CREATE TABLE a (x)")
    con.execute("CREATE TABLE b (y)")
    con.execute("INSERT INTO a VALUES (1)")
    con.commit()
    con.close()
    out = head(str(tmp_path / "m.db"))
    assert "showing the first of 2 tables" in out
    assert "m.db / b" not in out


def test_head_on_empty_file_does_not_crash(write):
    assert "first 0 rows" in head(write("e.csv", b""))
