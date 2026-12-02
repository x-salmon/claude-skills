import codecs

import pytest

from dfprof.common import ProfileError
from dfprof.sniff import sniff_csv, sniff_delimiter, sniff_encoding, sniff_header, sniff_line_endings

BODY = "id,name\n1,caf\u00e9\n2,Bo\n"


def enc(path, **kw):
    return sniff_encoding(path, **kw)


def test_plain_ascii(write):
    e = enc(write("a.csv", "a,b\n1,2\n"))
    assert (e["codec"], e["label"], e["bom"]) == ("utf-8", "ascii", False)


def test_utf8(write):
    e = enc(write("a.csv", BODY))
    assert (e["codec"], e["label"], e["method"]) == ("utf-8", "utf-8", "strict-utf8")


def test_utf8_bom(write):
    e = enc(write("a.csv", codecs.BOM_UTF8 + BODY.encode()))
    assert e["codec"] == "utf-8-sig" and e["bom"] and e["method"] == "bom"


@pytest.mark.parametrize("codec,bom", [("utf-16", True), ("utf-16-le", False), ("utf-16-be", False)])
def test_utf16_with_and_without_bom(write, codec, bom):
    e = enc(write("a.csv", BODY.encode(codec)))
    assert e["codec"].startswith("utf-16") and e["bom"] is bom


def test_invalid_utf8_falls_back_to_cp1252(write):
    e = enc(write("a.csv", "id,name\n1,caf\u00e9\n".encode("cp1252")))
    assert e["codec"] == "cp1252" and e["method"] == "fallback"


def test_empty_file(write):
    assert enc(write("a.csv", b""))["method"] == "empty-file"


def test_forced_encoding_and_unknown_encoding(write):
    p = write("a.csv", "a\n1\n")
    assert enc(p, override="latin-1")["method"] == "forced"
    with pytest.raises(ProfileError):
        enc(p, override="no-such-codec")


def test_multibyte_char_split_at_sniff_boundary_is_not_an_error(write, monkeypatch):
    import dfprof.sniff as sniff
    monkeypatch.setattr(sniff, "SNIFF_BYTES", 5)
    assert enc(write("a.csv", "ab\u00e9\u00e9\u00e9\u00e9\n"))["codec"] == "utf-8"


# ------------------------------------------------------------- line endings

@pytest.mark.parametrize("raw,style", [
    (b"a\nb\nc\n", "LF"), (b"a\r\nb\r\nc\r\n", "CRLF"), (b"a\rb\rc\r", "CR"),
    (b"a\r\nb\nc\r\n", "mixed"), (b"single line", "none"),
])
def test_line_ending_styles(write, raw, style):
    assert sniff_line_endings(write("a.csv", raw), "utf-8")["style"] == style


def test_line_ending_counts_and_final_newline(write):
    le = sniff_line_endings(write("a.csv", b"a\r\nb\nc\r\nd"), "utf-8")
    assert (le["crlf"], le["lf"], le["cr"]) == (2, 1, 0)
    assert le["mixed"] and le["final_newline"] is False


def test_crlf_split_across_chunks_counts_once(write, monkeypatch):
    p = write("a.csv", b"a\r\n" * 5)
    le = sniff_line_endings(p, "utf-8")
    assert le["crlf"] == 5 and le["cr"] == 0 and le["lf"] == 0


def test_line_endings_in_utf16(write):
    le = sniff_line_endings(write("a.csv", "a\r\nb\r\n".encode("utf-16")), "utf-16")
    assert le["style"] == "CRLF"


# ------------------------------------------------------------- delimiter

@pytest.mark.parametrize("text,delim", [
    ("a,b,c\n1,2,3\n4,5,6\n", ","),
    ("a;b;c\n1;2;3\n4;5;6\n", ";"),
    ("a\tb\tc\n1\t2\t3\n4\t5\t6\n", "\t"),
    ("a|b|c\n1|2|3\n4|5|6\n", "|"),
])
def test_delimiters(text, delim):
    assert sniff_delimiter(text)[0] == delim


def test_semicolon_file_with_decimal_commas_prefers_semicolon():
    text = "item;price;qty\nwidget;1,50;3\ngadget;2,25;4\nthing;3,75;5\n"
    assert sniff_delimiter(text)[0] == ";"


def test_comma_inside_quotes_does_not_confuse():
    text = 'name,notes\n"Ana, A.","likes a, b, c"\n"Bo","x"\n'
    assert sniff_delimiter(text)[0] == ","


def test_single_column_reports_not_detected():
    delim, found, _ = sniff_delimiter("alpha\nbeta\ngamma\n")
    assert delim == "," and found is False


def test_forced_delimiter_wins():
    assert sniff_delimiter("a,b\n1,2\n", forced=";")[0] == ";"


def test_tsv_extension_prefers_tab():
    assert sniff_delimiter("a\tb,c\n1\t2,3\n", ext=".tsv")[0] == "\t"


# ------------------------------------------------------------- header

def test_header_above_typed_columns():
    assert sniff_header([["id", "score"], ["1", "2.5"], ["2", "3.5"]])[0] is True


def test_no_header_when_first_row_is_data():
    assert sniff_header([["1", "2.5"], ["2", "3.5"], ["3", "4.5"]])[0] is False


def test_all_text_file_with_unique_labels_is_header():
    assert sniff_header([["first", "second"], ["alpha", "beta"], ["gamma", "delta"]])[0] is True


def test_repeated_labels_are_not_a_header():
    assert sniff_header([["x", "x"], ["alpha", "beta"]])[0] is False


def test_sniff_csv_end_to_end(write):
    p = write("a.csv", "id;name\n1;Ana\n2;Bo\n")
    s = sniff_csv(p, "utf-8")
    assert s["delimiter"] == ";" and s["header"] is True and s["quoted_fields_seen"] is False


def test_forced_header_overrides(write):
    p = write("a.csv", "1,2\n3,4\n")
    assert sniff_csv(p, "utf-8", forced_header=True)["header_reason"] == "forced"
