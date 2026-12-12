## React standards

- **A feature is private.** `features/<feature>/` imports no other feature, and shared code
  (`components/`, `lib/`, `hooks/`, `stores/`, `constants/`, `types/`, `utils/`) never imports a feature.
  What two features need moves to the shared directory of its kind. (`depcruise`)
- **No import cycles** (`deslop`), **no unused exports** (`knip`), **no barrel files**
  (`opengrep`).
- **Server state is TanStack Query**, in the feature's API hooks over the app's one HTTP client.
  Never `fetch` in a component, never fetch in `useEffect`.
- **Routes are thin:** a route file mounts a screen; the logic lives in the feature.
- **Types are strict.** No `any`, no `@ts-ignore` or `@ts-expect-error` (`opengrep`), no `as` on
  API data; infer from the libraries and the API layer.
- **Reuse before building:** a generic piece (a button, a table) lives in `components/ui/` and
  takes its data and translated labels from the caller.
- **Every user-visible string is translated**, in every locale in the same change; layout uses
  logical directions (`ms-`/`me-`, `start`/`end`), never left/right.
- **E2E tests drive the browser** with Playwright, against the local stack: they find elements
  by role, label or text, and check what the user sees with assertions that retry, never
  after a fixed wait. (`tamper`)
