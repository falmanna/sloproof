---
name: sloproof-setup
description: Adopts or updates sloproof, the engineering standards, in a repository as a wizard - detects its apps, asks the user's decisions, writes the configs, AGENTS.md sections and workflows, records the debt no check sees, and asks before accepting today's findings as the baseline. Use when asked to set up, install, adopt, update or resurvey sloproof or the engineering standards, or when a repository has no .sloproof/ directory.
argument-hint: "[update|survey]"
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/../sloproof/scripts/run *), Bash(python ${CLAUDE_SKILL_DIR}/../sloproof/scripts/run *), Bash(py ${CLAUDE_SKILL_DIR}/../sloproof/scripts/run *)
metadata:
  version: "0.32.0"
---

# Set up the standards in a repository

Setup is a wizard fitting the installed sloproof skills (`npx skills add falmanna/sloproof
--skill '*'`) to the repository. `sp` and what each stack needs are in
[`../sloproof/SKILL.md`](../sloproof/SKILL.md); every setting is in
[`../sloproof/references/config.md`](../sloproof/references/config.md). It changes
only the files named here and the apps' toolchains, and commits nothing.

**Asking:** never ask what the files answer: detect it, show it, take corrections. Ask only the
decisions that apply, each once, recommended option first with a line on what each changes,
with the agent's question tool where it has one. Step 2 records each answer, so no later run
asks it again.

To **update** after the user pulled a new version: remove any `sloproof-*` skill it no longer ships
(its folder and its `skills-lock.json` entry) and any config key that
[`../sloproof/references/config.md`](../sloproof/references/config.md) no longer lists, run
`sp sync`, `sp check` on every app and `sp check .`. Then:

- Each `debt-outdated` finding is a rule that changed since the survey. Judge all the code it
  names by it, as step 5 does, unchanged code included: add the entries it calls for, and correct
  or remove those the old rule wrote and the new one does not. Then set `rules` to the last
  finding's number.
- With no debt file, nothing has judged the old code: propose the survey (step 5) on all of it.
- Ask only what is new: a new app (steps 1–2), a tool or a setting a new check or rule needs (mapped
  as step 1 maps it, such as the test suites), a new shared rule that may not fit, and the baseline
  for new findings (step 6).

Report what changed, and the debt the new rules added.

To **survey** again: rerun step 5, and step 1's seams and coverage, on what changed since the
debt file's `commit` (`git diff --stat`) and on entries with no `path`, then update `surveyed`
and `commit`, never `rules`: only an update judges all the code by a changed rule. With no debt
file, survey all of it. Report what was paid and what is new.

## 1. Detect, then confirm

List the apps: each directory built and deployed on its own, the root included when it is one.
For each, `sp init <app>` writes `<app>/.sloproof/config.toml` from its files (its stacks and
source root). Read it against the code and add what differs from the defaults: its structure
(`src`, `features`, `shared`, `layers`, mapped from the code, not its docs; for Node also its
entry files, from `package.json`'s `main`, `bin` and scripts, as `not-orphans`), its feature
exceptions, the other apps and shared code it depends on (`[ci] watch`, or a suite's `watch`
when only that suite does), and the Node, PHP or
Flutter version CI should use. Where apps sit below other folders, list the files directly in
those folders that the apps' installs and tools read (a workspace's manifest and lockfile, a base
`tsconfig` or linter config) and, when they differ from the default, set `[ci] shared` in the
root config, or in an app's when only it differs: `[]` when each app owns its own. A server beside a front end in one package adds the `node` stack,
with its own `src` and `[node.layout] roots`. An app on a stack the standard does not have gets
no config.

Then map what the structure leaves open, in every app but Odoo's (`odoo-addons` holds each addon
to its `depends`):

- **Seams:** the packages that reach an outside system (a database, a queue, storage, mail,
  payments, an HTTP API, an SDK), from the app's manifest, and the files that import each. Where
  one module holds every import, it is the wrapper: add it to `seams`. Where they are spread, ask
  (step 2).
- **Coverage:** the source directories no structure rule covers: those outside every feature,
  `shared` directory and layer (React, Vue, Next.js, Node), every namespace in `layers`, its
  defaults included (Laravel), or `features`, `below` and `wiring` (Flutter). Map each the code
  shows a place for; ask about the rest (step 2).
