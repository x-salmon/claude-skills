"""Orchestration: stream a table through accumulators and assemble the profile dict."""
import json
import random

from . import __version__
from .accum import ColumnAcc, render_path
from .common import MAX_ARRAY_OBSERVE, MAX_JSON_DEPTH, Options, ProfileError, pct
from .infer import looks_like_primary_name
from .problems import build_file_problems, build_table_problems
from .readers import open_tables


def flatten(v, segs=(), depth=0):
    """Yield (segments, value). Containers are yielded too (for type tracking), then their children."""
    if isinstance(v, dict):
        if segs:
            yield segs, v
        if depth < MAX_JSON_DEPTH:
            for k, val in v.items():
                yield from flatten(val, segs + (str(k),), depth + 1)
    elif isinstance(v, list):
        yield segs, v
        if depth < MAX_JSON_DEPTH:
            for el in v[:MAX_ARRAY_OBSERVE]:
                yield from flatten(el, segs + ("[]",), depth + 1)
    else:
        yield segs, v


class DupTracker:
    def __init__(self, cap):
        self.cap, self.seen, self.dups, self.capped = cap, set(), 0, False

    def add(self, key):
        if key in self.seen:
            self.dups += 1
        elif len(self.seen) < self.cap:
            self.seen.add(key)
        else:
            self.capped = True


class RowFeeder:
    def __init__(self, cols, text_source, cfg):
        self.accs = [ColumnAcc(c, text_source, cfg) for c in cols]
        self.dup = DupTracker(cfg.dup_cap)
        self.empty_rows = 0
        self.rows = 0

    def feed(self, row):
        self.rows += 1
        for a, v in zip(self.accs, row):
            a.observe(v)
        if not any(row) and all(v is None or v == "" for v in row):
            self.empty_rows += 1
        try:
            self.dup.add(hash(tuple(row)))
        except TypeError:
            self.dup.add(hash(repr(row)))

    def columns(self, cfg):
        for a in self.accs:
            a.present = a.obs
        return self.accs


class RecordFeeder:
    def __init__(self, cfg):
        self.cfg, self.accs, self.rows = cfg, {}, 0
        self.dup = DupTracker(cfg.dup_cap)
        self.empty_rows = 0

    def feed(self, rec):
        self.rows += 1
        if not isinstance(rec, dict):
            rec = {"$": rec}
        if not rec:
            self.empty_rows += 1
        seen = set()
        for segs, val in flatten(rec):
            acc = self.accs.get(segs)
            if acc is None:
                acc = self.accs[segs] = ColumnAcc(render_path(segs), False, self.cfg, segs)
            acc.observe(val)
            if segs not in seen:
                seen.add(segs)
                acc.present += 1
        try:
            self.dup.add(hash(json.dumps(rec, sort_keys=True, default=str)))
        except (TypeError, ValueError):
            self.dup.add(hash(repr(rec)))

    def columns(self, cfg):
        return list(self.accs.values())


def _stream(it, opts, feeder):
    """Feed rows honouring --max-rows and --sample. Returns (read, truncated, sample_n_used, error)."""
    rng = random.Random(opts.seed)
    sample, read, truncated, error = [], 0, False, None
    n = opts.sample
    try:
        for item in it:
            if opts.max_rows and read >= opts.max_rows:
                truncated = True
                break
            read += 1
            if n is None:
                feeder.feed(item)
            elif len(sample) < n:
                sample.append(item)
            else:
                j = rng.randrange(read)
                if j < n:
                    sample[j] = item
    except ProfileError as exc:
        error = str(exc)
    for item in sample:
        feeder.feed(item)
    return read, truncated, error


