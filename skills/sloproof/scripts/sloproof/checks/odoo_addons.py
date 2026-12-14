"""The dependency direction between Odoo addons.

Odoo couples addons through model names (`env['x.y']`, `fields.Many2one('x.y')`,
`_inherit`, XML `model=` and `ref=`), not only through imports, so an import
checker misses most of it. This check maps every model to the local addon that
defines it and reports each use of a model, XML id or Python module from a local
addon outside the user's `depends` closure: code that works only because some
other addon happens to be installed, or an upward dependency in disguise.

Rules:
- `addon-dependency`: uses a model, XML id or module of an addon it does not depend on.
- `addon-undeclared-import`: imports `odoo.addons.X` with X only reached through other addons.
- `addon-cycle`: the manifests' `depends` form a cycle.
- `addon-upward-name`: names, in a Python string, an addon that depends on it: a hand-kept list
  of the addons built on it, which each new one must edit to join (a whole name, a path segment
  or a dotted part; docstrings left out).
"""

from __future__ import annotations

import ast
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..context import SKIP_DIRS, App
from ..deslop.odoo import class_attr, strings
from ..diagnostics import Diagnostic, ToolError

RELATION_FIELDS = {"Many2one", "One2many", "Many2many"}
WORD = re.compile(r"\W+")
"""What separates the names in a string: an addon is named whole, or as a path or dotted part."""
XML_PATTERNS = [
    ("model", re.compile(r'\bmodel="([a-z_][\w.]*)"')),
    ("model", re.compile(r'<field\s+name="(?:model|res_model)"[^>]*>\s*([a-z_][\w.]*)\s*<')),
    ("xmlid", re.compile(r'\bref="([a-z_]\w*)\.[\w.]+"')),
    ("xmlid", re.compile(r"""\bref\(\s*['"]([a-z_]\w*)\.[\w.]+['"]""")),
]


@dataclass
class Addon:
    name: str
    dir: Path
    depends: list[str]
    models: set[str] = field(default_factory=set)
    closure: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class Use:
    kind: str  # model | xmlid | import
    target: str
    path: Path
    line: int | None


def check(app: App) -> list[Diagnostic]:
    addons = discover(app)
    if not addons:
        raise ToolError("no Odoo addon (a directory with __manifest__.py) under the app")
    diagnostics = _cycles(app, addons)
    for addon in addons.values():
        addon.closure = _closure(addon.name, addons)
    owners: dict[str, set[str]] = {}
    for addon in addons.values():
        for model in addon.models:
            owners.setdefault(model, set()).add(addon.name)

    for addon in addons.values():
        for use in _uses(addon):
            diagnostic = _judge(app, addon, use, addons, owners)
            if diagnostic:
                diagnostics.append(diagnostic)
    # A line `addon-dependency` already reports is one finding, not two.
    reported = {(d.path, d.line) for d in diagnostics}
    names = _upward_names(app, addons)
    return diagnostics + [d for d in names if (d.path, d.line) not in reported]


def _upward_names(app: App, addons: dict[str, Addon]):
    """Each string in an addon's Python that names an addon above it: one that depends on it,
    directly or not, and that it does not depend on."""
    for addon in addons.values():
        above = {
            other.name
            for other in addons.values()
            if addon.name in other.closure and other.name not in addon.closure
        }
        for path in _python_files(addon) if above else ():
            tree = _parse(path)
            for node in _strings(tree) if tree else ():
                for higher in sorted(above & set(WORD.split(node.value))):
                    yield Diagnostic(
                        path_of(app, path),
                        "addon-upward-name",
                        f"`{addon.name}` names `{higher}`, which depends on it: a lower addon "
                        "never lists the addons built on it",
                        node.lineno,
                    )


def _strings(tree: ast.Module):
    """The string literals of a module, its docstrings left out."""
    documented = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, documented)
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstrings
    ]


def discover(app: App) -> dict[str, Addon]:
    roots = [app.dir / r for r in app.section("odoo").get("addons", ["."])]
    addons: dict[str, Addon] = {}
    for root in roots:
        for current, dirs, names in os.walk(root):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
            if "__manifest__.py" in names:
                path = Path(current)
                manifest = ast.literal_eval((path / "__manifest__.py").read_text(encoding="utf-8"))
                addon = Addon(path.name, path, list(manifest.get("depends", [])))
                addon.models = _defined_models(addon)
                addons[addon.name] = addon
                dirs[:] = []
    return addons


def _python_files(addon: Addon):
    for current, dirs, names in os.walk(addon.dir):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and d != "migrations")
        for name in sorted(names):
            if name.endswith(".py"):
                yield Path(current) / name


def _parse(path: Path) -> ast.Module | None:
    try:
        return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except SyntaxError:
        return None


def _defined_models(addon: Addon) -> set[str]:
    models = set()
    for path in _python_files(addon):
        tree = _parse(path)
        for node in ast.walk(tree) if tree else ():
            if isinstance(node, ast.ClassDef):
                names = strings(class_attr(node, "_name"))
                inherited = set(strings(class_attr(node, "_inherit")))
                models.update(n for n in names if n not in inherited)
    return models


