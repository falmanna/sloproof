# sloproof

Agent skills that make agents write and maintain better code, and the checks that hold them to
it. Every step, and every message, follows [No AI Slop](https://www.slopmanifesto.com/): what you
hand someone must cost them less to take in than it cost you to make.

## What it does

- **Writes the rules into `AGENTS.md`.** The engineering standards
  ([`rules.md`](skills/sloproof/assets/stacks/rules.md)) go in the root, each app's stack rules
  ([`stacks/`](skills/sloproof/assets/stacks/)) beside it, and `sync` keeps them current. A rule
  that a check enforces names it; the final pass and the review hold the rest.
- **Checks the code the same way on a laptop and in CI.** One command runs the linters and our
  own checks; CI runs that same command. A missing tool fails the run instead of passing it.
- **Ratchets the debt.** Today's findings go into a baseline in the app. Only new ones fail,
  and the baseline shrinks as they are fixed. A comment that silences a finding, or a config
  change that turns a rule off, is a finding itself, so findings get fixed.
- **Reviews the work.** Slash commands give a finished change a final pass and its tests, and review
  pull requests against the rules.

| Area | What it catches | Checks |
|---|---|---|
| Structure | import cycles, modules that know each other in a circle, a class's fields used outside it, shallow modules, a layer importing one above it, a feature reaching into another, a library used outside its wrapper | `deslop`, `depcruise`, `laravel-layers`, `flutter-layers`, `odoo-addons` |
| Size | long files, crowded directories, functions with too many branches, parameters or statements, duplicated code | `layout`, `complexity`, `duplication` |
| Code | type errors, lint, formatting, unused code, comments that silence a finding, network calls with no timeout, `any` (TypeScript) | each stack's linters, `knip`, `opengrep` |
| Security | committed secrets, packages with a high or critical advisory that a newer version fixes, containers running as root, unsafe workflows | `secrets`, `vulnerabilities`, `misconfig`, `zizmor`, `actionlint`, `shellcheck` |
| Tampering | tests deleted or skipped; CI steps made unable to fail; linter or sloproof configs that turn a rule off, leave code out or raise a limit | `tamper` |
| Tests | test files no declared suite runs, so no workflow runs them; tests that assert nothing, wait a fixed time, need more time or a retry to pass, or name the markup; how many tests and mocks a change adds, shown to the reviewer and never failing | `suites`, `test-code`, `test-growth` |
| Handover | comments narrating the edit, placeholders, commented-out code; commit and pull request messages; docs outside their homes, repeated, stale or linking to nothing; how much a doc grew, shown to the reviewer and never failing | `comments`, `handover`, `sync`, `docs`, `doc-growth` |

Layers on the TypeScript stacks, and wrappers on every stack but Odoo, are checked once the app
names them in its config; setup maps them from the code. The structure rules are
[drawn below](#why-the-structure-is-slop); what each check finds is in
[`checks.md`](skills/sloproof/references/checks.md).

## Stacks

An app is any directory, and its stack comes from its files or its config, so one repository can
hold several apps of different stacks.

| Stack | Linters | Own checks |
|---|---|---|
| Odoo (Python) | ruff | `odoo-addons` |
| Laravel (PHP) | Pint, PHPStan with Larastan, PHPMD | `laravel-layers` |
| React, Vue, Next.js, Node (TypeScript) | `tsc` or `vue-tsc`, ESLint, dependency-cruiser, knip | |
| Flutter (Dart) | `dart format`, `dart analyze` | `flutter-layers` |

Every stack also runs `deslop`, `layout`, `complexity`, `duplication` and `opengrep`, and every
repository runs the security, tampering, test-suite, handover and docs checks.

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
| `/sloproof-tests` | writes and runs the tests a change needs |
| `/sloproof-pr-review <pr> [pending]` | reviews a pull request; with `pending`, comments in your pending GitHub review |

The tool behind them, and what each stack needs installed, are in
[`SKILL.md`](skills/sloproof/SKILL.md); the settings in
[`config.md`](skills/sloproof/references/config.md).

## How a change flows

1. **Plan** the change with the agent, and agree the plan first unless the change is plain.
2. **Build** it, then run `/sloproof-final-pass`: the checks, a review against every rule, and
   the fixes.
3. Run `/sloproof-tests` for the tests the change needs.
4. **Open a draft pull request.** The checks run on every push.
5. **Request review.** The tests of the parts the change touches run (the quick suites ran on every
   push), and a person reviews it,
   with `/sloproof-pr-review` if they like. A push after that needs review requested again.
6. **Merge.** `main` deploys stage.

## Why the structure is slop

The structure rules come down to one idea, taken from
[deslop-please](https://github.com/deterministic-machines/deslop-please): **deep** modules,
**narrow** interfaces. A module that hides its details lets a reader, or an agent, work with its
interface alone. `deslop` ports deslop-please's four rules to every stack, reading each through
its language's own analyzer; the layer and seam rules are each stack's own.

### module-cycle

Two sibling modules that use each other have no order to read them in, even when the things in
them only form a chain. Move what the lower module borrows down into it.

![module-cycle: before, orders and billing use each other, though placeOrder, createInvoice and CURRENCY only form a chain; after, CURRENCY moves into billing and only orders uses billing](docs/module-cycle.svg)

### tangle

Things that know each other in a circle are a tangle, even when their modules make no cycle.
Cut the cheapest tie: pass the lower thing what it needs instead.

![tangle: before, Cart in cart/ calls PriceRules in cart/pricing/, which reads cart.items; after, Cart passes its items to PriceRules, which no longer knows Cart](docs/tangle.svg)

### field-leak

Code outside a class works on its fields. Give the class the operations its callers perform, and
change every caller together.

![field-leak: before, checkout.ts pushes to and summary.ts reads the length of the items of Cart; after, they call add and count, and only Cart works on items](docs/field-leak.svg)

### shallow-module

A directory that shows as many functions as it hides adds nothing. Show a few that do the work and
hide the rest behind them.

![shallow-module: before, app calls 6 of the 12 functions of store; after, it calls load, save and summary, and the other 9 are hidden](docs/shallow-module.svg)

### Layers and features

A feature imports another, or shared code imports a feature (`no-cross-feature`,
`shared-not-to-features`, `layer-direction`; for Odoo, an addon outside its `depends`). Move what
both need to the shared layer, so imports point down.

![layers: before, OrderList in features/orders imports CustomerBadge from features/customers, and Table in components imports formatMoney from features/orders; after, CustomerBadge and formatMoney move into components, and both features import from it](docs/feature-boundaries.svg)

### seam

A library, SDK or facade is used across the app instead of through the one module that wraps it,
so changing it means changing every caller. Import it only in its wrapper. The check covers the
wrappers the app names in `[<stack>.seams]`, on every stack but Odoo.

![seam: before, checkout.ts, refunds.ts and webhooks.ts each import stripe; after, only lib/payments.ts imports stripe and the three call it](docs/seam.svg)
