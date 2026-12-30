"""Which checks each stack runs, in order."""

import os
from concurrent.futures import ThreadPoolExecutor

from .. import deslop, sync
from ..context import App
from ..diagnostics import Diagnostic, ToolError
from . import (
    comments,
    complexity,
    debt,
    docs,
    duplication,
    flutter_layers,
    growth,
    handover,
    laravel_layers,
    layout,
    odoo_addons,
    opengrep,
    security,
    suite_coverage,
    tamper,
    testing,
    tools,
)

STACKS = {
    "odoo": {
        "layout": layout.check,
        "ruff": tools.ruff,
        "ruff-format": tools.ruff_format,
        "complexity": complexity.check,
        "duplication": duplication.check,
        "opengrep": opengrep.check,
        "odoo-addons": odoo_addons.check,
        "deslop": deslop.check,
    },
    "laravel": {
        "layout": layout.check,
        "pint": tools.pint,
        "phpstan": tools.phpstan,
        "complexity": complexity.check,
        "duplication": duplication.check,
        "opengrep": opengrep.check,
        "laravel-layers": laravel_layers.check,
        "deslop": deslop.check,
    },
    "react": {
        "layout": layout.check,
        "typecheck": tools.typecheck,
        "eslint": tools.eslint,
        "oxlint": tools.oxlint,
        "biome": tools.biome,
        "depcruise": tools.depcruise,
        "knip": tools.knip,
        "complexity": complexity.check,
        "duplication": duplication.check,
        "opengrep": opengrep.check,
        "deslop": deslop.check,
    },
    "vue": {
        "layout": layout.check,
        "typecheck": tools.typecheck,
        "eslint": tools.eslint,
        "oxlint": tools.oxlint,
        "biome": tools.biome,
        "depcruise": tools.depcruise,
        "knip": tools.knip,
        "complexity": complexity.check,
        "duplication": duplication.check,
        "opengrep": opengrep.check,
        "deslop": deslop.check,
    },
    "nextjs": {
        "layout": layout.check,
        "typecheck": tools.typecheck,
        "eslint": tools.eslint,
        "oxlint": tools.oxlint,
        "biome": tools.biome,
        "depcruise": tools.depcruise,
        "knip": tools.knip,
        "complexity": complexity.check,
        "duplication": duplication.check,
        "opengrep": opengrep.check,
        "deslop": deslop.check,
    },
    "node": {
        "layout": layout.check,
        "typecheck": tools.typecheck,
        "eslint": tools.eslint,
        "oxlint": tools.oxlint,
        "biome": tools.biome,
        "depcruise": tools.depcruise,
        "knip": tools.knip,
        "complexity": complexity.check,
        "duplication": duplication.check,
        "opengrep": opengrep.check,
        "deslop": deslop.check,
    },
    "flutter": {
        "layout": layout.check,
        "dart-format": tools.dart_format,
        "dart-analyze": tools.dart_analyze,
        "complexity": complexity.check,
        "duplication": duplication.check,
        "opengrep": opengrep.check,
        "flutter-layers": flutter_layers.check,
        "deslop": deslop.check,
    },
    "platform": {
        "sync": sync.check,
        "docs": docs.check,
        "debt": debt.check,
        "suites": suite_coverage.check,
        "test-code": testing.check,
        "test-growth": growth.check,
        "doc-growth": docs.growth,
        "actionlint": tools.actionlint,
        "shellcheck": tools.shellcheck,
        "zizmor": tools.zizmor,
        "vulnerabilities": security.vulnerabilities,
        "secrets": security.secrets,
        "misconfig": security.misconfig,
        "tamper": tamper.check,
        "comments": comments.check,
        "handover": handover.check,
    },
}

SCOPES = {"vulnerabilities": security.vulnerability_scope}
"""Checks that hold a change only to the files it touches, when it touches any: the paths in
scope, or None for all. `--update` always sees everything."""

CHANGES = {"tamper", "comments", "handover", "doc-growth", "test-growth"}
"""Checks that read only the change against its base. What the user accepts in one holds only in
the change that commits the baseline: an allowance left from an earlier change counts for
nothing, so no later change inherits it."""

NOTICES = {"doc-growth", "test-growth"}
"""Checks whose findings a reviewer weighs rather than a rule settles: they are shown, never fail
the run and have no baseline."""


def results(runs: list[tuple[App, str, str]]) -> dict[str, list[Diagnostic] | ToolError]:
    """What each (app, check, label) finds, or why it could not run, by label. The checks run side
    by side, one per core, and all end before the caller writes a baseline in the tree they read."""

    def result(run: tuple[App, str, str]) -> list[Diagnostic] | ToolError:
        app, name, _ = run
        try:
            return STACKS[app.stack][name](app)
        except ToolError as error:
            return error

    with ThreadPoolExecutor(os.cpu_count()) as pool:
        return dict(zip([label for *_, label in runs], pool.map(result, runs), strict=True))