def _key_analysis(cols, rows_fed, sampled, declared_pk):
    cands = [c for c in cols if c["type"] in ("int", "string") and c["nulls"] == 0 and c["empties"] == 0
             and rows_fed >= 2 and (c["unique"] or c["unique_estimated"]) and "[]" not in c["name"]]
    names = [c["name"] for c in cands]
    ranked = sorted(cands, key=lambda c: (not c.get("_key_name"), cols.index(c)))
    likely = ranked[0]["name"] if ranked else None
    if any(c.get("_primary_name") and c.get("repeated_values") for c in cols):
        likely = None  # a key-like column exists but has duplicates: do not promote some other column
    if declared_pk:
        likely = declared_pk[0] if len(declared_pk) == 1 else None
    return names, likely


def profile_table(tbl, opts):
    cols, it = tbl.start()
    feeder = RowFeeder(cols, tbl.text_source, opts) if tbl.kind == "rows" else RecordFeeder(opts)
    read, truncated, error = _stream(it, opts, feeder)
    pos = tbl.progress()
    fed = feeder.rows
    sampled = bool(opts.sample) and read > opts.sample
    accs = feeder.columns(opts)
    results = []
    for a in accs:
        r = a.result(fed)
        r["_key_name"] = a.key_like()
        r["_primary_name"] = looks_like_primary_name(r["name"], tbl.name)
        results.append(r)
    if tbl.total_rows is not None:
        total, exact = tbl.total_rows, True
    elif truncated or error:
        total, exact = None, False
    else:
        total, exact = read, True
    out = {"name": tbl.name, "kind": tbl.kind, "rows": total, "rows_exact": exact, "rows_read": read,
           "rows_profiled": fed, "columns_count": len(results)}
    out["sampling"] = _sampling(opts, read, fed, truncated, sampled, total, exact)
    dup = feeder.dup
    out["duplicate_rows"] = {"count": dup.dups, "pct": pct(dup.dups, fed), "exact": not (dup.capped or sampled),
                             "capped_at": opts.dup_cap if dup.capped else None}
    out["empty_rows"] = feeder.empty_rows
    declared = tbl.meta.get("primary_key")
    names, likely = _key_analysis(results, fed, sampled, declared)
    out["candidate_keys"] = names
    out["likely_primary_key"] = likely
    out["keys_exact"] = not sampled and all(c["distinct_exact"] for c in results if c["name"] in names)
    out["pii_columns"] = [{"column": c["name"], "kinds": c["pii"]["kinds"], "matches": c["pii"]["matches"],
                           "name_hint": c["pii"]["name_hint"]} for c in results if "pii" in c]
    out["columns"] = results
    out["meta"] = tbl.meta
    out["stream_error"] = error
    out["problems"] = build_table_problems(out, sampled)
    for r in results:
        r.pop("_key_name", None)
        r.pop("_primary_name", None)
    return out, pos


def _sampling(opts, read, fed, truncated, sampled, total, exact):
    mode = "exact"
    parts = []
    if truncated:
        mode = "first_rows"
        parts.append(f"only the first {read:,} rows were read (--max-rows); later rows are not represented")
    if sampled:
        mode = "sample"
        parts.append(f"statistics come from a uniform random sample of {fed:,} of the {read:,} rows read "
                     f"(--sample, seed {opts.seed}); counts are sample counts and distinct counts are lower bounds")
    note = "; ".join(parts) if parts else f"statistics cover all {fed:,} rows"
    return {"mode": mode, "sampled": mode != "exact", "rows_read": read, "rows_profiled": fed, "note": note}


def profile_file(path, opts=None):
    opts = opts or Options()
    info, tables = open_tables(path, opts)
    try:
        results = []
        for t in tables:
            res, pos = profile_table(t, opts)
            if res["rows"] is None and pos:
                res["rows_estimated"] = max(int(res["rows_read"] * info["size_bytes"] / pos), res["rows_read"])
            results.append(res)
    finally:
        for t in tables:
            t.close()
    prof = {"tool": "data-file-profiler", "version": __version__, "file": info, "tables": results}
    prof["file_problems"] = build_file_problems(info, results)
    return prof
