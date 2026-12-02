# Getting JUnit XML from your test runner

The generic adapter needs one thing from a runner: a JUnit XML file. This page
shows the command for each ecosystem and how to plug it into
`flaky.py run --runner generic`.

How the adapter works:
- `--cmd` is run through your shell once per run. Put `{junit}` where the
  runner takes its output path; the hunter substitutes a fresh path per run
  and sets `FH_JUNIT` in the environment to the same path.
- If the runner can only write to a fixed location, pass
  `--junit-file PATH` (a glob is allowed, for runners that write one file per
  class). The hunter deletes stale matches before each run.
- A test is identified as `classname::name`. If your reporter lets you choose
  the classname and name, make the pair unique and stable across runs.
- For isolation reruns pass `--single-cmd` with `{test}`, `{name}` and/or
  `{classname}`, each shell-quoted for you.
- For shuffled runs, put `{seed}` in `--cmd` and use the runner's own seeded
  shuffle flag. Without `{seed}` the generic adapter only does same-order runs.
- Turn result caching off (`-count=1`, `--no-cache`, `--ci`), otherwise a
  passing result can be replayed from cache and every run looks identical.

Tool versions and flags change. Check the linked tool's own README if a
command here is rejected.

## pytest (first-class adapter, no setup)

Use `--runner pytest` (the default). The hunter adds `--junitxml` itself. If
you want the generic adapter instead: `--cmd "python -m pytest -p no:cacheprovider --junitxml={junit}"`.

## Jest (jest-junit)

```
npm install --save-dev jest-junit
flaky.py run --runner generic \
  --cmd "npx jest --ci --reporters=default --reporters=jest-junit" \
  --junit-file junit.xml \
  --single-cmd "npx jest --ci --reporters=jest-junit -t {name}" \
  --runs 10
```
jest-junit writes `junit.xml` in the working directory by default. Control
the location with `JEST_JUNIT_OUTPUT_FILE`, or `outputDirectory` and
`outputName` in the reporter options. By default the classname and the name
are both built from the describe blocks and test title, which makes the id
the same text twice; the hunter collapses that to one string. For shuffled
runs, Jest 29.2 and later has `--randomize` with `--seed`:
`--cmd "npx jest --ci --randomize --seed={seed} --reporters=jest-junit"`.

## Vitest

```
flaky.py run --runner generic \
  --cmd "npx vitest run --reporter=junit --outputFile={junit}"
```
Shuffling: `--sequence.shuffle --sequence.seed={seed}`.

## Mocha

```
npm install --save-dev mocha-junit-reporter
--cmd "npx mocha --reporter mocha-junit-reporter --reporter-options mochaFile={junit}"
```

## Playwright

```
--cmd "npx playwright test --reporter=junit" --junit-file results.xml
```
Set `PLAYWRIGHT_JUNIT_OUTPUT_FILE` in the environment (or in the shell
command) to choose the path. Playwright can retry failed tests itself; set
`--retries=0` for hunting, otherwise a flaky test reports as passed.

## Go

`go test` has no JUnit output of its own. Convert the output:

```
go install github.com/jstemmer/go-junit-report/v2@latest
flaky.py run --runner generic \
  --cmd "go test -count=1 -v ./... 2>&1 | go-junit-report -set-exit-code -out {junit}" \
  --single-cmd "go test -count=1 -v -run {name} ./... 2>&1 | go-junit-report -out {junit}"
```
or with gotestsum: `gotestsum --junitfile {junit} -- -count=1 ./...`.
`-count=1` bypasses the test cache. For shuffled runs use Go's own flag:
`go test -count=1 -shuffle={seed} -v ./...` (Go 1.17+). `-run` takes a regular
expression, so anchor names: `-run '^{name}$'` and quote carefully for your
shell.

## .NET (dotnet test)

```
dotnet add package JunitXml.TestLogger
flaky.py run --runner generic \
  --cmd "dotnet test --no-build --logger \"junit;LogFilePath={junit}\"" \
  --single-cmd "dotnet test --no-build --filter FullyQualifiedName~{name} --logger \"junit;LogFilePath={junit}\""
```
Build once first (`dotnet build`) and use `--no-build` so runs are quick.

## Rust (cargo nextest)

nextest writes JUnit when a profile asks for it. In `.config/nextest.toml`:

```
[profile.hunt.junit]
path = "junit.xml"
```
then
```
flaky.py run --runner generic \
  --cmd "cargo nextest run --profile hunt" \
  --junit-file target/nextest/hunt/junit.xml \
  --single-cmd "cargo nextest run --profile hunt {name}"
```
nextest runs each test in its own process, so it already hides most order
dependence; leaks through files, ports and databases still show up. Passing
`--retries 0` keeps flaky tests from being silently retried.

## JVM (Maven Surefire, Gradle)

Both write one XML file per test class. Use a glob:
```
--cmd "mvn -q test" --junit-file "target/surefire-reports/TEST-*.xml"
--cmd "gradle test --rerun-tasks" --junit-file "build/test-results/test/*.xml"
```
`--rerun-tasks` (Gradle) and a clean build step (Maven) stop up-to-date checks
from skipping the tests. Isolation: `mvn -q test -Dtest={classname}#{name}`.

## Ruby (RSpec)

```
gem install rspec_junit_formatter
--cmd "bundle exec rspec --format RspecJunitFormatter --out {junit}"
```
RSpec can shuffle with a seed: `--order random:{seed}`.

## PHP (PHPUnit)

```
--cmd "vendor/bin/phpunit --log-junit {junit}"
```
Seeded shuffle: `--order-by=random --random-order-seed={seed}`.

## Anything else

If it can write JUnit XML, it works. If it only writes TAP or JSON, use a
converter (for example `tap-junit`) and put it in the pipeline inside `--cmd`.
Test the command by hand first; the hunter only needs the XML to appear at
`{junit}` and to list every test with `<failure>` or `<error>` on the failing
ones.
