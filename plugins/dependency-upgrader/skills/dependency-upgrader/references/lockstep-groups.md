# Peer and lockstep groups

Some packages only work at matching versions: `react` and `react-dom` must be the same major, `@types/foo` follows `foo`, every `@babel/*` package expects the others at a compatible version. Upgrading them one at a time leaves the project broken between steps, so the plan makes them a single step: one upgrade command, one test run, one commit.

## How a group forms

A group exists only if **two or more** of its members are outdated right now. A lone `react-dom` update with `react` current is an ordinary step.

1. **Types/stubs rule.** npm `@types/x` joins `x`; scoped types use the DefinitelyTyped encoding (`@types/babel__core` joins `@babel/core`). pip `types-x` and `x-stubs` join `x` (case-insensitive).
2. **Built-in families** (`scripts/du_groups.py`, list `FAMILIES`):
   - npm: `react`, `react-dom`, `react-is`, `react-test-renderer`, `@types/react`, `@types/react-dom`; `@babel/*`; `@angular/*` and `@angular-devkit/*`; `@typescript-eslint/*`; `jest`, `babel-jest`, `ts-jest`, `jest-environment-jsdom`, `@jest/*`; `@nestjs/*`; `@aws-sdk/*` and `@smithy/*`; `@mui/*`; `storybook` and `@storybook/*`; `vue`, `@vue/compiler-sfc`, `@vue/server-renderer`, `vue-template-compiler`; `next`, `eslint-config-next`, `@next/*`.
   - pip: `boto3`, `botocore`, `s3transfer`; `opentelemetry-*`.
   - cargo: `serde` and `serde_derive`; `clap`, `clap_derive`, `clap_builder`, `clap_lex`.
   - go: `k8s.io/*`; `go.opentelemetry.io/otel*`.
   - dotnet: `Microsoft.EntityFrameworkCore*`, `Microsoft.AspNetCore.*`, `Microsoft.Extensions.*`, `xunit` and `xunit.*`, `OpenTelemetry*`.
3. **Your own:** `--group react,acme-ui` (repeatable). Names not outdated are ignored. If a custom group touches two built-in families they merge into one.

The list is a heuristic from experience, not from registry metadata: it errs on the side of grouping packages that release together. If a group is too coarse for your project, exclude one member by hand (which drops the whole group, see below) or open an issue/PR to adjust `FAMILIES`.

## How filters treat groups

Groups are all-or-nothing, because splitting one recreates the broken intermediate state:

| Situation | Result |
|---|---|
| `--only react` | the whole group is selected (`react-dom` and the types come along) |
| `--exclude react-dom` | the whole group is skipped, reason `excluded by --exclude (a member of its lockstep group matched)` |
| one member is above `--max-level`, or is a prerelease | the rest are held back: `lockstep group held back: react skipped (major exceeds --max-level minor)` |
| a member's in-range alternative target (`wanted`/`compat`) is allowed | that member uses it; the others are judged on their own |

## Commit and rollback

A group is one commit: `chore(deps): bump react, react-dom to 19.0.0` if the targets agree, else `bump a to 1, b to 2`. If the test run fails the whole group is rolled back. The commit body lists each package with its from/to and level.

## Cases groups do not cover

- Cross-package constraints that live only in `peerDependencies` ranges (a plugin supporting `webpack ^5` while webpack goes to 6). The install may fail with a peer-resolution error; that step is rolled back and reported. Add a `--group` for the pair and retry.
- Packages that must match a **runtime** version (Node types versus the Node you run, `Microsoft.*` packages versus the target framework). Tests will not always catch this; mention it in the report.
- Monorepo workspaces: one `plan` covers the root folder only.
