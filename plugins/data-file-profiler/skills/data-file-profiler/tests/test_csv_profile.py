import json
import statistics

import pytest

from dfprof.common import ProfileError


def test_basic_people_profile(table, col, people):
    t = table(people)
    assert t["name"] == "people" and t["rows"] == 4 and t["rows_exact"] and t["columns_count"] == 7
    assert t["meta"]["delimiter"] == "," and t["meta"]["header"] is True
    assert [c["type"] for c in t["columns"]] == ["int", "string", "int", "date", "string", "string", "float"]
    age = col(t, "age")
    assert age["empties"] == 1 and age["non_null"] == 3
    assert col(t, "joined")["date"]["format"] == "%Y-%m-%d"
    assert col(t, "joined")["date"]["min"] == "2024-01-05" and col(t, "joined")["date"]["max"] == "2024-04-20"


def test_numeric_stats_match_the_statistics_module(write, table, col):
    values = [3, 7, 7, 19, 24, 24, 30, 41, 50, 52]
    p = write("n.csv", "v\n" + "\n".join(map(str, values)) + "\n")
    n = col(table(p), "v")["numeric"]
    assert n["min"] == 3 and n["max"] == 52 and n["count"] == 10
    assert n["mean"] == pytest.approx(statistics.mean(values))
    assert n["std"] == pytest.approx(statistics.stdev(values))
    assert n["median"] == pytest.approx(statistics.median(values))
    q = statistics.quantiles(values, n=4, method="inclusive")
    assert n["q1"] == pytest.approx(q[0]) and n["q3"] == pytest.approx(q[2])
    assert n["quantiles_approximate"] is False


def test_top_values_and_examples(write, table, col):
    p = write("t.csv", "color\nred\nred\nred\nblue\nblue\ngreen\n")
    c = col(table(p), "color")
    assert [(x["value"], x["count"]) for x in c["top"]] == [("red", 3), ("blue", 2), ("green", 1)]
    assert c["examples"] == ["red", "blue", "green"]
    assert c["distinct"] == 3 and c["distinct_exact"] is True


def test_top_omitted_when_every_value_is_unique(write, table, col):
    c = col(table(write("t.csv", "k\na\nb\nc\n")), "k")
    assert "top" not in c and c["unique"] is True


def test_string_length_stats(write, table, col):
    c = col(table(write("t.csv", "w\nab\nabcd\nabcdef\n")), "w")
    assert c["string_length"] == {"min": 2, "max": 6, "mean": 4.0}


# ------------------------------------------------------------- edge cases

def test_empty_file(table, write, problems):
    t = table(write("e.csv", b""))
    assert t["rows"] == 0 and t["columns"] == []
    assert any(p["code"] == "empty" for p in t["problems"])


def test_header_only_file(table, write):
    t = table(write("h.csv", "a,b,c\n"))
    assert t["rows"] == 0 and t["columns_count"] == 3
    assert any(p["code"] == "no_rows" for p in t["problems"])


def test_whitespace_only_file_does_not_crash(table, write):
    assert table(write("w.csv", "\n\n  \n"))["rows"] >= 0


def test_utf8_bom_is_stripped_from_first_header(table, write):
    t = table(write("b.csv", b"\xef\xbb\xbfid,name\n1,Ana\n2,Bo\n"))
    assert t["columns"][0]["name"] == "id"


def test_bom_is_reported_in_file_problems(prof, write):
    p = prof(write("b.csv", b"\xef\xbb\xbfid,name\n1,Ana\n"))
    assert p["file"]["encoding"]["bom"] is True
    assert "bom" in {x["code"] for x in p["file_problems"]}


def test_utf16_csv(table, write, col):
    t = table(write("u.csv", "id,name\n1,Ana\n2,B\u00f3\n".encode("utf-16")))
    assert t["rows"] == 2 and col(t, "name")["examples"] == ["Ana", "B\u00f3"]


def test_cp1252_csv_flags_guess(prof, write):
    p = prof(write("c.csv", "id,name\n1,caf\u00e9\n".encode("cp1252")))
    assert p["tables"][0]["columns"][1]["examples"] == ["caf\u00e9"]
    assert "encoding_guess" in {x["code"] for x in p["file_problems"]}


def test_semicolon_csv(table, write, col):
    t = table(write("s.csv", "id;price;name\n1;1,50;Ana\n2;2,25;Bo\n"))
    assert t["meta"]["delimiter"] == ";" and t["columns_count"] == 3
    assert col(t, "price")["type"] == "string"  # decimal comma is text, not a float


