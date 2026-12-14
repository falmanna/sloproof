"""Describes an Odoo app for the deslop rules, from Python's own `ast`.

Odoo code reaches most of what it uses by model name rather than by import: `self.env['x']`, a
relational field's comodel, `_inherit`. So a model is one thing wherever its classes are written:
the class that defines it (`_name`) is its type, and every class that extends it (`_inherit`)
writes members for that type, in its own module. A member access resolves through what is known
of the value: `self` is the class's model, `self.env['x']` and a relational field are model `x`,
a recordset method (`search`, `filtered`, `sudo`, ...) keeps the model, and a local variable or
loop variable has the type of what it was assigned.

An ORM field (`name = fields.Char()`) is the record's public data, like a database column, so it
is a member (`constant`) the rules count as a use but never as a leak; plain Python attributes
(`self._cache = ...`, a dataclass's fields) are fields.
"""

from __future__ import annotations

import ast
import os
from dataclasses import dataclass, field
from pathlib import Path

from ..context import SKIP_DIRS
from .model import Item, Model, Node, Reference, SourceFile, Wrapper

RELATION_FIELDS = {"Many2one", "One2many", "Many2many"}
ORM_FIELDS = RELATION_FIELDS | {
    "Char",
    "Text",
    "Html",
    "Integer",
    "Float",
    "Monetary",
    "Boolean",
    "Date",
    "Datetime",
    "Selection",
    "Binary",
    "Image",
    "Reference",
    "Many2oneReference",
    "Json",
    "Properties",
    "PropertiesDefinition",
    "Id",
}
RECORDSET_METHODS = {
    "search",
    "browse",
    "create",
    "filtered",
    "filtered_domain",
    "sorted",
    "sudo",
    "with_context",
    "with_user",
    "with_company",
    "with_env",
    "exists",
    "copy",
    "new",
    "search_fetch",
    "ensure_one",
}
ENV_MODELS = {"user": "res.users", "company": "res.company", "companies": "res.company"}
LEFT_OUT = {"tests", "migrations", "upgrades"}
PLAIN = {"int", "float", "str", "bool", "bytes", "None"}


@dataclass
class ClassInfo:
    node: ast.ClassDef
    file: str
    module: int
    model: str | None
    defines: bool
    mixins: list[str]
    item: int | None = None


@dataclass
class Unit:
    path: str
    tree: ast.Module
    module: int
    dotted: str
    names: dict[str, tuple[str, object]] = field(default_factory=dict)


def build(app_dir: Path, roots: list[str]) -> Model:
    return _Builder(app_dir.resolve(), roots).model()


