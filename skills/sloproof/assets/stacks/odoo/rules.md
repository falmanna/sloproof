## Odoo standards

- **Addons depend downward only.** An addon uses a model, XML id or module only from addons in
  its `depends`, and lists every addon it imports directly. A generic addon never learns a
  product's model or name: the product addon extends it, registers itself, or reacts to its
  events. (`odoo-addons`)
- **Extend, never patch.** Change a model or view by `_inherit` from the addon that needs the
  change. Third-party addons are pinned requirements, never copied or edited.
- **Every public model method is an RPC endpoint.** Helpers are `_`-prefixed or `@api.private`;
  button and `action_*` methods stay public and check access themselves, and a controller
  checks authorization itself, on top of access and record rules.
- **The ORM, in batches.** No SQL where the ORM can say it; never `env.cr.execute` with a
  formatted string (`ruff`). Batch reads with prefetch, `read_group` and one `search`.
  `sudo()` only with a reason, on the narrowest recordset.
- **Data changes ship with the module:** XML/CSV data, access rows and record rules in the
  addon; data migrations in `migrations/<version>/`. A model, field, security or data change
  needs a module upgrade, not a restart.
- **User-visible strings** go through `_()` with named placeholders.
- **E2E tests are `HttpCase` tours** of the important flows, in the addon's `tests/`; after the
  tour, the test asserts the records it left.
