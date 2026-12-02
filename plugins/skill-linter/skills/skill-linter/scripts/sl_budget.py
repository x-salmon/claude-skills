"""Estimate how much a skill adds to Claude Code's skill listing.

What the docs confirm: every skill's name and description sit in context; the
listing has a character budget that defaults to 1% of the model's context
window; SLASH_COMMAND_TOOL_CHAR_BUDGET sets a fixed character count instead;
each entry's description plus when_to_use is capped at 1,536 characters; when
the listing overflows, descriptions are dropped (names always stay).

What is approximate: the per-entry formatting overhead and the characters per
token used to turn 1% of a context window into characters. Treat every number
here as an estimate, not a measurement. /doctor and /context in Claude Code
report the real figures.
"""
import os

DESC_CAP = 1536                # confirmed: combined description + when_to_use cap
DEFAULT_CONTEXT_TOKENS = 200000   # assumption; pass --context-window to change
CHARS_PER_TOKEN = 4            # approximate
BUDGET_FRACTION = 0.01         # confirmed: 1% of the context window
ENTRY_OVERHEAD = 8             # approximate: bullet, colon, spacing, newline
ENV_VAR = "SLASH_COMMAND_TOOL_CHAR_BUDGET"


def budget_chars(context_tokens=DEFAULT_CONTEXT_TOKENS, explicit=None, environ=None):
    """Return (characters, source) for the listing budget."""
    if explicit:
        return int(explicit), "--budget"
    env = (environ if environ is not None else os.environ).get(ENV_VAR, "").strip()
    if env.isdigit() and int(env) > 0:
        return int(env), ENV_VAR
    return int(context_tokens * CHARS_PER_TOKEN * BUDGET_FRACTION), "approx. 1%% of a %d-token window" % context_tokens


def entry_cost(name, description, when_to_use=""):
    text = (description or "")
    if when_to_use:
        text = text + " " + when_to_use
    return len(name or "") + min(len(text), DESC_CAP) + ENTRY_OVERHEAD


def summarize(entries, budget, source):
    """entries: list of (skill name, cost). Returns the report 'budget' block."""
    total = sum(c for _, c in entries)
    return {
        "approximate": True,
        "budget_chars": budget,
        "budget_source": source,
        "total_chars": total,
        "percent_of_budget": round(100.0 * total / budget, 1) if budget else None,
        "skills": [{"name": n, "chars": c,
                    "percent_of_budget": round(100.0 * c / budget, 1) if budget else None}
                   for n, c in sorted(entries, key=lambda e: -e[1])],
    }
