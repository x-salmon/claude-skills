"""Streaming per-column accumulator with bounded memory.

Exact while small: distinct values and top-k live in one capped dict, numeric quantiles come from a
reservoir. Past the caps the distinct count switches to a k-minimum-values estimate and the report says so.
"""
import hashlib
import heapq
import math
import random
import re
from collections import Counter

from .common import EXAMPLE_CHARS, KMV_K, LONG_KEY_CHARS, clean_text, pct, trunc
from .infer import (classify, classify_str, looks_like_key_name, odd_unicode, pii_kind, pii_name_hint, render_ts)

MASK64 = (1 << 64) - 1
TEMPORAL = ("date", "datetime", "time")
_SKIP = frozenset(("null", "object", "array"))
SCALAR_NONNULL = ("bool", "int", "float", "date", "datetime", "time", "string", "bytes")
_SIMPLE_KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_\-]*")


def render_path(segs):
    out = ""
    for s in segs:
        if s == "$" and not out:
            out = "$"
        elif s == "[]":
            out += "[]"
        elif _SIMPLE_KEY.fullmatch(s):
            out += ("." if out else "") + s
        else:
            out += '["%s"]' % s.replace('"', '\\"')
    return out or "$"


def _mix(x):
    x &= MASK64
    x = ((x ^ (x >> 30)) * 0xBF58476D1CE4E5B9) & MASK64
    x = ((x ^ (x >> 27)) * 0x94D049BB133111EB) & MASK64
    return x ^ (x >> 31)


