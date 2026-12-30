# AGENTS.md — sloproof

Rules for working on this repository. Read [`README.md`](README.md), how others use it,
first.

## What lives where

[`skills/`](skills/) is the product: its five skills are copied, side by side, into every
repository that installs them; nothing else is.

| Path | What it is |
|---|---|
| `skills/sloproof-setup/`, `sloproof-final-pass/`, `sloproof-tests/`, `sloproof-pr-review/` | the slash commands, each doing only what its name says; they run the CLI from `sloproof/` beside them (`context.SKILLS` lists them) |
| `skills/sloproof/SKILL.md`, `references/` | the skill, not a command, that runs and fixes the checks: the commands, the CLI and what it needs (`SKILL.md`), what each check finds, fixing a finding, config, reviewing a change against every rule (`review.md`), commits and pull requests (`handover.md`) |
| `skills/sloproof/scripts/run` | the CLI entry point, runnable with plain `python3` |
| `skills/sloproof/scripts/sloproof/` | the CLI: `cli.py`, the ratchet (`baseline.py`), the report, the toolchain, `sync` (`agents.py`, `prose.py`, `workflows.py`), `hotspots.py`, `changes.py` (the change's base and files), `parts.py` (where an app's code and its parts sit), `pages.py` (the scripts HTML pages load) and `suites.py` (`sp test`) |
| `skills/sloproof/scripts/sloproof/checks/` | one module per own check or wrapped tool (`security.py` for Trivy, `complexity.py`, `duplication.py`, `opengrep.py`), `tools.py` for the single-linter ones, `__init__.py` for which stack runs which and which checks read only the change |
| `skills/sloproof/scripts/sloproof/deslop/` | the `deslop` check: the model every stack is read into (`model.py`), the rules over it (`graph.py`, `rules.py`, `report.py`), and one extractor per language (`odoo.py`; `extractors/` for TypeScript, PHP and Dart, run with the app's own toolchain; the Dart package also holds the `complexity` check's program) |
| `skills/sloproof/assets/tools.toml` | the pinned linter versions, and each binary's sha256 per platform |
| `skills/sloproof/assets/upgrades.toml` | the rule changes a repository's old code has to be judged by, which `/sloproof-setup update` follows |
| `skills/sloproof/assets/opengrep/` | the Opengrep rules per stack; their annotated cases are in `tests/opengrep/` |
| `skills/sloproof/assets/complexity/` | the complexity check's ESLint config and PHPMD ruleset |
| `skills/sloproof/assets/pull_request_template.md` | the template setup copies into a repository that has none |
| `skills/sloproof/assets/stacks/` | each stack's linter configs and `rules.md` (its section of every app's `AGENTS.md`); `rules.md` at the top is the root `AGENTS.md` section |
| `action.yml` | the action for repositories that do not carry the skill |
| `docs/` | the README's diagrams, as SVG |
| `pyproject.toml` | packages the CLI for `uvx` |
| `tests/` | `python3 -m unittest discover -s tests` with `PYTHONPATH=skills/sloproof/scripts` |

## Rules

- **Nothing about a particular repository.** An app is any directory; its stacks come from its
  config or its files; every convention a check relies on is a default with a config key, and a
  run can override any of them (`--set`). Never name a repository, an app or its folders in the
  skill.
- **Every stack or none.** What sloproof supports works equally on every stack, each through its own
  tools; what only some stacks would get, such as caching their packages in CI, is left to each
  repository.
- **The same command locally and in CI.** A workflow sets up the app's toolchain and calls
  `sloproof check`; it never runs a check of its own. What fails in CI fails on a
  laptop.
- **Standard library only** in `scripts/`, so the skill runs with plain `python3` wherever it is
  copied. Linters are pinned in `assets/tools.toml` and fetched by `toolchain.py`, or come from the
  app (`eslint`, `oxlint`, `biome`, `tsc`, `dart`).
- **A check returns `Diagnostic`s** with paths relative to the app; the ratchet, the report
  and the annotations are shared. A check that cannot run raises `ToolError`, which fails
  the run: a missing tool never passes silently.
- **Checks run side by side,** so a check writes nothing in the app, and what it installs or keeps
  for another check goes through `toolchain.one_at_a_time`.
- **deslop's rules read only the model.** A stack gets an extractor that writes `model.py`'s
  JSON from its language's own analyzer; the rules never learn a language, so they mean the same
  everywhere. Check a change to the rules against deslop-please, which they port.
- **A wrapped linter gets a pure `parse_*` function** tested on recorded output in
  `tests/test_parsers.py` or `tests/test_quality_checks.py`. When a tool's output changes,
  record it there.
