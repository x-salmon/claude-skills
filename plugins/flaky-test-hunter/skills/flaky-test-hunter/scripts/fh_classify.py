"""Turn many runs (plus isolation reruns) into one verdict per test."""
from __future__ import annotations

from dataclasses import dataclass, field

from fh_junit import FAIL, PASS, SKIP

ALWAYS_PASS = "always-pass"
ALWAYS_FAIL = "always-fail"
FLAKY = "flaky"
ORDER_DEPENDENT = "order-dependent"
SKIPPED = "skipped"
VERDICTS = (ALWAYS_PASS, ALWAYS_FAIL, FLAKY, ORDER_DEPENDENT, SKIPPED)


@dataclass
class TestStats:
    __test__ = False

    id: str
    same_pass: int = 0
    same_fail: int = 0
    shuf_pass: int = 0
    shuf_fail: int = 0
    skips: int = 0
    alone_pass: int = 0
    alone_fail: int = 0
    failing_runs: list = field(default_factory=list)
    errors: list = field(default_factory=list)  # (run index, message, full text)

    @property
    def passes(self):
        return self.same_pass + self.shuf_pass

    @property
    def fails(self):
        return self.same_fail + self.shuf_fail

    @property
    def alone_runs(self):
        return self.alone_pass + self.alone_fail

    @property
    def pass_rate(self):
        total = self.passes + self.fails
        return self.passes / total if total else None


def build_stats(full_runs, alone_runs) -> dict:
    stats: dict = {}

    def get(test_id):
        if test_id not in stats:
            stats[test_id] = TestStats(test_id)
        return stats[test_id]

    for run in full_runs:
        shuffled = run.mode == "shuffled"
        for test_id, res in run.results.items():
            item = get(test_id)
            if res.status == PASS:
                if shuffled:
                    item.shuf_pass += 1
                else:
                    item.same_pass += 1
            elif res.status == FAIL:
                if shuffled:
                    item.shuf_fail += 1
                else:
                    item.same_fail += 1
                item.failing_runs.append(run.index)
                item.errors.append((run.index, res.message, res.text))
            else:
                item.skips += 1
    for run in alone_runs:
        res = run.results.get(run.target)
        if res is None:
            continue
        item = get(run.target)
        if res.status == PASS:
            item.alone_pass += 1
        elif res.status == FAIL:
            item.alone_fail += 1
    return stats


def classify(item: TestStats):
    """Return (verdict, confidence). Confidence is 'confirmed' when isolation
    reruns back the verdict and 'suspected' when it rests on run patterns only."""
    if item.passes + item.fails == 0:
        return SKIPPED, "confirmed"
    if item.fails == 0:
        return ALWAYS_PASS, "confirmed"
    has_alone = item.alone_runs > 0
    if item.passes == 0:
        if has_alone and item.alone_fail == 0:
            return ORDER_DEPENDENT, "confirmed"
        return ALWAYS_FAIL, "confirmed" if has_alone else "suspected"
    # Mixed results across full runs.
    if item.same_pass and item.same_fail:
        return FLAKY, "confirmed"  # varies even with an identical order
    if has_alone:
        if item.alone_fail == 0 or item.alone_pass == 0:
            return ORDER_DEPENDENT, "confirmed"
        return FLAKY, "confirmed"
    same_runs = item.same_pass + item.same_fail
    shuf_runs = item.shuf_pass + item.shuf_fail
    if same_runs and shuf_runs:
        same_stable = not (item.same_pass and item.same_fail)
        shuf_stable = not (item.shuf_pass and item.shuf_fail)
        if same_stable and shuf_stable and bool(item.same_fail) != bool(item.shuf_fail):
            return ORDER_DEPENDENT, "suspected"
    return FLAKY, "suspected"
