"""ddmin-style search for the test that pollutes (or sets up) a target test."""
from __future__ import annotations

from dataclasses import dataclass, field


class ProbeBudgetExceeded(Exception):
    pass


@dataclass
class DdminResult:
    minimal: list
    probes: int
    complete: bool
    trace: list = field(default_factory=list)  # (size, outcome)


def _split(items, parts):
    size, extra = divmod(len(items), parts)
    out, start = [], 0
    for i in range(parts):
        end = start + size + (1 if i < extra else 0)
        out.append(items[start:end])
        start = end
    return out


def ddmin(items, test, max_probes=None) -> DdminResult:
    """Shrink `items` to a 1-minimal sublist for which test(sublist) is True.

    `test` takes an ordered list of predecessor ids and returns True when the
    target misbehaves after running them. The caller guarantees
    test(items) is True and test([]) is False. Order is always preserved.
    """
    cache: dict = {}
    trace: list = []

    def probe(candidate):
        key = tuple(candidate)
        if key not in cache:
            if max_probes is not None and len(cache) >= max_probes:
                raise ProbeBudgetExceeded()
            cache[key] = bool(test(list(candidate)))
            trace.append((len(candidate), cache[key]))
        return cache[key]

    current = list(items)
    granularity = 2
    try:
        while len(current) >= 2:
            chunks = _split(current, granularity)
            reduced = False
            for chunk in chunks:
                if probe(chunk):
                    current, granularity, reduced = chunk, 2, True
                    break
            if not reduced and granularity > 2:
                for i in range(len(chunks)):
                    complement = [x for j, c in enumerate(chunks) if j != i for x in c]
                    if probe(complement):
                        current, reduced = complement, True
                        granularity = max(granularity - 1, 2)
                        break
            if not reduced:
                if granularity >= len(current):
                    break
                granularity = min(len(current), granularity * 2)
    except ProbeBudgetExceeded:
        return DdminResult(current, len(cache), False, trace)
    return DdminResult(current, len(cache), True, trace)
