# Fixing what the checks find

The checks are deterministic; the fix is a design decision, not a way to quiet the check.

## 1. Run the checks

`sp check <app>` for the app, and `sp check .` for the repository ([SKILL.md](../SKILL.md),
*The command-line tool*). If a tool is missing, the run says which: run the app's install, and if the tool is
not among the app's dev dependencies, propose adding it ([sloproof-setup](../../sloproof-setup/SKILL.md), step 2). Never
skip the check.

Read the whole report before touching code. Findings that share a cause get one fix.

## 2. Fix from first principles

Never make a finding disappear without removing its cause:

- No `# noqa`, `// ignore:`, `eslint-disable`, `biome-ignore`, `@ts-expect-error`, or moving code into a
  file the check does not read.
- No mechanical moves: renaming, re-exporting, or splitting a file in half to get under a
  number leaves the problem where it was. Moving an item to a third file that has no reason to
  exist, or wrapping a call in a function that only passes it on, fixes nothing either: `deslop`
  sees through wrappers.
- Never edit a baseline by hand, and never accept a finding into one, or turn a check or rule
  off, on your own: ask the user (below).

### Ask the user

When a fix may be unwanted (it removes something kept for later, such as an unused component,
or changes behaviour) or the finding is not the change's doing (it came with the base), ask
the user; never expect them to know a command. Say what the finding is, and offer, with your
recommendation:

1. **Fix it:** what the fix is (an unused file is deleted; git keeps it).
2. **Accept it as debt:** it goes into the baseline, and leaves it by itself once fixed or used.

Then do what they choose. To accept, run `sp check <app> --only <check> --update --path <file>`
for each file they accept, its path relative to the app; without `--path` it accepts every finding the check reports, so fix
the others over the baseline first.

Per kind of finding, the question to answer before writing code:

