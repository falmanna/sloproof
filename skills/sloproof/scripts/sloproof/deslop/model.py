"""The plain model every language's extractor writes and the rules read.

An extractor describes an app's code as JSON, in its own language's analyzer; nothing past this
point knows the language:

- `nodes`: the package (the source root, `src`) and its modules. Each directory is a module, and
  so is each file in it, as the directory's child; a directory's own file (`index.ts`) may stand
  for the directory instead. `display` is the path relative to the app.
- `files`: each source file, the module it is, and its lines.
- `items`: what the code defines: a `type` (class, interface, enum, component), a `function`, a
  `field`, an enum member (`variant`) or a `constant`. A member names its type as `parent`.
  `takesSelf` marks a method that works on its type's state through `this`/`self`.
- `references`: every place code names an item: the module it is written in (`from`), the
  innermost item whose definition holds it (`holder`), and for a field whether the code only reads
  its value (`copies`): reads a primitive, or tests a reference without reaching into it.
- `wrappers`: functions that add nothing of their own. A `forwarder` only calls `target`, passing
  its parameters on, through the `fields` of `this` it calls on; an `accessor` only hands out or
  overwrites fields of `this`: `lent` by reference or overwritten, `copied` only by value.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PACKAGE = 0


@dataclass
class Node:
    display: str
    kind: str
    parent: int | None = None


@dataclass
class SourceFile:
    path: str
    module: int
    lines: int


@dataclass
class Item:
    name: str
    owner: int
    kind: str
    parent: int | None = None
    takes_self: bool = False
    file: str | None = None
    line: int | None = None


@dataclass
class Reference:
    file: str
    line: int
    source: int
    item: int
    holder: int | None = None
    copies: bool = False


@dataclass
class Wrapper:
    kind: str
    target: int | None = None
    fields: list[int] = field(default_factory=list)
    lent: list[int] = field(default_factory=list)
    copied: list[int] = field(default_factory=list)


@dataclass
class Model:
    nodes: list[Node]
    files: list[SourceFile]
    items: list[Item]
    references: list[Reference]
    wrappers: dict[int, Wrapper]

    def ancestors(self, node: int) -> list[int]:
        """`node`, then each module around it, up to the package."""
        chain = []
        at: int | None = node
        while at is not None and 0 <= at < len(self.nodes):
            chain.append(at)
            at = self.nodes[at].parent
        return chain

    def is_within(self, node: int, scope: int) -> bool:
        return scope in self.ancestors(node)

    def common_ancestor(self, a: int, b: int) -> int:
        around = set(self.ancestors(a))
        return next((n for n in self.ancestors(b) if n in around), PACKAGE)

    def display(self, node: int) -> str:
        return self.nodes[node].display if 0 <= node < len(self.nodes) else ""

    def has_children(self, node: int) -> bool:
        return node in self._parents

    @property
    def _parents(self) -> set[int]:
        if not hasattr(self, "_parent_set"):
            self._parent_set = {n.parent for n in self.nodes if n.parent is not None}
        return self._parent_set


def load(data: dict[str, Any]) -> Model:
    return Model(
        nodes=[Node(n["display"], n["kind"], n.get("parent")) for n in data["nodes"]],
        files=[SourceFile(f["path"], f["module"], f["lines"]) for f in data["files"]],
        items=[
            Item(
                i["name"],
                i["owner"],
                i["kind"],
                i.get("parent"),
                bool(i.get("takesSelf")),
                i.get("file"),
                i.get("line"),
            )
            for i in data["items"]
        ],
        references=[
            Reference(
                r["file"], r["line"], r["from"], r["item"], r.get("holder"), bool(r.get("copies"))
            )
            for r in data["references"]
        ],
        wrappers={
            w["item"]: Wrapper(
                w["kind"],
                w.get("target"),
                list(w.get("fields", [])),
                list(w.get("lent", [])),
                list(w.get("copied", [])),
            )
            for w in data.get("wrappers", [])
        },
    )


def read(path: Path) -> Model:
    return load(json.loads(path.read_text(encoding="utf-8")))
