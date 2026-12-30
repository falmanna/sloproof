# Config: `.sloproof/config.toml`

The tool assumes nothing about the repository: one app at the root, many in any folders, or
anything between. An **app** is any directory checked with `sp check <dir>`; the **repository**
is its git root, which also gets the `platform` checks. Every convention a check relies on is a
default below, and every key is optional.

- **Stacks.** An app's stacks are its `stack` (one name, or a list for an app that holds two,
  such as a Laravel backend with its Vue front end, or a Node server beside its React front end
  in one package), else what its files show: `__manifest__.py` (odoo), `laravel/framework` in
  `composer.json`, `next`, `vue` or `react` in `package.json`, `flutter` in `pubspec.yaml`, else
  any `package.json` (node). The repository root is an app only when its config names a
  `stack`. `sp init <dir>` writes the file from what it detects.
- **Any time.** Edit the file, or give a setting for one run: `--set section.key=value` (the value
  is TOML: `--set complexity.max-params=5`, `--set 'react.src="client"'`, `--set
  'checks.skip=["knip"]'`).
- **Globs.** `*` crosses folders, and a leading `**/` also matches at the top. Only in a stack's
  `features` and `layers` is `*` one directory name. A linter given an `exclude` (jscpd, Opengrep,
  ESLint, PHPMD, Trivy) reads it its own way: name a folder as `src/legacy/**`.
- **Per stack.** A section applies to every stack of the app; `[<stack>.<section>]` overrides it
  for one, e.g. `[vue.layout] roots = ["resources/js"]`. Where two stacks share a check name, its
  baseline is `.sloproof/<stack>.<check>.baseline.json`, and `--only vue.layout` picks one.