class _Builder:
    def __init__(self, app_dir: Path, roots: list[str]):
        self.app_dir = app_dir
        package = roots[0].strip("/") if len(roots) == 1 else "."
        self.package = package or "."
        self.nodes = [Node(self.package, "package")]
        self.folders = {self.package: 0}
        self.files: list[SourceFile] = []
        self.items: list[Item] = []
        self.references: list[Reference] = []
        self.wrappers: dict[int, Wrapper] = {}
        self.units: list[Unit] = []
        self.by_dotted: dict[str, Unit] = {}
        self.classes: list[ClassInfo] = []
        self.class_of: dict[int, ClassInfo] = {}  # id(ClassDef) -> info
        self.model_type: dict[str, int] = {}
        self.model_members: dict[str, dict[str, int]] = {}
        self.model_mixins: dict[str, list[str]] = {}
        self.class_members: dict[int, dict[str, int]] = {}
        self.class_bases: dict[int, list[int]] = {}
        self.comodel: dict[int, str] = {}
        self.plain_fields: set[int] = set()
        self.functions: dict[int, tuple[ast.AST, int | None]] = {}  # item -> (def, own type)
        self.resolved: dict[int, int] = {}  # id(expression) -> item it names
        self._read(roots)
        for unit in self.units:
            self._scan_classes(unit)
        self._choose_homes()
        for unit in self.units:
            self._declare(unit)
        self._merge_members()
        for unit in self.units:
            self._imports(unit)
        self._bases()
        for unit in self.units:
            _Uses(self, unit).visit(unit.tree)
        self._wrappers()

    def model(self) -> Model:
        return Model(self.nodes, self.files, self.items, self.references, self.wrappers)

    # Files and modules

    def _folder(self, directory: str) -> int:
        if directory in self.folders:
            return self.folders[directory]
        parent = self._folder(os.path.dirname(directory) or ".")
        self.nodes.append(Node(directory, "module", parent))
        self.folders[directory] = len(self.nodes) - 1
        return self.folders[directory]

    def _read(self, roots: list[str]) -> None:
        paths = []
        for root in roots:
            for current, dirs, names in os.walk(self.app_dir / root):
                dirs[:] = sorted(
                    d for d in dirs if d not in SKIP_DIRS | LEFT_OUT and not d.startswith(".")
                )
                paths += [Path(current) / n for n in names if n.endswith(".py")]
        for path in sorted(paths):
            rel = path.relative_to(self.app_dir).as_posix()
            try:
                text = path.read_text(encoding="utf-8")
                tree = ast.parse(text, filename=rel)
            except (SyntaxError, UnicodeDecodeError):
                continue  # `ruff` reports the file (`invalid-syntax`, `E902`) in the same run
            directory = os.path.dirname(rel) or "."
            if self.package != "." and not (rel + "/").startswith(self.package + "/"):
                continue
            if path.name == "__init__.py":
                module = self._folder(directory)
            else:
                self.nodes.append(Node(rel, "module", self._folder(directory)))
                module = len(self.nodes) - 1
            lines = text.count("\n") + (0 if text.endswith("\n") or not text else 1)
            self.files.append(SourceFile(rel, module, lines))
            unit = Unit(rel, tree, module, self._dotted(path))
            self.units.append(unit)
            self.by_dotted[unit.dotted] = unit

    def _dotted(self, path: Path) -> str:
        parts = list(path.with_suffix("").parts)
        if parts[-1] == "__init__":
            parts.pop()
        for index in range(len(parts) - 1, -1, -1):
            if (Path(*parts[: index + 1]) / "__manifest__.py").exists():
                return ".".join(["odoo", "addons", *parts[index:]])
        return ".".join(parts[len(self.app_dir.parts) :])

    # Declarations

    def _add(self, item: Item) -> int:
        self.items.append(item)
        return len(self.items) - 1

    def _scan_classes(self, unit: Unit) -> None:
        for node in unit.tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            names = strings(class_attr(node, "_name"))
            inherits = strings(class_attr(node, "_inherit"))
            odoo = bool(names or inherits) or any(
                _dotted_name(b).endswith("Model") for b in node.bases
            )
            model = (names or inherits or [None])[0] if odoo else None
            defines = bool(names) and names[0] not in inherits
            mixins = [m for m in inherits if m != model]
            inherits_map = class_attr(node, "_inherits")
            if isinstance(inherits_map, ast.Dict):
                mixins += [m for key in inherits_map.keys for m in strings(key)]
            info = ClassInfo(node, unit.path, unit.module, model, defines, mixins)
            self.classes.append(info)
            self.class_of[id(node)] = info

    def _choose_homes(self) -> None:
        self.homes: dict[str, ClassInfo] = {}
        for info in sorted(self.classes, key=lambda c: (not c.defines, c.file, c.node.lineno)):
            if info.model and info.model not in self.homes:
                self.homes[info.model] = info

    def _declare(self, unit: Unit) -> None:
        for node in unit.tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                item = self._add(
                    Item(node.name, unit.module, "function", file=unit.path, line=node.lineno)
                )
                unit.names[node.name] = ("item", item)
                self.functions[item] = (node, None)
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                for name in _target_names(node):
                    item = self._add(
                        Item(name, unit.module, "constant", file=unit.path, line=node.lineno)
                    )
                    unit.names[name] = ("item", item)
            elif isinstance(node, ast.ClassDef):
                self._declare_class(unit, self.class_of[id(node)])

    def _declare_class(self, unit: Unit, info: ClassInfo) -> None:
        node = info.node
        home = self.homes.get(info.model) if info.model else None
        if home is None or home is info:
            info.item = self._add(
                Item(node.name, unit.module, "type", file=unit.path, line=node.lineno)
            )
            if info.model:
                self.model_type[info.model] = info.item
        else:
            info.item = None  # members are written for the model's type, once it is declared
        unit.names.setdefault(
            node.name, ("item", info.item) if info.item is not None else ("model", info.model)
        )

    def _members(self, info: ClassInfo) -> None:
        parent = info.item if info.item is not None else self.model_type[info.model]
        type_name = self.items[parent].name
        module = info.module
        members: dict[str, int] = {}

        def member(name: str, kind: str, line: int, takes_self: bool = False) -> int:
            item = self._add(
                Item(f"{type_name}.{name}", module, kind, parent, takes_self, info.file, line)
            )
            members.setdefault(name, item)
            return item

        assigned: dict[str, list[ast.AST]] = {}
        for statement in info.node.body:
            if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
                decorators = {_dotted_name(d) for d in statement.decorator_list}
                own = (
                    bool(statement.args.args)
                    and not decorators & {"staticmethod", "classmethod"}
                    and statement.name != "__init__"
                )
                item = member(statement.name, "function", statement.lineno, own)
                self.functions[item] = (statement, parent)
                for sub in _self_stores(statement):
                    assigned.setdefault(sub.attr, []).append(sub)
            elif isinstance(statement, (ast.Assign, ast.AnnAssign)):
                value = statement.value
                for name in _target_names(statement):
                    orm = (
                        isinstance(value, ast.Call)
                        and _dotted_name(value.func).split(".")[-1] in ORM_FIELDS
                    )
                    if info.model and name.startswith("_") and not orm:
                        continue
                    if isinstance(statement, ast.AnnAssign) and not info.model:
                        item = member(name, "field", statement.lineno)
                        if _dotted_name(statement.annotation) in PLAIN:
                            self.plain_fields.add(item)
                    else:
                        item = member(name, "constant", statement.lineno)
                    if orm:
                        comodel = _comodel(value)
                        if comodel:
                            self.comodel[item] = comodel
        if not info.model:
            for name, sites in assigned.items():
                if name not in members:
                    self._assigned_field(member(name, "field", sites[0].lineno), sites)
        info.members = members  # type: ignore[attr-defined]

    def _assigned_field(self, item: int, sites: list[ast.AST]) -> None:
        """A field a plain class's methods assign is plain data when every value is a literal."""
        values = [getattr(s, "_value", None) for s in sites]
        if values and all(_literal(v) for v in values):
            self.plain_fields.add(item)

    def _merge_members(self) -> None:
        for unit in self.units:
            for node in ast.walk(unit.tree):
                if isinstance(node, ast.Assign):
                    for target in node.targets:
                        if isinstance(target, ast.Attribute):
                            target._value = node.value  # type: ignore[attr-defined]
        ordered = sorted(
            self.classes, key=lambda c: (self.homes.get(c.model) is not c, c.file, c.node.lineno)
        )
        for info in ordered:
            if info.model and info.model not in self.model_type:
                continue
            self._members(info)
        for info in ordered:
            members = getattr(info, "members", {})
            if info.model:
                merged = self.model_members.setdefault(info.model, {})
                for name, item in members.items():
                    merged.setdefault(name, item)
                self.model_mixins.setdefault(info.model, []).extend(info.mixins)
            elif info.item is not None:
                self.class_members[info.item] = members

    def _imports(self, unit: Unit) -> None:
        package = (
            unit.dotted if unit.path.endswith("__init__.py") else unit.dotted.rsplit(".", 1)[0]
        )
        for node in ast.walk(unit.tree):
            if isinstance(node, ast.ImportFrom):
                base = node.module or ""
                if node.level:
                    parts = package.split(".")
                    parts = parts[: len(parts) - (node.level - 1)] if node.level > 1 else parts
                    base = ".".join(p for p in [*parts, base] if p)
                source = self.by_dotted.get(base)
                for alias in node.names:
                    local = alias.asname or alias.name
                    sub = self.by_dotted.get(f"{base}.{alias.name}")
                    if sub is not None:
                        unit.names.setdefault(local, ("module", sub))
                    elif source is not None:
                        unit.names.setdefault(local, ("from", (source, alias.name)))
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    target = self.by_dotted.get(alias.name)
                    if target is not None and alias.asname:
                        unit.names.setdefault(alias.asname, ("module", target))

    def _bases(self) -> None:
        units = {u.path: u for u in self.units}
        for info in self.classes:
            if info.item is None:
                continue
            names = units[info.file].names
            found = [self.name(names, b.id) for b in info.node.bases if isinstance(b, ast.Name)]
            self.class_bases[info.item] = [
                b for b in found if b is not None and self.items[b].kind == "type"
            ]

    def name(self, names: dict, name: str, depth: int = 0) -> int | None:
        entry = names.get(name)
        if entry is None or depth > 8:
            return None
        kind, value = entry
        if kind == "item":
            return value  # type: ignore[return-value]
        if kind == "model":
            return self.model_type.get(value)  # type: ignore[arg-type]
        if kind == "from":
            source, original = value  # type: ignore[misc]
            return self.name(source.names, original, depth + 1)
        return None

    # Lookups

    def model_member(self, model: str, name: str, seen: frozenset = frozenset()) -> int | None:
        found = self.model_members.get(model, {}).get(name)
        if found is not None or model in seen:
            return found
        for mixin in self.model_mixins.get(model, []):
            found = self.model_member(mixin, name, seen | {model})
            if found is not None:
                return found
        return None

    def class_member(self, item: int, name: str, depth: int = 0) -> int | None:
        found = self.class_members.get(item, {}).get(name)
        if found is not None or depth > 8:
            return found
        for base in self.class_bases.get(item, []):
            found = self.class_member(base, name, depth + 1)
            if found is not None:
                return found
        return None

    def refer(
        self, unit: Unit, node: ast.AST, item: int | None, holder: int | None, copies: bool = False
    ) -> None:
        if item is None:
            return
        self.resolved[id(node)] = item
        self.references.append(
            Reference(unit.path, getattr(node, "lineno", 1), unit.module, item, holder, copies)
        )

    # Wrappers

    def _wrappers(self) -> None:
        for item, (node, _own) in self.functions.items():
            wrapper = self._forwarder(node)
            if wrapper and not _reaches(self.wrappers, wrapper.target, item):
                self.wrappers[item] = wrapper
        for item, (node, own) in self.functions.items():
            if item not in self.wrappers and own is not None and self.items[item].takes_self:
                wrapper = self._accessor(node, own)
                if wrapper:
                    self.wrappers[item] = wrapper

    def _forwarder(self, node) -> Wrapper | None:
        expression = _only_expression(node)
        params = _params(node)
        if not isinstance(expression, ast.Call) or params is None:
            return None
        passed = [_unstarred(a) for a in expression.args] + [k.value for k in expression.keywords]
        if not all(isinstance(a, ast.Name) and a.id in {*params, "self"} for a in passed):
            return None
        target = self.resolved.get(id(expression.func))
        if target is None or self.items[target].kind != "function":
            return None
        fields: list[int] = []
        receiver = expression.func.value if isinstance(expression.func, ast.Attribute) else None
        if receiver is None:
            return Wrapper("forwarder", target, fields)
        while isinstance(receiver, ast.Attribute):
            found = self.resolved.get(id(receiver))
            if found is None or self.items[found].kind != "field":
                return None
            fields.insert(0, found)
            receiver = receiver.value
        if isinstance(receiver, ast.Name) and (
            receiver.id == "self" or (receiver.id in params and not fields)
        ):
            return Wrapper("forwarder", target, fields)
        return None

    def _accessor(self, node, own: int) -> Wrapper | None:
        body = _body(node)
        params = _params(node)
        if len(body) != 1 or params is None:
            return None
        only = body[0]

        def own_field(expression) -> int | None:
            if not (
                isinstance(expression, ast.Attribute)
                and isinstance(expression.value, ast.Name)
                and expression.value.id == "self"
            ):
                return None
            found = self.resolved.get(id(expression))
            ok = (
                found is not None
                and self.items[found].kind == "field"
                and self.items[found].parent == own
            )
            return found if ok else None

        if isinstance(only, ast.Return) and not params:
            found = own_field(only.value)
            if found is None:
                return None
            if found in self.plain_fields:
                return Wrapper("accessor", lent=[], copied=[found])
            return Wrapper("accessor", lent=[found], copied=[])
        if isinstance(only, ast.Assign) and len(params) == 1 and len(only.targets) == 1:
            found = own_field(only.targets[0])
            if (
                found is not None
                and isinstance(only.value, ast.Name)
                and only.value.id == params[0]
            ):
                return Wrapper("accessor", lent=[found], copied=[])
        return None