def test_forced_delimiter_option(table, write):
    t = table(write("s.csv", "a|b\n1|2\n"), delimiter="|")
    assert t["columns_count"] == 2 and t["meta"]["delimiter"] == "|"


def test_tsv(table, write):
    t = table(write("t.tsv", "a\tb\n1\tx y\n2\tz\n"))
    assert t["meta"]["delimiter"] == "\t" and t["columns_count"] == 2


def test_ragged_rows_are_counted_not_fatal(table, write, problems):
    t = table(write("r.csv", "a,b,c\n1,2,3\n4,5\n6,7,8,9\n10,11,12\n"))
    rag = t["meta"]["ragged"]
    assert (rag["short"], rag["long"], rag["max_width"]) == (1, 1, 4)
    assert rag["examples"] == [3, 4]
    assert t["rows"] == 4
    assert (None, "ragged_rows") in problems(t)


def test_short_rows_are_padded_with_null_not_empty(table, write, col):
    t = table(write("r.csv", "a,b\n1,2\n3\n"))
    assert col(t, "b")["nulls"] == 1 and col(t, "b")["empties"] == 0


def test_quoted_newlines_stay_in_one_row(table, write, col):
    t = table(write("q.csv", 'id,note\n1,"line one\nline two"\n2,"plain, with comma"\n3,"say ""hi"""\n'))
    assert t["rows"] == 3
    assert col(t, "note")["string_length"]["max"] == len("line one\nline two")
    assert "\\n" in col(t, "note")["examples"][0]  # control characters are escaped in output


def test_crlf_and_mixed_line_endings(prof, write):
    p = prof(write("m.csv", b"a,b\r\n1,2\n3,4\r\n"))
    assert p["file"]["line_endings"]["style"] == "mixed"
    assert "line_endings" in {x["code"] for x in p["file_problems"]}
    assert p["tables"][0]["rows"] == 2


def test_blank_lines_are_skipped_and_counted(table, write):
    t = table(write("b.csv", "a,b\n1,2\n\n3,4\n\n"))
    assert t["rows"] == 2 and t["meta"]["blank_lines"] >= 2


def test_all_null_column(table, write, col, problems):
    t = table(write("n.csv", "id,notes\n1,\n2,\n3,\n"))
    c = col(t, "notes")
    assert c["type"] == "null" and c["empties"] == 3
    assert ("notes", "all_null") in problems(t)


def test_null_tokens_count_as_nulls_not_strings(table, write, col):
    c = col(table(write("n.csv", "v\n1\nnull\nN/A\n3\nNaN\n")), "v")
    assert c["type"] == "int" and c["nulls"] == 3


def test_huge_field_does_not_crash_and_is_truncated_in_output(table, write, col):
    big = "x" * 300_000
    t = table(write("h.csv", f"id,blob\n1,{big}\n2,short\n"))
    c = col(t, "blob")
    assert c["string_length"]["max"] == 300_000
    assert all(len(e) < 100 for e in c["examples"])
    assert len(json.dumps(t)) < 20_000


def test_duplicate_and_blank_headers_are_renamed(table, write, problems):
    t = table(write("d.csv", "a,a,,b\n1,2,3,4\n"))
    assert [c["name"] for c in t["columns"]] == ["a", "a_2", "column_3", "b"]
    assert (None, "header") in problems(t)


def test_no_header_option_generates_names(table, write):
    t = table(write("n.csv", "Ana,30\nBo,41\n"), header=False)
    assert [c["name"] for c in t["columns"]] == ["col1", "col2"] and t["rows"] == 2


def test_header_option_forces_header(table, write):
    t = table(write("n.csv", "1,2\n3,4\n"), header=True)
    assert [c["name"] for c in t["columns"]] == ["1", "2"] and t["rows"] == 1


def test_missing_file_is_a_profile_error(prof, tmp_path):
    with pytest.raises(ProfileError):
        prof(str(tmp_path / "nope.csv"))


def test_nul_byte_in_csv_does_not_crash(table, write):
    assert table(write("z.csv", b"a,b\n1,x\x00y\n2,z\n"))["rows"] == 2


# ------------------------------------------------------------- problems

def test_mixed_type_column(table, write, col, problems):
    t = table(write("m.csv", "v\n1\n2\n3\nabc\n5\n"))
    assert col(t, "v")["type"] == "mixed"
    assert ("v", "mixed_type") in problems(t)
    msg = next(p for p in t["problems"] if p["code"] == "mixed_type")["message"]
    assert "int 80.0%" in msg and "string 20.0%" in msg