- **Every Opengrep rule enforces a written rule** and cites it back: the rule's line in a
  `rules.md` names `opengrep`, the fixing guide has its row, and `tests/opengrep/` has a case that
  fires and one that does not, or `test_path_rules` for a rule whose paths its test mode cannot
  see (`SLOPROOF_TOOL_TESTS=1` runs them).
- **Every tool version is pinned**, in `assets/tools.toml`, and every action in `workflows.py`,
  `action.yml` and `.github/workflows/` by commit. Bump them in a PR of their own: a new linter version can add findings
  to every app's baseline.
- **Rule names are stable.** Baselines are keyed by them; renaming one turns every
  baselined finding into a new one.
- **A changed rule reaches old code.** A change that makes code the survey found right into debt no
  check sees adds an entry to `assets/upgrades.toml`; what a check sees reaches it through the
  baselines.
- **Checks are static.** `check` never runs an app's tests; `sp test` runs the suites an app
  declares, with the app's own commands, and decides only which tests run.
- **Baselines live in the app**, never here.
- **Stack defaults follow the code we have.** A rule that would put most of an app in its
  baseline needs a reason in the PR; a rule that conflicts with a framework's idiom does
  not ship (see `UP031` in `stacks/odoo/ruff.toml`).
- **This repository follows what it sets.** CI runs its own `platform` check, and holds its
  Python to the limits it sets every stack (ruff's complexity rules, `layout`, `duplication`, and
  `deslop` without `field-leak`); keep them at zero findings.

## The shared AGENTS.md sections

`stacks/rules.md` and `stacks/<stack>/rules.md` land in every repository's `AGENTS.md` files,
so each line costs every agent's context there. Keep them to rules that hold
for every app of the stack, one line each naming the check that enforces it, if
any, and none another part already says. A rule only one app needs belongs in its
own `AGENTS.md`.

## Adding a check

1. The check function in `checks/` (or a `parse_*` plus runner in `tools.py`).
2. Its line in `checks/__init__.py`.
3. A test with a small app in a temp dir, or recorded tool output.
4. Its row in `references/checks.md`, its config keys in `references/config.md`, a
   `references/fixing.md` row for each rule id it emits, and a case in `tests/test_tools.py` when
   it runs a tool.

## Adding a stack

The checks, its toolchain steps in `workflows.py`, its default `layout` patterns, its
`stacks/` configs and `rules.md`, its rows in `sloproof-setup`, `SKILL.md` (*What it
needs*) and `references/config.md`, its rule ids in `references/fixing.md`, and its rows in `references/checks.md`. Try it on a copy of a real app, never the
app's own repository, and put what it found in the PR description.

## Commits

Conventional Commits, scope by stack (`feat(odoo): …`, `fix(react): …`, `feat(core): …`).
`feat`/`fix`/`refactor` end with a `Why:` trailer.

## Releasing

Repositories follow `main` (`npx skills update`), so keep it releasable. Actions → Release
(`release.yml`) bumps `version` in `pyproject.toml` and every `SKILL.md`, commits it to `main`
and publishes `v<version>`.

<!-- sloproof:begin rules -->
## Engineering standards

Kept current by `sloproof sync`: change it in `falmanna/sloproof`, never
here. Each app's `AGENTS.md` adds its stack's rules and its own; none relaxes a rule here. These rules
hold every step of a change to [No AI Slop](https://www.slopmanifesto.com/):
what you hand someone must cost them less to take in than it cost you to make.

### Working

- **Own what you hand over:** only what you have read, run and can answer for line by line,
  however it was written. A reader's time costs more than an agent's.
- **Understand before building:** the outcome and who it is for, the code and its history, how
  the codebase already solves it, and for a bug its cause. Unless the
  change is plain, agree the plan with the user first (the approach, each decision with the
  alternative it rules out, the pull requests, the verification); stop and say when it proves
  wrong.
- **The code is the source of truth.** Read it before answering or planning; where a doc
  disagrees, fix the doc in the same change.
- **Fix the cause, not the symptom:** find why it fails before changing code. A workaround stays
  only where the cause is out of reach, and its comment says why.
- **Follow the repository's skills:** before changing code, load each skill that covers it (its
  stack, a library, a workflow) and work to it; the final pass and the review hold the change to
  them. Where one disagrees with an `AGENTS.md`, the `AGENTS.md` wins; a skill the repository
  wrote is fixed in the same change.
