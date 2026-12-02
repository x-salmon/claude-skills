import json

import pytest

from dfprof.common import ProfileError

RECORDS = [
    {"id": 1, "user": {"name": "Ana", "tags": ["a", "b"]}, "amount": 10.5, "when": "2024-01-05T10:00:00Z"},
    {"id": 2, "user": {"name": "Bo", "tags": []}, "amount": "12", "when": "2024-01-06T10:00:00Z", "extra": None},
    {"id": 3, "user": None, "amount": None},
]


def paths(t):
    return {c["name"]: c for c in t["columns"]}


def test_array_of_records_flattened_schema(table, write):
    t = table(write("n.json", json.dumps(RECORDS)))
    cols = paths(t)
    assert t["kind"] == "records" and t["rows"] == 3
    assert list(cols) == ["id", "user", "user.name", "user.tags", "user.tags[]", "amount", "when", "extra"]
    assert cols["id"]["presence_pct"] == 100.0 and cols["id"]["type"] == "int"
    assert cols["user"]["type"] == "object" and cols["user.tags"]["type"] == "array"
    assert cols["user.name"]["presence_pct"] == pytest.approx(66.67, abs=0.01)
    assert cols["user.tags[]"]["type"] == "string" and cols["user.tags[]"]["presence"] == 1
    assert cols["when"]["type"] == "datetime"
    assert cols["extra"]["presence_pct"] == pytest.approx(33.33, abs=0.01) and cols["extra"]["type"] == "null"


def test_json_null_vs_missing(table, write):
    c = paths(table(write("n.json", json.dumps(RECORDS))))
    assert c["user"]["nulls"] == 1                  # explicit null
    assert c["user.name"]["nulls"] == 1             # missing because the parent is null
    assert c["extra"]["nulls"] == 3                 # one explicit null plus two missing


def test_mixed_types_in_json_field_and_numeric_text(table, write, problems):
    t = table(write("n.json", json.dumps(RECORDS)))
    assert paths(t)["amount"]["type"] == "mixed"
    p = problems(t)
    assert ("amount", "mixed_type") in p and ("amount", "numeric_text") in p


def test_nested_arrays_of_objects(table, write):
    data = [{"items": [{"sku": "A1", "qty": 2}, {"sku": "B2", "qty": 5}]}, {"items": [{"sku": "A1", "qty": 1}]}]
    c = paths(table(write("o.json", json.dumps(data))))
    assert c["items[].sku"]["observations"] == 3 and c["items[].qty"]["numeric"]["max"] == 5
    assert c["items"]["type"] == "array" and c["items[]"]["type"] == "object"


def test_keys_that_need_quoting_in_paths(table, write):
    c = paths(table(write("o.json", json.dumps([{"a.b": 1, "c d": {"e": 2}}]))))
    assert '["a.b"]' in c and '["c d"].e' in c


def test_jsonl(table, write):
    lines = "\n".join(json.dumps(r) for r in RECORDS) + "\n"
    t = table(write("n.jsonl", lines))
    assert t["rows"] == 3 and t["meta"]["parse_errors"] == 0 and "user.name" in paths(t)


def test_jsonl_bad_and_blank_lines_are_counted(table, write, problems):
    text = '{"a": 1}\n\n{"a": 2}\nnot json\n{"a": 3}\n{broken\n'
    t = table(write("n.ndjson", text))
    assert t["rows"] == 3 and t["meta"]["parse_errors"] == 2 and t["meta"]["error_lines"] == [4, 6]
    assert (None, "parse_errors") in problems(t)


def test_json_extension_with_jsonl_content_is_detected(prof, write):
    p = prof(write("n.json", '{"a": 1}\n{"a": 2}\n'))
    assert p["file"]["format"] == "jsonl" and p["tables"][0]["rows"] == 2


def test_pretty_printed_single_object_is_one_record(table, write):
    t = table(write("o.json", json.dumps({"a": 1, "b": {"c": [1, 2]}}, indent=2)))
    assert t["rows"] == 1 and "b.c[]" in paths(t)


