# data-file-profiler

A Claude Code skill that profiles a data file without reading it into the conversation. It streams CSV, TSV,
JSON, JSONL/NDJSON and SQLite (and optionally Parquet and XLSX) and reports what is in them: size, encoding,
delimiter, row counts, per-column types and statistics, and the problems worth knowing about. It can also
emit a schema, diff two files and print safe row previews.

Python 3.8+. Standard library only for CSV, TSV, JSON, JSONL and SQLite. Parquet needs `pyarrow` and XLSX
needs `openpyxl` (`pip install -r requirements-optional.txt`).

## Install

As a Claude Code plugin from the marketplace, or copy `skills/data-file-profiler/` into `~/.claude/skills/`.

## Quick start

```
python -I scripts/dfp.py profile customers.csv
python -I scripts/dfp.py profile events.jsonl --markdown
python -I scripts/dfp.py profile big.csv --sample 50000
python -I scripts/dfp.py schema customers.csv --to sql --dialect sqlite
python -I scripts/dfp.py diff export_old.csv export_new.csv
python -I scripts/dfp.py head customers.csv -n 5 --mask-pii
```

Use `python3` where `python` is not available. `-I` (isolated mode) keeps the current folder and the data
folder off the import path; note that it also ignores `pip install --user` packages.

## Commands and flags

### `profile FILE`

| Flag | Meaning |
|---|---|
| `--json` / `--markdown` | machine-readable JSON (see `references/output-reference.md`) or a Markdown report; default is text. The two are mutually exclusive |
| `--output FILE` | write the report to a file instead of stdout |
| `--max-columns N` | columns shown in text/markdown (default 50; JSON always has all) |
| `--sample N` | profile a uniform random sample of N rows (one pass over the whole file) |
| `--max-rows N` | read only the first N rows |
| `--seed N` | seed for sampling and reservoirs (default 0, so reruns agree) |
| `--top K` | top values per column (default 5) |
| `--distinct-cap N` | exact distinct tracking per column before estimating (default 20,000) |
| `--table NAME` | one SQLite table or XLSX sheet (default: all) |
| `--input-format csv\|json\|jsonl\|sqlite\|parquet\|xlsx` | override format detection (normally by magic bytes, then extension, then content) |
| `--delimiter X` | CSV delimiter: a character, or `tab`, `comma`, `semicolon`, `pipe` |
| `--encoding NAME` | text encoding, for example `cp1252`, `utf-16`, `shift_jis` |
| `--header` / `--no-header` | force whether the first row is a header |

### `schema FILE --to TARGET`

Targets: `jsonschema` (default), `sql`, `dataclass`, `pydantic`. `--dialect postgres|sqlite|mysql` (default
postgres) applies to SQL. `--output FILE`. It takes all the source and sampling flags of `profile` and uses the
first table (`--table` to choose). Generated constraints come from the rows profiled and are not proven: a
primary key is only emitted when uniqueness was measured exactly.

### `diff A B`

Profiles both files and compares them. Schema differences (columns added, removed or reordered, type changes,
nullability, date format) are listed separately from statistic differences (row counts, ranges, means by 10
percent or more, null rate by 5 points or more, longest string, date range, uniqueness, PII hints).
`--json` for machine output, `--exit-code` to exit 1 when the schema changed. Takes the source and sampling
flags.

### `head FILE`

`-n N` rows (default 10), `--max-cell N` characters per cell (default 60; longer cells end in
`... (+N chars)`), `--columns a,b`, `--table`, `--json`, and `--mask-pii` to withhold emails, phones and IPs by
cell shape and by column name. Control characters, tabs, newlines, NBSP and zero-width characters are shown
escaped (`a\nb`, `\xa0`), so a cell cannot spoof the output.

Exit codes: 0 ok, 2 bad input or option (message on stderr, no traceback), 3 an optional library is missing.

## Example output

All fixtures are invented (example.com addresses, 555 numbers).

### CSV (with problems)

