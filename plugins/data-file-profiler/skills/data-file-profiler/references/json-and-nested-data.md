# JSON, JSONL and nested data

## Shapes handled

| Input | Handling |
|---|---|
| JSONL / NDJSON (one value per line) | streamed line by line; blank lines skipped; invalid lines counted (`parse_errors`, first five line numbers) |
| `.json` top-level array | streamed element by element with an incremental decoder (1 MB chunks, doubling for huge elements), so arrays larger than memory work |
| `.json` object wrapping exactly one array of objects (`{"meta": ..., "results": [...]}`) | the array is the table (`wrapper_key`); loaded in memory |
| `.json` any other object | one record; loaded in memory, refused above 200 MB |
| `.json` file whose content is really JSONL | detected from the first two lines |
| top-level scalars or arrays of scalars | column named `$` |

A truncated or malformed file stops with a `stream_error` problem and the statistics of the records read so far.

## Flattened paths

Every record is flattened to field paths: `user.name`, `items[].sku`, `items[].qty`. Each container is also a
path with type `object` or `array` (`user`, `items`). Keys that are not plain identifiers are bracketed:
`["a.b"]`, `["c d"].e`.

Per path: `presence` and `presence_pct` (records where the path occurs at all), `type` and `kinds`, `nulls`,
and the usual statistics over the values seen. Rules:

- Missing counts as null: `nulls = explicit nulls + records without the path`.
- For array element paths (`tags[]`) the denominator is the number of observations, not records; their
  `presence` counts records with at least one element.
- Only the first 1,000 elements of one array in one record are observed.
- Nesting deeper than 32 levels is not descended.
- Key order does not matter for duplicate-record detection.

`unique`, `top` and `distinct` for a path describe the values seen at that path, over all array elements.

## Mixed shapes

If the same path is sometimes a number and sometimes an object, its `kinds` shows both and its type is
`mixed`; generated JSON Schemas use `anyOf` when containers are involved and a type list for scalars.

## Schema generation from nested data

- JSON Schema keeps the nesting: objects with `properties` and `required` (present in every record), arrays
  with `items`, and `["type", "null"]` where an explicit null was seen.
- SQL flattens nested objects into `parent_child` columns and stores arrays as JSON (`JSONB`, `JSON`, `TEXT`).
- Dataclass and pydantic output create one class per nested object (`EventsUser`) and `List[...]` for arrays.

## Not handled

Concatenated JSON that is not newline separated, and top-level JSON objects over 200 MB. Convert those to
JSONL first (for example with `jq -c '.[]'`).
