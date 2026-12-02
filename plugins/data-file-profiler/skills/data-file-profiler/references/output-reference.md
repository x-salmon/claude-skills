# Output reference (`profile --json`)

```
{ "tool", "version",
  "file": { "path", "name", "size_bytes", "format",
            "encoding": {"label", "codec", "bom", "method"},       (text formats)
            "line_endings": {"lf", "crlf", "cr", "style", "mixed", "final_newline", "scanned_bytes"} },
  "file_problems": [problem],
  "tables": [table] }
```

## table

| Field | Meaning |
|---|---|
| `name`, `kind` | table, sheet or file stem; `rows` (CSV, SQLite, XLSX, Parquet) or `records` (JSON, JSONL) |
| `rows`, `rows_exact` | total rows when known (null if truncated and unknown); `rows_estimated` when estimated from bytes read |
| `rows_read`, `rows_profiled` | rows read from the file; rows the statistics are based on |
| `sampling` | `mode` (`exact`, `first_rows`, `sample`), `sampled`, `note` (the sentence shown in reports) |
| `duplicate_rows` | `count`, `pct`, `exact`, `capped_at` |
| `candidate_keys`, `likely_primary_key`, `keys_exact` | unique non-null int/string columns; the best one (a declared SQLite key wins; none if the table's own `id` column has duplicates) |
| `pii_columns` | `column`, `kinds` (email/phone/ip counts), `matches`, `name_hint`: never values |
| `meta` | format details: delimiter, quote, header and reason, ragged counts, blank lines, parse errors, SQLite declared types, keys, foreign keys and unique indexes, Parquet row groups, JSON shape |
| `problems` | list of `{severity, column, code, message}` sorted high, medium, low |
| `columns` | list of column objects |

## column

`name` (the path for nested JSON), `type`, `kinds` (counts per kind), `non_null`, `nulls`, `empties`,
`null_pct`, `empty_pct`, `distinct`, `distinct_exact`, `unique`, `unique_estimated`, and when relevant:

- `numeric`: `count, min, max, mean, median, std, q1, q3, quantiles_approximate` and `outliers`
  (`lower_fence, upper_fence, count, low, high, extreme, estimated`)
- `string_length`: `min, max, mean`
- `date`: `kind, format, min, max, formats, ambiguous, ambiguous_values`
- `top`: `[{value, count, pct}]` and `top_exact`; omitted when every value is unique
- `examples`: up to three distinct values, escaped and truncated to 40 characters
- `repeated_values`, `repeated_extra_rows`, `repeats_exact`: values occurring more than once
- `numeric_text`, `leading_zero_text`, `padded_whitespace`, `nonfinite`
- `unicode`: counts of values with `nbsp`, `zero_width`, `replacement_char`, `control_char`, `mojibake`
- `pii`: `kinds`, `matches`, `pct`, `name_hint`, `values_withheld: true`. When present, `examples`, `top` and
  numeric min, max, median and quartiles are removed from the column.
- JSON only: `segments`, `observations`, `presence`, `presence_pct`

## problem codes

High: `mixed_type`, `mixed_date_format`, `duplicate_key_values`, `ragged_rows`, `parse_errors`, `stream_error`,
`empty`, `encoding_guess`, `replacement_char`, `mojibake`.
Medium: `all_null`, `numeric_text`, `outliers`, `ambiguous_date`, `duplicate_rows`, `no_rows`, `header`,
`nbsp`, `zero_width`, `control_char`, `line_endings`.
Low: `constant`, `leading_zero`, `padded_whitespace`, `empty_strings`, `empty_rows`, `no_key`, `pii`,
`delimiter`, `bom`.

## PII detection

Shapes only, on string values: emails (`local@domain.tld`), phones (US style `555-010-0142`,
`(555) 010-0142`, `555-0142`, and `+` international forms), IPv4 and IPv6. A column is flagged when at least
20 percent of its strings match, or when its name contains an email, phone, mobile, tel, cell, fax or ip
token. Flagged columns have their values withheld everywhere; `head --mask-pii` masks by cell shape and
column name. Names, addresses, ids and free text are not detected: "no PII hints" does not mean "no personal
data".