```
FILE customers.csv
  665 B | csv | encoding ascii | line endings CRLF

TABLE customers: 11 rows, 7 columns
  delimiter ',' | quote '"' | header yes (first row is text above typed columns)
  stats: statistics cover all 11 rows
  duplicate rows: 1
  PII hints: email (email 11); phone (phone 11) - values withheld
  PROBLEMS (8)
    [high] id: key-like column has 1 repeated values (1 extra rows)
    [high] signup: dates use several formats: %Y-%m-%d (10), %m/%d/%Y (1)
    [medium] 1 duplicate rows (9.09%)
    [medium] spend: 1 IQR outliers (0 low, 1 high; 1 extreme) outside -229.656..622.094
    [low] no column is unique and non-null: no single-column key
    [low] email: looks like personal data (email 11); values withheld from this report
    [low] phone: looks like personal data (phone 11); values withheld from this report
    [low] spend: 1 empty-string values (separate from 0 nulls)
  COLUMNS
    id  int  nulls 0 (0.0%)  empty 0  distinct 10
    ...
    email  string  nulls 0 (0.0%)  empty 0  distinct 10
        string length: min 14  max 15  mean 14.45
        PII hint: email: 11 (values withheld)
    ...
    spend  float  nulls 0 (0.0%)  empty 1  distinct 9
        numeric: min 0  max 9999  mean 1134.975  median 111.125  std 3116.495466  IQR 89.75..302.6875
        outliers: 1 outside -229.65625..622.09375, 1 extreme
        top: 310.25 x2, 0 x1, 101.75 x1, 120.50 x1, 280.00 x1
        examples: '120.50', '0', '95.00'
```

### JSONL / nested JSON

```
TABLE events: 4 rows, 9 columns
  duplicate rows: 0 | unique columns: id
  PROBLEMS (1)
    [high] ms: mixed types: int 75.0%, string 25.0%
  COLUMNS
    user  object  nulls 1 (25.0%)
        present in 100.0% of records
    user.id  int  nulls 1 (25.0%)  empty 0  distinct 2
        numeric: min 1  max 2  mean 1.333333  median 1  std 0.57735  IQR 1..1.5
        present in 75.0% of records
    ts  datetime [%Y-%m-%dT%H:%M:%SZ]  nulls 0 (0.0%)  empty 0  distinct 4  UNIQUE
        datetime range: 2024-05-01T10:00:00 .. 2024-05-02T08:30:00
    tags[]  string  nulls 0 (0.0%)  empty 0  distinct 3  UNIQUE
        present in 50.0% of records
    ms  mixed  nulls 0 (0.0%)  empty 0  distinct 4  UNIQUE
        kinds: int 3, string 1
```

### SQLite (every table and view)

```
TABLE products: 3 rows, 4 columns
  table | declared primary key sku
  duplicate rows: 0 | likely primary key: sku | unique columns: sku, title
  PROBLEMS: none found
```

### XLSX (every sheet; needs openpyxl)

```
TABLE Budget: 4 rows, 3 columns
  header yes
  amount  float  nulls 1 (25.0%)  empty 0  distinct 3  UNIQUE
      numeric: min 1200.5  max 5000  mean 2500.166667  median 1300  std 2165.490726  IQR 1250.25..3150
```

### Parquet (needs pyarrow)

Same layout as SQLite: one table, exact row count from file metadata, the Arrow types in `meta.declared_types`,
row group count in `meta.row_groups`. Parquet output has not been captured on the machine this was written on
(pyarrow was not installed); the parquet tests skip when it is missing and run in CI where it is installed.

### Sampled run

```
TABLE big: at least 100,000 rows (about 512,778 total, estimated from bytes read), 8 columns
  SAMPLED: only the first 100,000 rows were read (--max-rows); later rows are not represented; statistics come
  from a uniform random sample of 20,000 of the 100,000 rows read (--sample, seed 0); counts are sample counts
  and distinct counts are lower bounds
```

### Markdown

`profile --markdown` gives a heading per table, a Problems list, a column summary table
(`| column | type | nulls | empty | distinct |`) and a bullet list of details per column.

### head