- **Test suites:** every suite of tests in the repository, as `[[tests]]` in the config of the app
  it tests (`sp init` declares those the manifests show): its command, the files it owns, the
  compose services it needs, how its runner picks a part's tests, by the folder or tag the tests
  carry, the tests that import some files (`related`, Vitest and Jest), and for Playwright the
  `browsers` its config's projects use. For an E2E suite whose tests are tagged by flow, map in
  `covers` the files each flow relies on that no feature folder of its name holds (a backend in
  layers, shared code), and in its `watch` the folders every flow does. Odoo's run in its server
  (`--test-tags`); a suite outside the apps, such as a separate E2E folder, names them in `apps`.
  Run each with `sp test`; ask about one that does not run (step 2).

Note what the repository has: `AGENTS.md` and `CLAUDE.md` files with instructions of their own,
its CI (GitHub workflows, or elsewhere), its pull request template, how it
merges (`(#123)` subjects are squashes), and each app's missing tools
([`../sloproof/SKILL.md`](../sloproof/SKILL.md), *What it needs*).

Confirm it in one summary that names each setting that leaves code out of a check.

## 2. Ask the decisions

Read the shared and stack rules (`../sloproof/assets/stacks/`) against the repository, then ask:

| Decision | When | Options, recommended first | Recorded in |
|---|---|---|---|
| Missing tool | an app lacks one | **add it as a dev dependency** · skip its check | the app; `[checks] skip` |
| Rule that does not fit | it is about what the repository lacks (Delivery with nothing deployed) | **leave it out**, saying why · keep it | `[rules] leave-out`, the root's for shared rules, an app's for its stack's |
| `AGENTS.md` with its own instructions | `sync` writes into one | **keep them beside the shared section**; the docs cleanup cuts repeats · fold them in now | the file |
| `CLAUDE.md` with instructions | one holds more than imports | **move them to the `AGENTS.md` beside it now** · leave them for the docs cleanup | the files |
| CI | the repository has GitHub workflows, or CI elsewhere | **a generated workflow per app, and one for the tests**, kept current by `sync`; the hand-written workflows they replace are deleted · steps in the existing workflows (step 3) · none | `[ci] workflows = false` for the last two, the root's or an app's |
| Pull request template | the repository has one | **keep it**, fitted to `handover.md` · use the standard's | the template |
| Merge method | the history does not show it | **squash** · merge · rebase | `[handover] merge` |
| Seam | a package's imports are spread (step 1) | **name its wrapper**, the module most go through; the rest become findings (step 6) · leave it unwrapped | `[<stack>.seams]` |
| Test suite | one does not run with `sp test` (step 1) | **fix it**: declare the service it lacks, fake the outside system it calls · record it as debt | the app's `[[tests]]`; else a `test` entry (step 5) |
| Uncovered code | a source directory the code shows no place for (step 1) | **map it** into a layer, a feature or shared code · record it as debt | the app's config; else a `structure` entry (step 5) |

Leave out only what does not apply; what applies but fails today goes in the baseline (step 6).

## 3. Write what was decided

Add the agreed dev dependencies, then run `sp sync`, with `--move-claude-md` when the user chose
to move `CLAUDE.md` now. It writes the shared `AGENTS.md` sections, a `CLAUDE.md` importing each
where there is none, and the workflows unless `[ci] workflows` is off. To fold an `AGENTS.md`
in, cut from its own text what the shared section or a check already says. Delete the
hand-written workflows and test steps the generated ones replace, never one that runs tests at
another time than before a merge (a release, a schedule). `tamper` reports each
(`ci-tests-removed`), and each setting confirmed in steps 1 and 2 that leaves code out
(`config-loosened`). The user's answers are their yes, so once `tamper` reports
only those, accept them with `sp check . --only tamper --update`.

Add steps only to the workflows the user names, skipped on a draft, with `ready_for_review` among
their `pull_request` types: after the app's toolchain, `python3 <skill>/scripts/run check <app>`,
with no `paths` filter (required checks must report); in one, `check . --stack platform`. A first
step running `changed <app>` sets the output `run` to skip an app the change misses. A step runs
`test <app> --changed` for each app that declares suites. The checkout needs `fetch-depth: 0`, and
the platform job `edited` among its types.

With no pull request template, or when the user chose the standard's, copy
[`../sloproof/assets/pull_request_template.md`](../sloproof/assets/pull_request_template.md)
to `.github/pull_request_template.md`. Give a dependency bot a Conventional Commits prefix.

