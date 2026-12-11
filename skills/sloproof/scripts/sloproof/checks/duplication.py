"""`duplication`: code repeated across the app's source, found by jscpd.

Each copy is a finding in its own file, so a baseline keeps both sides and fixing either one
lowers it. Tests and generated files are left out: a test may repeat its setup on purpose.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from ..context import SKIP_DIRS, App, run
from ..diagnostics import Diagnostic, ToolError, relative
from ..toolchain import node_tool
from . import layout

FORMATS = {
    "odoo": ["python"],
    "laravel": ["php"],
    "react": ["typescript", "tsx", "javascript", "jsx"],
    "vue": ["vue", "typescript", "javascript"],
    "nextjs": ["typescript", "tsx", "javascript", "jsx"],
    "node": ["typescript", "javascript"],
    "flutter": ["dart"],
}
TESTS = ["**/tests/**", "**/test/**", "**/*.test.*", "**/*.spec.*", "**/*_test.dart"]
MIN_TOKENS = 100
"""An upper limit with no published basis: twice jscpd's default of 50 tokens, so only a long
copy counts."""


def parse(data: dict, root: Path) -> list[Diagnostic]:
    diagnostics = []
    for clone in data.get("duplicates", []):
        sides = (clone["firstFile"], clone["secondFile"])
        for here, there in (sides, sides[::-1]):
            diagnostics.append(
                Diagnostic(
                    relative(here["name"], root),
                    "duplicate-code",
                    f"{clone['lines']} lines repeat"
                    f" {relative(there['name'], root)}:{there['start']}-{there['end']}",
                    here["start"],
                )
            )
    return diagnostics


def check(app: App) -> list[Diagnostic]:
    section = app.section("duplication")
    targets = [r for r in layout.roots(app) if (app.dir / r).exists()]
    if not targets:
        return []
    ignored = [f"**/{d}/**" for d in sorted(SKIP_DIRS)] + layout.excluded(app) + TESTS
    with tempfile.TemporaryDirectory() as out:
        cmd = [
            *node_tool("jscpd"),
            "--silent",
            "--absolute",
            "--reporters",
            "json",
            "--output",
            out,
            "--format",
            ",".join(FORMATS[app.stack]),
            "--min-tokens",
            str(section.get("min-tokens", MIN_TOKENS)),
            "--ignore",
            ",".join([*ignored, *section.get("exclude", [])]),
            *targets,
        ]
        run(cmd, app.dir, {0})
        report = Path(out) / "jscpd-report.json"
        if not report.exists():
            raise ToolError("jscpd wrote no report")
        return parse(json.loads(report.read_text(encoding="utf-8")), app.dir)
