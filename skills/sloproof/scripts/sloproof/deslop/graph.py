"""Who knows what. A thing is a type with everything written for it (its fields, methods and
members), a free function, or a free constant. A use is a reference to an item of a thing, seen
through wrappers: a use of a forwarder is a use of the function at the end of its chain and a read
of the fields of `this` the chain calls on, a use of an accessor is a use of its fields, and what a
wrapper's own body names is no one's use. A thing knows another if its code uses one of the
other's items; things that know each other in a circle are a tangle."""

from __future__ import annotations

from dataclasses import dataclass

from .model import Model, Reference


@dataclass
class Thing:
    item: int
    home: int
    """The module it is defined in, which is also its members' home."""


@dataclass
class Use:
    reference: int
    user: int | None
    """The thing whose code holds the reference."""
    item: int
    """What is used, past wrappers."""
    through: int | None
    """The wrapper the reference names, if it names one."""
    copies: bool


@dataclass
class Graph:
    things: list[Thing]
    thing_of: list[int | None]
    uses: list[Use]
    tangles: list[list[int]]
    tangle_of: list[int | None]


def build(model: Model) -> Graph:
    things: list[Thing] = []
    of_root: dict[int, int] = {}
    thing_of: list[int | None] = []
    for index in range(len(model.items)):
        root = index
        while model.items[root].parent is not None:
            root = model.items[root].parent
        item = model.items[root]
        if item.kind not in ("type", "function", "constant"):
            thing_of.append(None)
            continue
        if root not in of_root:
            things.append(Thing(root, item.owner))
            of_root[root] = len(things) - 1
        thing_of.append(of_root[root])
    uses = _uses(model, thing_of)
    knows: list[list[int]] = [[] for _ in things]
    for use in uses:
        used = thing_of[use.item]
        if use.user is not None and used is not None and use.user != used:
            knows[use.user].append(used)
    tangles = circles(knows)
    tangle_of: list[int | None] = [None] * len(things)
    for index, members in enumerate(tangles):
        for member in members:
            tangle_of[member] = index
    return Graph(things, thing_of, uses, tangles, tangle_of)


def _uses(model: Model, thing_of: list[int | None]) -> list[Use]:
    uses = []
    for index, reference in enumerate(model.references):
        if reference.holder is not None and reference.holder in model.wrappers:
            continue
        user = None if reference.holder is None else thing_of[reference.holder]
        through = reference.item if reference.item in model.wrappers else None
        for item, copies in _behind(model, reference):
            if thing_of[item] is not None:
                uses.append(Use(index, user, item, through, copies))
    return uses


def _behind(model: Model, reference: Reference) -> list[tuple[int, bool]]:
    """What `reference` uses, and whether it only reads each: the item it names, or what is behind
    it if that is a wrapper. A forwarder only reads the fields it calls on; what an accessor lends
    is only read where the code that calls it only reads it."""
    used: list[tuple[int, bool]] = []
    at = reference.item
    for _ in range(len(model.wrappers) + 1):
        wrapper = model.wrappers.get(at)
        if wrapper and wrapper.kind == "forwarder" and wrapper.target is not None:
            used += [(f, True) for f in wrapper.fields]
            at = wrapper.target
        elif wrapper and wrapper.kind == "accessor":
            used += [(f, reference.copies) for f in wrapper.lent]
            used += [(f, True) for f in wrapper.copied]
            return used
        else:
            used.append((at, at == reference.item and reference.copies))
            return used
    return used


def circles(edges: list[list[int]]) -> list[list[int]]:
    """Each strongly connected component of two or more nodes, sorted, in order of its first
    node (Tarjan, without recursion)."""
    index = [-1] * len(edges)
    low = [0] * len(edges)
    on_stack = [False] * len(edges)
    stack: list[int] = []
    found: list[list[int]] = []
    counter = 0
    for start in range(len(edges)):
        if index[start] != -1:
            continue
        work = [[start, 0]]
        index[start] = low[start] = counter
        counter += 1
        stack.append(start)
        on_stack[start] = True
        while work:
            top = work[-1]
            node, edge = top
            if edge < len(edges[node]):
                to = edges[node][edge]
                top[1] += 1
                if index[to] == -1:
                    index[to] = low[to] = counter
                    counter += 1
                    stack.append(to)
                    on_stack[to] = True
                    work.append([to, 0])
                elif on_stack[to]:
                    low[node] = min(low[node], index[to])
                continue
            work.pop()
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])
            if low[node] == index[node]:
                component = []
                while stack:
                    member = stack.pop()
                    on_stack[member] = False
                    component.append(member)
                    if member == node:
                        break
                if len(component) > 1:
                    found.append(sorted(component))
    return sorted(found, key=lambda c: c[0])
