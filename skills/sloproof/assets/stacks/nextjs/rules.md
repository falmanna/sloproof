## Next.js standards

- **A feature is full stack and private.** `features/<feature>/` holds its client code and its
  `server/`; another feature imports only its public files (`index.ts`, `server/index.ts`,
  `shared.ts`), and the shared kernel (`components/`, `hooks/`, `store/`, `lib/`) imports no
  feature, except the composition roots the app names. (`depcruise`)
- **Server code stays on the server.** Client code never imports a feature's `server/` or
  `worker/`; it reaches them through a route handler, a server action or a procedure
  (`depcruise`). Server files carry `import "server-only"` (`opengrep`).
- **No import cycles** (`deslop`), except through the app's `composition-roots`, **and no unused
  exports** (`knip`).
- **One seam per dependency:** a queue, logger, ORM dialect or SDK is imported only in the module
  that wraps it (the app's `[nextjs.seams]`) (`depcruise`); `process.env` is read only in the env
  modules (`opengrep`).
- **Route handlers and pages compose; they hold no business logic.** Data access goes through
  the request's access-controlled client, never a raw one.
- **Runtime imports are dependencies, not devDependencies**, so a production install has them.
  (`depcruise`)
- **Types are strict:** no `any`, no `@ts-ignore` or `@ts-expect-error` (`opengrep`). The app's
  own linter is clean. (`eslint`, `oxlint` or `biome`)
- **E2E tests drive the browser** with Playwright, against the local stack: they find elements
  by role, label or text, and check what the user sees with assertions that retry, never
  after a fixed wait. (`test-code`)
