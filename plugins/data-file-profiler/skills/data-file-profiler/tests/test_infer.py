import pytest

from dfprof.infer import (classify, looks_like_key_name, name_tokens, odd_unicode, parse_temporal, pii_kind,
                          pii_name_hint, render_ts)


@pytest.mark.parametrize("text,kind", [
    ("42", "int"), ("-7", "int"), ("+3", "int"), ("0", "int"),
    ("3.14", "float"), (".5", "float"), ("1e5", "float"), ("-2.5E-3", "float"),
    ("true", "bool"), ("No", "bool"), ("YES", "bool"),
    ("", "empty"), ("   ", "empty"),
    ("null", "null"), ("N/A", "null"), ("NaN", "null"), ("none", "null"),
    ("hello", "string"), ("12abc", "string"), ("1.2.3", "string"),
])
def test_text_source_kinds(text, kind):
    assert classify(text, True)[0] == kind


def test_leading_zero_digits_stay_text_and_are_flagged():
    assert classify("007", True) == ("string", "leading_zero")
    assert classify("0", True)[0] == "int"


@pytest.mark.parametrize("text", ["$1,234.50", "12%", "1,234", "$5", "-$3.50"])
def test_formatted_numbers_are_numeric_text(text):
    assert classify(text, True) == ("string", "numeric_text")


def test_native_numeric_string_is_number_stored_as_text():
    assert classify("123", False) == ("string", "numeric_text")
    assert classify("12.5", False) == ("string", "numeric_text")
    assert classify(123, False)[0] == "int"


def test_native_types():
    import datetime as dt
    assert classify(True, False)[0] == "bool"
    assert classify(1.5, False) == ("float", 1.5)
    assert classify(float("nan"), False)[0] == "null"
    assert classify(None, False)[0] == "null"
    assert classify({"a": 1}, False)[0] == "object"
    assert classify([1], False)[0] == "array"
    assert classify(b"ab", False)[0] == "bytes"
    assert classify(dt.date(2024, 1, 2), False)[0] == "date"
    assert classify(dt.datetime(2024, 1, 2, 3, 4), False)[0] == "datetime"


def test_bool_words_are_not_bool_for_native_strings():
    assert classify("yes", False)[0] == "string"


# ------------------------------------------------------------- dates

@pytest.mark.parametrize("text,kind,fmt", [
    ("2024-01-15", "date", "%Y-%m-%d"),
    ("2024/01/15", "date", "%Y/%m/%d"),
    ("2024.01.15", "date", "%Y.%m.%d"),
    ("15/01/2024", "date", "%d/%m/%Y"),
    ("01/15/2024", "date", "%m/%d/%Y"),
    ("15.01.2024", "date", "%d.%m.%Y"),
    ("15-01-2024", "date", "%d-%m-%Y"),
    ("15 Jan 2024", "date", "%d %b %Y"),
    ("15 January 2024", "date", "%d %B %Y"),
    ("Jan 15, 2024", "date", "%b %d, %Y"),
    ("January 15 2024", "date", "%B %d %Y"),
    ("2024-01-15T10:30:00", "datetime", "%Y-%m-%dT%H:%M:%S"),
    ("2024-01-15 10:30", "datetime", "%Y-%m-%d %H:%M"),
    ("2024-01-15T10:30:00.123Z", "datetime", "%Y-%m-%dT%H:%M:%S.%fZ"),
    ("2024-01-15T10:30:00+02:00", "datetime", "%Y-%m-%dT%H:%M:%S%z"),
    ("01/15/2024 3:45 PM", "datetime", "%m/%d/%Y %I:%M %p"),
    ("10:30", "time", "%H:%M"),
    ("10:30:15", "time", "%H:%M:%S"),
])
def test_date_formats_detected(text, kind, fmt):
    k, cands = parse_temporal(text)
    assert k == kind
    assert fmt in [f for f, _ in cands]


def test_ambiguous_day_month_gives_two_candidates():
    k, cands = parse_temporal("03/04/2024")
    assert [f for f, _ in cands] == ["%d/%m/%Y", "%m/%d/%Y"]


def test_day_above_twelve_resolves_the_order():
    assert [f for f, _ in parse_temporal("25/04/2024")[1]] == ["%d/%m/%Y"]
    assert [f for f, _ in parse_temporal("04/25/2024")[1]] == ["%m/%d/%Y"]


@pytest.mark.parametrize("text", ["2024-02-30", "2024-13-01", "32/01/2024", "2023-02-29", "25:00", "10:61",
                                  "13:00 PM", "Foo 15, 2024", "2024-01-15T25:00:00"])
def test_impossible_dates_are_not_dates(text):
    assert parse_temporal(text) is None


def test_leap_day_accepted():
    assert parse_temporal("2024-02-29")[0] == "date"


def test_render_ts_pads_and_formats():
    assert render_ts((2024, 1, 5, 0, 0, 0), "date") == "2024-01-05"
    assert render_ts((2024, 1, 5, 9, 8, 7), "datetime") == "2024-01-05T09:08:07"
    assert render_ts((0, 0, 0, 9, 8, 7), "time") == "09:08:07"


def test_date_strings_classify_as_dates_for_both_source_kinds():
    assert classify("2024-01-15", True)[0] == "date"
    assert classify("2024-01-15", False)[0] == "date"


# ------------------------------------------------------------- PII and Unicode

@pytest.mark.parametrize("text,kind", [
    ("ana@example.com", "email"), ("first.last+tag@mail.example.com", "email"),
    ("555-0142", "phone"), ("(555) 010-0142", "phone"), ("555-010-0142", "phone"), ("+1 555 010 0142", "phone"),
    ("192.0.2.14", "ip"), ("2001:db8::1", "ip"),
])
def test_pii_shapes(text, kind):
    assert pii_kind(text) == kind


@pytest.mark.parametrize("text", ["not an email", "a@b", "2024-01-15", "999.999.1.1", "12345678", "hello world",
                                  "v1.2.3"])
def test_non_pii(text):
    assert pii_kind(text) is None


def test_pii_name_hints_use_tokens():
    assert pii_name_hint("customerEmail") == "email"
    assert pii_name_hint("phone_number") == "phone"
    assert pii_name_hint("ip_address") == "ip"
    assert pii_name_hint("description") is None
    assert pii_name_hint("zipcode") is None


def test_key_name_tokens():
    assert looks_like_key_name("id") and looks_like_key_name("order_id") and looks_like_key_name("userId")
    assert looks_like_key_name("sku")
    assert not looks_like_key_name("name") and not looks_like_key_name("paid")


def test_name_tokens_split_camel_and_snake():
    assert name_tokens("userEmail_2") == ["user", "email", "2"]


def test_odd_unicode_categories():
    assert odd_unicode("plain ascii") == ()
    assert odd_unicode("caf\u00e9") == ()
    assert odd_unicode("a\u00a0b") == ("nbsp",)
    assert odd_unicode("a\u200bb") == ("zero_width",)
    assert odd_unicode("a\ufeffb") == ("zero_width",)
    assert odd_unicode("a\ufffdb") == ("replacement_char",)
    assert odd_unicode("a\x07b") == ("control_char",)
    assert odd_unicode("caf\u00c3\u00a9") == ("mojibake",)
    assert odd_unicode("it\u00e2\u20ac\u2122s") == ("mojibake",)
    assert odd_unicode("tab\tand\nnewline") == ()