## 4. See what the checks find

Install each stack's needs and each app's toolchain, and run the checks on each app and the
repository. A check that cannot run is fixed now, never skipped, unless the user left it out.

## 5. Survey what the checks cannot see

Write the gaps to `.sloproof/debt.toml` at the root, unfixed: each is a change the user
schedules. Kept tests are not debt.

```toml
# Debt the checks cannot see, as the survey judged it on `surveyed`. It goes stale as the code
# changes: rerun /sloproof-setup survey. A change that pays an entry removes it.
surveyed = 2026-01-31
commit = "<the base branch's commit it judged>"
rules = 3                           # the last upgrade it judged by: the highest `id` in the skill's assets/upgrades.toml

[[debt]]
kind = "test"                       # test, e2e, delivery, review, skills, docs or structure
path = "api/tests/test_totals.py"   # from the root
verdict = "replace"                 # a test's: fix, replace or delete; or add, for the code at `path`
what = "mocks the tax service it tests"
```

- **Tests:** per app, whether its suites pass (the `suites` check sees that every test file is in
  one), and the important flows with no E2E test, each an `e2e` entry for the user to choose
  which get one. Sort the tests by suite or file: **keep** what proves a case that no other test
  does, at the lowest level that shows it fail; **fix** the broken or skipped, and a suite that
  reaches a real outside system or needs a secret (a fake in the compose file takes its place), or
  whose fake answers as the real system never would; **replace** a test at the wrong level: E2E
  tests that walk the inputs of a decision, by a small test of that decision, or a test that mocks
  how a flow is wired, by an E2E test of the flow; **delete** what restates the code or its
  calculation, asserts what it was told, tests code that only passes data along, or proves a case
  another test does; **add** a small test for code that decides about money, permissions or
  migrated data and has none.
- **Structure:** per app, what the structure checks cannot read: lists a lower module keeps of
  the modules built on it (in its tests, tools or config), code other modules share that lives in
  a product module instead of a generic one, and each source directory the user chose not to map
  (step 2), its `what` naming the rules it escapes; each a `structure` entry.
- **Delivery:** stage and prod defined in the repository, one `Dockerfile` per app used
  everywhere, an `.env.example`, a compose file running every app with the cloud's services
  and versions, and no tests run in an image build or a deploy, only in the generated tests
  workflow ([`../sloproof/references/checks.md`](../sloproof/references/checks.md), *In GitHub*).
- **Review:** `main` takes changes only through pull requests a person approves, with the
  sloproof checks required (a ruleset the user sets in GitHub).
- **Skills:** a skill from its maintainers for each app's stack and libraries (`npx skills add`);
  removing those that cover nothing the repository uses.
- **Docs:** the plans, status, history and restated code in `AGENTS.md` and `README.md` files;
  ask which of the `docs` check's stray docs another party reads (`[docs] keep`).

## 6. Baselines: the user decides

Report the findings per app and check, and the few that matter most (cycles,
cross-feature imports, layers importing upward). Report `secrets` and `vulnerabilities` first
and apart: a committed secret must be rotated regardless. Then ask whether to accept them into
the baselines. Only with a yes:

```bash
sp check <app> --update      # for each app
sp check . --update          # the repository (and the root app, when the root is one)
```

Doc findings can be baselined: the docs cleanup (step 7) pays them.

## 7. Hand over

List what was written, uncommitted, for the user to commit on its own branch; each
decision and its answer; the debt file's entries per kind; and per app the top of
`sp hotspots <app>`, where paying debt pays back first. Mention that the configs' toolchain
versions must match the apps', added steps are the repository's to keep current, and
`skills-lock.json` pins the skills' version.

Then propose two cleanups, each on its own branch:

1. **Docs**, first: the `stray-doc`, `repeated-text` and `claude-md-content` findings sorted as
   the fixing guide says, and the lines debt entries of kind `docs` name, cut (a `README.md`
   line for whoever changes the code moves to an `AGENTS.md`). It only moves, merges and deletes.
2. **Tests**, per app, from the `test` and `e2e` entries: the E2E tests of the flows the user
   chose and the small tests, then deleting the tests they replace, so no case goes unproven; the
   user accepts each deletion's `tamper` finding in its pull request.

Each pull request removes the debt entries it pays.
