# Rule reference

Every finding has an id, a severity and a hint. Severities:

- **error**: Claude Code will not load the skill correctly, an install will fail, or something private is exposed. Fix before publishing.
- **warn**: it works but triggers badly, wastes context or ships dead weight. Fix unless you can say why not.
- **info**: advice, or a figure worth knowing.

"Confirmed" means stated on the Claude Code docs pages (skills, plugins, manifest reference, marketplace reference) when this was written. "Approximate" means it comes from the Agent Skills spec or general guidance and was not restated there.

## Frontmatter (FM)

| Id | Sev | Triggers | Why |
|---|---|---|---|
| FM001 | error | SKILL.md missing or unreadable | Nothing to lint or load. |
| FM002 | error | First line is not `---` | Confirmed: Claude Code reads frontmatter only when the opening `---` is the file's first line; otherwise the markers are treated as content and name and description are lost. A BOM is tolerated here. |
| FM003 | error | Frontmatter never closed, a line that is not `key: value`, unterminated quote, tab indentation, or an unquoted value containing `: ` | Confirmed: when the YAML does not parse, the skill still loads but with no fields, so Claude cannot match your description. The unquoted `: ` case is the most common real-world cause, for example `description: Use when: the user asks`. Quote the value or use a `>` block. This linter is a subset reader, not a full YAML parser, so it can miss exotic breakage; `claude plugin validate` is authoritative. |
| FM004 | warn | Unknown frontmatter key | Confirmed: unrecognised fields are silently ignored, so a typo like `descripton` disappears without any error. |
| FM005 | info | Field works in Claude Code but is not in the portable set (`name`, `description`, `license`, `compatibility`, `metadata`, `allowed-tools`) | Confirmed: claude.ai uploads and the Skills API reject other keys with a hard error. Only matters if you also upload the skill there. |
| FM006 | warn | Duplicate key | Last one wins, which is rarely what you meant. |
| FM007 | warn | Bad boolean, `effort` outside low/medium/high/xhigh/max, `context` other than `fork`, `compatibility` over 500 characters | Confirmed values from the frontmatter table. |
| FM008 | warn | ` #` inside an unquoted value | YAML treats it as a comment and drops the rest of the value, silently shortening your description. |
| FM009 | warn | `disable-model-invocation: true` with `user-invocable: false` | Nobody can invoke the skill. |

## Name (NM)

| Id | Sev | Triggers | Why |
|---|---|---|---|
| NM001 | warn | No `name` | Confirmed: it defaults to the folder name, so it works, but an explicit name keeps the command stable if the folder moves. |
| NM002 | error | Not lowercase letters, digits and single hyphens, or not a string | Agent Skills spec format (approximate for Claude Code, which only refuses special characters). Uppercase and underscores break portability. |
| NM003 | error | Longer than 64 characters | Agent Skills spec limit (approximate). |
| NM004 | error | `name` differs from the folder name | The spec requires a match, and a mismatch makes the plugin-namespaced command (`/plugin:name`) differ from where you look for the files. |
| NM005 | error / warn | Starts with `anthropic-skills` (error); contains the whole word `claude` or `anthropic` (warn); folder named `synced` (error) | Confirmed: `anthropic-skills` and `synced` are reserved. The whole-word warning follows best-practice guidance (approximate). |
| NM006 | error | Angle brackets, zero-width, bidi, control, private-use or no-break characters, doubled or edge spaces in name or folder | Confirmed: Claude Code refuses these, and the skill does not load or does not show in the `/` menu. |

## Description (DS)

See `writing-descriptions.md` for how to fix these well.

| Id | Sev | Triggers | Why |
|---|---|---|---|
| DS001 | error | No or empty description | Confirmed: it falls back to the first body line, which is rarely a good trigger. The description is the only thing Claude sees before loading the skill. |
| DS002 | warn | 1,025 to 1,536 characters | The Agent Skills spec and claude.ai upload allow 1,024 (approximate). Claude Code itself accepts more. |
| DS003 | warn | `description` plus `when_to_use` over 1,536 characters | Confirmed: the listing cuts each entry at 1,536 characters. Anything after is invisible to triggering. |
| DS004 | warn | Under 50 characters or 8 words | Too little vocabulary to match real requests. |
| DS005 | warn / info | No trigger cue (no "Use when", "whenever", "the user asks", "mentions", quoted phrases...); or the first cue is past the 1,536 cap (warn); or past 600 characters (info) | A description should say what the skill does and when to use it. Cues put user vocabulary in the listing. Heuristic: a well-written description in unusual phrasing can be flagged. |
| DS006 | warn | Vague filler (`helps with`, `various`, `stuff`, `utility`, `etc.`) or a description that only restates the name | Vague text matches everything and nothing. |
| DS007 | info | First or second person (`I can`, `you can use this`) | Descriptions are injected into a system-style listing; third person reads consistently (best-practice guidance, approximate). |
| DS009 | warn | `<` or `>` | Confirmed: shown as `&lt;` and `&gt;`. Use `[square brackets]`. |

## Body (BD)

| Id | Sev | Triggers | Why |
|---|---|---|---|
| BD001 | warn / info | SKILL.md over 500 lines (warn, configurable with `--max-lines`); over 400 (info) | Confirmed: keep SKILL.md under 500 lines. The body stays in context once loaded and every line is a recurring token cost, so push detail into `references/` files that load only when needed. |
| BD002 | warn | Fewer than three non-empty body lines | A skill with no instructions only costs listing budget. |

## Links and paths (LK)

