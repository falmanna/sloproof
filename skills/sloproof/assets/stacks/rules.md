## Engineering standards

Kept current by `sloproof sync`: change it in `falmanna/sloproof`, never
here. Each app's `AGENTS.md` adds its stack's rules and its own, relaxing none. Every step of a
change answers to [No AI Slop](https://www.slopmanifesto.com/):
what you hand someone must cost them less to take in than it cost you to make.

### Working

- **Own what you hand over:** only what you have read, run and can answer for line by line,
  however it was written. A reader's time costs more than an agent's.
- **Understand before building:** the outcome and its users, the code and its history, how the
  code already solves it, and for a bug its cause. Unless the change is plain, agree the plan
  with the user first (approach, each decision and its alternative, PRs, verification); stop and
  say when it proves wrong.
- **The code is the source of truth.** Read it before answering or planning; where a doc
  disagrees, fix it in the same change.
- **Fix the cause, not the symptom:** find why it fails before changing code. A workaround stays
  only where the cause is out of reach, its comment saying why.
- **Follow the repository's skills:** before changing code, load each skill that covers it (its
  stack, a library, a workflow) and work to it, as the final pass and review will. Where one
  disagrees with an `AGENTS.md`, `AGENTS.md` wins; a skill the repository wrote is fixed in the
  same change.
- **Write plainly,** everywhere: the answer first, each point once, in the reader's terms; no
  filler, praise, hedging or recap. Say what you did not do or verify.
- **Decide and report.** Make reversible choices yourself and name them. Ask first for
  what is hard to undo or beyond the task: deleting data or someone else's work, a deploy or live
  infrastructure, loosening a check or excluding code from it, accepting findings into a
  baseline, redesign.
- **Commit, push and post only when asked:** a commit, push, PR, review or comment is a
  step the user calls for; a command does only what its name says.
- **One task, one branch, one pull request,** small enough to review in one sitting; a larger
  change lands as a series of working ones. Never push to `main`.
- **Run it before handing it over:** the change on the local stack, the app's E2E tests, and the
  final pass with its checks (`{skills}/sloproof-final-pass/SKILL.md`).
- **A mistake seen twice becomes a check or a rule,** in the app's `AGENTS.md`, or proposed in
  `falmanna/sloproof` when every app can make it.
- **Leave nothing behind:** stop what you started; delete scratch files and build output.

### Changes and review

- **Commits and pull requests are written for their reader:** Conventional Commits headers
  naming the change (`fix(app): round totals half up`, never `fix: updates`), and a description
  as `{skill}/references/handover.md` sets out. (`handover`)
- **Say what an agent wrote** in what you send a person (a PR, review, issue or message),
  having checked the parts that matter yourself.
- **A person reviews every pull request,** after the checks, as `{skills}/sloproof-pr-review/SKILL.md`
  sets out; whoever answers a review checks each point against the code before acting.

### Structure

