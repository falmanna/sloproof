---
name: sloproof
description: Runs the sloproof checks (the engineering standards) on an app or the repository and fixes what they find from first principles - structure (deslop), linters, security, comments, docs, commits and pull requests, each held to a baseline. Use when asked to check, deslop or untangle code, fix a failing sloproof job or a finding, accept a finding into a baseline, commit or open a pull request, or when another sloproof skill runs the checks.
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/run *), Bash(python ${CLAUDE_SKILL_DIR}/scripts/run *), Bash(py ${CLAUDE_SKILL_DIR}/scripts/run *)
user-invocable: false
metadata:
  version: "0.28.0"
---

# Sloproof

Given an app, run its checks and fix the findings as [references/fixing.md](references/fixing.md)
says; given nothing, the apps the current change touches and the repository. It edits code and
baselines; it commits nothing. Committing and opening a pull request, when the user asks, follow
[references/handover.md](references/handover.md).

The commands, each doing what its name says and nothing more:

| Command | Does |
|---|---|
| `/sloproof-setup [update\|survey]` | adopts, updates or resurveys the standards in a repository, fitted to it |
| `/sloproof-final-pass` | reviews finished work against the rules and the checks, and fixes what it finds |
| `/sloproof-tests` | writes and runs the tests a change needs, and reports what they find in the code |
| `/sloproof-pr-review <pr> [pending]` | reviews a pull request; with `pending`, writes the comments into your pending GitHub review |

Each holds work to the shared rules in the root `AGENTS.md`.

## The command-line tool

`scripts/run` runs the checks locally and in CI alike, so what passes here passes there. Below and in the other sloproof skills, `sp` stands for:

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/run     # Windows: py instead of python3
```

`${CLAUDE_SKILL_DIR}` is this skill's folder: `.agents/skills/sloproof` once installed.

| Command | Does |
|---|---|
| `sp init <app>` | writes the app's `.sloproof/config.toml` from what its files show |
| `sp check <app>` | the app's checks, held to its baselines in `<app>/.sloproof/`; outside CI it also lowers each baseline to what the code still needs (findings fixed, files moved), to commit with the change |
| `sp check .` | the `platform` checks (secrets, vulnerable packages, Dockerfiles, workflows, `AGENTS.md` files, docs, the debt file, the test suites) and, against the change's base, `tamper`, `comments`, `doc-growth`, `handover`; plus the root app's checks if the root is an app |
| `sp check <app> --only <check> --update` | accepts every current finding of that check into its baseline, or with `--path <file>` (relative to the app) only that file's: **only when the user chose it** ([references/fixing.md](references/fixing.md), *Ask the user*) |
| `sp resolve` | merges and stages the baselines a merge or rebase left conflicted; `sp check <app>` then lowers them |
| `sp changed <app>` | whether the change reaches the app (its files, the lockfiles and base configs above it that `[ci] shared` names, its workflow, the skill, `[ci] watch`), and `run=true\|false` for GitHub Actions |
| `sp changed <app> --parts` | also the parts of the app the change touches (its features, or Odoo's addons), by name, or `all` when it touches anything outside them, and the test files it changes; `sp test --changed` makes the same choice |
| `sp changed . --files` | the change's base and every file it adds, edits, renames or deletes, untracked ones included: what a review reads ([references/review.md](references/review.md)) |
| `sp test <app>` | runs the test suites the app declares under `[[tests]]` ([references/config.md](references/config.md)), with the app's own commands, each after starting the compose services it names in a project of their own, with `.env.example`'s values; `--suite <name>` runs one |
| `sp test <app> --changed` | only the suites the change reaches, and of each only the tests of the parts it touches, the test files it changes and the tests the runner finds importing other code it changes, where the suite says how to pick them; its `covers` link code outside the feature folders to its tests, and code they leave out runs none; a part none of its tests is picked by is skipped, and so is a change to `.sloproof/` that leaves the suite's entry as it was |
| `sp hotspots <app>` | the app's files ranked by commits times findings and debt entries |
| `sp sync` | writes the shared `AGENTS.md` sections, a `CLAUDE.md` beside each, and the `sloproof*.yml` workflows, the tests one included |
| `sp list` | the stacks and their checks |

An app is any directory, wherever the repository puts it; with no config, its stacks come from
its files. `--only a,b` and `--skip a,b` narrow a run to named checks, `--stack a,b` picks the
stacks, and `--set section.key=value` gives any setting for one run
([references/config.md](references/config.md)). What each check finds is in
[references/checks.md](references/checks.md).

## What it needs

Python 3.11+ and git always; then what the app's stack needs. The tools the standard owns are
pinned in `assets/tools.toml` and installed on first use into `~/.cache/sloproof`, never
into the app; the app's own toolchain must be installed first.

| Stack | Needs | Install the app's toolchain with |
|---|---|---|
| every stack | Node.js 22.6+ with npm (duplication; on the TypeScript stacks also complexity, depcruise, knip and deslop) | |
| `odoo` | nothing more | |
| `laravel` | PHP 8.2+ and Composer | `composer install`, with Larastan as a dev dependency (`phpstan` and `deslop` read the app through it) |
| `react`, `vue`, `nextjs`, `node` | | `npm ci`, `pnpm install` or `yarn install`, with TypeScript and ESLint as dev dependencies |
| `flutter` | Flutter (its `dart`) | `flutter pub get` |

A check whose tool is missing fails and names what to install; it never passes silently.
`sp test` also needs Docker with Compose when a suite names services.

Never edit the sloproof skills' files to make a check pass: every repository shares them, and
they change in `falmanna/sloproof`.
