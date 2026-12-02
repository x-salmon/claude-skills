# Type inference rules

Each non-empty value is classified on its own, then a column's type is decided from the mix.

## Per value

Text sources (CSV, TSV) hand the tool strings, so strings are parsed. Typed sources (JSON, SQLite, XLSX,
Parquet) already carry types, so a string stays a string. The order of checks for a string:

1. Strip whitespace. Nothing left: `empty` (counted separately from null).
2. Null tokens, any case: `null`, `none`, `nan`, `n/a`, `na`, `nil`, `#n/a`, `<null>` count as `null`.
3. Bool (text sources only): `true`, `false`, `yes`, `no`, any case. `0`/`1`, `t`/`f` and `y`/`n` are NOT
   bool: they are ints or strings, because they collide with grades, flags and codes.
4. Number (text sources only), ASCII digits only:
   - `int`: optional sign, then `0` or digits without a leading zero (`42`, `-7`, `+3`).
   - digit strings with a leading zero (`007`, `02134`) stay `string` and are counted as `leading_zero_text`:
     they are nearly always identifiers (zip codes, account numbers) and would lose information as ints.
   - `float`: digits with a point and/or exponent (`3.14`, `.5`, `1e5`, `-2.5E-3`). Overflow to infinity
     makes it a string.
5. Date, datetime or time (see `date-formats.md`) when the value has a separator and is a valid calendar date.
6. Number-like text: `1,234`, `$5`, `12%`, `$1,200.50` are `string`, counted as `numeric_text`. In typed
   sources any string that is a plain int or float is also `numeric_text` ("number stored as text").
7. Otherwise `string`.

Typed values: Python `bool` is bool (checked before int), `int`, `float`, `Decimal` is float, NaN is null,
`datetime`/`date`/`time` objects are datetime/date/time (no format, no range), bytes are `bytes`, JSON
objects are `object`, arrays are `array`.

## Per column

The kinds seen among non-null, non-empty values decide the type:

| kinds seen | column type |
|---|---|
| none | `null` |
| `int` only | `int` |
| `int` and `float` | `float` |
| `date` only / `datetime` only / both | `date` / `datetime` / `datetime` |
| any single other kind | that kind |
| anything else | `mixed` |

`mixed` always comes with the per-kind counts (`kinds`) and a high-severity problem showing the percentages,
for example "int 98.2%, string 1.8%": usually a few bad cells ("unknown", "--") in a numeric column.

## Why these choices

- Identifiers are not numbers. Treating `007` as 7 silently corrupts data on a round trip.
- Decimal commas (`1,50`) are not guessed: a semicolon CSV with `1,50` reports a `string` column, because
  the same text could be a list. Check `examples`.
- Nulls versus empties: an empty CSV cell is `empty`; a short row padded by the reader is `null`. Diff and
  schema generation treat both as "missing values" for nullability.
- Booleans in JSON are real booleans; the strings "true"/"false" in JSON stay strings.

## Known limits

- Classification is value by value: a column of 99 ints and one date is `mixed`, not "int with a bad cell".
- Integers of more than 15 digits are ints, but mean and standard deviation use floating point.
- Currency symbols other than `$`, euro, pound and yen are not recognised as number-like text.
