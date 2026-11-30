## Laravel standards

- **Layers point down:** controllers → services → models, with a repository between services
  and models only for a query several services share. Nothing below `Http`
  knows it; models know no service or repository. (`laravel-layers`)
- **Thin controllers:** a controller authorizes, hands a FormRequest's validated data to a
  service, and returns an API Resource. No inline validation, no `DB::`. (`laravel-layers`)
- **One seam per dependency:** a facade or SDK the app wraps (storage, payments, SMS) is used
  only through its wrapper (the app's `[laravel.seams]`). (`laravel-layers`)
- **Eloquent, eager:** query through models and relationships; no raw SQL where Eloquent can
  say it, and raw SQL takes bindings, never an interpolated variable (`opengrep`); eager-load
  what a response uses; paginate anything that grows.
- **Configuration is read with `config()`;** `env()` only in `config/`. (`opengrep`)
- **Long work is queued:** exports, mail, notifications and imports are `ShouldQueue` jobs that
  are safe to run twice.
- **Types are strict:** `declare(strict_types=1)` in every file (`laravel-layers`); typed
  parameters, returns and properties; Larastan clean at the app's level (`phpstan`).
- **Schema changes are migrations.**
- Code is formatted by Pint. (`pint`)
- **E2E tests call the HTTP API** (Pest feature tests through the routes) against the database
  engine the local stack runs, never SQLite.
