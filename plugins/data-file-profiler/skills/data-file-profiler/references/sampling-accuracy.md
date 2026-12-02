# Sampling, caps and accuracy

Everything is computed in one streaming pass with bounded memory. The report always states which rows the
numbers come from.

## Modes

| Flags | Rows used | Row count | Banner |
|---|---|---|---|
| none | all rows | exact | `stats: statistics cover all N rows` |
| `--max-rows N` | the first N rows | exact for SQLite and Parquet; otherwise "at least N" with an estimate from bytes read | `SAMPLED: only the first N rows were read` |
| `--sample N` | uniform random N rows (reservoir sampling, Algorithm R, `--seed`) | exact (all rows are read once) | `SAMPLED: ... random sample of N of M rows` |
| both | random N of the first `--max-rows` | as `--max-rows` | both sentences |

A sample at least as large as the file is not a sample: the mode stays exact.

`--max-rows` is fastest but biased by file order (sorted files, appended logs, newest-first exports).
`--sample` is unbiased but reads the whole file; it is still several times faster than a full profile because
only N rows are analysed.

## What is exact and what is not

| Quantity | Full run | Sampled run |
|---|---|---|
| encoding (first 4 MB), line endings (first 16 MB) | as sniffed | same |
| row count | exact | exact (`--sample`), estimate (`--max-rows`, text formats) |
| nulls, empties, percentages | exact | sample counts and percentages |
| min, max, mean, std | exact | of the sample (min and max are sample extremes) |
| median, quartiles, outliers | exact up to 50,000 values per column, then a reservoir estimate | estimate |
| distinct count | exact up to 20,000 distinct values per column, then a k-minimum-values estimate (k = 2,048, about 2 percent standard error, never above the value count) | lower bound of the true distinct count |
| top values | exact while distinct values fit the cap; after overflow only the first 20,000 distinct values are tracked (`top_exact: false`) | counts within the sample |
| duplicate rows | exact up to 500,000 row hashes; after that only rows matching those are caught | duplicates within the sample only |
| unique / candidate key | exact when distinct tracking did not overflow | "unique in the sample": not proof (`keys_exact: false`) |

## Estimating the distinct count

Once a column exceeds `--distinct-cap` distinct values, every value is hashed and the 2,048 smallest 64-bit
hashes are kept (a k-minimum-values sketch). The estimate is `(k - 1) * 2^64 / (k-th smallest hash)`. Repeated
values hash identically, so duplicates do not inflate it. Expect about 2 percent (one standard error). The
`unique_estimated` flag means "within about 10 percent of the number of values", not proof of uniqueness.

## Reading sampled numbers correctly

- A sampled null percentage has sampling error of about `sqrt(p(1-p)/N)`: with N = 50,000 and p = 5 percent,
  about 0.1 point.
- Rare problems vanish from samples. One mixed-type cell or outlier in a million rows will usually not be in a
  50,000-row sample. A clean sampled profile does not prove the file is clean.
- Duplicates found in a sample are real duplicates; duplicates not found prove nothing.
- Mean and standard deviation of heavy-tailed columns converge slowly; trust the median and quartiles more.

## Memory

Roughly, per column: up to `--distinct-cap` dictionary entries (default 20,000), up to 50,000 numbers and a
2,048-entry sketch; per table: up to 500,000 row hashes, and N rows when `--sample` is used. A table with
100 high-cardinality string columns can use hundreds of MB at the defaults (not measured precisely); lower
`--distinct-cap` (for example 2000) for wide files.