class _Uses(ast.NodeVisitor):
    """Every place code names an item, typing what it can on the way."""

    def __init__(self, builder: _Builder, unit: Unit):
        self.b = builder
        self.unit = unit
        self.holder: int | None = None
        self.self_type: tuple | None = None
        self.locals: dict[str, tuple | None] = {}
        for node in ast.walk(unit.tree):
            for child in ast.iter_child_nodes(node):
                child._parent = node  # type: ignore[attr-defined]

    def refer(self, node, item, copies=False):
        self.b.refer(self.unit, node, item, self.holder, copies)

    # Statements

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        info = self.b.class_of.get(id(node))
        outer = (self.holder, self.self_type, self.locals)
        if info is None:
            self.generic_visit(node)
            return
        own = info.item if info.item is not None else self.b.model_type.get(info.model)
        self.holder = own
        for base in node.bases:
            self.ev(base)
        for model in info.mixins:
            target = self.b.model_type.get(model)
            if target != own:
                self.refer(node, target)
        self.self_type = ("model", info.model) if info.model else ("class", own)
        members = getattr(info, "members", {})
        for statement in node.body:
            if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self.function(statement, members.get(statement.name, own))
            elif isinstance(statement, (ast.Assign, ast.AnnAssign)):
                names = _target_names(statement)
                self.holder = members.get(names[0], own) if names else own
                if statement.value is not None:
                    self.ev(statement.value)
                self.holder = own
            else:
                self.visit(statement)
        self.holder, self.self_type, self.locals = outer

    def visit_FunctionDef(self, node) -> None:
        if self.holder is None:
            self.function(node, self.b.name(self.unit.names, node.name))
        else:
            self.statements(node.body)

    visit_AsyncFunctionDef = visit_FunctionDef

    def function(self, node, item) -> None:
        outer = (self.holder, self.locals)
        self.holder = item
        self.locals = {}
        for argument in [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]:
            if isinstance(argument.annotation, (ast.Name, ast.Constant)):
                name = (
                    argument.annotation.id
                    if isinstance(argument.annotation, ast.Name)
                    else argument.annotation.value
                )
                found = self.b.name(self.unit.names, name) if isinstance(name, str) else None
                if found is not None and self.b.items[found].kind == "type":
                    self.refer(argument.annotation, found)
                    self.locals[argument.arg] = ("class", found)
            elif argument.annotation is not None:
                self.ev(argument.annotation)
        if node.returns is not None:
            self.ev(node.returns)
        for decorator in node.decorator_list:
            self.ev(decorator)
        self.statements(node.body)
        self.holder, self.locals = outer

    def statements(self, body) -> None:
        for statement in body:
            self.visit(statement)

    def visit_Assign(self, node: ast.Assign) -> None:
        kind = self.ev(node.value)
        for target in node.targets:
            if isinstance(target, ast.Name):
                self.locals[target.id] = kind
            else:
                self.ev(target)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        kind = self.ev(node.value) if node.value is not None else None
        if isinstance(node.target, ast.Name):
            self.locals[node.target.id] = kind
        else:
            self.ev(node.target)

    def visit_For(self, node) -> None:
        kind = self.ev(node.iter)
        if isinstance(node.target, ast.Name):
            self.locals[node.target.id] = kind if kind and kind[0] == "model" else None
        self.statements(node.body)
        self.statements(node.orelse)

    visit_AsyncFor = visit_For

    def generic_visit(self, node) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.expr):
                self.ev(child)
            else:
                self.visit(child)

    def visit_Import(self, node) -> None:
        return None

    visit_ImportFrom = visit_Import

    # Expressions: what each names, and what it is when known

    def ev(self, node) -> tuple | None:
        if isinstance(node, ast.Name):
            return self.ev_name(node)
        if isinstance(node, ast.Attribute):
            return self.ev_attribute(node)
        if isinstance(node, ast.Subscript):
            return self.ev_subscript(node)
        if isinstance(node, ast.Call):
            return self.ev_call(node)
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            self.ev_comprehension(node)
            return None
        if isinstance(node, ast.Lambda):
            self.ev(node.body)
            return None
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.expr):
                self.ev(child)
            elif isinstance(child, ast.AST):
                self.generic_visit(child)
        return None

    def ev_subscript(self, node: ast.Subscript) -> tuple | None:
        """`env["model"]` is that model; indexing a recordset keeps its model."""
        base = self.ev(node.value)
        if base == ("env",):
            models = strings(node.slice)
            if models:
                self.refer(node, self.b.model_type.get(models[0]))
                return ("model", models[0])
        self.ev(node.slice)
        return base if base and base[0] == "model" else None

    def ev_comprehension(self, node) -> None:
        """A comprehension's target is a record of the model it iterates."""
        for generator in node.generators:
            kind = self.ev(generator.iter)
            if isinstance(generator.target, ast.Name):
                self.locals[generator.target.id] = kind if kind and kind[0] == "model" else None
            for condition in generator.ifs:
                self.ev(condition)
        for part in ("elt", "key", "value"):
            if hasattr(node, part):
                self.ev(getattr(node, part))

    def ev_name(self, node: ast.Name) -> tuple | None:
        if node.id == "self" and self.self_type is not None:
            return self.self_type
        if node.id in self.locals:
            return self.locals[node.id]
        if node.id == "env":
            return ("env",)
        entry = self.unit.names.get(node.id)
        if entry and entry[0] == "module":
            return ("module", entry[1])
        item = self.b.name(self.unit.names, node.id)
        if item is None:
            return None
        self.refer(node, item)
        return ("classref", item) if self.b.items[item].kind == "type" else None

    def ev_attribute(self, node: ast.Attribute) -> tuple | None:
        base = self.ev(node.value)
        if base is None:
            return None
        name = node.attr
        if base[0] == "model":
            if name == "env":
                return ("env",)
            item = self.b.model_member(base[1], name)
            self.refer(node, item, self._copies(node, item))
            return ("model", self.b.comodel[item]) if item in self.b.comodel else None
        if base == ("env",):
            return ("model", ENV_MODELS[name]) if name in ENV_MODELS else None
        if base[0] in ("class", "classref"):
            item = self.b.class_member(base[1], name)
            self.refer(node, item, self._copies(node, item))
            return None
        if base[0] == "module":
            item = self.b.name(base[1].names, name)
            self.refer(node, item)
            return (
                ("classref", item)
                if item is not None and self.b.items[item].kind == "type"
                else None
            )
        return None

    def ev_call(self, node: ast.Call) -> tuple | None:
        func = node.func
        callee = _dotted_name(func).split(".")[-1]
        result = None
        if isinstance(func, ast.Attribute):
            base = self.ev(func.value)
            if base and base[0] == "model" and func.attr in RECORDSET_METHODS:
                result = base
            elif base and base[0] == "env" and func.attr == "ref":
                result = None
            elif base is not None:
                self.ev_attribute_on(func, base)
        else:
            kind = self.ev(func)
            if kind and kind[0] == "classref":
                init = self.b.class_member(kind[1], "__init__")
                self.refer(node, init)
                result = ("class", kind[1])
        if callee in RELATION_FIELDS - {"One2many"}:  # the inverse of a Many2one the comodel holds
            for model in _comodels(node):
                self.refer(node, self.b.model_type.get(model))
        for argument in [*node.args, *(k.value for k in node.keywords)]:
            self.ev(argument)
        return result

    def ev_attribute_on(self, node: ast.Attribute, base: tuple) -> None:
        """An attribute whose base is already evaluated: the method a call names."""
        if base[0] == "model":
            self.refer(node, self.b.model_member(base[1], node.attr))
        elif base[0] in ("class", "classref"):
            self.refer(node, self.b.class_member(base[1], node.attr))
        elif base[0] == "module":
            self.refer(node, self.b.name(base[1].names, node.attr))

    def _copies(self, node: ast.AST, item: int | None) -> bool:
        """For a plain field: whether the code only reads its value."""
        if item is None or self.b.items[item].kind != "field":
            return False
        parent = getattr(node, "_parent", None)
        written = isinstance(getattr(node, "ctx", None), (ast.Store, ast.Del)) or (
            isinstance(parent, ast.AugAssign) and parent.target is node
        )
        if written:
            return False
        tested = (
            isinstance(parent, ast.Compare)
            or (isinstance(parent, ast.UnaryOp) and isinstance(parent.op, ast.Not))
            or (isinstance(parent, (ast.If, ast.While, ast.IfExp)) and parent.test is node)
        )
        return item in self.b.plain_fields or tested