def test_number_stored_as_text(table, write, col, problems):
    t = table(write("m.csv", 'price\n"$1,200.00"\n"$30.00"\n"$4,500.00"\n'))
    assert col(t, "price")["type"] == "string" and col(t, "price")["numeric_text"] == 3
    assert ("price", "numeric_text") in problems(t)


def test_leading_zero_ids_stay_text(table, write, col, problems):
    t = table(write("z.csv", "zip\n02134\n10001\n00501\n"))
    assert col(t, "zip")["leading_zero_text"] == 2 and col(t, "zip")["type"] == "mixed"
    assert ("zip", "leading_zero") in problems(t)


def test_outliers_use_iqr(table, write, col, problems):
    vals = [10, 11, 12, 12, 13, 13, 14, 14, 15, 15, 16, 400]
    t = table(write("o.csv", "v\n" + "\n".join(map(str, vals)) + "\n"))
    o = col(t, "v")["numeric"]["outliers"]
    assert o["count"] == 1 and o["high"] == 1 and o["low"] == 0 and o["extreme"] == 1
    assert o["lower_fence"] < 10 < 16 < o["upper_fence"] < 400
    assert ("v", "outliers") in problems(t)


def test_outliers_skipped_when_iqr_is_zero(table, write, col):
    t = table(write("o.csv", "v\n" + "\n".join(["5"] * 10 + ["900"]) + "\n"))
    assert "skipped" in col(t, "v")["numeric"]["outliers"]


def test_no_outlier_check_for_tiny_columns(table, write, col):
    assert "outliers" not in col(table(write("o.csv", "v\n1\n2\n300\n")), "v")["numeric"]


def test_duplicate_rows(table, write, problems):
    t = table(write("d.csv", "a,b\n1,x\n2,y\n1,x\n1,x\n"))
    assert t["duplicate_rows"]["count"] == 2 and t["duplicate_rows"]["exact"] is True
    assert (None, "duplicate_rows") in problems(t)


def test_likely_primary_key_prefers_key_like_names(table, write):
    t = table(write("k.csv", "code,order_id,qty\nA,1,5\nB,2,6\nC,3,7\n"))
    assert t["likely_primary_key"] == "order_id"
    assert "order_id" in t["candidate_keys"] and "code" in t["candidate_keys"]


def test_duplicate_values_in_a_key_column_are_flagged(table, write, problems, col):
    t = table(write("k.csv", "id,v\n1,a\n2,b\n2,c\n3,d\n"))
    assert ("id", "duplicate_key_values") in problems(t)
    assert col(t, "id")["repeated_values"] == 1 and t["likely_primary_key"] is None


def test_repeated_foreign_key_names_are_not_flagged_but_the_tables_own_id_is(table, write, problems):
    t = table(write("orders.csv", "order_id,customer_id,user.id\n1,7,9\n2,7,9\n2,8,9\n"))
    p = problems(t)
    assert ("order_id", "duplicate_key_values") in p
    assert ("customer_id", "duplicate_key_values") not in p and ("user.id", "duplicate_key_values") not in p


def test_no_key_when_columns_have_nulls(table, write):
    t = table(write("k.csv", "id,v\n1,a\n,b\n3,c\n"))
    assert "id" not in t["candidate_keys"]


def test_constant_column(table, write, problems):
    assert ("v", "constant") in problems(table(write("c.csv", "v\nx\nx\nx\n")))


def test_padded_whitespace(table, write, problems):
    assert ("v", "padded_whitespace") in problems(table(write("p.csv", 'v\n" a"\n"b "\nc\n')))


def test_problems_are_sorted_by_severity(table, write):
    t = table(write("m.csv", "v,w\n1,x\n2,x\nabc,x\n"))
    sev = [p["severity"] for p in t["problems"]]
    assert sev == sorted(sev, key=["high", "medium", "low"].index)


# ------------------------------------------------------------- dates in CSV

def test_mixed_date_formats(table, write, col, problems):
    t = table(write("d.csv", "d\n2024-01-05\n05/01/2024\n2024-02-06\n"))
    assert col(t, "d")["date"]["format"] == "mixed"
    assert ("d", "mixed_date_format") in problems(t)


def test_ambiguous_dates_are_reported_not_guessed(table, write, col, problems):
    t = table(write("d.csv", "d\n03/04/2024\n05/06/2024\n01/02/2024\n"))
    d = col(t, "d")["date"]
    assert d["ambiguous"] is True and "min" not in d and d["format"].startswith("ambiguous:")
    assert ("d", "ambiguous_date") in problems(t)


