# Writing descriptions that trigger

The description is the only part of a skill that is always in Claude's context. The body loads only after the skill is chosen. So the description does two jobs: say what the skill does, and say when to reach for it, using the words a user would actually type.

## The rules the linter encodes

1. **Lead with the key use case.** Confirmed: each entry is cut at 1,536 characters in the listing, and when the whole listing overflows, descriptions are dropped for the least-used skills. Front-load. DS005 warns when the first cue is beyond the cap and notes it past 600 characters.
2. **Include a "Use when" sentence.** Not as ritual: it is where the user's vocabulary goes. Quote real phrases ("lint my skill", "is this safe to publish").
3. **Be concrete about inputs and outputs.** "Reads a CSV and writes a profile report" beats "helps with data".
4. **Say what it is not for.** One short sentence stops false triggers on the neighbouring skill. (The linter does not check this, but it is the usual fix for "my skill fires too often".)
5. **Third person.** "Converts X" rather than "I convert X". The listing mixes many skills in one voice.
6. **No angle brackets.** They display as `&lt;`. Use `[square brackets]`.
7. **Quote the YAML.** An unquoted `Use when: ...` breaks the frontmatter and the skill loads with no description at all (FM003). Either wrap the whole description in double quotes (escape inner quotes) or use a folded block:

```yaml
description: >
  Convert widget manifests into sprocket reports. Use when the user asks to
  "audit a widget manifest" or mentions manifest gaps. Not for gadget files.
```

## Before and after

Vague (flags DS004, DS005, DS006):

```
description: Helps with various widget stuff
```

Better:

```
description: Convert invented widget manifests into sprocket reports and check them for missing fields. Use when the user asks to "audit a widget manifest", wants a sprocket report, or mentions manifest gaps. Not for gadget files.
```

Too long: a 1,400-character description that lists every feature. Keep the three or four trigger-relevant capabilities in the description and move the feature list into SKILL.md or `references/`.

## Calibrating

- Too many false triggers: add the exclusion sentence, narrow the nouns, or set `disable-model-invocation: true` so the skill only runs when invoked by name.
- Never triggers: add the phrases users really say, and check with `--debug` that the frontmatter parses (the linter's FM003 catches the usual cause).
- The docs describe `claude plugin eval` and the skill-creator plugin for measuring trigger hit rates. This linter is static: it can tell you a description has no cues, not whether the cues are the right ones.

## What the heuristics miss

DS005 looks for phrases like "use when", "whenever", "the user asks", "mentions", "wants to", "triggers" and quoted phrases. A description that is clear in other words can be flagged. If so, accept the finding with `--ignore DS005` in your CI command, or add a quoted example phrase, which is good practice anyway.
