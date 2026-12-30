---
name: sloproof-tests
description: Writes and runs the tests a change needs, as a step of its own after development - small tests for the decisions it changes and the bugs it fixes, E2E tests only for the flows the user names, and none for a case a test already proves - and reports what they find wrong in the code. Use when the user asks to test a change or write its tests.
argument-hint: "[what to test: default, the branch's changes]"
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/../sloproof/scripts/run *), Bash(python ${CLAUDE_SKILL_DIR}/../sloproof/scripts/run *), Bash(py ${CLAUDE_SKILL_DIR}/../sloproof/scripts/run *)
disable-model-invocation: true
metadata:
  version: "0.32.0"
---

# Tests: prove the change

It edits tests and reports.

Development is done. This step proves what the change decides and the flows its user meets, and
finds where it breaks. The code under test is not this step's to change, except for the breaks
step 3 makes and undoes: what a test shows wrong in it goes in the report, with the test as
evidence.

## 1. Scope

Test what the user names; otherwise the change that `sp changed . --files` lists, run from the
repository root (`sp`: [`../sloproof/SKILL.md`](../sloproof/SKILL.md)). Read the whole diff,
then, for each app and part it touches, the shared *Tests* rules and its stack's E2E rule in
its `AGENTS.md`, its existing tests wherever they live (in the app, and in any suite outside it
that tests it, such as a separate E2E folder), and the repository's skills that cover its test
tools.

## 2. Decide what needs a test

List the cases the change could get wrong, each with the lowest level that shows it fail:

- **a small test**, which gives the code that decides its values: each case of a decision the
  change adds or alters (a price, a permission, a date, a status), data a migration rewrites, a
  contract another system reads, and each bug it fixes. Where only an E2E test could show the case,
  because the logic is tied to its side effects, report that instead of writing one;
- **a property test**, a small test too: a rule of that code that holds for every input, such as
  parts that add up to their total, a value read back as it was written, or an order that does not
  change the result. Where the only rule to state is the code's own calculation, list cases instead;
- **an E2E test**, new or extended: each flow the user names, once, for the outcome its user
  comes for;
- **an update**: each existing test of a part it touches, E2E included, whose behaviour the change
  altered on purpose.

Nothing else gets a test: not code that only passes data along, nor what the framework or the
types already guarantee. An E2E test is a developer's choice: every other flow the change adds or
alters goes in the report, never into a new E2E test. What the code decides and nobody asked for
goes in the report too, for the user to confirm.

## 3. Break first, then write

Take the cases one at a time, the simplest first. Breaking the code shows whether a test already
proves the case, and that the test you write can fail:

1. Copy each file you will break to a place outside the repository, once for all its cases.
2. Break the case with the one small mistake that would get this case wrong and leave the others
   right (a condition reversed, a permission check left out, a field not saved), in the app's
   code, never in a test or its fixtures. For a bug, undo its fix.
3. Run the tests the app has for that part: its small tests, whatever services they need, and the
   E2E tests only where reading them shows that they reach the case. If one fails on an assertion
   about the case, the case is covered: write no test for it.
4. Otherwise write the test and run it. It must fail on its assertion about the case, not on an
   error elsewhere; if it passes, make it assert what the break changed. A new test that no break
   can fail is deleted; an older one is reported.
5. Put the copy back, even when the run was cut short. Never restore with git: the change under
   test may not be committed. The test now passes, or shows a fault in the change. After the last
   case, check that each file matches its copy and delete the copies.

An updated test goes through the same steps, less the third.

Build each test where the app's tests of that kind already are, and the way they are built:
their fixtures, helpers and page objects. Extend the test of a flow before adding another. Each
test holds to the shared *Tests* rules, its stack's E2E rule, and these:

- **One case, one test:** where existing tests prove a case twice, propose deleting the one at the
  higher level; an E2E test that is its flow's only proof stays, less the inputs that small tests
  cover. Deleting is the user's call (`tamper`).
- **One table per decision:** its cases are rows of inputs and the outcome expected, in the test
  tool's own form (`test.each`, a dataset, `subTest`), never a test per row.
- **A property test** uses the stack's library, added as a dev dependency where the app has none:
  Hypothesis for Odoo, with `derandomize=True`; fast-check for the TypeScript stacks, with a `seed`;
  Eris for Laravel, with `ERIS_SEED` in `phpunit.xml`; kiri_check for Flutter, whose seed is fixed.
  Run it with a few other seeds before you keep it.
- **What it expects** is worked out by hand from the spec, the plan or the user's answer. Never copy
  it from the code's output; where nothing says what is right, ask.
- **A fake** gives the answers, errors included, that the real system's docs or a recorded response
  show.
- **Its title** says who does what and what they end up with, or which case gives which outcome.
- **The real role:** an E2E test signs in as the role that does the flow in real life, never an
  owner or admin who can do everything.
- **Its data is its own:** it creates the users and records it needs through the shared
  fixtures, with unique values; only the seed the app cannot start without is shared. It asserts
  only on its own records, never on totals, counts or empty states other tests change, and its
  dates are relative to now unless the app's clock can be set.
- **The user's view:** an E2E test of a screen uses the API only to set data up. The result is read
  where the user reads it (the screen, a downloaded file; for an API, its response) and in the
  records the flow left, never from the requests a screen makes.
- **Shared state** the whole app needs is set once before the suite (in Playwright, a setup
  project) and only read; no serial mode, and nothing kept between tests.
- **Its part** is on it, as the suite's `parts` picks it (a tag, a folder); where the suite has
  `covers`, the part lists there the files the flow relies on outside its feature folder.
- **Helpers** more than one test needs live in the fixtures (`duplication`).

## 4. Run

Run the tests with `sp test <app> --changed`: it runs the suites the app declares, against
services of their own, never the development stack and its data, and only the tests of the parts
the change touches and the test files it changes. While writing, `--suite <name>` narrows it to
the suite at hand. For each failure, read its trace first, then find why: a wrong test is fixed;
wrong code is reported with the test that shows it. A test that failed before the change is
reported, not fixed here.

When every case is done, run it once without `--suite`: on the restored code it passes, apart from
the failures you report.

Then run `sp check <app>` for each app and `sp check . --only tamper,suites,test-code,test-growth`,
fix what they find in the tests you wrote and in the suites the configs declare, and report what
was there before.

## 5. Report

Lead with whether the change does what it should. Then the tests written or changed (one line
each, and one per row of a table: its level, the case it alone proves, and the break that made it
fail), the cases a test already covered, each fault found in the code with the test or the request
that shows it, what needs a test and has none (with the reason), the flows the change altered that
no E2E test covers, for the user to choose from, and what was run and what was not.
The tests stay uncommitted for the user to read.