def test_one_unambiguous_value_resolves_the_whole_column(table, write, col, problems):
    t = table(write("d.csv", "d\n03/04/2024\n25/04/2024\n01/02/2024\n"))
    d = col(t, "d")["date"]
    assert d["format"] == "%d/%m/%Y" and d["min"] == "2024-02-01" and d["max"] == "2024-04-25"
    assert ("d", "ambiguous_date") not in problems(t)


def test_datetime_column_with_timezone(table, write, col):
    t = table(write("d.csv", "ts\n2024-01-05T10:00:00Z\n2024-01-06T11:30:00Z\n"))
    c = col(t, "ts")
    assert c["type"] == "datetime" and c["date"]["format"] == "%Y-%m-%dT%H:%M:%SZ"
    assert c["date"]["min"] == "2024-01-05T10:00:00"


def test_date_and_datetime_mix_is_datetime(table, write, col):
    assert col(table(write("d.csv", "d\n2024-01-05\n2024-01-06 10:00:00\n")), "d")["type"] == "datetime"


def test_bool_column(table, write, col):
    c = col(table(write("b.csv", "ok\ntrue\nfalse\nTrue\nfalse\n")), "ok")
    assert c["type"] == "bool" and c["distinct"] == 3


# ------------------------------------------------------------- unicode

def test_unicode_oddities_are_counted_per_column(table, write, col, problems):
    rows = ["id,txt", "1,a\u00a0b", "2,c\u200bd", "3,caf\u00c3\u00a9", "4,ok", "5,bad\ufffdbyte"]
    t = table(write("u.csv", "\n".join(rows) + "\n"))
    u = col(t, "txt")["unicode"]
    assert u == {"nbsp": 1, "zero_width": 1, "mojibake": 1, "replacement_char": 1}
    p = problems(t)
    assert {("txt", "nbsp"), ("txt", "zero_width"), ("txt", "mojibake"), ("txt", "replacement_char")} <= p


def test_invalid_bytes_beyond_the_sniffed_window_become_replacement_chars(table, write, col, monkeypatch):
    import dfprof.sniff as sniff
    monkeypatch.setattr(sniff, "SNIFF_BYTES", 16)
    raw = b"id,txt\n" + b"1,fine\n" * 3 + b"2,bad\xffbyte\n"
    t = table(write("u.csv", raw))
    assert col(t, "txt")["unicode"]["replacement_char"] == 1
    assert any(p["code"] == "replacement_char" and p["severity"] == "high" for p in t["problems"])


def test_invalid_bytes_inside_the_window_switch_encoding_instead(prof, write):
    p = prof(write("u.csv", b"id,txt\n1,bad\xffbyte\n"))
    assert p["file"]["encoding"]["method"] == "fallback"


def test_escaped_examples_make_odd_characters_visible(table, write, col):
    c = col(table(write("u.csv", "txt\na\u00a0b\n")), "txt")
    assert c["examples"] == ["a\\xa0b"]


# ------------------------------------------------------------- sampling

def make_numbers(write, n):
    return write("big.csv", "id,v,tag\n" + "".join(f"{i},{i % 97},t{i % 13}\n" for i in range(n)))


def test_max_rows_truncates_and_says_so(table, write):
    t = table(make_numbers(write, 1000), max_rows=100)
    assert t["rows_read"] == 100 and t["rows_profiled"] == 100 and t["rows_exact"] is False
    assert t["sampling"]["mode"] == "first_rows" and "first 100 rows" in t["sampling"]["note"]


def test_max_rows_estimates_total_from_bytes(prof, write):
    t = prof(make_numbers(write, 2000), max_rows=200)["tables"][0]
    assert 1000 < t["rows_estimated"] < 4000


def test_max_rows_larger_than_file_is_exact(table, write):
    t = table(make_numbers(write, 50), max_rows=100)
    assert t["rows_exact"] and t["sampling"]["mode"] == "exact"


def test_sample_is_flagged_and_sized(table, write):
    t = table(make_numbers(write, 2000), sample=100)
    assert t["rows"] == 2000 and t["rows_profiled"] == 100
    assert t["sampling"]["mode"] == "sample" and t["sampling"]["sampled"] is True
    assert "random sample of 100 of the 2,000 rows" in t["sampling"]["note"]
    assert t["keys_exact"] is False


