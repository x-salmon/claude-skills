# Encoding, BOM, line ending, delimiter, quote and header sniffing

## Encoding

Applies to CSV, TSV, JSON and JSONL. SQLite, Parquet and XLSX define their own text encoding.

1. **BOM** (first bytes): UTF-8 (`EF BB BF`), UTF-16 LE/BE, UTF-32 LE/BE. Reported as "with BOM"; the BOM is
   removed so the first header is not polluted. A UTF-8 BOM raises a low problem.
2. **No BOM but many NUL bytes in the first 4 MB**: if more than 30 percent of the bytes at odd (or even)
   positions are NUL and almost none at the other parity, it is UTF-16 LE (or BE) without BOM.
3. **Strict UTF-8** decode of the first 4 MB (an incomplete character at the cut is not an error). Success:
   `utf-8`, or `ascii` if every byte is below 128.
4. **Fallback**: cp1252 if it decodes, else latin-1, labelled "(guessed)" with a high problem ("the file is
   not valid UTF-8; decoded as ..."). Override with `--encoding`.

Only the first 4 MB are examined. Invalid bytes later in a UTF-8 file are decoded as U+FFFD and counted as
`replacement_char` per column (high severity), so they are still reported. A wrong guess (a Shift-JIS file
read as cp1252) looks like mojibake; rerun with `--encoding shift_jis`.

## Line endings

Counted over the first 16 MB after decoding: `LF`, `CRLF`, lone `CR`. `style` is `LF`, `CRLF`, `CR`, `mixed`
or `none`. Mixed endings raise a medium problem (usually a file concatenated or edited on two systems).
`final_newline` says whether the last byte ends a line (ASCII-compatible encodings only). Newlines inside
quoted CSV fields are legal and stay part of the field.

## Delimiter

Candidates: comma, semicolon, tab, pipe. The first 256 KB (cut at a line boundary) are parsed with each
candidate using standard CSV rules, so delimiters inside quotes do not count. A candidate is scored by the
share of the first 200 records that have the most common field count (the last record is ignored because the
cut may split it) and must produce more than one column. Highest consistency wins; ties go to the candidate
with more columns, then to the order comma, semicolon, tab, pipe. The `.tsv` extension prefers tab.

A semicolon file with decimal commas (`1,50;2`) is correctly semicolon because the commas are inconsistent. A
single-column file has no delimiter: the report says "(assumed)" and raises a low problem when there are
several rows. Override with `--delimiter` (a character, or `tab`, `comma`, `semicolon`, `pipe`).

## Quote character

Always `"` with doubled quotes as the escape (RFC 4180). `quoted_fields_seen` says whether any quote appears in
the sample. Single-quote CSV, backslash escapes and multi-character delimiters are not supported.

## Header row

Decided from the first 100 data rows, per column:

- if the data in a column is typed (int, float, bool, date, time) and the first cell is text, that is
  evidence for a header (+1); if the first cell is typed too, evidence against (-1);
- positive total: header; negative total: no header;
- zero (all-text files): header if the first row is entirely unique, non-empty text, otherwise no header.

The reason is printed (`header yes (first row is text above typed columns)`). Force with `--header` or
`--no-header` (columns become `col1`, `col2`, ...). Blank and duplicate header names are renamed
(`column_3`, `name_2`) with a medium problem.

## Rows with the wrong width

Short rows are padded with null; long rows are truncated to the header width. Both are counted
(`ragged.short`, `ragged.long`, widest row, first five line numbers) and raise a high problem: they usually
mean an unquoted delimiter or newline inside a field. Fully blank lines are skipped and counted.

## Very large fields

The CSV field size limit is raised to the platform maximum, so a multi-megabyte cell parses. Examples and top
values are truncated to 40 characters, and `head` shows `(+N chars)` for what it hid.