```toml
stack = "react"                       # odoo | laravel | react | vue | nextjs | node | flutter, or a list

[checks]
skip = ["knip"]                       # checks this app does not run

[ci]
watch = ["packages/ui/**"]            # files outside the app it builds on, from the repository root: any change there, docs too, runs its checks and tests
shared = ["package.json", "pnpm-lock.yaml"]   # files above the app that its checks read: a change to one runs them (the root's for every app; default: `SHARED` in `changes.py`)
workflows = false                     # no generated workflow or test jobs for this app (root config: none), when CI runs them another way (`sloproof-setup`, step 3)

[rules]
leave-out = ["Every user-visible string is translated"]   # stack rules that do not apply to this app: a rule's bold title or a section's heading

[[tests]]                             # a test suite `sp test` runs, one table each; `sp init` declares those the manifests show
name = "pest"                         # unique in the app
command = ["vendor/bin/pest"]         # the app's own command, run from `dir`
paths = ["tests/**"]                  # the files it owns, from `dir`: a changed test file runs alone, any other file here (a fixture) runs the whole suite
files = ["{file}"]                    # how to run some test files: an argument holding {file} is repeated per file
services = ["db"]                     # compose services started first in a project of their own, with `.env.example`'s values, and removed with their data after

[[tests]]
name = "unit"
command = ["npx", "vitest", "run"]
paths = ["src/**/*.test.*"]
related = ["npx", "vitest", "related", "--run", "{source}"]   # the runner's own command for the tests that import some files (Jest: ["npx", "jest", "--findRelatedTests", "--passWithNoTests", "{source}"]): code under the source root but outside every part runs it in place of the whole suite

[[tests]]
name = "e2e"
dir = "../e2e"                        # where it runs, from the app (default: the app)
apps = ["apps/api", "apps/web"]       # the apps whose changes run it, from the repository root (default: the app)
watch = ["odoo/addons/sale_x/**"]     # like `[ci] watch`, for this suite alone
command = ["npx", "playwright", "test"]
paths = ["tests/**"]
parts = ["--grep", "@{part}"]         # how to run some parts' tests (features, or Odoo's addons): an argument holding {part} is repeated per part
join = "|"                            # or joined into one argument with this (Odoo: parts = ["--test-tags", "/{part}"], join = ",")
                                      # a part runs only when its argument picks one of the suite's test files: a path the file is in, the text an option's value names (`@orders`), or, for Odoo, the addon the file sits in
                                      # a change to `.sloproof/` runs no suite, unless it edits the suite's own entry
services = ["api", "web"]
browsers = ["chromium"]               # the browsers CI installs for Playwright, by the names `playwright install` takes (default: all of its default ones)
reports = ["playwright-report", "test-results"]   # what CI keeps of a failed run, from `dir` (default: these two for Playwright, else nothing)
[tests.covers]                        # the files each part's tests rely on, in any app or folder, from the repository root; added to the parts the folders show
orders = ["apps/api/app/*/Order*", "packages/money/**"]   # the name is what `parts` picks (`@orders`); a file may be in several parts
billing = ["apps/api/app/*/Invoice*", "packages/money/**"]
                                      # with `covers`, code in an app's folders that no part holds runs none of the suite, and a notice on the run names it; files directly in the app's directory (manifests, configs), fixtures, `[ci] shared` and `watch` still run it whole, so a folder every test builds on goes in the suite's `watch`

[deslop]
src = "src"                           # the source root (default: the stack's src; laravel app; flutter lib; odoo the addons)
rules = ["module-cycle", "tangle"]    # default: all four (module-cycle, tangle, field-leak, shallow-module)
exclude = ["src/legacy/**"]           # code neither checked nor counted as a use
composition-roots = ["src/lib/db.ts"] # files that wire the app: what they use counts for nothing

[layout]
max-lines = 2000                      # twice pylint's 1,000: an upper limit, no published basis
max-entries = 30                      # twice deslop-please's 15, likewise; an Odoo addons directory may hold any number
roots = ["src"]                       # where layout, complexity, duplication and opengrep look (Odoo's complexity: the whole app); opengrep also reads the test folders beside it (`tests`, `test`, `e2e`, `__tests__`; Flutter's `integration_test`)
exclude = ["src/legacy/**"]           # left out of layout, complexity, duplication and opengrep
extensions = [".ts", ".tsx"]          # the files layout reads; default: the stack's

[complexity]                          # the limits for every stack (these are the defaults)
max-complexity = 15                   # the most NIST SP 500-235 reports used successfully
max-params = 10                       # twice pylint's 5: an upper limit, no published basis
max-statements = 100                  # twice pylint's 50, likewise; Laravel: PHPMD's 200 lines, fixed

[duplication]
min-tokens = 100                      # twice jscpd's 50: an upper limit, no published basis
exclude = ["src/legacy/**"]           # added to tests, generated files and [layout] exclude

[opengrep]
skip-rules = ["barrel-file"]          # rule ids this app does not run

[odoo]
addons = ["custom-addons"]            # where the addons are; default: anywhere under the app

[laravel]
php-version = "8.3"                   # for the generated workflow
php-extensions = ["gd"]               # added to the composer.json `ext-*` ones
phpstan-level = 5                     # the lowest that checks argument types; raise it as the baseline empties
phpstan-paths = ["app"]
strict-types = true                   # every file under app/ declares strict_types
[laravel.layers]                      # namespace = namespaces it must not use (replaces the defaults)
"App\\Domain" = ["App\\Http"]
[laravel.seams]                       # a class or facade used only where it is wrapped
"Illuminate\\Support\\Facades\\Storage" = ["app/Services/Storage/"]

[react]                               # [vue], [nextjs] and [node] take the same keys
src = "src"                           # where the code is; "." for an app without a src/ folder
tsconfig = "tsconfig.app.json"        # the project depcruise and deslop read; default: the one with the source
node-version = "22"                   # for the generated workflow
lint = ["src"]                        # what the app's linter lints (default: `src` above); add a test folder outside it once the linter's config covers that folder
typecheck = ["tsc", "--noEmit", "--pretty", "false"]   # vue: vue-tsc
features = "src/features"             # or patterns: ["src/modules/admin/*", "src/modules/*"]; a part's name is its path below the folders they share (`admin/users`)
shared = ["src/components", "src/lib", "src/hooks", "src/stores", "src/constants", "src/types", "src/utils"]   # node: none; setup maps it from the code
layers = [["src/routes"], ["src/services", "src/jobs"], ["src/db"]]   # top to bottom, each imports only those below; none by default; `*` is one directory name; none nested in another
not-orphans = ["/views/"]             # modules nothing imports by design, added to the stack's (vue: pages, layouts; nextjs: src/app; node: none, setup maps its entry files)
feature-entries = ["index.ts"]        # a feature's files others may import (nextjs: index, server/index, shared)
composition-roots = ["src/lib/db.ts"] # shared files that may import features (deslop exempts them too)
[react.feature-imports]
setup = ["users", "teams"]            # features one feature may import
[react.seams]
bullmq = ["src/lib/queue/"]           # a package imported only where it is wrapped

[nextjs]
env-modules = ["**/env.ts", "**/*-env.ts", "**/env/**"]   # the only files that read process.env

[flutter]
flutter-version = "3.47.0"            # for the generated workflow; default: stable
features = "lib/features"             # each folder in it is a feature
below = ["lib/core", "lib/shared"]    # what no feature owns; it imports no feature
wiring = ["lib/app"]                  # routes and injection, above the features
layers = [["ui"], ["cubit", "bloc"], ["data"]]   # a feature's layers, top to bottom; the second holds state
[flutter.feature-imports]
dashboard = ["orders"]
[flutter.seams]                       # a package imported only where it is wrapped
"package:dio/" = ["lib/core/network/", "/data/"]
```

