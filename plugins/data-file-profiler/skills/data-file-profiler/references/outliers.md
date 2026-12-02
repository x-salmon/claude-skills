# Outlier method

Numeric columns (`int` and `float`, including the numeric part of a mixed column) are checked with Tukey's
fences on the interquartile range (IQR).

```
Q1, Q3  = 25th and 75th percentile (linear interpolation, the "type 7" definition used by NumPy and Excel)
IQR     = Q3 - Q1
outlier = below Q1 - 1.5 * IQR or above Q3 + 1.5 * IQR
extreme = below Q1 - 3 * IQR or above Q3 + 3 * IQR
```

Reported per column: `lower_fence`, `upper_fence`, `count`, `low`, `high`, `extreme`. A medium problem is
raised when `count > 0`.

## Rules and exceptions

- At least 8 numeric values are needed. Smaller columns get no outlier block.
- If `IQR = 0` (more than half the values identical) the test is skipped and the report says so: every other
  value would otherwise be an "outlier".
- Quartiles come from a reservoir of up to 50,000 values per column. Up to that many values everything is
  exact. Beyond it the quartiles are approximate and the counts are scaled up from the reservoir, flagged
  `estimated: true` ("about N" in the problem text). Min, max, mean and standard deviation are always exact
  for the rows profiled (the standard deviation is the sample standard deviation, n - 1, computed with
  Welford's streaming algorithm).
- Non-finite values (`inf`) are counted in `nonfinite` and excluded.

## What an outlier means here

An outlier is a value far from the middle 50 percent, not necessarily an error: a 9,999 order total among
orders of 100 to 300 is flagged whether it is a typo or a real bulk order. Skewed data (prices, durations)
produces many high outliers by this rule; treat the count as a pointer, then look with `head` or a query.
The method is not suited to bimodal columns or to columns that mix units.
