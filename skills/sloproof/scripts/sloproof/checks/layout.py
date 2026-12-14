"""`long-file` and `wide-directory`, from deslop-please: a reader scrolls through a
file and lists a directory, so each has a most it can hold. Language-agnostic: a
stack only says which files are source and which are generated."""

from __future__ import annotations

import fnmatch
import os
from pathlib import Path

from ..context import SKIP_DIRS, App
from ..diagnostics import Diagnostic, ToolError

MAX_LINES = 2_000
"""An upper limit with no published basis: twice pylint's default of 1,000 lines a module."""
MAX_ENTRIES = 30
"""An upper limit with no published basis: twice the 15 that deslop-please allows."""


STACKS = {
    "odoo": {"extensions": [".py"], "roots": ["."], "exclude": ["**/migrations/**"]},
    "react": {
        "extensions": [".ts", ".tsx", ".js", ".jsx"],
        "roots": ["src"],
        "exclude": ["**/*.gen.ts", "**/*.d.ts"],
    },
    "vue": {
        "extensions": [".ts", ".js", ".vue"],
        "roots": ["src"],
        "exclude": ["**/*.d.ts"],
    },
    "nextjs": {
        "extensions": [".ts", ".tsx", ".js", ".jsx"],
        "roots": ["src"],
        "exclude": ["**/*.d.ts"],
    },
    "node": {
        "extensions": [".ts", ".mts", ".cts", ".js", ".mjs", ".cjs"],
        "roots": ["src"],
        "exclude": ["**/*.d.ts", "**/*.d.mts", "**/*.d.cts"],
    },
    "laravel": {
        "extensions": [".php"],
        "roots": ["app", "routes", "database", "resources/views", "tests"],
        "exclude": ["database/migrations/**"],
    },
    "flutter": {
        "extensions": [".dart"],
        "roots": ["lib", "test"],
        "exclude": [
            "**/*.g.dart",
            "**/*.freezed.dart",
            "**/*.gr.dart",
            "**/*.mocks.dart",
            "**/generated/**",
            "lib/l10n/**",
        ],
    },
}


def roots(app: App) -> list[str]:
    """Where the app's source lives: the `[layout] roots` it names, else its stack's."""
    defaults = STACKS.get(app.stack, {"roots": ["."]})
    return app.section("layout").get("roots", defaults["roots"])


def sources(app: App) -> list[str]:
    """The roots that exist. With none, a check would read nothing and pass, so it fails."""
    found = [root for root in roots(app) if (app.dir / root).exists()]
    if not found:
        raise ToolError(
            f"no {app.stack} source: none of {', '.join(roots(app))} exists;"
            f" set `[{app.stack}.layout] roots`"
        )
    return found


def excluded(app: App) -> list[str]:
    """Generated and migration files no check reads as source: the stack's, plus the app's
    `[layout] exclude`."""
    return STACKS.get(app.stack, {}).get("exclude", []) + app.section("layout").get("exclude", [])


def kept(app: App, found: list[Diagnostic]) -> list[Diagnostic]:
    """The findings outside the excluded paths, for a tool that does not leave them all out."""
    patterns = excluded(app)
    return [d for d in found if not any(matches(d.path, p) for p in patterns)]


def _addons_path(app: App, directory: str, entries: set[str]) -> bool:
    """An Odoo addons directory: Odoo's addons path needs its addons side by side."""
    base = app.dir / directory
    return app.stack == "odoo" and any((base / e / "__manifest__.py").is_file() for e in entries)


def check(app: App) -> list[Diagnostic]:
    defaults = STACKS.get(app.stack, {"extensions": []})
    own = app.section("layout")
    extensions = tuple(own.get("extensions", defaults["extensions"]))
    exclude = excluded(app)
    max_lines = own.get("max-lines", MAX_LINES)
    max_entries = own.get("max-entries", MAX_ENTRIES)

    files: list[str] = []
    for root in sources(app):
        files.extend(_sources(app.dir, app.dir / root, extensions, exclude))

    diagnostics = []
    for path in files:
        lines = _line_count(app.dir / path)
        if lines > max_lines:
            diagnostics.append(
                Diagnostic(
                    path,
                    "long-file",
                    f"{lines} lines, over {max_lines}: split it by what its parts are about",
                )
            )

    members: dict[str, set[str]] = {}
    for path in files:
        parts = path.split("/")
        for depth in range(len(parts)):
            directory = "/".join(parts[:depth]) or "."
            members.setdefault(directory, set()).add(parts[depth])
    for directory, entries in sorted(members.items()):
        if len(entries) > max_entries and not _addons_path(app, directory, entries):
            diagnostics.append(
                Diagnostic(
                    directory,
                    "wide-directory",
                    f"{len(entries)} entries, over {max_entries}: group them in directories by topic",
                )
            )
    return diagnostics


def _sources(app_dir: Path, root: Path, extensions: tuple[str, ...], exclude: list[str]):
    for current, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        for name in sorted(names):
            if not name.endswith(extensions):
                continue
            rel = (Path(current) / name).relative_to(app_dir).as_posix()
            if not any(matches(rel, pattern) for pattern in exclude):
                yield rel


def matches(path: str, pattern: str) -> bool:
    """A glob where `*` crosses directories and a leading `**/` also matches at the top."""
    if fnmatch.fnmatchcase(path, pattern):
        return True
    return pattern.startswith("**/") and fnmatch.fnmatchcase(path, pattern[3:])


def _line_count(path: Path) -> int:
    with path.open("rb") as handle:
        return sum(1 for _ in handle)