- **Write plainly,** in answers, commits, pull requests, comments and docs: the answer first,
  each point once, in the reader's terms; no filler, praise, hedging or recap. Say what you did
  not do or verify. Short does not mean compressed: write whole sentences that keep their
  articles and "that", in common words, with verbs used as verbs; never stack nouns or give a
  thing an action only a person takes.
- **Decide and report.** Make reversible choices yourself and say which you made. Ask first for
  what is hard to undo or beyond the task: deleting data or someone else's work, a deploy or live
  infrastructure, loosening a check or excluding code from it, accepting findings into a
  baseline, a redesign.
- **Commit, push and post only when asked:** a commit, a push, a pull request, a review or a
  comment is a step the user calls for. A command does what its name says, and nothing more.
- **One task, one branch, one pull request,** small enough to review in one sitting; a larger
  change lands as a series that each works. Never push to `main`.
- **Run it before handing it over:** before a commit or pull request, run the change on the local
  stack and the checks (`skills/sloproof/SKILL.md`).
- **A mistake seen twice becomes a check or a rule,** in the app's `AGENTS.md`, or proposed in
  `falmanna/sloproof` when every app can make it.
- **Leave nothing behind:** stop what you started; delete scratch files and build output.

### Changes and review

- **Commits and pull requests are written for their reader:** Conventional Commits headers
  naming the change (`fix(app): round totals half up`, never `fix: updates`), and a short
  description of what changes and why, the decisions and what to test, without code, as
  `skills/sloproof/references/handover.md` sets out. (`handover`)
- **Say what an agent wrote** in what you send a person (a pull request, a review, an issue, a
  message), having checked the parts that matter yourself.
- **A person reviews every pull request,** after the checks and the tests, as
  `skills/sloproof-pr-review/SKILL.md` sets out; it stays a draft until it is ready for review.
  Whoever answers a review checks each point against the code before acting on it.

### Structure