The repository root's `.sloproof/config.toml` also takes `[checks] skip` and the sections below: shared
rules left out, docs kept, security levels and paths, extra test paths, and the limits on a change:

```toml
[rules]
leave-out = ["Delivery"]              # it deploys no service: a section's heading or a rule's bold title

[docs]
keep = ["docs/partner-api.md"]        # the partner's integrators read it

[security]
severity = ["HIGH", "CRITICAL"]       # vulnerabilities and misconfig at these levels (default)
exclude = ["docs/samples/**"]         # paths Trivy does not read

[tamper]
tests = ["**/*.cy.ts", "qa/**"]       # test files for tamper, suites, test-code and test-growth, added to tests/, test_*.py, *Test.php, *.test.*, *.spec.*, *_test.dart, e2e/

[handover]
merge = "squash"                      # how pull requests merge: squash (only the title lands, so only it is read), merge or rebase (each commit is read)
max-lines = 800                       # lines a change may add; unset (the default), size is not checked
exclude = ["db/migrations/**"]        # added to lockfiles, baselines, generated code, linguist-generated files and the sloproof*.yml workflows
types = ["feat", "fix", "docs"]       # header types; default: feat fix refactor perf docs test build ci chore style revert
max-subject = 100                     # characters in a commit subject or pull request title
description-words = 1                 # words a pull request description has of its own (default: 1, not empty)
max-description-words = 200           # words a description may have of its own; unset (the default), length is not checked

[comments]
exclude = ["**/fixtures/**"]          # paths whose added comments are not read
```

An app adds rules of its own to the stack's Opengrep rules in `.sloproof/opengrep.yml`.
`tamper`, `comments`, `handover`, `doc-growth`, `test-growth` and, on a branch, `vulnerabilities` compare the
change with `SLOPROOF_BASE`, else the pull request's base, else `main`, so their workflow
needs `fetch-depth: 0`. `handover` reads the title and description from the GitHub Actions
event, so the platform workflow reruns when they are edited.

**Change-scoped checks** (`tamper`, `comments`, `handover`) read only the change, so
a finding accepted into their baseline holds only for the change that commits it: later changes
ignore it, and the next local run outside that change removes it. `--update` accepts them only when
named with `--only`.

Keys that turn a check or a rule off, leave code out of one or loosen it (`[checks] skip`,
`[rules] leave-out`, `[ci] workflows`, `[deslop] rules`, `[opengrep] skip-rules`, every `exclude`, `[docs] keep`, `not-orphans`,
`composition-roots`, `feature-entries`, `feature-imports`, `seams`, an entry taken from `[layout]
roots` or `extensions`, `[odoo] addons` or a stack's `lint`, `[laravel] phpstan-level`,
`phpstan-paths` and `strict-types`, a raised limit or a lowered `description-words`, `[security]
severity`, `[handover] types` and `merge`, a tool config in `.sloproof/`) are the user's call (the shared rules, *Working*), in the file or with `--set`
alike; `tamper` reports a change that loosens them in the file (`config-loosened`). `shared` and `feature-entries` replace the stack's list; `not-orphans` and `[tamper]
tests` add to it.

Environment variables: `SLOPROOF_CACHE` moves the tool cache (default
`$XDG_CACHE_HOME/sloproof`, else `~/.cache/sloproof`); `SLOPROOF_NO_UV=1`
installs the Python tools into a virtual environment even when uv is there;
`SLOPROOF_BASE` names the branch a change is compared with.

A tool's config file in `.sloproof/` (`ruff.toml`, `pint.json`, `phpstan.neon`, `dependency-cruiser.cjs`)
replaces the stack's (Pint also honours the app's own `pint.json`);
prefer the baseline, because a replaced config stops following the standard.
