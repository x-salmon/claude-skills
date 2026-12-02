# Format reference and confidence

What the linter assumes about skills, plugins and marketplaces, and how sure that is. Sources read on 2026-12-02: the Claude Code docs pages for skills, plugins, the manifest reference, create-marketplace and the marketplace reference (the older docs.claude.com addresses redirect to code.claude.com). Docs change; re-check when a rule seems wrong.

## Skill folder

```
my-skill/
  SKILL.md        required; YAML frontmatter then markdown
  references/     loaded when needed
  scripts/        executed, not loaded
```

Confirmed:

- Frontmatter is read only if `---` is the very first line. Unparseable YAML loads the skill with no fields.
- All fields are optional; `description` is recommended. Unknown fields are silently ignored.
- Fields: `name`, `description`, `when_to_use`, `argument-hint`, `arguments`, `disable-model-invocation`, `user-invocable`, `allowed-tools`, `disallowed-tools`, `model`, `effort`, `context`, `agent`, `background`, `hooks`, `paths`, `shell`, `metadata`, `license`, `compatibility` (500 characters max).
- claude.ai uploads and the Skills API accept only `name`, `description`, `license`, `compatibility`, `metadata`, `allowed-tools`.
- `description` + `when_to_use` is cut at 1,536 characters in the listing.
- Keep `SKILL.md` under 500 lines; link supporting files from it.
- A name with zero-width, control, private-use, bidi characters, `<`, `>`, no-break spaces or doubled or edge spaces is refused. `synced` as a folder name is reserved. `anthropic-skills` names are reserved outside a plugin.
- On compaction only the first 5,000 tokens of a skill are re-attached (25,000 shared), so put the most important instructions first.

Approximate (Agent Skills spec or general guidance, not restated on the pages above):

- `name` is lowercase letters, digits and hyphens, at most 64 characters, and equals the folder name.
- `description` is at most 1,024 characters for portable skills.
- Names should not contain the words "claude" or "anthropic".

## Plugin

Confirmed:

- `.claude-plugin/plugin.json` is optional; `name` is the only required key. Only the manifest goes inside `.claude-plugin/`; `skills/`, `commands/`, `agents/`, `hooks/` sit at the plugin root.
- Keys: `name`, `displayName`, `version`, `description`, `author` (object, `name` required), `homepage`, `repository`, `license`, `keywords`, `metadata`, `icon` and the directory-listing URLs, `defaultEnabled`, `engines`, `dependencies`, `network`, `userConfig`, `types`, `channels`, `skills`, `commands`, `agents`, `hooks`, `mcpServers`, `lspServers`, `outputStyles`, `workflows`, `experimental`. Unknown top-level keys are stripped.
- Component paths start with `./`, stay inside the plugin and must exist.
- Names starting `claude-`, `anthropic-`, `anthropics-`, `cc-plugin-` or equal to `claude`, `anthropic`, `claude-code`, `claude-mods` are rejected by `claude plugin validate`.
- A `CLAUDE.md` at the plugin root is not loaded.
- `version` is not checked against semver.

## Marketplace

Confirmed:

- `.claude-plugin/marketplace.json` needs `name`, `owner` (with `name`) and `plugins`. Each entry needs `name` and `source`.
- Names use letters, digits, `.`, `_`, `-`, starting with a letter or digit.
- A relative `source` starts with `./`, resolves from the marketplace root (the folder containing `.claude-plugin/`), may not contain `..`, and a missing folder passes validate but fails install.
- The entry `name` must equal the plugin's own manifest `name`.
- Source object types: `github`, `url`, `git-subdir`, `npm`, `archive`, `command`.
- A list of reserved marketplace names exists (embedded in `sl_plugin.py`; it may grow).

## Not covered

The linter does not parse hooks files, MCP or LSP configs, agent frontmatter or command files. It does not execute anything from the target. For the authoritative check run `claude plugin validate <path>` (Claude Code v2.1.233 or later for skill frontmatter, per the docs); this linter adds the checks that command does not make, such as description quality, orphans, broken links and budget cost.