def quantile(sorted_vals, q):
    """Linear-interpolation quantile (the 'type 7' definition used by NumPy and Excel)."""
    n = len(sorted_vals)
    if n == 0:
        return None
    pos = (n - 1) * q
    lo = int(math.floor(pos))
    hi = min(lo + 1, n - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


class ColumnAcc:
    def __init__(self, name, text_source, cfg, segments=None):
        self.name = name
        self.segments = segments
        self.text_source = text_source
        self.cfg = cfg
        self.obs = 0
        self.present = 0
        self.kinds = {}
        self.counts = {}
        self.overflow = False
        self._heap = []
        self._kmv = set()
        self.n = 0
        self.mean = 0.0
        self.m2 = 0.0
        self.min = None
        self.max = None
        self.nonfinite = 0
        self.reservoir = []
        self.rng = random.Random(cfg.seed)
        self.len_n = 0
        self.len_sum = 0
        self.len_min = None
        self.len_max = 0
        self.padded = 0
        self.numeric_text = 0
        self.leading_zero = 0
        self.unicode = Counter()
        self.pii = Counter()
        self.str_seen = 0
        self.examples = []
        self.fmts = {}
        self._cap = cfg.distinct_cap
        self._k = min(KMV_K, cfg.distinct_cap)
        self._ex_open = cfg.examples > 0
        self._ex_keys = set()
        self.ranges = {}

    # ------------------------------------------------------------ observe
    def observe(self, v):
        self.obs += 1
        kinds = self.kinds
        if type(v) is str:
            st = v.strip()
            if not st:
                kinds["empty"] = kinds.get("empty", 0) + 1
                return
            kind, info = classify_str(st, self.text_source)
            is_str = True
        else:
            kind, info = classify(v, self.text_source)
            is_str = False
        kinds[kind] = kinds.get(kind, 0) + 1
        if kind in _SKIP:
            return
        if is_str:
            key = v if len(v) <= LONG_KEY_CHARS else v[:128] + "...#%x" % (hash(v) & MASK64)
        elif kind == "bytes":
            key = "bytes#" + hashlib.blake2b(bytes(v), digest_size=8).hexdigest()
        else:
            key = v
        counts = self.counts
        seen = counts.get(key)
        if seen is not None:
            counts[key] = seen + 1
        elif not self.overflow and len(counts) < self._cap:
            counts[key] = 1
        else:
            self._overflowed(key)
        if kind == "int" or kind == "float":
            self._num(info)
        elif kind == "string":
            self.len_n += 1
            n = len(v)
            self.len_sum += n
            if self.len_min is None or n < self.len_min:
                self.len_min = n
            if n > self.len_max:
                self.len_max = n
            if info is not None:
                if info == "numeric_text":
                    self.numeric_text += 1
                else:
                    self.leading_zero += 1
            if 7 <= len(st) <= 45:
                pk = pii_kind(st)
                if pk:
                    self.pii[pk] += 1
        elif kind in TEMPORAL:
            self._temporal(info)
        if is_str:
            self.str_seen += 1
            if len(st) != len(v):
                self.padded += 1
            if not v.isascii() or not v.isprintable():
                for cat in odd_unicode(v):
                    self.unicode[cat] += 1
        if self._ex_open and key not in self._ex_keys:
            self._example(key, v, kind)

    def _example(self, key, v, kind):
        self._ex_keys.add(key)
        ex = "<%d bytes>" % len(v) if kind == "bytes" else clean_text(trunc(str(v), EXAMPLE_CHARS))
        if ex not in self.examples:
            self.examples.append(ex)
            if len(self.examples) >= self.cfg.examples:
                self._ex_open = False

    def _overflowed(self, key):
        if not self.overflow:
            self.overflow = True
            for k in self.counts:
                self._kmv_add(k)
        self._kmv_add(key)

    def _kmv_add(self, key):
        h = hash(key) & MASK64
        if type(key) is not str:
            h = _mix(h)
        if h in self._kmv:
            return
        k = self._k
        if len(self._kmv) < k:
            self._kmv.add(h)
            heapq.heappush(self._heap, -h)
        elif h < -self._heap[0]:
            self._kmv.discard(-heapq.heappushpop(self._heap, -h))
            self._kmv.add(h)

    def _num(self, x):
        if isinstance(x, float) and not math.isfinite(x):
            self.nonfinite += 1
            return
        self.n += 1
        delta = x - self.mean
        self.mean += delta / self.n
        self.m2 += delta * (x - self.mean)
        if self.min is None or x < self.min:
            self.min = x
        if self.max is None or x > self.max:
            self.max = x
        cap = self.cfg.reservoir
        if len(self.reservoir) < cap:
            self.reservoir.append(x)
        else:
            j = int(self.rng.random() * self.n)
            if j < cap:
                self.reservoir[j] = x

    def _temporal(self, cands):
        if not isinstance(cands, list):  # native date/datetime objects carry no format
            return
        if len(cands) == 1:
            key = cands[0][0]
        else:
            key = "|".join(f for f, _ in cands)
        self.fmts[key] = self.fmts.get(key, 0) + 1
        ranges = self.ranges
        for fmt, tup in cands:
            r = ranges.get(fmt)
            if r is None:
                ranges[fmt] = [tup, tup]
            elif tup < r[0]:
                r[0] = tup
            elif tup > r[1]:
                r[1] = tup

    # ------------------------------------------------------------ results
    def distinct(self):
        if not self.overflow:
            return len(self.counts), True
        k = self._k
        if len(self._kmv) < k:
            return len(self._kmv), True
        kth = -self._heap[0]
        est = int((k - 1) * (MASK64 + 1) / max(kth, 1))
        return min(est, sum(self.kinds.get(x, 0) for x in SCALAR_NONNULL)), False

    def _type(self, kinds):
        names = set(kinds)
        if not names:
            return "null"
        if names <= {"int", "float"}:
            return "float" if "float" in names else "int"
        if names <= {"date", "datetime"}:
            return "datetime" if "datetime" in names else "date"
        if len(names) == 1:
            return next(iter(names))
        return "mixed"

    def result(self, nrows, redact_ok=True):
        kinds = {k: v for k, v in self.kinds.items() if k not in ("null", "empty")}
        in_array = bool(self.segments) and "[]" in self.segments
        denom = self.obs if in_array else nrows
        missing = 0 if in_array else max(nrows - self.present, 0)
        nulls = self.kinds.get("null", 0) + missing
        empties = self.kinds.get("empty", 0)
        scalar = sum(kinds.get(k, 0) for k in SCALAR_NONNULL)
        ctype = self._type(kinds)
        d, exact = self.distinct()
        out = {
            "name": render_path(self.segments) if self.segments else self.name,
            "type": ctype,
            "kinds": dict(sorted(kinds.items(), key=lambda kv: -kv[1])),
            "non_null": sum(kinds.values()),
            "nulls": nulls,
            "empties": empties,
            "null_pct": pct(nulls, denom),
            "empty_pct": pct(empties, denom),
            "distinct": d,
            "distinct_exact": exact,
            "unique": bool(exact and scalar > 0 and d == scalar),
            "unique_estimated": bool((not exact) and scalar > 0 and d >= 0.9 * scalar),
        }
        if self.segments:
            out["segments"] = list(self.segments)
            out["observations"] = self.obs
            out["presence"] = present = self.present
            out["presence_pct"] = pct(present, nrows)
        if self.padded:
            out["padded_whitespace"] = self.padded
        if self.nonfinite:
            out["nonfinite"] = self.nonfinite
        rep_vals = sum(1 for c in self.counts.values() if c > 1)
        if rep_vals:
            out["repeated_values"] = rep_vals
            out["repeated_extra_rows"] = sum(c - 1 for c in self.counts.values() if c > 1)
            out["repeats_exact"] = not self.overflow
        if self.n:
            out["numeric"] = self._numeric()
        if self.len_n:
            out["string_length"] = {"min": self.len_min, "max": self.len_max,
                                    "mean": round(self.len_sum / self.len_n, 2)}
        if self.numeric_text:
            out["numeric_text"] = self.numeric_text
        if self.leading_zero:
            out["leading_zero_text"] = self.leading_zero
        if self.unicode:
            out["unicode"] = dict(self.unicode)
        temporal = self._temporal_result()
        if temporal:
            out["date"] = temporal
        self._pii_and_values(out, scalar, redact_ok)
        return out

    def _numeric(self):
        n = self.n
        res = sorted(self.reservoir)
        approx = n > len(res)
        q1, med, q3 = quantile(res, 0.25), quantile(res, 0.5), quantile(res, 0.75)
        std = math.sqrt(self.m2 / (n - 1)) if n > 1 else 0.0
        num = {"count": n, "min": self.min, "max": self.max, "mean": round(self.mean, 10),
               "median": med, "std": round(std, 10), "q1": q1, "q3": q3,
               "quantiles_approximate": approx}
        out = self._outliers(res, q1, q3, n, approx)
        if out is not None:
            num["outliers"] = out
        return num

    def _outliers(self, res, q1, q3, n, approx):
        if len(res) < 8:
            return None
        iqr = q3 - q1
        if iqr == 0:
            return {"method": "iqr", "skipped": "IQR is 0 (more than half the values are identical)"}
        lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        xlo, xhi = q1 - 3 * iqr, q3 + 3 * iqr
        low = sum(1 for x in res if x < lo)
        high = sum(1 for x in res if x > hi)
        extreme = sum(1 for x in res if x < xlo or x > xhi)
        scale = n / len(res)
        return {"method": "iqr", "lower_fence": lo, "upper_fence": hi,
                "count": int(round((low + high) * scale)), "low": int(round(low * scale)),
                "high": int(round(high * scale)), "extreme": int(round(extreme * scale)),
                "estimated": approx}

    def _temporal_result(self):
        if not self.fmts:
            return None
        unamb = {k: c for k, c in self.fmts.items() if "|" not in k}
        final = Counter(unamb)
        unresolved = 0
        amb_options = None
        for key, c in self.fmts.items():
            if "|" not in key:
                continue
            opts = key.split("|")
            hit = next((o for o in opts if o in unamb), None)
            if hit:
                final[hit] += c
            else:
                unresolved += c
                amb_options = amb_options or opts
        kind = "datetime" if self.kinds.get("datetime") else ("time" if self.kinds.get("time") and
                                                                  not self.kinds.get("date") else "date")
        out = {"kind": kind}
        if unresolved and not final:
            out["format"] = "ambiguous: " + " or ".join(amb_options)
            out["ambiguous"] = True
        elif len(final) > 1 or (final and unresolved):
            out["format"] = "mixed"
            out["formats"] = dict(final.most_common())
        elif final:
            fmt = next(iter(final))
            out["format"] = fmt
            r = self.ranges.get(fmt)
            if r:
                out["min"], out["max"] = render_ts(r[0], kind), render_ts(r[1], kind)
        if unresolved and final:
            out["ambiguous_values"] = unresolved
        return out

    def _pii_and_values(self, out, scalar, redact_ok):
        hint = pii_name_hint(self.name if not self.segments else self.segments[-1])
        matched = sum(self.pii.values())
        strings = self.kinds.get("string", 0)
        flagged = bool(matched and (matched >= 0.2 * strings or hint))
        if flagged or (hint and scalar):
            out["pii"] = {"kinds": dict(self.pii), "matches": matched, "pct": pct(matched, scalar),
                          "name_hint": hint, "values_withheld": True}
        redact = redact_ok and ("pii" in out)
        if not redact:
            out["examples"] = list(self.examples)
        top = heapq.nsmallest(self.cfg.top, self.counts.items(), key=lambda kv: (-kv[1], str(kv[0])))
        if top and top[0][1] > 1 and not redact:
            out["top"] = [{"value": clean_text(trunc(str(k), EXAMPLE_CHARS)), "count": c,
                           "pct": pct(c, scalar)} for k, c in top]
            out["top_exact"] = not self.overflow
        if redact:
            out["numeric"] = {k: v for k, v in out.get("numeric", {}).items()
                              if k not in ("min", "max", "median", "q1", "q3")} or None
            if out["numeric"] is None:
                del out["numeric"]

    def key_like(self):
        return looks_like_key_name(self.name if not self.segments else self.segments[-1])
