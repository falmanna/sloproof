---
name: sloproof-pr-review
description: Reviews the changes of a pull request as a person would - its intent, whether it is reviewable, then outcome, design, tests and lines against the repository's AGENTS.md rules and skills - and, when asked, writes the comments into the user's pending GitHub review (opening one or updating the one they have), never submitting it. Comments are short, human and say what is wrong and why, without code or a prescribed fix. Use when asked to review a pull request or a diff.
argument-hint: "<pull request number or URL> [pending]"
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/../sloproof/scripts/run *), Bash(python ${CLAUDE_SKILL_DIR}/../sloproof/scripts/run *), Bash(py ${CLAUDE_SKILL_DIR}/../sloproof/scripts/run *)
metadata:
  version: "0.29.1"
---

# Review a pull request

It reads the pull request and writes the review in the conversation. Only when the user asks
(or passes `pending`) does it write the comments into their pending review on GitHub; it never
submits a review, approves, requests changes, or posts a comment outside that pending review.

A review answers whether this change, as it stands, should become part of the codebase, and what
has to change first: a person's judgement on what the checks cannot see.

## 1. Before reading the lines

- **Read the description, then the linked issue:** what should change, for whom, and why. If the
  description does not say, that is the first and only comment: a change cannot be judged against
  an intent the reviewer has to guess.
- **Is it reviewable?** A change too large to read in one sitting, or one its author plainly has
  not read (code that does not run, leftovers, a description that does not match the diff or
  restates it instead of saying what changes and why), goes back now with one kind comment
  asking for it to be split or self-reviewed. Reviewing it line by line spends more of the
  reviewer's time than it cost to make.
- **Did the checks and the tests pass?** If not, say so and stop. Some suites run on every
  push, the others when review is requested; a commit pushed since has no result from those until
  review is requested again. The checks' findings are annotated on the diff already; a review
  never repeats them. A notice is yours to weigh: do the words a doc gained (`doc-growth`), or the
  tests and mocks added (`test-growth`), earn their place? Where the tests run names code that no
  part covers, should a test cover it?

## 2. Review the change, most important first

Read the whole diff, then each touched file in full. Hold the change to the root `AGENTS.md` (its
shared rules first), the `AGENTS.md` of every app it touches, and the repository's skills that
cover what it touches (load them first, not only those the description names), in this order,
and stop going deeper where a higher level must change:

1. **Outcome:** does it do what the description says, for the people it is for? Run it on the
   local stack when the stakes call for it (money, permissions, data, a contract another system
   reads) or the description's evidence does not convince you.
2. **Design and tests:** hold every file in the pull request's file list to every rule, one lens
   at a time, as [`../sloproof/references/review.md`](../sloproof/references/review.md) sets
   out, and keep going after the first finding: every rule ends with a verdict. A second way to
   do something that already has one, or an abstraction with one user, is a design finding, not
   a style one. A changed or removed test with no behaviour change that the description states
   hides a failure, or was tied to how the code works rather than what it does, unless another
   test proves its case.
3. **Lines:** what a reader would trip on: names, dead code, an error handled by hiding it.

A problem that turns up in a second pull request deserves a rule or a check (the shared rules,
*Working*): propose it to the user instead of writing the comment again.

## 3. Write the comments

Each comment is what a thoughtful colleague would write, held to the shared *Write plainly* rule:

- **One point, on its line,** in a sentence or two: what is wrong and why it matters (the bug,
  the cost, or the rule or skill it breaks, by name).
- **The problem, not the fix.** No code, no suggestion block, no step-by-step change: the author
  owns the solution. Where the direction is not obvious, name what to look at (the existing
  helper, the skill, the pattern elsewhere in the code), not how to write it.
- **Say when it should not block** the merge; everything else must change.

Say also, to the user, what you did not review: a file you skimmed, a flow you did not run.

## 4. The pending review, when asked

Use whatever GitHub access the session has (a GitHub MCP server or `gh api`).

- **Find the user's pending review first.** GitHub keeps one per reviewer per pull request: add to
  it, and edit or delete its comments rather than adding a second comment on the same point. Open
  one only when there is none.
- **Anchor each comment** to the lines it is about on the new side of the diff; a comment that
  belongs to no line is said once, in the conversation, for the user to put in the review's body.
- **Leave it pending.** The verdict and the review's body are the user's, written when they
  submit it.

## 5. Report

In the conversation: the verdict you would give and why, the comments (line, then text), what
you did not review, and, when you wrote to GitHub, the pending review's link and what you added,
changed or removed in it.