```
customers.csv / customers: first 3 rows, 7 columns
  #  id  name      email             phone             signup      plan  spend
  1  1   Ana Ruiz  <email withheld>  <phone withheld>  2024-01-05  pro   120.50
  2  2   Bo Chen   <email withheld>  <phone withheld>  2024-01-17  free  0
  3  3   Cy Dole   <email withheld>  <phone withheld>  2024-02-02  pro   95.00
```

### schema

```
$ dfp.py schema customers.csv --to sql --dialect sqlite
CREATE TABLE "customers" (
  "id" INTEGER NOT NULL,
  "name" TEXT NOT NULL,
  ...
  "spend" REAL
);
```

`--to dataclass` produces one `@dataclass` per nested object, required fields first, `Optional[...] = None`
for nullable or sometimes-missing fields, and `Union[int, str]` for mixed columns. `--to pydantic` is the same
with `BaseModel` (pydantic v2 syntax) and `Field(alias=...)` where a column name is not a valid identifier.

### diff

```
DIFF customers.csv -> c2.csv
  schema changes: 3 | statistic changes: 13
  SCHEMA
    customers / c2.signup: date format: mixed -> %Y-%m-%d
    customers / c2.plan: missing values: no -> yes
  STATS
    customers / c2: rows: 11 -> 5 (-54.5%)
```

## What it detects

- **Size and encoding**: file size, row count, BOM, UTF-8/UTF-16/UTF-32, cp1252 fallback, line endings (LF,
  CRLF, CR, mixed), delimiter (comma, semicolon, tab, pipe), quote, header row, ragged rows, blank lines.
- **Columns**: type (int, float, bool, date, datetime, time, string, bytes, object, array, mixed), nulls and
  empties, distinct count, min/max/mean/median/stddev, quartiles, top values, string lengths, examples.
- **Problems**: IQR outliers, duplicate rows, duplicate values in key-like columns, likely primary key, mixed
  types, numbers stored as text, leading-zero identifiers, mixed or ambiguous date formats, padded whitespace,
  NBSP, zero-width and control characters, mojibake, replacement characters, constant and all-null columns.
- **JSON**: flattened field paths with presence percentage and types, nested arrays.
- **PII hints**: emails, phones and IPs by shape or column name; counts only, values withheld everywhere.

## Performance notes

- Memory is bounded per column (see `references/sampling-accuracy.md`), and files are read once, in a stream,
  so files larger than memory work. JSON top-level arrays and JSONL stream; a top-level JSON object is loaded
  whole.
- Measured on one Windows laptop with Python 3.13, a 35 MB, 500,000 row, 8 column CSV: full profile about
  20 seconds; `--max-rows 100000` about 4 seconds; `--sample 20000` about 2 seconds. Cost is dominated by per
  value analysis (about 5 microseconds per cell), so wide files cost more per row. Your numbers will differ.
- For a quick look at anything over a few hundred MB use `--sample 50000`; for a file you know is shuffled,
  `--max-rows 200000` is faster still. Parquet cost depends on pyarrow; XLSX is read in openpyxl's read-only
  mode, which is slow for large workbooks.
- Lower `--distinct-cap` for wide, high-cardinality tables to save memory.

## Limits

- Statistics are for the rows profiled. A sample cannot prove absence of rare problems, uniqueness or the
  true maximum (`references/sampling-accuracy.md`).
- Type inference is rule based; decimal commas, two-digit years and epoch timestamps are not interpreted.
- PII detection is shape based and limited to emails, phones and IPs. It is a safety net, not a classifier.
- Native date cells in XLSX and Parquet have a type but no format or range.
- Encoding sniffing reads the first 4 MB; delimiter sniffing the first 256 KB.
- The profiler never executes or evaluates data, and never writes to the file; SQLite is opened read-only.

## Tests

```
python -m pytest tests -q -p no:cacheprovider
```

Fixtures are generated inside the tests from small invented data (BOM, semicolon CSV, ragged rows, quoted
newlines, empty file, all-null column, huge field, UTF-16, cp1252, JSON streaming across chunk boundaries,
SQLite multi-table, XLSX and Parquet when the libraries are installed, which skip cleanly when they are not).
