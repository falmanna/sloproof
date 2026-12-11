# sloproof

Agent skills that make agents write and maintain better code, and the checks that hold them to
it. Every step, and every message, follows [No AI Slop](https://www.slopmanifesto.com/): what you
hand someone must cost them less to take in than it cost you to make.

## What it does

- **Writes the rules into `AGENTS.md`.** The engineering standards
  ([`rules.md`](skills/sloproof/assets/stacks/rules.md)) go in the root, each app's stack rules
  ([`stacks/`](skills/sloproof/assets/stacks/)) beside it, and `sync` keeps them current. Each
  rule names the check that enforces it.
- **Checks the code the same way on a laptop and in CI.** One command runs the linters and our
  own checks; CI runs that same command. A missing tool fails the run instead of passing it.
- **Ratchets the debt.** Today's findings go into a baseline in the app. Only new ones fail,
  and the baseline shrinks as they are fixed. Findings are fixed, never silenced with an ignore
  comment or a rule turned off.
- **Reviews the work.** Slash commands give a finished change a final pass and review pull
  requests against the rules.

| Area | What fails | Checks |
|---|---|---|
| Structure | import cycles, modules that know each other in a circle, a class's fields used outside it, shallow modules, a layer importing one above it, a feature reaching into another, a library used outside its wrapper | `deslop`, `depcruise`, `laravel-layers`, `flutter-layers`, `odoo-addons` |
| Size | long files, crowded directories, functions with too many branches, parameters or statements, duplicated code | `layout`, `complexity`, `duplication` |
| Code | type errors, lint, formatting, unused code, `any` and ignore comments | each stack's linters, `knip`, `opengrep` |
| Security | committed secrets, packages with a high or critical advisory that a newer version fixes, containers running as root, unsafe workflows | `secrets`, `vulnerabilities`, `misconfig`, `zizmor`, `actionlint`, `shellcheck` |
| Tests | tests deleted, skipped or without assertions; CI steps made unable to fail | `tamper` |
| Handover | comments narrating the edit, placeholders, commented-out code; commit and pull request messages; docs that repeat, drift or grow | `comments`, `handover`, `sync`, `docs`, `doc-growth` |

`deslop` ports the rules of [deslop-please](https://github.com/deterministic-machines/deslop-please)
(deep modules, narrow interfaces) to every stack, reading each through its language's own analyzer.
What each check finds is in [`checks.md`](skills/sloproof/references/checks.md).

## Stacks

An app is any directory, and its stack comes from its files or its config, so one repository can
hold several apps of different stacks.

| Stack | Linters | Own checks |
|---|---|---|
| Odoo (Python) | ruff | `odoo-addons` |
| Laravel (PHP) | Pint, PHPStan with Larastan, PHPMD, Opengrep | `laravel-layers` |
| React, Vue, Next.js, Node (TypeScript) | `tsc` or `vue-tsc`, ESLint, dependency-cruiser, knip, Opengrep | |
| Flutter (Dart) | `dart format`, `dart analyze` | `flutter-layers` |

Every stack also runs `deslop`, `layout`, `complexity` and `duplication`, and every repository runs
the security, test, handover and docs checks.

## Install

```bash
npx skills add falmanna/sloproof --skill '*'
```

Then run `/sloproof-setup`: a wizard asking only your decisions. To update, run
`npx skills update -p`, then `/sloproof-setup update`.

## Commands

| Command | Does |
|---|---|
| `/sloproof-setup [update\|survey]` | adopts, updates or resurveys the standards, fitted to the repository |
| `/sloproof-final-pass` | reviews finished work and fixes what it finds |
| `/sloproof-pr-review <pr> [pending]` | reviews a pull request; with `pending`, comments in your pending GitHub review |

The tool behind them, and what each stack needs installed, are in
[`SKILL.md`](skills/sloproof/SKILL.md); the settings in
[`config.md`](skills/sloproof/references/config.md).