def test_wrapper_object_with_one_list_of_records(table, write):
    t = table(write("o.json", json.dumps({"meta": {"v": 1}, "results": RECORDS})))
    assert t["rows"] == 3 and t["meta"]["wrapper_key"] == "results"


def test_top_level_array_of_scalars(table, write):
    t = table(write("o.json", "[1, 2, 3, 4]"))
    assert t["rows"] == 4 and t["columns"][0]["name"] == "$" and t["columns"][0]["type"] == "int"


def test_empty_array_and_empty_object(table, write):
    assert table(write("a.json", "[]"))["rows"] == 0
    assert table(write("b.json", "{}"))["rows"] == 1


def test_streaming_array_across_tiny_chunks(table, write, monkeypatch):
    import dfprof.readers as readers
    monkeypatch.setattr(readers, "JSON_CHUNK", 7)
    data = [{"id": i, "text": "x" * (i % 40), "n": i * 1.5} for i in range(60)]
    t = table(write("s.json", json.dumps(data, indent=1)))
    assert t["rows"] == 60 and paths(t)["n"]["numeric"]["max"] == pytest.approx(88.5)


def test_streaming_array_number_at_chunk_boundary(table, write, monkeypatch):
    import dfprof.readers as readers
    monkeypatch.setattr(readers, "JSON_CHUNK", 3)
    t = table(write("s.json", "[12345, 678, 9]"))
    assert [c["numeric"]["max"] for c in t["columns"]] == [12345]


def test_truncated_array_reports_stream_error_with_partial_stats(table, write, problems):
    t = table(write("s.json", '[{"a": 1}, {"a": 2}, {"a": 3'))
    assert t["rows_profiled"] == 2 and t["stream_error"]
    assert (None, "stream_error") in problems(t)


def test_invalid_json_object_is_an_error(prof, write):
    with pytest.raises(ProfileError):
        prof(write("bad.json", '{"a": 1,, }'))


def test_json_utf8_bom(table, write):
    assert table(write("b.json", b"\xef\xbb\xbf" + b'[{"a": 1}]'))["rows"] == 1


def test_max_rows_applies_to_json_and_jsonl(table, write):
    data = [{"i": i} for i in range(100)]
    t = table(write("m.json", json.dumps(data)), max_rows=10)
    assert t["rows_read"] == 10 and t["sampling"]["mode"] == "first_rows"
    t2 = table(write("m.jsonl", "\n".join(json.dumps(r) for r in data)), max_rows=10)
    assert t2["rows_read"] == 10 and t2["rows_estimated"] > 10


def test_sample_applies_to_jsonl(table, write):
    data = [{"i": i} for i in range(500)]
    t = table(write("m.jsonl", "\n".join(json.dumps(r) for r in data)), sample=40)
    assert t["rows"] == 500 and t["rows_profiled"] == 40 and t["sampling"]["sampled"]


def test_duplicate_records_in_json(table, write):
    t = table(write("d.json", json.dumps([{"a": 1, "b": 2}, {"b": 2, "a": 1}, {"a": 9}])))
    assert t["duplicate_rows"]["count"] == 1  # key order does not matter


def test_record_without_object_root_in_jsonl(table, write):
    t = table(write("s.jsonl", '1\n2\n"three"\n'))
    assert t["rows"] == 3 and t["columns"][0]["type"] == "mixed"


def test_deep_nesting_does_not_blow_the_stack(table, write):
    deep = cur = {}
    for _ in range(200):
        cur["k"] = {}
        cur = cur["k"]
    assert table(write("deep.json", json.dumps([deep])))["rows"] == 1


def test_huge_json_array_element_count_is_capped_per_record(table, write):
    t = table(write("a.json", json.dumps([{"xs": list(range(5000))}])))
    assert paths(t)["xs[]"]["observations"] == 1000
