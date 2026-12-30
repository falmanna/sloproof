# Reviewing a change against every rule

How the final pass and the pull request review read a change, so that every file is held to
every rule. A reader who carries all the rules over a whole diff stops at the first few findings;
a reader who carries one section of them, and owes a verdict on each rule, does not.

## The files

`sp changed . --files`, run from the repository root, lists the change's base and every file it
adds, edits, renames or deletes, uncommitted and untracked ones included; a pull request has its
own file list. You and every reviewer below read each file on it: its diff, then the whole file
(a deleted file as it was on the base). A file left unread is reported as unread.

## The lenses

The rules are the shared section of the root `AGENTS.md`, the rest of each touched app's
`AGENTS.md` (its stack's rules and its own), and each of the repository's skills whose
description covers what the change touches. Each rule belongs to one lens, and each lens names
where finished work most often drifts:

- **Structure** (the shared *Structure* rules): where each new unit sits and what it imports;
  side effects at its edges. A lower module edited to list a new higher one is a hand-kept
  registry: ask whether the new module could register itself.
- **Construction** (the shared *Construction* rules): for each new helper, type, wrapper or
  option, check, do not assume, whether the framework or a library already does it, in the
  skills and the library's docs. Two ways to do one thing, a wrapper beside what it wraps, or one
  value set in two places. An option only one caller sets, a branch no caller reaches, and
  leftovers (unused imports, debug output, scratch files). Every identifier the change removed
  or renamed, searched for across the repository, docs included. For each comment the change
  adds, what it says that the code does not: a comment that repeats what the code, its names or
  a nearby comment already say is deleted.
- **Data and types** (the shared *Data and types* rules): types derived, input validated where
  it enters, no error swallowed, every action authorized, safe to run twice.
- **Tests and enforcement** (the shared *Tests* and *Enforcement* rules, and *Break first,
  then write* in [`../../sloproof-tests/SKILL.md`](../../sloproof-tests/SKILL.md)): each test of a
  flow the change altered is updated; a new E2E test is one a developer asked for; each test
  belongs to one part; each new test proves one case that no other test does, in the app or in a
  suite outside it, at the lowest level that shows it fail (for each, name the existing tests of
  that code and what this one adds); a small test covers code that decides, mocks nothing and
  lists its cases in one table; a property test states a rule, with its seed fixed; what a test
  expects comes from outside the code, and a fake answers as the real system does; each asserts what the user and the data end up with, or what the
  code decided; an E2E test uses the app only as its user does, a small test calls the code that
  decides as the app does, and neither touches markup, internal calls or timing; each changed or
  removed test follows a behaviour change made on purpose, or leaves its case proven by another
  test, and never hides a failure or follows a refactor it was tied to; no ignore comment, rule
  turned off, or code moved out of a check's sight.
- **Docs and delivery** (the shared *Docs* and *Delivery* rules): no new doc file and no
  appended narrative; each fact the change altered is changed in its one home; a doc grows only
  by what the change needs (`doc-growth`); what the change adds to one environment (a service, a
  version, a variable) is in the others too; an app it makes depend on another app or on shared
  code lists that in `[ci] watch`.
- **The apps' own rules:** each touched app's `AGENTS.md` below the shared section.
- **Each skill**, one lens per skill: the skill as it is written.

*Working* and *Changes and review* are about how the work was done and handed over, so they stay
with you rather than with a lens. Leave a lens out only when none of its rules can apply (no
infrastructure, doc or Dockerfile touched, and nothing a doc says changed, for *Docs and
delivery*), and say so in the report.

A rule that names a check still gets a verdict. The check's findings come from `sp check` and are
not repeated, but a check rarely sees all of its rule: `duplication` finds copied lines, not an
option only one caller sets.

## A reviewer for each lens

Where you can start subagents, give each lens its own, and run them together. Give each one:

- the base and the file list, and in a sentence what the change is for;
- its lens's rules, quoted in full with the file each comes from, and none of the other lenses';
- none of your own findings or opinions of the change, so that its reading is its own;
- this brief: read every file on the list, its diff and then the whole file. For each rule, look
  beyond the listed files where the rule needs it: the callers of a changed function, how the
  code already builds that kind of component, the library's docs for a helper the change wrote.
  Edit nothing, and run no tests, app or install. Report every finding, not only the first: the
  whole list is what you return.

Each reviewer returns a verdict on every one of its rules: *holds*, *does not apply* with the
reason, or its findings. A finding gives the file and line, the rule it breaks, what is wrong and
why it matters, and the smallest fix. The reviewer also lists the files it read.

When the change is too large for one reader to hold, split a lens's files between reviewers by
app or directory, never its rules.

Without subagents, do the same yourself: one lens at a time, reading every file again for each,
and write down its verdicts before you start the next.

## Taking the findings

A reviewer gives a second reading, not a ruling. Check each finding against the code before you
act on it, and drop any that does not hold, with the reason. Findings from two lenses that share a
cause get one fix. Only you edit: reviewers that run side by side never touch the working tree.
