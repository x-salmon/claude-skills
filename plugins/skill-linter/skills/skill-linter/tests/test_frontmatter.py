from sl_frontmatter import parse_frontmatter, as_bool


def parse(body):
    return parse_frontmatter("---\n" + body + "---\nbody\n")


def problems(fm):
    return {p[0] for p in fm.problems}


def test_parses_plain_and_quoted_values():
    fm = parse("name: a-b\ndescription: \"Hello: world\"\nlicense: 'it''s'\n")
    assert fm.fields["name"] == "a-b"
    assert fm.fields["description"] == "Hello: world"
    assert fm.fields["license"] == "it's"
    assert not fm.problems


def test_folded_and_literal_blocks():
    fm = parse("description: >\n  one\n  two\n\n  three\nwhen_to_use: |\n  a\n  b\n")
    assert fm.fields["description"] == "one two\nthree"
    assert fm.fields["when_to_use"] == "a\nb"


def test_multiline_plain_scalar_joined():
    fm = parse("description: first line\n  second line\n")
    assert fm.fields["description"] == "first line second line"


def test_lists_and_nested_map():
    fm = parse("allowed-tools:\n  - Read\n  - Grep\npaths: [a, b]\nmetadata:\n  author: x\n")
    assert fm.fields["allowed-tools"] == ["Read", "Grep"]
    assert fm.fields["paths"] == ["a", "b"]
    assert fm.fields["metadata"] == {"author": "x"}


def test_colon_space_in_plain_value_is_error():
    fm = parse("description: Use when: the user asks\n")
    assert "FM003" in problems(fm)


def test_colon_in_continuation_line_is_error():
    fm = parse("description: fine so far\n  but then: broken\n")
    assert "FM003" in problems(fm)


def test_hash_comment_truncates_value_and_warns():
    fm = parse("description: abc #def\n")
    assert fm.fields["description"] == "abc"
    assert "FM008" in problems(fm)


def test_unterminated_quote_and_reserved_start():
    assert "FM003" in problems(parse('description: "never closed\n'))
    assert "FM003" in problems(parse("description: @mention\n"))
    assert "FM003" in problems(parse("description: [open\n"))


def test_duplicate_key_warns():
    assert "FM006" in problems(parse("name: a\nname: b\n"))


def test_garbage_line_is_error():
    assert "FM003" in problems(parse("name: a\nthis is not yaml\n"))


def test_no_frontmatter_and_unterminated():
    assert not parse_frontmatter("# just a heading\n").present
    fm = parse_frontmatter("---\nname: a\nno end\n")
    assert fm.present and not fm.terminated and "FM003" in problems(fm)


def test_bom_tolerated():
    assert parse_frontmatter("﻿---\nname: a\n---\nx\n").fields["name"] == "a"


def test_booleans():
    assert as_bool("Yes") is True and as_bool("off") is False and as_bool("maybe") is None
