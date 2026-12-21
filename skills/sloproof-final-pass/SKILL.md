---
name: sloproof-final-pass
description: Reviews finished work when the user asks - runs the checks, holds every changed file to each of the repository's AGENTS.md rules and skills, fixes what they find without changing behaviour, and reports; the tests run in CI when review is requested. It edits the working tree only; it never commits, pushes or opens a pull request. Use when the user asks for a final pass, a last review or a cleanup of finished work.
disable-model-invocation: true
argument-hint: "[what to review: default, the branch's changes]"
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/../sloproof/scripts/run *), Bash(python ${CLAUDE_SKILL_DIR}/../sloproof/scripts/run *), Bash(py ${CLAUDE_SKILL_DIR}/../sloproof/scripts/run *)
metadata:
  version: "0.26.2"
---

# Final pass: review finished work

It edits the working tree and reports.

The implementation is done and works. This pass asks a different question: is this the change
the codebase would have wanted? Code written while solving a problem carries the marks of how it
was solved: a helper added before finding the library had one, an option threaded through three
layers for one caller. The pass removes those marks.

Behaviour stays the same. If a finding can only be fixed by changing behaviour, report it instead
of fixing it.

## 1. Scope

Review what the user names; otherwise the change that `sp changed . --files` lists, run from the
repository root (`sp`: [`../sloproof/SKILL.md`](../sloproof/SKILL.md)): the branch's changes
against its base, or the uncommitted changes. Read the whole diff, then every file on the list in
full: most findings come from how the change sits in its file and its neighbours.

Stay inside the change. A problem already there, or in `.sloproof/debt.toml`, is one line in the
report, not a fix, unless the change made it worse; a debt entry the change pays is removed.

Every edit comes before anything runs the app: it runs once, in step 5, on the finished change.

## 2. Run the checks first

Run `sp check` for every app the change touches, and `sp check .` for the repository. Fix each
finding as [`../sloproof/references/fixing.md`](../sloproof/references/fixing.md) says. The
checks are static and quick, and the code they make you change is code the review then reads.

## 3. Hold it to every rule

The standard is the root `AGENTS.md` (its shared section first), the `AGENTS.md` of every app
the change touches, and each of the repository's skills whose description covers what it
touches. Hold every file on the list to every one of those rules, one lens at a time, as
[`../sloproof/references/review.md`](../sloproof/references/review.md) sets out: with a reviewer
for each lens where you can start subagents, and a pass of your own for each lens where you
cannot. The review ends when every rule has a verdict, not at the first finding.

Two questions stay with you, because they need what the change was for:

- **Outcome:** it does what was asked, for the people it is for, as the plan agreed; work beyond
  that is a change of its own.
- **Size:** could a reviewer read it in one sitting? If not, propose how to split it into changes
  that each work, in the order they can merge.

## 4. Fix

Check each finding against the code, then fix it in place, smallest first; findings that share a
cause get one fix. A missing or outdated test is reported for `/sloproof-tests`. When a fix is
a redesign the shared rules ask about first, describe it with a recommendation instead: a final
pass that rewrites the work is no longer a final pass. Where a fix may be unwanted, ask the user
([`../sloproof/references/fixing.md`](../sloproof/references/fixing.md), *Ask the user*). When
the fixes are done, run `sp check` again: a fix can bring a finding of its own.

## 5. Verify once, at the end

Run the app's own checks, now that every fix is in. When the fixes touched code that runs,
exercise it on the local stack. The test suites are left to CI, which runs those of the parts
the change touches when review is requested; only for an app with `[ci] workflows = false`, whose
tests no generated workflow runs, run `sp test <app> --changed`.

## 6. Report

Write for someone who has not seen the diff. Lead with whether the change is clean, then what was
fixed (one line each: what was wrong, what it is now), what was found and left alone with a
recommendation, and what was verified and what was not. Give one line per lens: how many of its
rules hold, which do not apply and why, and any file it did not read. A finding you have seen
before ends with the rule or check you propose to stop it (the shared rules, *Working*). The fixes
stay uncommitted for the user to read; when they are committed, they go in a commit of their own,
so they read apart from the work they review.