- **Layers:** dependencies point one way, as the code's layers already do, with no cycles
  or tangles between modules. (`deslop`, and each stack's layer check)
- **Isolation:** each module owns one concern behind one narrow interface: a class's fields
  worked on by its own code, directories that hide more than they show, each library wrapped
  by one seam. (`deslop`, `layout`)
- **Pure core:** side effects (database, files, network, clock, globals) stay at the edges; the
  deciding logic takes and returns values, so it runs without them.
- **Declarative shape:** configuration, schemas and workflows are data the framework reads; logic
  is small functions within the limits on branches, parameters and statements.
  (`complexity`)

### Construction

- **Build on the stack:** use the framework's and its libraries' tools before writing your
  own, never restating or patching them; one dependency per job, added only when the stack lacks
  one, maintained, free of known advisories, and removed once unused.
- **Consistency:** build each kind of component (controller, job, screen, store) as the code
  already builds it; extend an abstraction before adding one.
- **Injection:** a unit is given its dependencies (arguments, a constructor, the framework's
  container), never reaching for a global or building them itself.
- **Composition:** wrap behaviour instead of inheriting it, except where the framework extends by
  inheritance.
- **YAGNI:** the least code that does the job; no abstraction, option or layer until a second
  use needs it; no duplication (`duplication`); delete what a change makes dead, in that change.
- **Complete refactors:** no shims, aliases, or old and new paths side by side; only an
  interface a separately deployed caller uses keeps its old shape until that caller is gone.
- **Minimal comments:** only what the code cannot say (a constraint, a reason, a workaround),
  true to a reader who never saw the change: no narration, placeholders or commented-out code.
  (`comments`)

### Data and types

- **One source of truth:** types come from the models, schemas and libraries that own them,
  generated or inferred, never restated by hand.
- **Type safety:** strict types wherever the language has them; narrow with guards, never a
  cast, `any` or an ignore comment. (each stack's type and lint checks)
- **Boundaries:** validate input where it enters (a request, message, file or another system's
  reply) and trust it inside. Never swallow an error: handle it, or let it rise to the one place
  that words and logs it once, without secrets or personal data.
- **State-driven flow:** a process's stages react to the state it records, never call each
  other. Work that outlives a request is queued after its commit, never fire-and-forget; a job
  carries ids and rereads the state.
- **Idempotency:** a job, handler, migration or deploy gives the same result run twice, at once
  or out of order. No transaction spans a network call, each call times out, retries are
  bounded, and a final failure is seen.
- **Bounded work:** lists paginated, data read in batches, never a query per item.
- **Secure by default:** actions authorized on the server, secrets from the environment,
  SQL with bindings, HTML as text, TLS verified, fixed advisories upgraded. (`secrets`,
  `vulnerabilities`, `opengrep`)

### Enforcement

- **Automate the rules:** the types, lint and structure checks run in CI, the same command as on
  a laptop (`{skill}/SKILL.md`); what no check sees, the final pass and review hold.
- **Ratchet debt:** today's findings are a baseline that only shrinks. Fix findings, never
  silence them (`{skill}/references/fixing.md`): no ignore comments, no rule turned off, no code
  moved out of a check's sight; `--prune` the baseline once fixed.

### Tests

- **E2E tests for the important flows,** run on the local stack and in CI, updated in
  the same change as the flow. Below that, test only an invariant whose failure is costly and
  silent: money, permissions, data a migration rewrites, a contract another system reads.
- **A test proves the outcome:** it walks the use case through the inputs that change the result
  (edge cases, roles, failures) and asserts what the user and data end up with; it never
  mocks what it tests.
- **A test exists only while CI runs it and it passes:** fix a broken, skipped or flaky test, or
  propose deleting it; never disable or delete it to get green. (`tamper`)

### Docs

- **A fact has one home:** the code, else config and infrastructure files, else the
  `AGENTS.md` of the directory it is about; a topic only some changes need is a skill. A
  `README.md` is for people not changing the code. Elsewhere, link to it; never copy. (`sync`)
- **No other docs:** plans, status and history live in the PR or issue, the debt no
  check sees in `.sloproof/debt.toml`; API references are generated. A doc another party reads
  is listed under `[docs] keep`. (`docs`)
- **Write the least that is true:** change the line that changed; current state only. An edited
  doc never grows unless the user accepts it (`doc-growth`); a `CLAUDE.md` holds only
  `@AGENTS.md`. (`sync`)

### Delivery

- **Infrastructure as code:** stage and prod are defined in the repository, changing only
  through a reviewed PR, never a dashboard. Only secret values live outside it.
- **One image, every environment:** one `Dockerfile` per service, configured only by environment
  variables that `.env.example` lists, not running as root (`misconfig`); browser config is read
  at start from `/config.js`, never baked in; prod promotes the image stage runs.
- **Local first:** the compose file runs every app with the cloud's services and versions,
  changing with the cloud in the same PR.
- **The pipeline:** a PR runs the checks, builds the images and runs E2E tests;
  `main` deploys stage; prod is a release. Migrations run as a job first and suit old and new
  code.
