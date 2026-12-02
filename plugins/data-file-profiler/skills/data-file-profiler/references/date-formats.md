# Dates and times detected

A value is a date only if it matches one of these shapes AND is a real calendar date (`2023-02-29`,
`2024-13-01` and `32/01/2024` are rejected). Formats are reported strptime style.

## Dates

| Example | Reported format |
|---|---|
| `2024-01-15` | `%Y-%m-%d` |
| `2024/01/15` | `%Y/%m/%d` |
| `2024.01.15` | `%Y.%m.%d` |
| `15/01/2024`, `15-01-2024`, `15.01.2024` | `%d/%m/%Y`, and the same with `-` or `.` |
| `01/15/2024` | `%m/%d/%Y` (with `-` or `.` the same way) |
| `15 Jan 2024`, `15-Jan-2024` | `%d %b %Y`, `%d-%b-%Y` |
| `15 January 2024` | `%d %B %Y` |
| `Jan 15, 2024`, `Jan 15 2024` | `%b %d, %Y`, `%b %d %Y` |
| `January 15, 2024` | `%B %d, %Y` |

Years must be four digits. Two-digit years, `YYYYMMDD` without separators and epoch numbers are not detected
(they stay int); a column of Unix timestamps shows as `int` with a 10 or 13 digit range.

## Datetimes

A numeric date (the first rows above and the numeric day/month forms) followed by `T` or a space and a time:
`2024-01-15T10:30:00`, `2024-01-15 10:30`, `2024-01-15T10:30:00.123Z`, `2024-01-15T10:30:00+02:00`,
`01/15/2024 3:45 PM`. Seconds, fractions (up to nine digits), AM/PM and a `Z` or offset are optional and are
reflected in the format (`%Y-%m-%dT%H:%M:%S.%fZ`, `%m/%d/%Y %I:%M %p`). Time zones are reported, not applied:
ordering for min/max uses the wall-clock fields.

## Times

`10:30`, `10:30:15`, `3:45 PM`: formats `%H:%M`, `%H:%M:%S`, `%I:%M %p`. Hours above 23 or minutes above 59
are not times.

## Day/month ambiguity

`03/04/2024` is valid as day-month and as month-day. The tool keeps both readings per value and resolves the
column from the rest of its values:

- A value whose first part is above 12 (`25/04/2024`) proves day-first; a second part above 12 proves
  month-first. Ambiguous values then take that reading, and the min/max range is computed with it.
- If both orders are proven in one column, the column has `mixed` formats (high severity).
- If no value settles it, the format is reported as `ambiguous: %d/%m/%Y or %m/%d/%Y`, no range is given and
  a medium problem is raised. The tool never guesses.

## Mixed formats

If a column uses more than one resolved format (`%Y-%m-%d` and `%m/%d/%Y`), the format is `mixed`, the counts
per format are in `date.formats`, and a high-severity problem lists them. Date and datetime values in one
column are not "mixed": the column is `datetime`.

## Ranges

`date.min` and `date.max` are ISO strings (`2024-01-05` or `2024-01-05T10:00:00`), exact for the rows profiled
(a sampled run reports the range of the sample). Native date objects from XLSX or Parquet are typed but carry
no format or range in this version.