| Id | Sev | Triggers | Why |
|---|---|---|---|
| LK001 | error | A markdown link `[x](path)` in SKILL.md points at a file that does not exist | Claude follows the link and finds nothing. Links in code fences are ignored. URLs, `#anchors` and `mailto:` are skipped. |
| LK002 | warn | A path like `scripts/x.py` or `references/y.md` (also under `${CLAUDE_SKILL_DIR}/`) is mentioned but absent | Often a rename left behind. It is a warning because the path may be a file the skill creates; paths containing `*`, `<`, `{` or `$` are skipped. |
| LK003 | warn | Absolute, `~` or drive-letter link | Will not exist on another machine. |
| LK004 | warn | A link leaves the skill folder (`../`) | Only the plugin is installed, so files outside it may not ship. |
| LK005 | warn | Broken markdown link inside `README.md` or `references/*.md` | Same problem one level down. |
| LK007 | warn | Backslash in a link | Breaks on Linux and macOS. |

## Orphans (OR)

Scanned folders: `scripts/`, `references/`, `assets/`, `templates/`, `examples/`, `resources/`. A file counts as mentioned when another file contains its relative path or file name, when a Python file imports its module name, or when a parent folder two levels or deeper is mentioned. `tests/` never counts as a mention, so a script used only by its tests is still an orphan. `__init__.py`, `requirements*.txt`, `.gitkeep` and `__pycache__` are ignored.

| Id | Sev | Triggers | Why |
|---|---|---|---|
| OR001 | warn | Nothing mentions the file | Dead weight, or documentation Claude is never told about. Dynamic imports (`importlib` with a computed name) cannot be seen; ignore the rule or mention the file. |
| OR002 | info | Mentioned, but only by README or other files not reachable from SKILL.md | Claude reads SKILL.md first; a file only the README knows about is invisible to it. Reported once per skill. |

## Plugin (PL)

| Id | Sev | Triggers | Why |
|---|---|---|---|
| PL001 | warn / error | No `plugin.json` (warn); unreadable or invalid JSON (error) | Confirmed: the manifest is optional, but a published plugin should carry metadata. |
| PL002 | error / warn | Name empty, or has spaces, `@`, `:` or slashes (error); not kebab-case (warn) | Confirmed: those characters are refused; kebab-case is the recommendation. |
| PL003 | error / warn | Name passes as an Anthropic plugin (`claude-`, `anthropic-`, `cc-plugin-` prefix, `claude-code`, `official` beside claude) (error); contains the word claude or anthropic elsewhere (warn) | Confirmed from the manifest reference. |
| PL004 | warn / error | Missing `version`, `description` or `author` (warn); `author` not an object with a non-empty `name` (error) | Confirmed: validate warns on the missing fields. |
| PL005 | warn | `name` differs from the folder | Not an install failure, but confusing. |
| PL006 | error | A component path (`skills`, `commands`, `agents`, `hooks`, ...) lacks `./`, contains `..` or does not exist | Confirmed: paths must start with `./`, stay inside the plugin and exist. |
| PL007 | warn | Unknown top-level key | Confirmed: it is stripped at load time. |
| PL008 | warn | No skills or other components | An empty plugin. |
| PL009 | warn | Anything but `plugin.json` / `marketplace.json` inside `.claude-plugin/` | Components belong at the plugin root. |
| PL010 | warn | `CLAUDE.md` at the plugin root | Confirmed: not loaded as context. Put it in a skill. |
| PL011 | info / error | Version is not semver (info); not a string (error) | Confirmed: any string works, semver is convention. |
| PL012 | info | `author.email` set | It becomes public on publish. |

## Marketplace (MK)

| Id | Sev | Triggers | Why |
|---|---|---|---|
| MK001 | error | No or invalid `marketplace.json` | Nothing to install from. |
| MK002 | error | Missing name or `owner.name`; name has characters other than letters, digits, `.`, `_`, `-`; reserved name; `plugins` not an array | Confirmed. The reserved list is copied from the marketplace reference and may grow. |
| MK003 | error | Entry not an object, bad or duplicate `name` | Confirmed: duplicates and bad ids fail validation. |
| MK004 | error / info | `source` missing, relative path without `./`, containing `..`, or pointing at a missing folder (error); unknown object source type (error); object source cannot be checked offline (info) | Confirmed: a missing path passes `claude plugin validate` but install fails with "Source path does not exist". Catching it here is the point. |
| MK005 | error | Entry `name` differs from the plugin's `plugin.json` name | Confirmed: installs by the manifest name then fail with "not found in marketplace". |
| MK006 | warn | No marketplace description or entry description | Confirmed: validate warns. |
| MK007 | warn | Unknown marketplace or entry key | Confirmed: ignored silently. |
| MK008 | warn | Entry version differs from `plugin.json` | Confirmed: `plugin.json` wins. |
| MK009 | warn | A `plugins/<x>/` folder with a manifest is not listed | It will never be installable. |
| MK010 | warn | Empty `plugins` | Nothing published. |

## Budget (BG) and privacy (PV)

| Id | Sev | Triggers | Why |
|---|---|---|---|
| BG001 | info | Always, once per run | Total approximate listing cost and percentage of the budget. |
| BG002 | warn | One skill is over 25% of the budget | One entry crowds out others. |
| BG003 | warn | The linted skills alone exceed the budget | Descriptions of other skills will be dropped. See `listing-budget.md`. |
| PV001 | info | `--privacy` set but privacy-check not found | Install it next to this plugin or pass `--privacy-script`. |
| PV002 | warn | privacy-check crashed, timed out or printed bad JSON | |
| PV003 | error / warn / info | privacy-check finding: high becomes error, medium warn, low info | Run privacy-check directly for the full text and fixes. |