def test_sample_larger_than_file_is_not_sampled(table, write):
    t = table(make_numbers(write, 50), sample=100)
    assert t["sampling"]["sampled"] is False and t["rows_profiled"] == 50


def test_sample_is_deterministic_per_seed_and_differs_across_seeds(table, write, col):
    p = make_numbers(write, 3000)
    a = col(table(p, sample=50, seed=1), "id")["numeric"]["mean"]
    b = col(table(p, sample=50, seed=1), "id")["numeric"]["mean"]
    c = col(table(p, sample=50, seed=2), "id")["numeric"]["mean"]
    assert a == b and a != c


def test_sample_mean_is_close_to_truth(table, write, col):
    m = col(table(make_numbers(write, 5000), sample=1000, seed=3), "id")["numeric"]["mean"]
    assert abs(m - 2499.5) < 250


def test_distinct_is_estimated_past_the_cap(table, write, col):
    p = write("hi.csv", "k\n" + "".join(f"key{i}\n" for i in range(20000)))
    c = col(table(p, distinct_cap=3000), "k")
    assert c["distinct_exact"] is False
    assert abs(c["distinct"] - 20000) / 20000 < 0.08
    assert c["unique_estimated"] is True and c["unique"] is False


def test_distinct_estimate_with_repeats(table, write, col):
    p = write("hi.csv", "k\n" + "".join(f"key{i % 9000}\n" for i in range(30000)))
    c = col(table(p, distinct_cap=3000), "k")
    assert abs(c["distinct"] - 9000) / 9000 < 0.08 and c["unique_estimated"] is False


def test_top_k_is_marked_inexact_after_overflow(table, write, col):
    p = write("hi.csv", "k\n" + "a\n" * 50 + "".join(f"u{i}\n" for i in range(500)))
    c = col(table(p, distinct_cap=100), "k")
    assert c["top"][0] == {"value": "a", "count": 50, "pct": pytest.approx(9.09, abs=0.01)}
    assert c["top_exact"] is False


def test_quantiles_flagged_approximate_past_reservoir(table, write, col):
    p = write("n.csv", "v\n" + "".join(f"{i}\n" for i in range(5000)))
    n = col(table(p, reservoir=500), "v")["numeric"]
    assert n["quantiles_approximate"] is True and n["min"] == 0 and n["max"] == 4999
    assert abs(n["median"] - 2499.5) < 400


def test_duplicate_row_detection_cap_is_reported(table, write):
    p = write("d.csv", "a\n" + "".join(f"{i}\n" for i in range(50)) + "1\n")
    t = table(p, dup_cap=10)
    assert t["duplicate_rows"]["exact"] is False and t["duplicate_rows"]["capped_at"] == 10


# ------------------------------------------------------------- PII

def test_pii_columns_report_counts_but_never_values(prof, write):
    csv_text = ("id,contact,call,host,notes\n"
                "1,ana@example.com,555-0101,192.0.2.10,fine\n"
                "2,bo@example.com,555-0102,192.0.2.11,fine\n"
                "3,cy@example.com,555-0103,192.0.2.12,fine\n")
    p = prof(write("pii.csv", csv_text))
    dumped = json.dumps(p)
    for secret in ("ana@example.com", "555-0101", "192.0.2.10", "bo@example.com", "555-0103"):
        assert secret not in dumped
    t = p["tables"][0]
    kinds = {c["column"]: c["kinds"] for c in t["pii_columns"]}
    assert kinds == {"contact": {"email": 3}, "call": {"phone": 3}, "host": {"ip": 3}}
    from dfprof.render import render_markdown, render_text
    for text in (render_text(p), render_markdown(p)):
        assert "ana@example.com" not in text and "values withheld" in text


def test_pii_by_column_name_alone_withholds_values(prof, write):
    p = prof(write("pii.csv", "email\nnot-really-an-email\nanother one\n"))
    dumped = json.dumps(p)
    assert "not-really" not in dumped and p["tables"][0]["pii_columns"][0]["name_hint"] == "email"


def test_pii_numeric_stats_withheld_for_phone_as_int(prof, write):
    p = prof(write("pii.csv", "phone\n5550101\n5550102\n5550103\n"))
    c = p["tables"][0]["columns"][0]
    assert "pii" in c and "min" not in c.get("numeric", {}) and "examples" not in c


def test_non_pii_free_text_is_not_flagged(table, write):
    assert table(write("t.csv", "note\nhello world\nsee you at 5\n"))["pii_columns"] == []
