---
name: sloproof-tests
description: Writes and runs the tests a change needs, as a step of its own after development - the E2E tests of the flows it touches and the tests of the costly invariants it changes, held to the repository's test rules - and reports what they find wrong in the code. It edits tests only; it never commits, pushes or opens a pull request. Use when the user asks to test a change or write its tests.
argument-hint: "[what to test: default, the branch's changes]"
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/../sloproof/scripts/run *), Bash(python ${CLAUDE_SKILL_DIR}/../sloproof/scripts/run *), Bash(py ${CLAUDE_SKILL_DIR}/../sloproof/scripts/run *)
disable-model-invocation: true
metadata:
  version: "0.25.0"
---

# Tests: prove the change

It edits tests and reports.

Development is done. This step proves the change the way its user meets it, and finds where it
breaks. The code under test is not this step's to change: what a test shows wrong in it goes in
the report, with the test as evidence.

## 1. Scope

Test what the user names; otherwise the change that `sp changed . --files` lists, run from the
repository root (`sp`: [`../sloproof/SKILL.md`](../sloproof/SKILL.md)). Read the whole diff,
then, for each app it touches, the shared *Tests* rules and its stack's E2E rule in its
`AGENTS.md`, its existing tests, and the repository's skills that cover its test tools.

## 2. Decide what needs a test

List, from the change:

- each important flow it adds or changes, and the E2E test that covers it, new or existing;
- each costly, silent invariant it touches (money, permissions, data a migration rewrites, a
  contract another system reads), with a test below E2E only where an E2E test cannot reach it;
- each existing test whose behaviour the change altered on purpose.

Nothing else gets a test. A flow already covered by a test that still holds needs nothing.

## 3. Write

Build each test the way the app's tests are already built: its fixtures, helpers and page
objects. Extend the test of a flow before adding another. Hold each to the shared *Tests* rules:
it walks the use case through the inputs that change the result, asserts what the user and the
data end up with, creates the data and users it needs, and drives the app only as its user does.

## 4. Run

Start the local stack, run the tests written or changed, then the app's E2E suite once. For each
failure, find why: a wrong test is fixed; wrong code is reported with the test that shows it. A
test that failed before the change is reported, not fixed here. Never skip, weaken or delete a
test to get green.

Then run `sp check <app>` for each app and `sp check . --only tamper`, and fix what they find in
the tests.

## 5. Report

Lead with whether the change does what it should. Then the tests written or changed (one line
each: the flow or invariant, and what it proves), each fault found in the code with the test that
shows it, what needs a test and has none (with the reason), and what was run and what was not.
The tests stay uncommitted for the user to read.
