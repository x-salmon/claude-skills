from dfprof.render import render_markdown, render_text


def big(write, n=3000):
    return write("big.csv", "id,v\n" + "".join(f"{i},{i % 7}\n" for i in range(n)))


def test_text_report_for_a_truncated_read_says_so(prof, write):
    text = render_text(prof(big(write), max_rows=100))
    assert "at least 100 rows (about" in text and "estimated from bytes read" in text
    assert "SAMPLED: only the first 100 rows were read" in text


def test_text_report_for_a_sample_says_so(prof, write):
    text = render_text(prof(big(write), sample=100))
    assert "3,000 rows, 2 columns" in text
    assert "SAMPLED: statistics come from a uniform random sample of 100 of the 3,000 rows" in text
    assert "lower bounds" in text


def test_markdown_report_flags_sampling_and_lists_columns(prof, write):
    md = render_markdown(prof(big(write), sample=100))
    assert "**SAMPLED**" in md and "| `id` | int |" in md and "### Columns" in md


def test_exact_report_has_no_sampling_banner(prof, write):
    text = render_text(prof(big(write, 50)))
    assert "SAMPLED" not in text and "statistics cover all 50 rows" in text


def test_outlier_free_numeric_column_says_none(prof, write):
    text = render_text(prof(write("n.csv", "v\n" + "\n".join(str(i) for i in range(30)) + "\n")))
    assert "outliers: none outside" in text


def test_problems_section_lists_severity_and_column(prof, write):
    text = render_text(prof(write("m.csv", "v\n1\n2\nabc\n")))
    assert "PROBLEMS (" in text and "[high] v: mixed types" in text


def test_clean_file_says_no_problems(prof, write):
    assert "PROBLEMS: none found" in render_text(prof(write("c.csv", "a,b\n1,x\n2,y\n3,z\n")))


def test_max_columns_note_in_markdown(prof, write):
    p = write("w.csv", ",".join(f"c{i}" for i in range(6)) + "\n" + ",".join("1" * 6) + "\n")
    md = render_markdown(prof(p), max_columns=2)
    assert "4 more columns not shown" in md


def test_pipes_in_cells_do_not_break_markdown_tables(prof, write):
    md = render_markdown(prof(write("p.csv", "a|b,c\n1,2\n")))
    assert "`a" + chr(92) + "|b`" in md


def test_estimated_distinct_never_exceeds_the_value_count(prof, write):
    t = prof(write("d.csv", "k\n" + "".join(f"{i}\n" for i in range(4000))), distinct_cap=2500)["tables"][0]
    c = t["columns"][0]
    assert c["distinct_exact"] is False and c["distinct"] <= 4000
