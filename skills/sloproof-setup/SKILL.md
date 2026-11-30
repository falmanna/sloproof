---
name: sloproof-setup
description: Adopts or updates sloproof, the engineering standards, in a repository as a wizard - detects its apps and what it already has, asks each decision that is the user's with a recommended answer, writes the configs, AGENTS.md sections and workflows, surveys tests and delivery, and asks before accepting today's findings as the baseline. Use when asked to set up, install, adopt or update sloproof or the engineering standards, or when a repository has no .sloproof/ directory.
argument-hint: "[update]"
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/../sloproof/scripts/run *), Bash(python ${CLAUDE_SKILL_DIR}/../sloproof/scripts/run *), Bash(py ${CLAUDE_SKILL_DIR}/../sloproof/scripts/run *)
metadata:
  version: "0.10.0"
---

# Set up the standards in a repository

The sloproof skills are installed in the repository (`npx skills add falmanna/sloproof
--skill '*'`). Setup is a wizard that fits them to it. `sp` and what each stack needs are in
[`../sloproof/SKILL.md`](../sloproof/SKILL.md); every setting is in
[`../sloproof/references/config.md`](../sloproof/references/config.md). It changes
only the files named here and the apps' toolchains, and commits nothing.

**Asking:** never ask what the files answer: detect it, show it, take corrections. Ask only the
decisions that apply, each once, recommended option first with a line on what each changes;
use the agent's question tool where it has one, else ask in the chat and wait. An answer lives
where step 2 records it, so no later run asks it again.

To **update** after the user pulled a new version: remove any `sloproof-*` skill it no longer ships
(its folder and its `skills-lock.json` entry), run `sp sync`, `sp check` on every app and
`sp check .`. Ask only what is new: a new app (steps 1–2), a tool a new check needs, a new shared
rule that may not fit, and the baseline for new findings (step 6). Report what changed.

## 1. Detect, then confirm

List the apps: each directory built and deployed on its own, the root included when it is one.
For each, `sp init <app>` writes `<app>/.sloproof/config.toml` from its files (its stacks, two
for a Laravel backend with its Vue front end, and its source root). Read it against the code and
add where the app differs from the defaults: its structure (`src`, `features`, `shared`, the
Flutter layers, mapped from the code, not its docs), its feature exceptions, and the Node, PHP
or Flutter version CI should use (from its workflow or Dockerfile). An app on a stack the
standard does not have gets no config.

Note what the repository has: `AGENTS.md` and `CLAUDE.md` files with instructions of their own,
its CI (GitHub workflows that lint each app, or CI elsewhere), its pull request template, how it
merges (`(#123)` subjects are squashes), and each app's missing tools: Larastan (`phpstan`,
`deslop`) for Laravel, `vue-tsc` or `tsc` (`typecheck`) and ESLint for the web stacks.

Show it all in one summary and ask only whether it is right.

## 2. Ask the decisions

Read the shared rules (`../sloproof/assets/stacks/rules.md`) and each stack's
(`../sloproof/assets/stacks/<stack>/rules.md`) against the repository, then ask:

| Decision | When | Options, recommended first | Recorded in |
|---|---|---|---|
| Missing tool | an app lacks one | **add it as a dev dependency** · skip its check | the app; `[checks] skip` |
| Rule that does not fit | it is about something the repository lacks (Delivery with no service deployed, translations in a one-language app) | **leave it out**, saying why · keep it | `[rules] leave-out`, the root's for shared rules, an app's for its stack's |
| `AGENTS.md` with its own instructions | `sync` writes into one | **keep them beside the shared section**; the docs cleanup cuts repeats · fold them in now | the file |
| `CLAUDE.md` with instructions | one holds more than imports | **move them to the `AGENTS.md` beside it now**: one file to read, a plain move to review · leave them for the docs cleanup | the files |
| CI | the repository has GitHub workflows, or CI elsewhere | **a generated workflow per app**, kept current by `sync` · steps in the existing workflows (step 3) · none | `[ci] workflows = false` for the last two, the root's or an app's |
| Pull request template | the repository has one | **keep it**, adding what `handover` reads · use the standard's | the template |
| Merge method | the history does not show it | **squash** · merge · rebase | `[handover] merge` |