def _is_env(node) -> bool:
    return (isinstance(node, ast.Name) and node.id == "env") or (
        isinstance(node, ast.Attribute) and node.attr == "env"
    )


def _uses(addon: Addon):
    for path in _python_files(addon):
        tree = _parse(path)
        for node in ast.walk(tree) if tree else ():
            yield from _python_uses(node, path)
    for current, dirs, names in os.walk(addon.dir):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in sorted(names):
            if name.endswith(".xml"):
                yield from _xml_uses(Path(current) / name)


def _python_uses(node, path: Path):
    line = getattr(node, "lineno", None)
    if isinstance(node, ast.Subscript) and _is_env(node.value):
        for model in strings(node.slice):
            yield Use("model", model, path, line)
    elif isinstance(node, ast.Call):
        yield from _call_uses(node, path)
    elif isinstance(node, ast.ClassDef):
        yield from _class_uses(node, path)
    elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
        parts = node.module.split(".")
        names = [parts[2]] if len(parts) > 2 else [alias.name for alias in node.names]
        if parts[:2] == ["odoo", "addons"]:
            yield from (Use("import", name, path, line) for name in names)
    elif isinstance(node, ast.Import):
        for alias in node.names:
            parts = alias.name.split(".")
            if parts[:2] == ["odoo", "addons"] and len(parts) > 2:
                yield Use("import", parts[2], path, line)


def _call_uses(node: ast.Call, path: Path):
    """A relational field's comodel, and `env.ref`'s addon."""
    func = node.func
    name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
    first = strings(node.args[0]) if node.args else []
    if name in RELATION_FIELDS:
        named = [m for k in node.keywords if k.arg == "comodel_name" for m in strings(k.value)]
        for model in first + named:
            yield Use("model", model, path, node.lineno)
    elif name == "ref" and isinstance(func, ast.Attribute) and _is_env(func.value):
        for xmlid in first:
            if "." in xmlid:
                yield Use("xmlid", xmlid.split(".", 1)[0], path, node.lineno)


def _class_uses(node: ast.ClassDef, path: Path):
    """The models a class extends: `_inherit`, and the keys of `_inherits`."""
    for model in strings(class_attr(node, "_inherit")):
        yield Use("model", model, path, node.lineno)
    inherits = class_attr(node, "_inherits")
    for key in inherits.keys if isinstance(inherits, ast.Dict) else []:
        for model in strings(key):
            yield Use("model", model, path, node.lineno)


def _xml_uses(path: Path):
    text = path.read_text(encoding="utf-8", errors="replace")
    for number, line in enumerate(text.splitlines(), start=1):
        for kind, pattern in XML_PATTERNS:
            for match in pattern.finditer(line):
                yield Use(kind, match.group(1), path, number)


def _judge(app, addon: Addon, use: Use, addons, owners) -> Diagnostic | None:
    rel = path_of(app, use.path)
    if use.kind == "model":
        if use.target in addon.models:
            return None
        defined_by = owners.get(use.target, set())
        if not defined_by or defined_by & (addon.closure | {addon.name}):
            return None
        owner = ", ".join(sorted(defined_by))
        return Diagnostic(
            rel,
            "addon-dependency",
            f"`{addon.name}` uses model `{use.target}` from `{owner}`, which it does not depend on",
            use.line,
        )
    if use.target == addon.name or use.target not in addons:
        return None
    what = "XML id" if use.kind == "xmlid" else "module"
    if use.target not in addon.closure:
        return Diagnostic(
            rel,
            "addon-dependency",
            f"`{addon.name}` uses {what} of `{use.target}`, which it does not depend on",
            use.line,
        )
    if use.kind == "import" and use.target not in addon.depends:
        return Diagnostic(
            rel,
            "addon-undeclared-import",
            f"`{addon.name}` imports `odoo.addons.{use.target}` but reaches it only through "
            f"other addons: add `{use.target}` to its `depends`",
            use.line,
        )
    return None


def path_of(app: App, path: Path) -> str:
    return path.resolve().relative_to(app.dir.resolve()).as_posix()


def _closure(name: str, addons: dict[str, Addon]) -> set[str]:
    seen: set[str] = set()
    stack = list(addons[name].depends)
    while stack:
        current = stack.pop()
        if current in seen or current == name:
            continue
        seen.add(current)
        if current in addons:
            stack.extend(addons[current].depends)
    return seen


def _cycles(app: App, addons: dict[str, Addon]) -> list[Diagnostic]:
    diagnostics = []
    state: dict[str, int] = {}
    trail: list[str] = []

    def visit(name: str):
        state[name] = 1
        trail.append(name)
        for dep in addons[name].depends:
            if dep not in addons:
                continue
            if state.get(dep) == 1:
                cycle = trail[trail.index(dep) :] + [dep]
                manifest = addons[name].dir / "__manifest__.py"
                diagnostics.append(
                    Diagnostic(
                        path_of(app, manifest),
                        "addon-cycle",
                        "depends cycle: " + " -> ".join(cycle),
                    )
                )
            elif dep not in state:
                visit(dep)
        trail.pop()
        state[name] = 2

    for name in sorted(addons):
        if name not in state:
            visit(name)
    return diagnostics
