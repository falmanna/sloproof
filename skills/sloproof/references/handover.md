# Commits and pull requests

How a change is handed over, whoever commits it. The `handover` check enforces the headers and
that a description exists; the rest is for the person writing them. Commit, push and open a pull
request only when the user asks, and only the steps they ask for.

## Before committing

- The final pass has run (`/sloproof-final-pass`), and `sp check` passes on every app the change
  touches and on the repository. A failure is reported, never committed over.
- Stage the change's files by name; leave out scratch files, build output and unrelated edits.
- Never commit on `main` or the branch the pull request merges into: propose a branch named for
  the change.

## Commits

A Conventional Commits header naming the change (`fix(billing): round invoice totals half up`,
never `fix: updates`), and the why in the body when the subject cannot carry it:

```text
fix(billing): round invoice totals half up

Totals were truncated, so an invoice could be a cent short of its lines.
```

## The pull request

Its title is the header the change would land as when squashed. Its description follows the
repository's template (setup copies
[`../assets/pull_request_template.md`](../assets/pull_request_template.md) where there is none)
and says, in this order and as briefly as is true:

1. what changes, for whom, and why; the issue it closes;
2. how to review it: where to start reading, the skills it was held to, what deserves a close
   look, the decisions a reviewer might question (with the alternative left), and which parts an
   agent wrote that a person must check;
3. what was run (the local stack, the E2E tests, `sp check`) and what was not.

Never the diff restated, a list of the files, or the steps you took. A one-line fix gets a
one-line description; a description longer than the change it describes is the wrong one.
