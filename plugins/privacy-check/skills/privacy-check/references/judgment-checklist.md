# Manual judgment checklist

A scanner finds patterns. These questions need a person (or Claude reading the
files). Answer each one in the report, even if the answer is "no".

## Ownership
- Was any of this written for an employer or client, on their time or equipment,
  or using their data, docs or know-how? If unsure, treat it as not publishable
  until checked against the contract.
- Does it include code, text, art or models copied from someone else? Is the
  license compatible with publishing?
- Does a header, comment, license file or copyright line name another company?

## Data provenance
- Are test fixtures, eval cases, sample logs or screenshots derived from real
  private data (chats, customer records, server logs, personal files), even if
  names were swapped? Renaming is not anonymizing.
- Could someone be re-identified from timestamps, IDs, locations or rare details
  in the sample data?
- Were any images taken with a phone or camera (GPS, device, owner metadata)?

## Identity and context
- Do the README, comments, commit messages, issue links or file names mention
  personal project names, private repos, servers, communities, people or
  machine names?
- Do paths, usernames or hostnames appear in screenshots, pasted error output
  or build artifacts?
- Do the author name and contact in the manifest match what you want public?

## Internal references
- Internal URLs, intranet hostnames, ticket or wiki links, private Git remotes,
  private package registries, VPN or admin endpoints.
- References to unreleased products, roadmaps, pricing or customers.

## History
- Does `git log` contain removed secrets, deleted data files, or earlier
  versions of fixtures that were later replaced? Check with `--git-history`.
- If history is dirty: rotate the secret, then either rewrite history or publish
  from a fresh repository containing only the cleaned tree.

## Verdict
- DON'T PUBLISH: unresolved HIGH finding, employer/client material, or private-derived data.
- PUBLISH AFTER FIXES: only mechanical fixes remain; list them.
- PUBLISH: HIGH empty, MEDIUMs fixed or accepted with a reason, every answer above is "no".
