"""`deslop`: deep modules and narrow interfaces, the same four rules for every stack.

- `module-cycle`: sibling modules (directories, files) that use each other in a circle.
- `tangle`: things (types, free functions) that know each other in a circle, across modules or
  more of them than a reader holds in mind.
- `field-leak`: code outside a class working on a field the class otherwise keeps to itself.
- `shallow-module`: a directory that shows about as many functions as it hides, in lists longer
  than a reader holds in mind.

Each stack's extractor describes the code in that language's own analyzer (the TypeScript
compiler, PHPStan with Larastan, the Dart analyzer, Python's ast with Odoo's models); the rules
here read only that description, so a rule means the same in every stack. A port of
[deslop-please](https://github.com/deterministic-machines/deslop-please), under its MIT
license (`LICENSE-deslop-please`).

    [deslop]
    rules = ["module-cycle", "tangle"]     # the rules to run; default all four
    exclude = ["src/legacy/**"]            # code neither checked nor counted as a use
    composition-roots = ["src/lib/db.ts"]  # files that wire the app: what they use counts for nothing
"""

from __future__ import annotations

from dataclasses import replace
from fnmatch import fnmatchcase

from ..context import App
from ..diagnostics import Diagnostic, ToolError
from . import extract, graph, rules
from .model import Model
from .report import RULES


def check(app: App) -> list[Diagnostic]:
    config = app.section("deslop")
    wanted = config.get("rules", list(RULES))
    unknown = sorted(set(wanted) - set(RULES))
    if unknown:
        raise ToolError(f"[deslop] rules: unknown {', '.join(unknown)}; known: {', '.join(RULES)}")
    model = extract.model(app)
    roots = [
        *config.get("composition-roots", []),
        *app.section(app.stack).get("composition-roots", []),
    ]
    _leave_out(model, config.get("exclude", []), roots)
    return [_diagnostic(f) for f in findings(model, wanted)]


def findings(model: Model, wanted=RULES) -> list[rules.Finding]:
    built = graph.build(model)
    found = []
    if "module-cycle" in wanted:
        found += rules.module_cycles(model)
    if "tangle" in wanted:
        found += rules.tangles(model, built)
    if "field-leak" in wanted:
        found += rules.field_leaks(model, built)
    if "shallow-module" in wanted:
        found += rules.shallow_modules(model, built)
    return sorted(found, key=lambda f: (RULES.index(f.rule), f.key))


def _leave_out(model: Model, exclude: list[str], roots: list[str]) -> None:
    """Drops excluded code, with what it uses and what uses it, and what composition roots use."""

    def matches(path: str | None, patterns: list[str]) -> bool:
        return bool(path) and any(fnmatchcase(path, p) or path == p for p in patterns)

    model.references = [
        r for r in model.references if not matches(r.file, exclude) and not matches(r.file, roots)
    ]
    _drop_items(model, {i for i, item in enumerate(model.items) if matches(item.file, exclude)})


def _drop_items(model: Model, gone: set[int]) -> None:
    """The model without the items `gone` and the references to them, its indexes renumbered."""
    kept = [i for i in range(len(model.items)) if i not in gone]
    index = {old: new for new, old in enumerate(kept)}

    def moved(item: int | None) -> int | None:
        return None if item is None else index.get(item)

    model.items = [replace(model.items[i], parent=moved(model.items[i].parent)) for i in kept]
    model.references = [
        replace(r, item=index[r.item], holder=moved(r.holder))
        for r in model.references
        if r.item in index
    ]
    model.wrappers = {
        index[item]: replace(
            wrapper,
            target=moved(wrapper.target),
            fields=[index[f] for f in wrapper.fields if f in index],
            lent=[index[f] for f in wrapper.lent if f in index],
            copied=[index[f] for f in wrapper.copied if f in index],
        )
        for item, wrapper in model.wrappers.items()
        if item in index
    }


def _diagnostic(finding: rules.Finding) -> Diagnostic:
    path, line = finding.anchor
    message = "\n".join([finding.message, *(f"  {note}" for note in finding.notes)])
    return Diagnostic(path, finding.rule, message, line)