- **Layers:** dependencies point one way, the way the code's layers already do, with no cycles
  or tangles between modules. (`deslop`, and each stack's layer check)
- **Isolation:** each module owns one concern behind one narrow interface: a class's fields
  worked on by its own code, directories that hide more than they show, each library wrapped
  only by its one seam. (`deslop`, `layout`, and each stack's layer check)
- **Pure core:** side effects (the database, files, the network, the clock, globals) stay at the
  edges; the logic that decides takes values and returns values, so it runs without them.
- **Declarative shape:** configuration, schemas and workflows are data the framework reads; the
  logic is small functions, within the limits on branches, parameters and statements.
  (`complexity`)

### Construction

- **Build on the stack:** use the framework's and its libraries' own tools before writing your
  own, never restating or patching them; one dependency per job, added only when the stack has
  none for it, maintained and free of known advisories, and removed once unused.
- **Consistency:** build each kind of component (a controller, a job, a screen, a store) the way
  the code already builds it; extend an abstraction before adding one.
- **Injection:** a unit is given its dependencies (arguments, a constructor, the framework's
  container); it never reaches for a global or builds them itself.
- **Composition:** wrap behaviour instead of inheriting it, except where the framework extends by
  inheritance.
- **YAGNI:** the least code that does the job; no abstraction, option or layer until a second
  use needs it; no duplication (`duplication`); delete what a change makes dead, in that change.
- **Complete refactors:** no shims, aliases, or old and new paths side by side; only an
  interface a separately deployed caller uses keeps its old shape until that caller is gone.
- **Minimal comments:** only what the code cannot say (a constraint, a reason, a workaround),
  true to a reader who never saw the change: no narration, placeholders or commented-out code.
  (`comments`)

### Data and types

- **One source of truth:** types come from the models, schemas and libraries that own them,
  generated or inferred, never restated by hand.
- **Type safety:** strict types wherever the language has them; narrow with guards, never with a
  cast, `any` or an ignore comment. (each stack's type and lint checks)
- **Boundaries:** validate input where it enters (a request, a message, a file, a response from
  another system) and trust it inside. Never swallow an error: handle it, or let it rise to the
  one place that turns it into a message and logs it once, without secrets or personal data.
- **State-driven flow:** the stages of a process react to the state it records, never call each
  other. Work that outlives a request is queued after the request's transaction commits, never
  fired and forgotten; a job carries ids and reads the current state itself.
- **Idempotency:** a job, a handler, a migration or a deploy gives the same result when it runs
  twice, at the same time or out of order. No transaction stays open across a network call, every
  call has a timeout, retries are limited, and a failure that outlasts its retries is reported.
  (`opengrep`: timeouts)
- **Bounded work:** a list that grows is paginated, and data is read in batches, never with one
  query per item.
- **Secure by default:** the server authorizes every action; secrets come from the environment,
  SQL uses bindings, HTML is rendered as text, TLS is verified, and fixed advisories are upgraded.
  (`secrets`, `vulnerabilities`, `opengrep`)

### Enforcement

- **Automate the rules:** the types, lint and structure checks run in CI, the same command as on
  a laptop (`skills/sloproof/SKILL.md`); what no check sees, the final pass and the review hold.
- **Ratchet debt:** today's findings are a baseline that only shrinks, lowered by the next local
  run once they are fixed. Fix findings, never silence them (`skills/sloproof/references/fixing.md`): no
  ignore comments (`opengrep`), no rule turned off (`tamper`), no code moved out of a check's sight.

### Tests

- **Testing is a step of its own:** `skills/sloproof-tests/SKILL.md` writes and runs the tests
  when the user calls for it; until then, the report and the pull request name the decisions,
  the fixed bugs and the flows the change needs tested.
- **E2E tests for the important flows** a developer chooses, run against the local stack and in
  CI, and updated in the same pull request as their flow; each proves that its flow works, not each
  input it takes, and creates the data and users it needs, so it passes alone and in any order.
- **Small tests only for what decides:** logic that picks an outcome (a price, a permission, a
  date, a status), data a migration rewrites, a contract another system reads, and every fixed
  bug. A small test gives that code its values, with no mocks, and lists the cases of one decision
  in one table. Code that only passes data along gets none.
- **Property tests for what holds for every input** (parts that add up to their total, a value read
  back as it was written): the test states the rule and generates the inputs from a fixed seed, and
  an input that broke it stays as a row of the decision's table.
- **One case, one test:** a case is proven once, at the lowest level that shows it fail. No small
  test repeats what an E2E test proves, and no E2E test walks the inputs a small test covers.
  (`test-growth` shows the tests a change adds)
- **A test belongs to one part** of the app (a feature, an addon), which its folder or tag names,
  and gets what other parts own through the fixtures, so a change runs only the tests of the parts
  it touches and the tests it changes.
- **A test proves the outcome:** it asserts what the user and the data end up with, or what the code
  decided, when things fail too. What it expects comes from the spec or a worked example, never from
  repeating the code's calculation, and a fake answers as the real system does. An E2E test drives
  the app only as its user does, through the screen or the public API; a small test calls the code
  that decides as the app does. Neither touches markup, internal calls or timing, nor mocks what it
  tests, so a change that keeps the behaviour leaves it as it is. (`test-code`)
- **A test exists only while CI runs it and it passes:** a broken, skipped or flaky test is
  reported, to be fixed or deleted; it is never disabled, weakened, retried or given more time to
  get green. It changes only with the behaviour it proves, and goes only when that behaviour does
  or another test proves its case. (`suites`, `tamper`, `test-code`)

### Docs

- **A fact has one home:** the code, else the config and infrastructure files, else the
  `AGENTS.md` of the directory it is about; a topic only some changes need is a skill. A
  `README.md` is for people who will not change the code. Elsewhere, link to it; never copy. (`sync`)
- **No other docs:** plans, status and history live in the pull request or issue, the debt no
  check sees in `.sloproof/debt.toml`; API references are generated. A doc another party reads
  is listed under `[docs] keep`. (`docs`)
- **Write the least that is true:** change the line that changed; current state only. An edited
  doc grows only by what the change needs (`doc-growth` shows how much); a `CLAUDE.md` holds only
  `@AGENTS.md`. (`sync`)

### Delivery

- **Infrastructure as code:** stage and prod are defined in the repository and change only
  through a reviewed pull request, never in a dashboard. Only secret values live outside it.
- **One image, every environment:** one `Dockerfile` per service, configured only by environment
  variables that `.env.example` lists, not running as root (`misconfig`); browser config is read
  at start from `/config.js`, never baked in; prod promotes the image stage runs.
- **Local first:** the compose file runs every app with the cloud's services and versions, and
  changes with the cloud in the same pull request.
- **The pipeline:** a draft runs nothing in CI; once ready for review, every push runs the checks
  and the tests of the parts the change reaches. An app lists the code it depends on outside its
  folder in `[ci] watch`, kept current (`skills/sloproof/references/checks.md`). Tests run with
  `.env.example`'s values: an outside system is a fake in the compose file, never a secret. `main`
  deploys stage; prod is a release. Migrations run as a job first and work with both the old and the
  new code.
<!-- sloproof:end rules -->
