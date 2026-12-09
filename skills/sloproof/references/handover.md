# Commits and pull requests

How a change is handed over, whoever commits it. The `handover` check enforces the headers, and
that a description exists and holds no code; the rest is for the person writing them.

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
[`../assets/pull_request_template.md`](../assets/pull_request_template.md) where there is none).
It is written for someone who has not opened the diff, and says in this order:

1. what changes, for whom, and why, in two or three sentences; the issue it closes;
2. what was done, in a few bullets about what the change does, not how the code does it;
3. the decisions a reviewer might question, each with the alternative left, one line each;
4. the flow to test by hand, if the change touches one, and in one line what was run, what was
   not, and which parts an agent wrote.

Read in under a minute, it gives the reviewer the change, not its code. No code blocks (the
`handover` check reports them); a file, function or command is named only where a decision
cannot be explained without it. Never the diff restated, a list of the files, the commands run or
the steps you took. A section with nothing to say is deleted; a one-line fix gets a one-line
description.

It opens as a draft, and is marked ready for review, when the user asks, once the final pass is
clean and the checks pass: that runs the E2E tests, so the reviewer never reads a broken change.
