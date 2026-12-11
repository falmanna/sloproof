## Node standards

- **Layers point down:** the directories the app orders in `layers` import only those below
  them; a feature directory imports no other feature, and shared code (`lib/`, `utils/`,
  `constants/`, `types/`) imports no feature. (`depcruise`)
- **One seam per dependency:** a queue, database driver, HTTP client or SDK is imported only in
  the module that wraps it (the app's `[node.seams]`). (`depcruise`)
- **No import cycles** (`deslop`), **no unused exports** (`knip`).
- **Runtime imports are dependencies, not devDependencies**, so a production install has them.
  (`depcruise`)
- **Types are strict:** no `any`, no `@ts-ignore` or `@ts-expect-error` (`opengrep`). The app's
  ESLint config is clean. (`eslint`)
- **E2E tests drive the app through its entry point** (the HTTP API, the queue, the command
  line) against the local stack.