Leave out only what does not apply; what applies but fails today goes in the baseline (step 6).

## 3. Write what was decided

Add the agreed dev dependencies, then run `sp sync`, with `--move-claude-md` when the user chose
to move `CLAUDE.md` now. It writes the shared `AGENTS.md` sections (creating missing files), a
`CLAUDE.md` importing each where there is none, and the `sloproof*.yml` workflows unless
`[ci] workflows` is off. `--move-claude-md` first moves each `CLAUDE.md`'s instructions into its
`AGENTS.md`, ahead of the shared sections, keeping its imports. To fold an `AGENTS.md` in, cut
from its own text what the shared section or a check already says.

For steps in existing workflows, add them only to the workflows the user names: after the app's
toolchain, `python3 <skill>/scripts/run check <app>`, on every pull request (a `paths`
filter keeps a required check from reporting); in one, `check . --stack platform`. A first step
running `changed <app>` sets the output `run` to skip an app the change misses. The checkout
needs `fetch-depth: 0`, and the platform job `edited` among its `pull_request` types.

With no pull request template, or when the user chose the standard's, copy
[`../sloproof/assets/pull_request_template.md`](../sloproof/assets/pull_request_template.md)
to `.github/pull_request_template.md`. Give a dependency bot (Dependabot, Renovate) a Conventional
Commits prefix.

## 4. See what the checks find

Install what each stack needs and each app's toolchain, and run the checks for each app and the
repository. A check that cannot run is fixed now, never skipped, unless the user left it out.

## 5. Survey what the checks cannot see

List the gaps against the Tests and Delivery sections it keeps, without fixing them: each is a
change the user schedules.

- **Tests:** per app, its suites, whether CI runs them and whether they pass; the important flows
  with no E2E test; the broken or skipped tests worth fixing, and those to propose for deletion
  (they mock what they test, or assert what they were told). Propose; do not delete.
- **Delivery:** stage and prod defined in the repository, one `Dockerfile` per app used
  everywhere, an `.env.example`, and a compose file running every app with the cloud's services
  and versions.
- **Review:** `main` takes changes only through pull requests a person approves, with the
  sloproof checks required (branch protection or a ruleset, set by the user in GitHub).
- **Skills:** a skill from its maintainers for each app's stack and libraries (`npx skills add`);
  removing those that cover nothing the repository uses.
- **Docs:** the `docs` check's list of docs outside their homes, a line each on what it holds;
  ask which ones another party reads (kept under `[docs] keep`).

## 6. Baselines: the user decides

Report per app and check how many findings there are, and the few that matter most (cycles,
cross-feature imports, addon dependencies). Report `secrets` and `vulnerabilities` first and
apart: a secret in the repository must be rotated whatever is decided, and most advisories are
fixed by a version bump. Then ask whether to accept them as the starting debt (the shared rules,
*Working*). Only with a yes:

```bash
es check <app> --update      # for each app
es check . --update          # the repository (and the root app, when the root is one)
```

Repeated text and stray docs are fine to baseline: rewriting a team's docs is its own change.

## 7. Hand over

List what was written (configs, baselines, `AGENTS.md` sections, workflows or added steps),
uncommitted for the user to read and commit on a branch of its own; each decision and its
answer; the survey's gaps; and per app the top of `sp hotspots <app>`, where paying the baseline
down pays back first. Mention that the workflows need the configs' toolchain versions to match
the apps', that added steps are the repository's to keep current, and that `skills-lock.json`
pins the skills' version.

Then propose the docs cleanup as the first change after setup, on its own branch: every
`stray-doc`, `repeated-text` and `claude-md-content` finding sorted as the fixing guide says, so
each fact ends in its one home, said once, in the fewest words that still cover it. The cleanup
only moves, merges and deletes; the user reviews it like any change.
