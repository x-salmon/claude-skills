# What the scanner looks for, and why

Severity is how likely it is to be a real problem. Each finding prints a
fingerprint (`fp:HASH`) you can use to accept it.

| Rule | Severity | Why it matters | Not flagged / common false positives |
|---|---|---|---|
| `secret-aws-key`, `secret-github-token`, `secret-anthropic-key`, `secret-openai-key`, `secret-slack-token`, `secret-slack-webhook`, `secret-stripe-live`, `secret-private-key`, `secret-jwt` | high | A live credential gives anyone account access; bots scrape new public repos within minutes. | Documentation examples that happen to match the shape; confirm they are invented. |
| `secret-stripe-test` | medium | Test keys are low value but still tie to your account. | |
| `secret-assignment` | high | A long high-entropy value assigned to a name containing key, token, secret, password or pwd. | Placeholders (your, example, changeme, `${...}`), values without both letters and digits, hash/checksum/uuid names. |
| `env-file` | high | `.env*` files hold real config. | `.env.example`, `.sample`, `.template`, `.dist`. |
| `key-file` | high | `.pem`, `.key`, `.p12`, `id_rsa`, `credentials.json`, `.npmrc`, `.pypirc`, `.netrc`. | Public certificates in a `.pem`; confirm. |
| `email` | medium | Personal addresses invite spam and identify you. | `noreply@`, `no-reply@`, `*.noreply.*`, example.com/org/net, `git@host`, filenames like `image@2x.png`, version strings. |
| `home-path` | medium | Windows, Linux and macOS home paths reveal your username and machine layout. | Placeholders: user, you, player, username, `<name>`, `%USERNAME%`, runner, root, public, and similar. |
| `ip` | medium | Public addresses can identify your servers or home. | Private, loopback, link-local, documentation ranges, common public DNS, version-like strings. |
| `log` | medium / high | Real logs carry names, IDs, paths, IPs and times. 50+ timestamped lines is medium; 200+ in a `.log` file is high. | A synthetic log you generated; accept it after reading. |
| `fixture-dir` | medium | `eval`, `fixtures`, `testdata`, `snapshots` folders are where real data is most often copied in. Flagged once per folder as a reminder to read them. | Folders of hand-written inputs. |
| `binary` | medium | DLL, EXE, ZIP, SO, JAR, PDB, DB and similar can hide paths, user names and unreviewable code. | Intentional release assets. |
| `pycache` | medium | `.pyc` files embed the build machine's source paths. | None; delete them. |
| `gps-exif` | high | A JPEG with a GPS EXIF block shows where it was taken. | An EXIF block with an empty GPS section is not flagged. |
| `steam-id` | low | A Steam64 ID links to a public profile. | Fake IDs. |
| `discord-id` | low | Only flagged on lines that mention "discord". | Bot IDs you intend to publish. |
| `phone` | low | Phone numbers are personal. | Order or part numbers of the same shape; the fictional 555-01xx range is ignored. |
| `denylist` | high | A term from your private denylist appears in content or in a file path. | None; if intentional, accept it. |
| `git-author` | medium | Commit author and committer emails are public in history. | `noreply` addresses. |
| secret rules, in history | high | A secret deleted in a later commit is still in history. Rotate it; rewriting history is a separate choice. | |

## Scope and limits

- In a git repo, tracked and untracked-but-not-ignored files are scanned
  (`git ls-files --cached --others --exclude-standard`). Ignored files are not
  published, so they are not scanned. Outside git, everything except `.git` is.
- Text files are read up to 5 MB. Binary and media content is not inspected
  (except JPEG EXIF).
- Images, PDFs and archives can still contain private text. Look at them.
- The history scan is limited to the scanned folder's paths.
- Matches are masked in output (first two and last character), and a snippet
  masks every finding on its line.
