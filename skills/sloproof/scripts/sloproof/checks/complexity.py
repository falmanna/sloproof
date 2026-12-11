"""`complexity`: functions too complex to read at once, held to the same limits in every stack.

- Odoo: ruff's complexity rules (`C901`, `PLR0913`, `PLR0915`).
- React, Vue, Next.js, Node: our own pinned ESLint with only ESLint's size rules, never the app's
  config, so every app is measured the same way, `.vue` files included.
- Laravel: PHPMD's code-size rules.
- Flutter: our own Dart program (`deslop/extractors/dart/bin/complexity.dart`), which measures
  as ESLint does and reports under ESLint's rule names.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

from ..context import SKIP_DIRS, App, assets_dir, run
from ..deslop.extract import HERE as EXTRACTORS
from ..diagnostics import Diagnostic, ToolError, relative
from ..toolchain import dart_program, node_home, node_tool, php_tool, python_tool
from . import layout, tools

LIMITS = {"max-complexity": 15, "max-params": 10, "max-statements": 100}
"""Branches, parameters and statements per function. Branches: the most NIST SP 500-235 reports
used successfully. The others have no published basis, so they are upper limits that flag only the
extreme: twice pylint's defaults (5 parameters, 50 statements)."""
PHP_METHOD_LINES = 200
"""PHPMD counts a method's lines, not its statements: twice its default of 100, as above."""


def limits(app: App) -> dict[str, int]:
    return {**LIMITS, **app.section("complexity")}


def check(app: App) -> list[Diagnostic]:
    if app.stack == "odoo":
        return _ruff(app)
    if app.stack == "laravel":
        return _phpmd(app)
    if app.stack == "flutter":
        return _dart(app)
    return _eslint(app)


def _ruff(app: App) -> list[Diagnostic]:
    limit = limits(app)
    cmd = [
        *python_tool("ruff"),
        "check",
        ".",
        "--output-format=json",
        "--no-cache",
        "--exit-zero",
        "--config",
        str(app.config_file("ruff.toml")),
        "--select",
        "C901,PLR0913,PLR0915",
        *(arg for pattern in layout.excluded(app) for arg in ("--extend-exclude", pattern)),
        "--config",
        f"lint.mccabe.max-complexity = {limit['max-complexity']}",
        "--config",
        f"lint.pylint.max-args = {limit['max-params']}",
        "--config",
        f"lint.pylint.max-statements = {limit['max-statements']}",
    ]
    return tools.parse_ruff(run(cmd, app.dir, {0}).stdout, app.dir)


def parse_eslint(text: str, root: Path) -> list[Diagnostic]:
    return [d for d in tools.parse_eslint(text, root) if d.rule != "parse-error"]


def _eslint(app: App) -> list[Diagnostic]:
    targets = [r for r in layout.roots(app) if (app.dir / r).exists()]
    if not targets:
        return []
    config = node_home() / "complexity.config.mjs"
    shutil.copyfile(assets_dir() / "complexity" / "eslint.config.mjs", config)
    cmd = [*node_tool("eslint"), "--config", str(config), "--no-inline-config", "--format", "json"]
    for pattern in [*(f"**/{d}/**" for d in sorted(SKIP_DIRS)), *layout.excluded(app)]:
        cmd += ["--ignore-pattern", pattern]
    env = {"SLOPROOF_COMPLEXITY": json.dumps(limits(app))}
    return parse_eslint(run([*cmd, *targets], app.dir, {0, 1}, env).stdout, app.dir)


def parse_dart(text: str, limit: dict[str, int]) -> list[Diagnostic]:
    """The Dart program's measures held to the limits, worded as ESLint words them."""
    try:
        functions = json.loads(text)
    except json.JSONDecodeError as error:
        raise ToolError(f"the Dart complexity program printed no JSON: {text[:500]}") from error
    diagnostics = []
    for f in functions:
        for rule, measure, what in (
            ("complexity", "complexity", "a complexity of"),
            ("max-params", "params", "too many parameters:"),
            ("max-statements", "statements", "too many statements:"),
        ):
            allowed = limit[rule if rule != "complexity" else "max-complexity"]
            if f[measure] > allowed:
                message = f"`{f['name']}` has {what} {f[measure]}. Maximum allowed is {allowed}."
                diagnostics.append(Diagnostic(f["file"], rule, message, f["line"]))
    return diagnostics


def _dart(app: App) -> list[Diagnostic]:
    targets = [r for r in layout.roots(app) if (app.dir / r).exists() and r != "test"]
    if not targets:
        return []
    program = dart_program(app, EXTRACTORS / "dart", "complexity")
    found = parse_dart(run([*program, str(app.dir), *targets], app.dir, {0}).stdout, limits(app))
    excluded = layout.excluded(app)
    return [d for d in found if not any(layout.matches(d.path, p) for p in excluded)]


def parse_phpmd(text: str, root: Path) -> list[Diagnostic]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise ToolError(f"phpmd printed no JSON: {text.strip()[:500]}") from error
    if data.get("errors") and not data.get("files"):
        raise ToolError(f"phpmd failed: {data['errors'][0].get('message')}"[:2000])
    return [
        Diagnostic(
            relative(file["file"], root),
            violation["rule"],
            violation["description"].strip(),
            violation.get("beginLine"),
        )
        for file in data.get("files", [])
        for violation in file["violations"]
    ]


def _phpmd(app: App) -> list[Diagnostic]:
    targets = [
        r
        for r in layout.roots(app)
        if (app.dir / r).exists() and r not in ("tests", "resources/views")
    ]
    if not targets:
        return []
    limit = limits(app)
    ruleset = (assets_dir() / "complexity" / "phpmd.xml").read_text(encoding="utf-8")
    for key, value in {
        "max-complexity": limit["max-complexity"],
        "max-params": limit["max-params"],
        "max-lines": PHP_METHOD_LINES,
    }.items():
        ruleset = ruleset.replace("{" + key + "}", str(value))
    excluded = [*(f"*/{d}/*" for d in sorted(SKIP_DIRS)), *layout.excluded(app)]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "phpmd.xml"
        path.write_text(ruleset, encoding="utf-8")
        cmd = [*php_tool("phpmd"), "analyze", *targets, "--format", "json", "--ruleset", str(path)]
        for pattern in excluded:
            cmd += ["--exclude", pattern]
        # PDepend, which PHPMD measures with, caches under XDG_CACHE_HOME and serves a rewritten
        # method's old metrics while an unchanged file extends or uses its class: each run gets
        # an empty cache of its own.
        result = run(cmd, app.dir, {0, 2}, {"XDG_CACHE_HOME": tmp})
    return parse_phpmd(result.stdout, app.dir)
