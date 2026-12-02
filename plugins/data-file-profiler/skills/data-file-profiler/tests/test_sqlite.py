import sqlite3

import pytest

from dfprof.common import ProfileError


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "shop.db"
    con = sqlite3.connect(path)
    con.executescript("""
        CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT, joined TEXT);
        CREATE TABLE orders (order_no TEXT, customer_id INTEGER REFERENCES customers(id), total REAL, note BLOB);
        CREATE UNIQUE INDEX orders_no ON orders(order_no);
        CREATE VIEW big_orders AS SELECT * FROM orders WHERE total > 50;
    """)
    con.executemany("INSERT INTO customers VALUES (?,?,?,?)", [
        (1, "Ana", "ana@example.com", "2024-01-05"), (2, "Bo", "bo@example.com", "2024-02-06"),
        (3, "Cy", None, "2024-03-07")])
    con.executemany("INSERT INTO orders VALUES (?,?,?,?)", [
        ("A-1", 1, 20.0, b"\x00\x01"), ("A-2", 1, 75.5, None), ("A-3", 2, 120.0, b"\x02")])
    con.commit()
    con.close()
    return str(path)


def test_every_table_and_view_is_profiled(prof, db):
    p = prof(db)
    assert p["file"]["format"] == "sqlite"
    assert [t["name"] for t in p["tables"]] == ["big_orders", "customers", "orders"]
    by = {t["name"]: t for t in p["tables"]}
    assert by["customers"]["rows"] == 3 and by["orders"]["rows"] == 3 and by["big_orders"]["rows"] == 2
    assert by["big_orders"]["meta"]["object_type"] == "view"


def test_declared_keys_and_constraints_are_reported(prof, db):
    cust = next(t for t in prof(db)["tables"] if t["name"] == "customers")
    assert cust["meta"]["primary_key"] == ["id"] and cust["likely_primary_key"] == "id"
    orders = next(t for t in prof(db)["tables"] if t["name"] == "orders")
    assert orders["meta"]["foreign_keys"] == [{"from": "customer_id", "table": "customers", "to": "id"}]
    assert orders["meta"]["unique_indexes"] == ["orders_no"]


def test_native_types_and_nulls(prof, db, col):
    t = next(t for t in prof(db)["tables"] if t["name"] == "customers")
    assert col(t, "id")["type"] == "int" and col(t, "email")["nulls"] == 1
    assert col(t, "joined")["type"] == "date"
    assert col(t, "email")["pii"]["kinds"] == {"email": 2}


def test_blob_column(prof, db, col):
    t = next(t for t in prof(db)["tables"] if t["name"] == "orders")
    assert col(t, "note")["type"] == "bytes" and col(t, "note")["nulls"] == 1


def test_table_option_selects_one(prof, db):
    p = prof(db, table="orders")
    assert [t["name"] for t in p["tables"]] == ["orders"]


def test_unknown_table_lists_choices(prof, db):
    with pytest.raises(ProfileError) as e:
        prof(db, table="nope")
    assert "customers" in str(e.value)


def test_max_rows_and_exact_total(prof, db):
    t = next(t for t in prof(db, max_rows=2)["tables"] if t["name"] == "orders")
    assert t["rows"] == 3 and t["rows_exact"] and t["rows_read"] == 2 and t["sampling"]["mode"] == "first_rows"


def test_sample(prof, tmp_path):
    path = tmp_path / "big.sqlite"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE t (n INTEGER)")
    con.executemany("INSERT INTO t VALUES (?)", [(i,) for i in range(1000)])
    con.commit()
    con.close()
    t = prof(str(path), sample=50)["tables"][0]
    assert t["rows"] == 1000 and t["rows_profiled"] == 50 and t["sampling"]["sampled"]


def test_mixed_affinity_column(prof, tmp_path, col, problems):
    path = tmp_path / "m.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE t (v)")
    con.executemany("INSERT INTO t VALUES (?)", [(1,), (2,), ("three",), (4.5,)])
    con.commit()
    con.close()
    t = prof(str(path))["tables"][0]
    assert col(t, "v")["type"] == "mixed"


def test_database_is_not_modified(prof, db):
    import hashlib
    before = hashlib.sha256(open(db, "rb").read()).hexdigest()
    prof(db)
    assert hashlib.sha256(open(db, "rb").read()).hexdigest() == before


def test_empty_database_is_an_error(prof, tmp_path):
    path = tmp_path / "e.db"
    sqlite3.connect(path).close()
    with pytest.raises(ProfileError):
        prof(str(path))


def test_table_with_awkward_name_and_zero_rows(prof, tmp_path):
    path = tmp_path / "w.db"
    con = sqlite3.connect(path)
    con.execute('CREATE TABLE "my ""odd"" table" (a INTEGER)')
    con.commit()
    con.close()
    t = prof(str(path))["tables"][0]
    assert t["name"] == 'my "odd" table' and t["rows"] == 0


def test_path_with_ampersand_and_space(prof, tmp_path):
    d = tmp_path / "a & b"
    d.mkdir()
    con = sqlite3.connect(d / "x y.db")
    con.execute("CREATE TABLE t (a)")
    con.execute("INSERT INTO t VALUES (1)")
    con.commit()
    con.close()
    assert prof(str(d / "x y.db"))["tables"][0]["rows"] == 1


def test_non_sqlite_file_with_db_extension_is_not_treated_as_sqlite(prof, write):
    p = prof(write("fake.db", "a,b\n1,2\n"), fmt="csv")
    assert p["file"]["format"] == "csv"
