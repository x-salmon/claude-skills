---
name: privacy-check
description: Before publishing a skill, plugin, repo or marketplace entry, find anything that should not go public. Runs a read-only scanner for emails, real home-directory paths, API keys and tokens, private keys, .env files, real-looking logs, public IPs, Steam/Discord IDs, phone numbers, committed binaries and DLLs, GPS EXIF in photos, eval/fixture folders, git author emails, secrets buried in git history, and terms from the user's private denylist; then does a judgment pass the script can't (employer or client work, fixtures derived from private data, personal project names, internal URLs) and gives a publish / don't-publish verdict with fixes. Use whenever the user is about to push, publish, open-source, share or add something to a public marketplace, or asks "is this safe to publish", "anything private in here", "check for secrets/PII", or "scrub this repo", even if they don't say "privacy".
---

# Privacy check

Publishing is hard to undo: once something is pushed, assume it is copied. This
skill scans a folder, then judges what a regex cannot, and ends with a clear
verdict. It never edits files unless the user asks.

## Steps

1. **Identify the target folder** (the plugin, skill or repo the user wants to publish).
2. **Run the scanner** (read-only; safe on untrusted repos):

   ```
   python scripts/privacy_check.py <folder> --git-history
   ```

   The script path is relative to this skill's folder. Add `--denylist FILE` for
   extra terms; it also reads `~/.config/privacy-check/denylist.txt` when present.
   `--json` gives machine-readable output. Exit code 1 means at least one HIGH
   finding. Never print or paste the denylist; report only the masked snippets
   the script prints.
3. **Triage findings.** For each: real (must fix), accepted (say why; record it
   with `--allow fp:HASH` or a `.privacy-check-allow` file only if the user asks
   you to write that file), or false positive. `references/patterns.md` explains
   each rule and its usual false positives.
4. **Judgment pass.** Work through `references/judgment-checklist.md`. At minimum:
   - Is any of this employer or client work, or built on their time, data or
     knowledge? Look at licenses, headers, "internal" wording, client names.
   - Are test fixtures, evals or sample logs derived from real private data
     (real server logs, chats, customer records), even if renamed?
   - Do README, comments or file names mention personal project names, people
     or machines that identify the author or a private project?
   - Are there internal URLs, hostnames, ticket links or private repo links?
   - Does the git history contain removed secrets? A clean working tree is not
     enough if the history scan shows findings.
   Read the files behind any fixture-dir, log or binary finding rather than
   trusting the filename.
5. **Report the verdict.**
   - **DON'T PUBLISH** if any HIGH finding is unresolved, or the judgment pass
     found employer/client material or private-derived data.
   - **PUBLISH AFTER FIXES** when only mechanical fixes remain; list them.
   - **PUBLISH** only when HIGH is empty, every MEDIUM is fixed or consciously
     accepted, and the checklist is answered.
   Give a short list: finding, file:line, exact fix. For a leaked secret, say
   rotate/revoke first; deleting the file does not make it safe. If history is
   affected, explain the options (rewrite history, or publish a fresh repo from
   a clean copy) and let the user choose.

## Rules

- Do not modify, delete or scrub files unless the user asks.
- Do not echo a secret, a denylist term, or the denylist contents in your reply.
  Refer to file:line.
- Scanner output is not a clean bill of health: patterns miss things. State what
  the scan did not cover (text inside images or PDFs, contents of binaries).
- Low-confidence findings (IDs, phone numbers) are prompts to look, not verdicts.
