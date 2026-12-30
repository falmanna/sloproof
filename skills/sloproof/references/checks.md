# The checks

What each check finds. `sp list` shows which checks each stack runs; the settings are in
[config.md](config.md), and how to fix each finding in [fixing.md](fixing.md). The baseline idea and the `layout` and `deslop` checks
come from [deslop-please](https://github.com/deterministic-machines/deslop-please).

| Check | Tool | Finds |
|---|---|---|
| `layout` | this tool | files over 2,000 lines (`long-file`), directories over 30 entries (`wide-directory`) |
| `ruff` | ruff, [`stacks/odoo/ruff.toml`](../assets/stacks/odoo/ruff.toml) | likely bugs, unused code, commented-out code, SQL built from strings |
| `ruff-format` | ruff | unformatted files |
| `odoo-addons` | this tool | an addon using a model, XML id or module of an addon outside its `depends` (`addon-dependency`), importing an addon it reaches only transitively (`addon-undeclared-import`), `depends` cycles (`addon-cycle`), a string naming an addon that depends on it, such as a hand-kept list of the addons built on it (`addon-upward-name`) |
| `pint` | Pint, pinned, with [`stacks/laravel/pint.json`](../assets/stacks/laravel/pint.json) or the app's `pint.json` | unformatted code, per fixer |
| `phpstan` | the app's PHPStan with Larastan | type errors, dead code, relations and properties that do not exist, at the app's level (5 by default) |
| `laravel-layers` | this tool | a layer using one above it (`layer-direction`), a wrapped facade used outside its wrapper (`seam`), controllers validating inline or querying `DB::` (`controller-validates`, `controller-queries`), files without `strict_types` |
| `typecheck` | the app's `tsc` or `vue-tsc` | type errors |
| `eslint` | the app's ESLint and its own config; an app that uses Oxlint or Biome instead needs none | whatever the app's config enforces |
| `oxlint` | the app's Oxlint and its own config, where its `package.json` names Oxlint or it holds its config | whatever the app's config enforces, the type-aware rules where it turns them on |
| `biome` | the app's Biome and its own config, found the same way, unless that config turns the linter off; its formatter is not run | whatever the app's config enforces |
| `depcruise` | dependency-cruiser, [`stacks/react/dependency-cruiser.cjs`](../assets/stacks/react/dependency-cruiser.cjs) (Vue, Next.js and Node too) | one feature importing another or anything but its public files, shared code importing a feature, a layer importing one above it (`layer-direction`, the app's `layers`), client code importing server code (Next.js), a package used outside its wrapper (`seam`), modules that nothing imports and no HTML page of the app loads, unresolvable imports, devDependencies in shipped code |
| `knip` | knip; an app with no knip config gets the scripts its HTML pages load as entries, and a Vue app `pages/` and `layouts/` | unused files, exports, types and dependencies: an interface wider than its users need |
| `complexity` | ruff (Odoo), our pinned ESLint with only its size rules (React, Vue, Next.js and Node, `.vue` included), PHPMD (Laravel), our Dart program on the Dart analyzer's parser (Flutter) | functions over the same limits in every stack: 15 branches, 10 parameters, 100 statements (Laravel: 200 lines); set in `[complexity]`. Dart counts positional parameters only and does not count `??` as a branch, its idioms |
| `duplication` | jscpd | code repeated across the app's source (`duplicate-code`), a finding on each copy; tests and generated files left out |
| `opengrep` | Opengrep with [`assets/opengrep/`](../assets/opengrep/) and the app's `.sloproof/opengrep.yml`, over each stack's source roots and test folders; a `nosemgrep` comment silences nothing | the written rules no linter checks: a comment that silences a finding (`ignore-comment`: `# noqa`, `# fmt: off`, `# isort: skip`, `eslint-disable`, `oxlint-disable`, `biome-ignore`, knip's `@public` and `@beta` tags, `@phpstan-ignore`, `@SuppressWarnings`, `// ignore:`, `jscpd:ignore`) and a network call with no timeout (`call-without-timeout`: `fetch` and axios clients, Guzzle and curl, `urlopen` beside ruff's `S113`, Dio and `http`; a call on axios itself is not read, as its defaults may set the limit), in every stack; `any`, `@ts-ignore` and `@ts-nocheck`, raw HTML, TLS verification off (TypeScript), barrel files (React), `process.env` outside the env modules and server files without `server-only` (Next.js), `env()` outside `config/`, SQL built from variables, TLS verification off (Laravel) |
| `dart-format` | the app's `dart format` | unformatted files |
| `dart-analyze` | the app's `dart analyze` and `analysis_options.yaml` | analyzer errors, warnings and lints |
| `flutter-layers` | this tool | `core/`/`shared/` importing features, one feature importing another, `ui → cubit → data` broken, widgets importing repositories, cubits importing Flutter, a package outside its one wrapper |
| `deslop` | this tool, reading each stack's code through its own analyzer: the TypeScript compiler (with Vue's SFC parser), PHPStan with Larastan, the Dart analyzer, Python's `ast` with Odoo's models | sibling modules using each other in a circle (`module-cycle`), things that know each other in a circle across modules (`tangle`), a class's fields worked on by code outside it (`field-leak`), directories that show as much as they hide (`shallow-module`): the same rules in every stack |
| `sync` | this tool | an `AGENTS.md` missing or with a stale shared section (`missing`, `stale-part`), leaving out a rule that does not exist (`unknown-rule`), or linking to nothing (`broken-link`); a sentence a repository wrote in one `AGENTS.md`, `CLAUDE.md` or `README.md` and again in another, or that restates the shared rules (`repeated-text`); a `CLAUDE.md` holding more than `@AGENTS.md` (`claude-md-content`; a symlink passes); a sloproof workflow missing, edited or orphaned (`missing-workflow`, `stale-workflow`, `orphan-workflow`) |
| `docs` | this tool | a tracked doc outside a fact's homes (`stray-doc`): anything but an `AGENTS.md`, `CLAUDE.md`, `README.md`, `LICENSE.md` or `SECURITY.md`, a file under `.github/`, or the skills, subagents, commands and path-scoped rules an agent loads, unless the root config keeps it under `[docs] keep`; a skill the repository wrote that an agent cannot load: a `name` other than its folder's, or a `description` missing or over the Agent Skills limit (`skill-invalid`) |
| `debt` | this tool | in `.sloproof/debt.toml`, a malformed entry (`debt-invalid`) or one naming a path that is gone (`debt-gone`); a rule that changed since the survey judged the code (`debt-outdated`) |
| `suites` | this tool, over the `[[tests]]` of every app and the root | a test file, by the usual names or `[tamper] tests`, that no declared suite holds (`test-not-run`), so no workflow runs it; one two suites hold (`test-in-two-suites`); a suite whose `paths` hold no test file (`suite-without-tests`); in a suite with `covers`, a pattern that matches no file (`cover-without-files`), a part that picks no test (`cover-without-tests`), a test no part picks, so no change to its code runs it (`test-without-cover`) |
| `test-code` | this tool, over every test file, in an app or outside them | how the tests are written: one that asserts nothing (`test-without-assertion`), a wait for a fixed time (`test-fixed-wait`), a time limit raised by hand (`test-long-timeout`: a JavaScript, Dart or Dusk one above 30 seconds, a tour's above 60; a Playwright config's own `timeout` is not read) and a retry, in the test or the runner's config (`test-retry`), in each stack's own test tools; PHPUnit and Pest have no retry or time limit of their own, so there only Dusk's waits are read. In Playwright, also a selector naming a class, an id, a child or XPath (`test-markup-selector`) and an assertion on a value read once from the page (`test-unretried-assertion`) |
| `test-growth` | this tool, against the change's base | a test file that holds more tests than it did, with the suite that runs it (`tests-grew`), when the change adds tests in all, and one that holds more mocks (`mocks-added`), shown for the reviewer to weigh and never failing the run |
| `doc-growth` | this tool, against the change's base | an edited doc that ends with more words of the repository's own than it had (`doc-grew`), shown for the reviewer to weigh and never failing the run; installed skills are left out |
| `actionlint` | actionlint | workflow errors, script injection |
| `zizmor` | zizmor (offline) | workflow security: unpinned actions, credential leaks, injection |
| `shellcheck` | shellcheck | shell script bugs, for every tracked `*.sh` |
| `vulnerabilities` | Trivy, over every lockfile in the repository | packages with a high or critical advisory that a newer version fixes; dev dependencies left out. A change answers only for the lockfiles it touches; the weekly run, a run on the base and `--update` see them all |
| `secrets` | Trivy | credentials written into tracked files (never repeating the value) |
| `misconfig` | Trivy | Dockerfiles and infrastructure files that run as root or expose what they should not, at high or critical |
| `tamper` | this tool, against the change's base | fewer tests than on the base (a test renamed, rewritten or moved counts as kept), skipped or focused tests, test-runner configs that newly leave tests out, and CI steps made unable to fail or test commands dropped; a linter's config that newly turns a rule off or leaves code out (`lint-config-loosened`: ESLint, Oxlint, Biome, `tsconfig`, knip, Pint, `analysis_options.yaml`, the stack configs copied into `.sloproof/`), and a `.sloproof/config.toml` that newly skips a check or a rule, leaves code out or raises a limit (`config-loosened`) |
| `comments` | this tool, in the lines the change adds | comments about the edit rather than the code (`edit-narration`), placeholders for missing code (`placeholder-comment`), code left in a `//` comment (`commented-out-code`) |
| `handover` | this tool, against the change's base and the pull request event | a pull request title, or each commit that lands as is (merge, rebase), with no Conventional Commits header or saying nothing (`pr-title`, `commit-message`); a pull request with no description of its own (`pr-description`), one holding a code block (`pr-description-code`) or, where the repository sets a limit, longer than it (`pr-description-long`); where the repository sets a limit, more lines added than it, lockfiles and generated code left out (`change-too-large`) |

## In GitHub

`sync` writes one workflow per app. Its first job runs `sp changed <app>`; when the change
reaches the app (its files, the lockfiles and base configs above it that `[ci] shared` names, its workflow, the skill, `[ci] watch`), or the first job
fails, the second job sets up the app's toolchain and runs
`sp check <app>`; otherwise it is skipped, which counts as passing, so it can be required. The platform
workflow runs on every pull request with the full history, again when its title or description
is edited, and weekly for new advisories. Findings over the baseline are annotated on their lines
in "Files changed" (GitHub shows 10 per step; the log has all), a finding about the whole change on the
run, and the job summary gets a table per app.

`sync` also writes `sloproof-tests.yml` when an app or the root declares test suites
(`[[tests]]`). It runs when a pull request's review is requested (`review_requested`,
`ready_for_review`), never on a draft, or when started by hand. Its first job runs
`sp test <app> --changed --reached` for each app; each suite then gets a job of its own, which a
change that misses the suite skips (a skipped job passes, so each can be required): it sets up the
toolchain of the directory the suite runs in, and the browsers it names when it runs Playwright,
and runs `sp test <app> --suite <name> --changed`. On a pull request, that is only the tests of the
parts the change touches, the test files it changes and, where the suite names its runner's
`related` command, the tests that import the other code it changes. When the suite fails,
the run keeps its `reports` for 7 days. A push after review is requested leaves the new commit
without the required results, so it merges only once review is requested again. Another reviewer
added to a commit waits for the run under way, then runs only the suites that have not passed on
it. An app lists in
`[ci] watch` the shared code it builds on, so a change there runs its suites; a suite's own
`watch` runs that suite alone. A suite's `covers` links code in any stack or folder to the parts
whose tests rely on it; with it, code no part holds runs none of the suite, and a notice on the
run names that code. The suites run with `.env.example`'s values and no secret: an outside system
a test reaches is a fake in the compose file.

A hand-written workflow (`[ci] workflows = false`) runs the same commands: `sp test <app> --changed`
when review is requested. Tests at any other time, such as every suite before a release, are a
workflow the repository writes and keeps beside the generated one: `sp test <app>`, without
`--changed`, runs each suite in full.

A repository that does not carry the skill can call the root [`action.yml`](../../../action.yml)
instead, after setting up the app's toolchain:

```yaml
- uses: falmanna/sloproof@<commit sha> # vX.Y.Z
  with:
    working-directory: apps/odoo
```
