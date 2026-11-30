## Flutter standards

- **Layers:** features over what no feature owns (by default `features/<feature>/{ui,cubit,data}`
  over `core/` and `shared/`; the app's `[flutter]` layout). Layers point down; a widget reaches
  data through the state layer, never a repository; the state layer imports nothing from Flutter
  but `foundation.dart`. What no feature owns imports no feature, and a feature imports no other
  feature. (`flutter-layers`)
- **One seam per dependency:** a plugin or SDK is imported only in the wrapper that owns it
  (the app's `[flutter.seams]`). (`flutter-layers`)
- **Never trust backend data:** no `!`, `as` or `int.parse` on it; models parse defensively and
  survive a missing or renamed field.
- **One place per kind of literal:** translation keys, colours, route paths and form validators
  each live in their one file, never inline.
- **Layout follows the text direction:** `EdgeInsetsDirectional`, `AlignmentDirectional`, `start`/`end`,
  never left/right.
- **Configuration is read in one file;** no secrets in the app. A store build takes it at compile
  time (`--dart-define-from-file`), one build per environment from one commit; a web build reads
  it at start, like any web image (shared *Delivery*).
- Code is formatted and analyzer-clean. (`dart-format`, `dart-analyze`)
- **E2E tests are `integration_test` flows** against the local backend.
