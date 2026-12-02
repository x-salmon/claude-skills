# The skill listing budget

## What the docs confirm

- Claude Code puts every invocable skill's name and description in context so Claude knows what exists. The names always appear.
- The listing has a character budget. It scales at **1% of the model's context window** by default.
- When the listing overflows, Claude Code drops descriptions, starting with the skills you invoke least.
- Each entry's `description` plus `when_to_use` is capped at **1,536 characters**, whatever the budget (setting `skillListingMaxDescChars` changes the cap).
- To raise the budget: set `skillListingBudgetFraction` (for example `0.02` for 2%) or set the **`SLASH_COMMAND_TOOL_CHAR_BUDGET`** environment variable to a fixed number of characters.
- To spend less: trim descriptions, set low-priority skills to `"name-only"` in `skillOverrides`, or set `disable-model-invocation: true` (the skill then stays out of Claude's automatic list).
- `/doctor` shows an estimate of the listing's context cost and its biggest contributors; `/context` shows the size after the budget is applied.
- Plugins count: an enabled plugin's skills are listed in every session, including sessions that never use it.

## What this linter estimates (approximate)

```
cost per skill = len(name) + min(len(description + when_to_use), 1536) + 8
budget         = SLASH_COMMAND_TOOL_CHAR_BUDGET   (if set to a positive integer)
               = --budget                          (if passed; wins over the env var)
               = context_tokens x 4 x 0.01         (otherwise; default 200000 tokens = 8000 chars)
```

Treat the following as approximate:

- The `+ 8` per entry for bullet, colon and spacing. The real format is not documented.
- 4 characters per token, used only to turn 1% of a context window into characters. Pass `--context-window 1000000` for a 1M-token model (40,000 characters).
- The model's real context window. The linter cannot know which model you run.
- The total across all your skills. The linter only sees the skills you point it at, not your personal, project and other plugin skills. Use it to compare skills, not to predict whether yours will fit.

Every figure printed is prefixed "approximate" for that reason. Run `/doctor` for the truth.

## Reading the output

- **BG001 (info)**: total characters for the linted skills and the percentage of the budget.
- **BG002 (warn)**: one skill takes more than 25% of the budget.
- **BG003 (warn)**: the linted skills alone exceed the budget, so something will lose its description.

A marketplace with eight skills of about 1,000 characters each uses roughly 8,000 characters, which is the whole default budget for a 200,000-token window. Users who install many marketplaces will hit the cap, so shorter descriptions are a courtesy to them.

## Tuning checklist

1. Trim descriptions that exceed 600 characters; keep the cues, drop the feature lists.
2. Mark rarely auto-needed skills `disable-model-invocation: true`.
3. If you maintain many skills yourself, raise the budget rather than shortening everything: `SLASH_COMMAND_TOOL_CHAR_BUDGET=40000`.