def class_attr(node: ast.ClassDef, name: str):
    """The value a class body assigns to `name` (`_name`, `_inherit`), or None."""
    for statement in node.body:
        if isinstance(statement, ast.Assign):
            for target in statement.targets:
                if isinstance(target, ast.Name) and target.id == name:
                    return statement.value
    return None


def strings(node) -> list[str]:
    """The string literals a node holds: one string, or a list or tuple of them."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, (ast.List, ast.Tuple)):
        return [
            e.value for e in node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)
        ]
    return []


def _dotted_name(node) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{_dotted_name(node.value)}.{node.attr}"
    if isinstance(node, ast.Call):
        return _dotted_name(node.func)
    if isinstance(node, ast.Constant) and node.value is None:
        return "None"
    return ""


def _self_stores(function) -> list[ast.Attribute]:
    """Every `self.<name> = …` in a method."""
    return [
        sub
        for sub in ast.walk(function)
        if isinstance(sub, ast.Attribute)
        and isinstance(sub.ctx, ast.Store)
        and isinstance(sub.value, ast.Name)
        and sub.value.id == "self"
    ]


def _target_names(statement) -> list[str]:
    targets = statement.targets if isinstance(statement, ast.Assign) else [statement.target]
    return [t.id for t in targets if isinstance(t, ast.Name)]


def _comodels(call: ast.Call) -> list[str]:
    found = strings(call.args[0]) if call.args else []
    return found + [m for k in call.keywords if k.arg == "comodel_name" for m in strings(k.value)]


def _comodel(call: ast.Call) -> str | None:
    if _dotted_name(call.func).split(".")[-1] not in RELATION_FIELDS:
        return None
    found = _comodels(call)
    return found[0] if found else None


def _literal(node) -> bool:
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, ast.JoinedStr):
        return True
    if isinstance(node, ast.UnaryOp):
        return _literal(node.operand)
    if isinstance(node, ast.BinOp):
        return _literal(node.left) and _literal(node.right)
    return False


def _body(node) -> list[ast.stmt]:
    body = list(node.body)
    if (
        body
        and isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
        and isinstance(body[0].value.value, str)
    ):
        body = body[1:]
    return body


def _params(node) -> list[str] | None:
    args = node.args
    names = [a.arg for a in [*args.posonlyargs, *args.args, *args.kwonlyargs]]
    names = names[1:] if names and names[0] in ("self", "cls") else names
    return [*names, *(a.arg for a in (args.vararg, args.kwarg) if a)]


def _unstarred(node: ast.AST) -> ast.AST:
    """`args` for `*args`: a parameter passed on whole."""
    return node.value if isinstance(node, ast.Starred) else node


def _only_expression(node):
    body = _body(node)
    if len(body) != 1:
        return None
    only = body[0]
    expression = only.value if isinstance(only, (ast.Return, ast.Expr)) else None
    while isinstance(expression, ast.Await):
        expression = expression.value
    return expression


def _reaches(wrappers: dict[int, Wrapper], start: int | None, item: int) -> bool:
    at = start
    for _ in range(len(wrappers) + 1):
        if at is None:
            return False
        if at == item:
            return True
        nxt = wrappers.get(at)
        at = nxt.target if nxt and nxt.kind == "forwarder" else None
    return False
