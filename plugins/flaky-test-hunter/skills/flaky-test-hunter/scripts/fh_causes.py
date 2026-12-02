"""Guess likely causes of a flaky or failing test from its error text."""
from __future__ import annotations

import re

DOC = "references/flakiness-taxonomy.md"

CAUSES = [
    {
        "id": "time", "title": "Time, clocks or sleeps", "anchor": "time-and-sleeps",
        "error": r"\bsleep\b|time\.time|datetime|\bdeadline\b|expired|\bexpiry\b|timezone|\btz\b|midnight|elapsed|\bttl\b|too (slow|fast)|\b\d+\.\d+\s*(<|>|<=|>=)\s*\d",
        "name": r"time|date|clock|expire|ttl|cache|schedule|delay|sleep",
        "fix": "Inject a fake clock and advance it explicitly; never sleep to wait for state.",
    },
    {
        "id": "randomness", "title": "Unseeded randomness", "anchor": "randomness",
        "error": r"\brandom\b|\bseed\b|uuid|shuffle|falsifying example|\bhypothesis\b|\bflake\b",
        "name": r"random|shuffle|uuid|fuzz|property",
        "fix": "Seed every RNG from one logged value; print the seed on failure; pin it in a regression test.",
    },
    {
        "id": "network", "title": "Real network or service dependency", "anchor": "network-and-external-services",
        "error": r"connection ?(error|refused|reset|aborted)|max retries exceeded|getaddrinfo|name or service|temporary failure in name|ssl(error)?|econn(reset|refused)|etimedout|dial tcp|\bhttp(error)? 5\d\d\b|\b50[234]\b|socket\.|unreachable|remote end closed",
        "name": r"http|api|client|fetch|request|remote|download|upload",
        "fix": "Stub the network at the boundary or use a local fake server on an ephemeral port.",
    },
    {
        "id": "shared-files", "title": "Shared temp files or directories", "anchor": "shared-files-and-ports",
        "error": r"fileexistserror|permissionerror|winerror 32|used by another process|no such file or directory|\benoent\b|\beexist\b|\bebusy\b|/tmp/|\\temp\\|\.lock\b|database is locked|directory not empty|text file busy",
        "name": r"file|dir|path|tmp|temp|write|read|save|load|db",
        "fix": "Give each test its own temp dir (tmp_path, t.TempDir, mkdtemp) and unique file names.",
    },
    {
        "id": "ports", "title": "Fixed ports and scarce resources", "anchor": "shared-files-and-ports",
        "error": r"address already in use|eaddrinuse|only one usage of each socket|too many open files|\bemfile\b|out of memory|memoryerror",
        "name": r"server|socket|port|listen",
        "fix": "Bind to port 0 and read back the assigned port; close handles in teardown.",
    },
    {
        "id": "global-state", "title": "Global or shared mutable state", "anchor": "global-state",
        "error": r"already (exists|registered|initiali[sz]ed|started|open|defined)|call_count|expected .{0,30}(call|to have been called)|assert_called|singleton|\bglobal\b|os\.environ|contextvar|\bleak|polluted|stale|\bcached\b|not isolated",
        "name": r"singleton|global|config|setting|registry|cache|env",
        "fix": "Reset module state, env vars, mocks and caches in fixtures; avoid import-time side effects.",
    },
    {
        "id": "timeouts", "title": "Timeouts under load", "anchor": "timeouts",
        "error": r"timeout|timed out|deadline ?exceeded|exceeded .{0,20}(ms|seconds|s\b)|etimedout",
        "name": r"timeout|slow|wait|poll",
        "fix": "Wait on a condition with a generous ceiling instead of a tight fixed delay; keep the ceiling out of the pass path.",
    },
    {
        "id": "async-race", "title": "Async or thread race", "anchor": "async-and-concurrency-races",
        "error": r"\brace\b|asyncio|event loop|task was destroyed|never awaited|\bawait\b|\bfuture\b|\bthread|deadlock|concurrent|not yet (ready|completed|finished)|still (running|pending)|eventually|wait_for|queue\.empty",
        "name": r"async|thread|concurren|parallel|race|worker|queue|event",
        "fix": "Await or join explicitly, use events/latches instead of sleeps, and assert on the final state only.",
    },
    {
        "id": "unordered", "title": "Unordered collections or hash seeds", "anchor": "unordered-collections",
        "error": r"pythonhashseed|dict_keys|dict_values|set\(\{|ordering|order of|\bunordered\b",
        "name": r"order|sort|keys|set|dict",
        "fix": "Sort before comparing, or compare as sets; do not depend on iteration order of sets or hash seeds.",
    },
]

ORDER_CAUSE = {
    "id": "test-order", "title": "Test order or shared state between tests", "anchor": "test-order-dependence",
    "fix": "Find the polluting test with the bisect command, then make that test clean up after itself.",
}

UNKNOWN_CAUSE = {
    "id": "unknown", "title": "No strong signal in the error text", "anchor": "how-to-triage-an-unknown-flake",
    "fix": "Rerun with --mode mixed --isolate all, read the full failure output, and check the taxonomy.",
}

_COMPILED = [
    (c, re.compile(c["error"], re.I), re.compile(c["name"], re.I)) for c in CAUSES
]


def _view(cause, score, signals):
    return {
        "id": cause["id"], "title": cause["title"], "fix": cause["fix"],
        "reference": f"{DOC}#{cause['anchor']}", "score": score, "signals": signals,
    }


def diagnose(test_id: str, texts, verdict: str, limit: int = 3) -> list:
    """Return up to `limit` likely causes, strongest first."""
    blob = "\n".join(t for t in texts if t)
    scored = []
    for cause, err_re, name_re in _COMPILED:
        hits = sorted({m.group(0).lower() for m in err_re.finditer(blob)})
        score = len(hits)
        name_hit = bool(name_re.search(test_id.split("::")[-1]))
        if hits and name_hit:
            score += 1
        if score:
            scored.append((score, cause, hits[:4]))
    scored.sort(key=lambda item: -item[0])
    found = [_view(c, s, sig) for s, c, sig in scored[:limit]]
    if verdict == "order-dependent":
        found.insert(0, _view(ORDER_CAUSE, 5, ["passes alone, fails in a full run"]))
        found = found[:limit]
    if not found and verdict in ("flaky", "order-dependent", "always-fail"):
        found = [_view(UNKNOWN_CAUSE, 0, [])]
    return found
