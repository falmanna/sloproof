# sloproof

Agent skills that make agents write and maintain better code, and the checks that hold them to
it. The rules land in every repository's `AGENTS.md`:
[`rules.md`](skills/sloproof/assets/stacks/rules.md) for the repository, and one per stack
beside it. Every step, and every message, follows [No AI Slop](https://www.slopmanifesto.com/).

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

## Checks

The checks run the same way on a laptop and in CI, each against a baseline: only findings above
it fail. The tool, and what it needs, are in [`SKILL.md`](skills/sloproof/SKILL.md); what
each check finds in [`checks.md`](skills/sloproof/references/checks.md); the settings in
[`config.md`](skills/sloproof/references/config.md).
