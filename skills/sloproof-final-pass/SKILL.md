---
name: sloproof-final-pass
description: Reviews finished work before it is handed over - holds the change to the repository's AGENTS.md rules and skills, runs the checks, fixes what they find without changing behaviour, and reports. It edits the working tree only; it never commits, pushes or opens a pull request. Use when implementation is done, before a commit or pull request, or when asked for a final pass, a last review or a cleanup of finished work.
argument-hint: "[what to review: default, the branch's changes]"
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/../sloproof/scripts/run *), Bash(python ${CLAUDE_SKILL_DIR}/../sloproof/scripts/run *), Bash(py ${CLAUDE_SKILL_DIR}/../sloproof/scripts/run *)
metadata:
  version: "0.17.0"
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

Review what the user names; otherwise the branch's changes against `main`, or the uncommitted
changes. Read the whole diff, then every touched file in full: most findings come from how the
change sits in its file and its neighbours.

Stay inside the change. A problem already there, or in `.sloproof/debt.toml`, is one line in the
report, not a fix, unless the change made it worse; a debt entry the change pays is removed.

## 2. Hold it to the standard

The standard is the root `AGENTS.md` (its shared section first), the `AGENTS.md` of every app
the change touches, and each of the repository's skills whose description covers what it
touches: load them first. Go through them against the change; this list is only where finished
work most often drifts, and how to look:

- **Outcome:** it does what was asked, for the people it is for, as the plan agreed; work beyond
  that is a change of its own.
- **Design:** hold each new unit to the shared *Structure*, *Construction* and *Data and types*
  rules: where it sits and what it imports, side effects at its edges, dependencies injected,
  types derived, input validated at entry, no error swallowed, actions authorized, safe to rerun.
- **Code, built on the stack:** for each new helper, type, wrapper or option, check (do not
  assume) whether the framework or a library already does it, in those skills and the library's
  docs. Two ways to do one thing, a wrapper beside what it wraps, or one value set in
  two places: keep one.
- **Code, less of it:** an option only one caller sets, a branch no caller reaches, and
  leftovers (unused imports, debug output, scratch files) go. Search the repository, its docs
  included, for every identifier the change removed or renamed.
- **Tests:** an important flow the change touched has its E2E test updated, and each other new
  test guards a costly, silent invariant; each new test asserts what the user and the data end
  up with and mocks nothing it tests; each changed or removed test follows a behaviour change the
  change makes on purpose, never a failure it hides.
- **Docs and comments:** no new doc file, no appended narrative; each fact the change altered is
  changed in its one home, a doc grows only by what the change needs (`doc-growth`), and
  comments describe the code as it stands, not the edit (no placeholder, no code left commented
  out).
- **Size:** could a reviewer read it in one sitting? If not, propose how to split it into changes
  that each work, in the order they can merge.
- **Delivery:** whatever the change adds to one environment (a service, a version, a variable)
  is in the others too, and an app it makes depend on another app or shared code lists that in
  `[ci] watch`.
- **Checks:** run them (`sp`: [`../sloproof/SKILL.md`](../sloproof/SKILL.md)) for
  every app the change touches, and for the repository. Fix each finding as
  [`../sloproof/references/fixing.md`](../sloproof/references/fixing.md) says.

## 3. Fix

Fix each finding in place, smallest first. When a fix is a redesign the shared rules ask about
first, describe it with a recommendation instead: a final pass that rewrites the work is no
longer a final pass. Where a check's fix may be unwanted, ask the user
([`../sloproof/references/fixing.md`](../sloproof/references/fixing.md), *Ask the user*).

## 4. Verify once, at the end

Run the app's own checks and E2E tests (as its `AGENTS.md` lists them) and `sp check` after all
fixes, on the local stack. When the fixes touched code that runs, exercise it.

## 5. Report

Write for someone who has not seen the diff. Lead with whether the change is clean, then what was
fixed (one line each: what was wrong, what it is now), what was found and left alone with a
recommendation, and what was verified and what was not. A finding you have seen before ends with
the rule or check you propose to stop it (the shared rules, *Working*). The fixes stay
uncommitted for the user to read; when they are committed, they go in a commit of their own, so
they read apart from the work they review.
