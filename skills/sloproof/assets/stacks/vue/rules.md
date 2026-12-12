## Vue standards

- **A feature is private.** A feature directory (the app's `features` patterns) imports no
  other feature, and shared code (`components/`, `composables/`, `utils/`, `stores/`,
  `plugins/`, `layouts/`, `constants/`, `types/`) never imports a feature. What two features need moves to shared
  code. (`depcruise`)
- **No import cycles** (`deslop`), **no unused exports** (`knip`).
- **Auto-import only what is truly global:** Vue's own APIs and the shared `components/`. A
  feature's components and composables are imported explicitly, so the dependency graph can
  see them.
- **`<script setup lang="ts">`** in every component; no `any`, no `@ts-ignore` or
  `@ts-expect-error` (`opengrep`), no `as` on API data.
- **Server calls go through the app's one HTTP client**, wrapped in a composable per resource;
  components never call it directly. State that outlives a component lives in a Pinia store.
- **Every user-visible string is translated** in every locale in the same change; layout uses
  logical directions (`ms-`/`me-`, `start`/`end`), never left/right.
- **E2E tests drive the browser** with Playwright, against the local stack: they find elements
  by role, label or text, and check what the user sees with assertions that retry, never
  after a fixed wait. (`tamper`)
