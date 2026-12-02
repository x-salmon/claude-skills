import json
import sys

import pytest

from dfprof.common import ProfileError
from dfprof.schema import emit

CSV = ("id,name,age,joined,active,ratio,note\n"
       "1,Ana,30,2024-01-05,true,0.5,hi\n"
       "2,Bo,,2024-02-06,false,1.5,\n"
       "3,Cy,41,2024-03-07,true,2.5,there\n")

NESTED = [
    {"id": 1, "user": {"name": "Ana", "tags": ["a", "b"]}, "when": "2024-01-05T10:00:00Z", "n": 1},
    {"id": 2, "user": {"name": "Bo", "tags": []}, "when": "2024-01-06T10:00:00Z", "n": "x"},
    {"id": 3, "note": None},
]


@pytest.fixture
def csv_table(table, write):
    return table(write("people data.csv", CSV))


@pytest.fixture
def nested_table(table, write):
    return table(write("recs.json", json.dumps(NESTED)))


def test_jsonschema_for_csv(csv_table):
    s = json.loads(emit(csv_table, "jsonschema"))
    assert s["$schema"].endswith("2020-12/schema") and s["title"] == "people data"
    p = s["properties"]
    assert p["id"] == {"type": "integer"}
    assert p["age"]["type"] == ["integer", "null"]
    assert p["joined"] == {"type": "string", "format": "date", "description": "detected format %Y-%m-%d"}
    assert p["active"] == {"type": "boolean"} and p["ratio"] == {"type": "number"}
    assert p["note"]["type"] == ["string", "null"]            # empty cells make a CSV column nullable
    assert set(s["required"]) == set(p)


def test_jsonschema_validates_its_own_rows(csv_table):
    s = json.loads(emit(csv_table, "jsonschema"))
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.validate({"id": 1, "name": "x", "age": None, "joined": "2024-01-01", "active": True,
                         "ratio": 1.0, "note": None}, s)


def test_jsonschema_nested(nested_table):
    s = json.loads(emit(nested_table, "jsonschema"))
    p = s["properties"]
    assert p["user"]["type"] == "object"          # missing in one record, never an explicit null
    assert p["note"] == {}                         # only ever null: nothing to say about its type
    assert p["user"]["properties"]["tags"] == {"type": "array", "items": {"type": "string"}}
    assert p["when"]["format"] == "date-time"
    assert sorted(p["n"]["type"]) == ["integer", "string"]
    assert s["required"] == ["id"]                              # only id is in every record
    assert "user" not in s["required"]


def test_sql_postgres(csv_table):
    sql = emit(csv_table, "sql", "postgres")
    assert 'CREATE TABLE "people data" (' in sql
    assert '"id" INTEGER NOT NULL' in sql and '"age" INTEGER,' in sql
    assert '"joined" DATE NOT NULL' in sql and '"active" BOOLEAN NOT NULL' in sql
    assert '"ratio" DOUBLE PRECISION NOT NULL' in sql and '"note" TEXT' in sql
    assert 'PRIMARY KEY ("id")' in sql


def test_sql_sqlite_and_mysql_dialects(csv_table):
    lite = emit(csv_table, "sql", "sqlite")
    assert '"ratio" REAL' in lite and '"joined" TEXT' in lite and '"active" INTEGER' in lite
    my = emit(csv_table, "sql", "mysql")
    assert "CREATE TABLE `people data`" in my and "`ratio` DOUBLE" in my and "`name` VARCHAR(64)" in my


def test_sql_is_actually_valid_in_sqlite(csv_table):
    import sqlite3
    con = sqlite3.connect(":memory:")
    con.executescript(emit(csv_table, "sql", "sqlite"))
    cols = [r[1] for r in con.execute('PRAGMA table_info("people data")')]
    assert cols == ["id", "name", "age", "joined", "active", "ratio", "note"]


def test_sql_big_integers_use_bigint(table, write):
    t = table(write("b.csv", "n\n1\n9999999999\n"))
    assert '"n" BIGINT' in emit(t, "sql", "postgres")


def test_sql_flattens_nested_objects_and_uses_json_for_arrays(nested_table):
    sql = emit(nested_table, "sql", "postgres")
    assert '"user_name" TEXT' in sql and '"user_tags" JSONB' in sql
    assert '"n" TEXT' in sql and "mixed types" in sql


def test_sql_withholds_primary_key_when_sampled(table, write):
    t = table(write("s.csv", "id\n" + "".join(f"{i}\n" for i in range(300))), sample=50)
    sql = emit(t, "sql")
    assert "PRIMARY KEY" not in sql and "not proven" in sql


def test_sql_quotes_awkward_identifiers(table, write):
    t = table(write("q.csv", 'a "b",select\n1,2\n'))
    assert '"a ""b"" "' in emit(t, "sql") or '"a ""b"""' in emit(t, "sql")


def test_dataclass_compiles_and_instantiates(csv_table):
    src = emit(csv_table, "dataclass")
    ns = {}
    exec(compile(src, "<dc>", "exec"), ns)
    cls = ns["PeopleData"]
    import datetime
    obj = cls(id=1, name="Ana", joined=datetime.date(2024, 1, 5), active=True, ratio=0.5)
    assert obj.age is None and obj.note is None
    assert list(cls.__dataclass_fields__)[:5] == ["id", "name", "joined", "active", "ratio"]  # required first


def test_dataclass_nested(nested_table):
    src = emit(nested_table, "dataclass")
    ns = {}
    exec(compile(src, "<dc>", "exec"), ns)
    cls = ns["Recs"]
    assert cls(id=1).user is None
    assert "class RecsUser" in src and "Optional[List[str]]" in src and "Union[int, str]" in src


def test_pydantic_text(csv_table):
    src = emit(csv_table, "pydantic")
    assert "from pydantic import BaseModel, ConfigDict, Field" in src
    assert "class PeopleData(BaseModel):" in src and "id: int" in src
    assert "age: Optional[int] = Field(default=None)" in src


def test_pydantic_model_works_when_installed(csv_table):
    pytest.importorskip("pydantic")
    import types
    mod = types.ModuleType("generated_people_model")
    sys.modules[mod.__name__] = mod
    try:
        exec(compile(emit(csv_table, "pydantic"), "<pd>", "exec"), mod.__dict__)
        m = mod.PeopleData(id=1, name="Ana", joined="2024-01-05", active=True, ratio=0.5)
        assert m.age is None
    finally:
        del sys.modules[mod.__name__]


def test_python_names_are_sanitized_with_aliases(table, write):
    t = table(write("k.csv", "class,2nd col,ok\n1,2,3\n4,5,6\n"))
    dc = emit(t, "dataclass")
    assert "class_: int" in dc and "f_2nd_col: int" in dc and "original name: 'class'" in dc
    pd = emit(t, "pydantic")
    assert "Field(alias='class')" in pd
    exec(compile(dc, "<dc>", "exec"), {})


def test_unknown_target(csv_table):
    with pytest.raises(ProfileError):
        emit(csv_table, "avro")
