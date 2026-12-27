---
name: sloproof-tests
description: Writes and runs the tests a change needs, as a step of its own after development - tests below E2E for the costly invariants it touches, updates to the tests of the parts it changed, and E2E tests only for the flows the user names, held to the repository's test rules - and reports what they find wrong in the code. Use when the user asks to test a change or write its tests.
argument-hint: "[what to test: default, the branch's changes]"
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/../sloproof/scripts/run *), Bash(python ${CLAUDE_SKILL_DIR}/../sloproof/scripts/run *), Bash(py ${CLAUDE_SKILL_DIR}/../sloproof/scripts/run *)
disable-model-invocation: true
metadata:
  version: "0.29.1"
---

# Tests: prove the change

It edits tests and reports.

Development is done. This step proves the change the way its user meets it, and finds where it
breaks. The code under test is not this step's to change, except for the breaks step 4 makes and
undoes: what a test shows wrong in it goes in the report, with the test as evidence.

## 1. Scope

Test what the user names; otherwise the change that `sp changed . --files` lists, run from the
repository root (`sp`: [`../sloproof/SKILL.md`](../sloproof/SKILL.md)). Read the whole diff,
then, for each app and part it touches, the shared *Tests* rules and its stack's E2E rule in
its `AGENTS.md`, its existing tests wherever they live (in the app, and in any suite outside it
that tests it, such as a separate E2E folder), and the repository's skills that cover its test
tools.

## 2. Decide what needs a test

List, from the change:

- each costly, silent invariant it touches (money, permissions, data a migration rewrites, a
  contract another system reads) that no E2E test reaches: it gets a test below E2E;
- each existing test of a part it touches, E2E included, whose behaviour the change altered on
  purpose: it is updated;
- each flow the user names: it gets an E2E test, new or extended.

Nothing else gets a test. An E2E test is a developer's choice: every other flow the change adds or
alters goes in the report, never into a new E2E test. A flow or invariant that a test in the app
or in a suite outside it already covers, and that still holds, needs nothing.

## 3. Write

Build each test where the app's tests of that kind already are, and the way they are built:
their fixtures, helpers and page objects. Extend the test of a flow before adding another. Each
test holds to the shared *Tests* rules, its stack's E2E rule, and these:

- **One flow, one test:** a lower test of a flow an E2E test covers, in the app or a suite
  outside it, is proposed for deletion; deleting it is the user's call (`tamper`).
- **Its title** says who does what and what they end up with.
- **The real role:** it signs in as the role that does the flow in real life, never an owner or
  admin who can do everything.
- **Its data is its own:** it creates the users and records it needs through the shared
  fixtures, with unique values; only the seed the app cannot start without is shared. It asserts
  only on its own records, never on totals, counts or empty states other tests change, and its
  dates are relative to now unless the app's clock can be set.
- **The user's view:** the API only sets data up. The result is read where the user reads it (the
  screen, a downloaded file) and in the records the flow left, never from the app's own requests.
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

Then prove that each test you wrote or changed can fail, one at a time, once it passes:

1. Copy the file you will break to a place outside the repository.
2. Break the behaviour the test proves with one small mistake a person could make (a condition
   reversed, a permission check left out, a field not saved), in the app's code, never in the
   test or its fixtures.
3. Run the test's suite. The test must fail on its assertion about that behaviour, not on an
   error elsewhere. If it passes, make it assert what the break changed and run it again. A new
   test that no break can fail is deleted; an older one is reported.
4. Put the copy back, even when the run was cut short, and delete it once the two files match.
   Never restore with git: the change under test may not be committed.

When every test is proven, run `sp test <app> --changed` once without `--suite`: on the restored
code it passes, apart from the failures you report.

Then run `sp check <app>` for each app and `sp check . --only tamper,suites,test-code`, and fix what they
find in the tests and in the suites the configs declare.

## 5. Report

Lead with whether the change does what it should. Then the tests written or changed (one line
each: the flow or invariant, what it proves, and the break that made it fail), each fault found
in the code with the test that shows it, what needs a test and has none (with the reason), the
flows the change altered that no E2E test covers, for the user to choose from, and what was run
and what was not.
The tests stay uncommitted for the user to read.