| Finding | Ask |
|---|---|
| `module-cycle`, `tangle`, `addon-cycle`, `knip` (`cycles`) | What is the intended layer of each module or thing? Which one belongs lower? The lower one must not know the higher: move what it borrows down to where it belongs, or pass it in from above. The cheapest tie, listed first, is usually the one to cut. |
| `field-leak` | Why does the field exist, and what do all its outside users do with it? Give the class the operation they perform, and change every caller together, not one leak at a time. |
| `shallow-module` | What do callers outside the directory actually need? Hide the rest behind a few operations that do the work; an interface as wide as its implementation adds nothing. |
| `no-cross-feature`, `core-not-to-features`, `shared-not-to-features`, `layer-direction` | Is the imported thing really owned by the other feature, or is it shared? Move it to the layer that owns it; do not make the import longer. |
| `addon-dependency` | Should this addon depend on the other, or should the other call it (hook, event, `_inherit` from the higher addon)? A shared addon never learns a product addon's model: invert the dependency. |
| `addon-undeclared-import` | Add the addon to `depends`; it is used directly. |
| `addon-upward-name` | Why does the lower addon know this one? Let each higher addon register itself (a registry model or a hook it fills, a test in its own `tests/`), so a new addon never edits the lower one to join. |
| `ui-not-to-repository`, `cubit-not-to-flutter`, `seam` | Put the call behind the layer the rule names (the state layer, the top layer, the package's wrapper). |
| `strict-types` | Add `declare(strict_types=1);` and fix what it surfaces. |
| `controller-validates`, `controller-queries` | Move the validation into a FormRequest, and the query behind a service. |
| `client-not-to-server` | Reach the server code through a route handler, a server action or a procedure. |
| `not-to-unresolvable` | Fix the import path, or add the package it names. |
| `not-to-dev-dependency` | Move the package to `dependencies`: shipped code needs it. |
| `missing`, `stale-part`, `missing-workflow`, `stale-workflow`, `orphan-workflow` | Run `sp sync`. Never edit inside the `sloproof` markers or a generated workflow. |
| `unknown-rule` | Spell the name as the section's heading or the rule's bold title reads in the shared section, or drop it from `[rules] leave-out`. |
| `claude-md-content` | `sp sync --move-claude-md` moves its content to the `AGENTS.md` beside it. |
| `doc-grew` | A notice for the reviewer, never a failure. Keep what the change needs, written plainly, and cut what the code or another file already says; never compress the rest to save words. |
| `repeated-text` | Which file is the sentence's one home (the shared rules, *Docs*)? Keep it there and, where the other file needs it, link to it; a sentence that restates the shared rules is deleted, since every agent already reads them. |
| `broken-link` | Point the link at the file's current home, or drop it. |
| `stray-doc` | Sort it line by line: what the code already says is deleted; what is true and about one directory moves to that directory's `AGENTS.md`; a topic only some changes need becomes a skill (or a path-scoped rule under `.claude/rules/`); a reference the code can produce is generated. Then delete the file. When another party reads it, propose keeping it under `[docs] keep` with its reason (the user's call). |
| `debt-invalid`, `debt-gone` | Do what the message says; the format is in `sloproof-setup`, step 5. |
| `debt-outdated` | Ask the user to run `/sloproof-setup update`, which judges the old code by the changed rule. Never raise `rules` without judging it. |
| `skill-invalid` | Give the front matter the folder's name and a `description` of what the skill covers and when to use it: agents choose a skill by it alone. |
| `complexity` (`C901`, `PLR0913`, `PLR0915`; `complexity`, `max-params`, `max-statements`; `CyclomaticComplexity`, `ExcessiveParameterList`, `ExcessiveMethodLength`) | What steps does the function take? Give each one a name, as a function beside it; parameters that travel together are one object (a form request, a DTO), and a flag parameter is two functions. |
| `duplicate-code` | Which copy is the one the code means? Move it to where its responsibility lives (the layer, the feature, the shared kernel) and call it from both places; where the copies differ on purpose, the difference is a parameter. |
| `ignore-comment` | Delete the comment (or the `@public` or `@beta` tag knip honours) and fix what it hid, as that finding's row here says. Where it cannot be fixed in this change, ask the user to accept the finding into the baseline instead: a baseline shrinks, a comment stays. |
| `explicit-any`, `ts-ignore` | What is the real type? Take it from the library or the API layer; at an untyped boundary, take `unknown` and parse it. |
| `unsafe-html`, `unsafe-html-vue` | Render text. Where HTML must be rendered, sanitise it in one place, where it enters the app. |
| `barrel-file` | Delete the file and import from the files that define things. |
| `process-env-outside-env-modules`, `env-outside-config` | Add the variable to the env module (Next.js) or a `config/*.php` file (Laravel) and read it from there; list it in `.env.example`. |
| `server-file-without-server-only` | Add `import "server-only";` as the file's first import. If client code needs the file, the file is in the wrong place. |
| `raw-sql-interpolation` | Pass each value as a binding (`?` and an array), or say the query with the query builder. A column or table name chosen at run time comes from a fixed list in the code. |
| `tls-verification-off` | Turn verification back on. If the server's certificate is private, give the client its CA. |
| `call-without-timeout`, `call-without-timeout-vue` | Set the limit once, in the client every call goes through, as long as the slowest good answer takes, and handle the error it raises where the call's other failures are handled. A signal the caller passes (TanStack Query's) cancels a call and sets no limit: combine them with `AbortSignal.any`. In Next.js, a `fetch` with a signal is not deduplicated within a render: wrap the function that loads the data in React's `cache`. |
| `vulnerabilities` (an advisory id) | Upgrade the package to the fixed version (or the direct dependency that pulls it in), on a branch of its own; the app's E2E tests run on its pull request. |
| `secrets` | Move the value to an environment variable, listed in `.env.example`, never printing or repeating it, and tell the user to rotate it: it stays in the history. A public client key (Firebase or Maps) goes in the baseline, with the user's approval. |
| `misconfig` (`DS-…` in Dockerfiles; other Trivy ids in infrastructure files) | Do what the message says, in the file it names; for `DS-0002`, create a user and switch to it after the steps that need root. |
| `test-not-run` | Which suite runs the test? Add its `paths` to that suite, or declare the suite under `[[tests]]` in the config of the app it tests (the stack's runner, the services it needs: [config.md](config.md)) and run it with `sp test`. A test that proves no case of its own is the user's to delete. |
| `test-in-two-suites`, `suite-without-tests` | Narrow or fix the suites' `paths` until each test file sits in exactly one. |
| `cover-without-files` | Find where the files went (`git log --follow`) and name them there, or remove the pattern if they were deleted. |
| `cover-without-tests` | Is the part's name spelled as its tests' tag or folder is? Match them. A part whose tests were deleted goes from `covers`. |
| `test-without-cover` | Which part does the test prove? Give it that part's tag or folder. Where no `features` folder or addon has that name, add the part to `covers` with the files the flow relies on, in every app. |
| `test-without-assertion` | Assert what the user and the data end up with (the shared rule *A test proves the outcome*); a test that shows only that nothing raises asserts the state after it. |
| `test-fixed-wait` | Wait for what shows the step is done: in a browser or a widget, an assertion that retries on the text, the role or the URL; for a queued job or a request, run it or await it. Where the wait itself is what the test proves, set the clock (Playwright's `page.clock`, Vitest's and Jest's fake timers, Laravel's `travel`, Flutter's `tester.pump(duration)`). |
| `test-long-timeout` | What takes that long? Fix the slow step or the slow set-up, or split the flow, and leave the runner's default. |
| `tests-grew`, `mocks-added` | Notices for the reviewer, never a failure. Delete a new test whose case another one proves, and put the cases of one decision in one table. Where a test mocks code of the app's, pass the logic its values, or leave the wiring to the flow's E2E test. |
| `test-retry` | Why does it fail at times: a fixed wait, data another test changes, the clock, an outside system? Fix that and take the retry out. A test nobody can make stable is the user's to delete. |
| `test-markup-selector` | Find the element as the user does, with `getByRole`, `getByLabel` or `getByText`; where nothing the user reads tells it apart, give it a `data-testid` and use `getByTestId`. |
| `test-unretried-assertion` | Assert on the locator or the page with the assertion that retries: `toHaveText`, `toHaveValue`, `toHaveAttribute`, `toBeVisible`, `toBeChecked`, `toHaveTitle`, `toHaveURL`. |
| `test-file-deleted`, `tests-removed`, `test-skipped`, `test-focused`, `test-config-loosened`, `ci-loosened`, `ci-tests-removed` | Put the test or the step back and fix what fails. Deleting a test whose behaviour the change removes, or one not worth fixing, or a step whose suite `sloproof-tests.yml` now runs, is the user's call: ask, and with a yes, `sp check . --only tamper --update` once it reports only that deletion, and commit the baseline with the change ([config.md](config.md), *Change-scoped checks*). |
| `lint-config-loosened`, `config-loosened` | Put the setting back and fix what it hid. Turning a rule or a check off, leaving code out or raising a limit is the user's call: ask, and with a yes, `sp check . --only tamper --update` once it reports only that, committed with the change. |
| `change-too-large` (where the repository sets `[handover] max-lines`) | Which parts can merge on their own, in order (a refactor first, the feature on top, a migration before the code that reads it)? Split the branch into pull requests that each work. Only when the change cannot be split (a framework upgrade, a generated migration) ask the user to accept it, then `sp check . --only handover --update` once it reports only that, committed with the change. |
| `commit-message` | With the user's go, reword it on your own unmerged branch: `git commit --amend` for the last commit; for a `fixup!`, `GIT_SEQUENCE_EDITOR=: git rebase -i --autosquash <base>`; then force-push the branch. A Conventional Commits header naming what changed, the why in the body. |
| `pr-title`, `pr-description`, `pr-description-code`, `pr-description-long` | Edit the pull request as [handover.md](handover.md) says, with the user's go; the check runs again on the edit. A bot's title gets its prefix from the bot's config: `commit-message: prefix` or `semanticCommits`. |
| `edit-narration` | Say what the code does or why, for a reader who never saw the edit, or delete the comment: what changed belongs in the commit. |
| `placeholder-comment` | Write the code the comment stands in for, or remove the comment if nothing is missing. |
| `commented-out-code` | Delete it; git keeps the old version. |
| `long-file`, `wide-directory` | What are the parts about? Split by topic, so each new file or directory has a name a reader would search for. |
| `knip` (`exports`, `nsExports`, `types`, `nsTypes`, `files`, `enumMembers`, `namespaceMembers`, `subpaths`, `duplicates`) | Why is it exported? Delete it, or make it private. If the user may mean to keep it for later, ask first (*Ask the user*). |
| `knip` (`dependencies`, `devDependencies`, `optionalPeerDependencies`, `unlisted`, `binaries`, `unresolved`, `catalog`, `catalogReferences`) | Remove the unused package or catalog entry; add the one the code uses but `package.json` or the workspace's catalog does not list. |
| `depcruise` `no-orphans` | Delete the module, or wire it where it was meant to be used. Before deleting an "unused" file, make sure that neither the framework, by convention, nor a page or template the check cannot match to it loads it; if one does, propose adding it to `not-orphans` (the user's call). |
| Formatting (`unformatted`, `format`, Pint's fixer names) | Run the formatter: `ruff format`, `dart format`, `pint`. |
| Linter rules (`ruff`, `eslint`, `oxlint`, `biome`, `dart-analyze`, `typecheck`, `phpstan`, `actionlint`, `shellcheck`, `zizmor`; ruff's `invalid-syntax`; their fallbacks `syntax-error`, `parse-error`, `phpstan-error`) | Fix the code the rule points at; read the rule's docs when the fix is not obvious. |

When a structural fix (cycles, cross-feature, addon dependencies, splits) is a redesign the
shared rules ask about first, stop and show the user the structure before and after as a small
diagram (Mermaid or ASCII), with the files that move.

## 3. Re-run

```bash
sp check <app-dir>           # must pass
```

Outside CI the run also lowers each baseline to what the code still needs. The code and its
changed `.sloproof/*.baseline.json` belong in the same commit, made when the user asks for one. Report what was
fixed, what remains over the baseline and why, and anything you chose not to change.
