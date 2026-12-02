---
name: data-file-profiler
description: Profile a data file WITHOUT reading it into the conversation (CSV, TSV, JSON, JSONL, SQLite, Parquet, XLSX). Streams the file and reports rows, encoding and delimiter, each column's inferred type, nulls, distinct counts, numeric stats, top values and problems (outliers, duplicate rows or keys, mixed types, numbers stored as text, odd Unicode, ragged rows), a field-path schema for nested JSON, and PII hints with column names and counts only. Also emits JSON Schema, SQL or Python models, diffs two files and prints safe truncated previews. Use whenever the user asks what is in a data file, export or database, its schema, whether it is clean, why an import fails or how two versions differ, and BEFORE you cat, Read or paste any data file that may be large or hold personal data.
---

# Data file profiler

Profile first, read second. A data file is usually too big or too repetitive to read, and a profile answers
most questions in a few hundred tokens: what the columns are, what types and ranges they hold, what is broken,
and what a handful of rows look like. The tool is `scripts/dfp.py` (Python 3.8+, standard library only for
CSV/TSV/JSON/JSONL/SQLite; `pyarrow` for Parquet and `openpyxl` for XLSX are optional).

`<skill>` below means this skill's folder (where this SKILL.md is). Run everything with `python -I` so no file
in the current folder or the data folder can be imported as code. Use `python3` where `python` is missing.

```
python -I <skill>/scripts/dfp.py profile FILE [--json | --markdown] [--sample N] [--max-rows N]
python -I <skill>/scripts/dfp.py schema  FILE --to jsonschema|sql|dataclass|pydantic [--dialect sqlite|postgres|mysql]
python -I <skill>/scripts/dfp.py diff    A B [--json] [--exit-code]
python -I <skill>/scripts/dfp.py head    FILE [-n 10] [--max-cell 60] [--columns a,b] [--mask-pii]
```

## Rules

1. **Do not `cat`, `head`, `Read` or paste a data file you have not profiled.** Run `profile` first. For a
   file over about 50 MB, or of unknown size, add `--sample 50000` (random rows, whole file read once) or
   `--max-rows 200000` (first rows only; fastest).
2. **Use `head` for rows, not `Read`.** It truncates long cells, escapes control characters and can mask
   emails, phones and IPs with `--mask-pii`.
3. **Never ask for PII values.** Columns that look like emails, phones or IPs show a name and a count; the
   profile deliberately withholds their examples, top values and min/max. Do not work around that by reading
   the raw file. Reason from the counts and string lengths instead.
4. **Say when numbers are sampled.** If the report contains a `SAMPLED:` line, every count, distinct number
   and uniqueness claim is about the sample. Repeat that caveat when you quote the numbers.
5. The tool only reads (SQLite is opened read-only), but profile a copy if another process is still writing.

## Reading the text report

Top of the report: file size and format, encoding (with BOM), line endings, and for CSV the delimiter, quote
and whether a header row was detected and why. Then per table:

- `stats:` / `SAMPLED:` says exactly which rows the numbers come from. The row count is exact unless it says
  "at least ... (about ... estimated)".
- `duplicate rows`, `likely primary key`, `unique columns`: a column is listed only if it is unique and has no
  nulls in the rows profiled. "(not exact)" means estimated or sampled.
- `PROBLEMS` is sorted high, medium, low. High means data is probably wrong or will break an import (mixed
  types, ragged rows, duplicate values in the table's own `id`, mojibake, mixed date formats, parse errors).
  Medium means worth checking (outliers, numbers stored as text, duplicate rows, NBSP or zero-width
  characters, mixed line endings, ambiguous day/month dates). Low is informational.
- `COLUMNS`: type (date columns show the detected format in brackets), nulls and empty strings (separate
  counts), `distinct` (exact up to 20,000 per column, then "(estimated)", about 2 percent error), numeric
  summary, outliers by the 1.5 x IQR rule, string length stats, date range, top values and examples.
- JSON and JSONL show one line per field path (`user.name`, `tags[]`) with `present in N% of records`;
  missing fields count as nulls. A `mixed` path lists the kinds seen.

Types: `int`, `float`, `bool`, `date`, `datetime`, `time`, `string`, `bytes`, `object`, `array`, `null` (every
value empty) and `mixed` (more than one kind; the breakdown is in the problems and `kinds`). CSV text is
parsed: "42" is an int, "007" stays text (an identifier), "$1,200" is a string flagged as a number stored as
text.

## Workflow

1. `profile FILE` (add `--sample`/`--max-rows` for big files; `--json` when you will process it with code).
2. Act on PROBLEMS first: fix the delimiter or encoding (`--delimiter`, `--encoding`), decide what to do about
   mixed types and duplicates, then re-profile.
3. `head FILE -n 5` to see real rows only if the profile is not enough; `--columns` narrows it.
4. `schema FILE --to ...` turns the profile into a JSON Schema, SQL table or Python model. Review the
   generated constraints: they come from the rows profiled and are not proven.
5. `diff old new` for two versions of an export: schema changes (columns, types, nullability, date format) are
   listed apart from statistic changes (row counts, ranges, means).
6. SQLite and XLSX hold several tables or sheets: all are profiled; `--table NAME` picks one.

## Limits to remember

- Sampling and `--max-rows` change what the numbers mean; see `references/sampling-accuracy.md`.
- Type inference is rule based (`references/type-inference.md`). Day/month order is reported as ambiguous when
  no value settles it; the tool never guesses.
- A top-level JSON object (not an array, not JSONL) is loaded whole, so it is refused above 200 MB.
- Native date/datetime cells from XLSX and Parquet are typed but have no format or range yet.
- Parquet and XLSX need `pip install pyarrow openpyxl`. `python -I` ignores `pip install --user` packages; if
  the tool says a library is missing although it is installed, install it into the main environment or rerun
  without `-I` from an empty directory.
- Exit codes: 0 ok, 2 bad input or option, 3 optional library missing.

Deeper reference: `references/type-inference.md`, `references/date-formats.md`, `references/outliers.md`,
`references/sampling-accuracy.md`, `references/encoding-and-delimiters.md`,
`references/json-and-nested-data.md`, `references/output-reference.md`.
