"""The rules. `module-cycle` reads which modules use which, by where code is written; `tangle`,
`field-leak` and `shallow-module` read the graph of which things know which, wherever they are
written."""

from __future__ import annotations

from .graph import Graph, Use, circles
from .model import Model
from .report import (
    HELD_IN_MIND,
    Finding,
    Tie,
    circle_report,
    clickable,
    counted,
    full_name,
    listed,
    locale_key,
)

BREAK_EVEN = 1
"""What a module hides for each function it shows, at break-even: shallow when it hides no more
than it shows."""


def module_cycles(model: Model) -> list[Finding]:
    """Sibling modules that use each other in a circle, so there is no order to read them in. A
    module uses a sibling when code written in it or inside it names an item written in the
    sibling or inside it. What a module and the modules inside it use of each other makes no
    circle."""
    ties: dict[int, dict[tuple[int, int], Tie]] = {}
    for reference in model.references:
        pair = _siblings(model, reference.source, model.items[reference.item].owner)
        if pair is None:
            continue
        parent, user, used = pair
        ties.setdefault(parent, {}).setdefault((user, used), Tie()).add(
            reference.item, reference, user
        )
    findings = []
    for parent, by_pair in sorted(ties.items()):
        children = sorted({m for pair in by_pair for m in pair})
        uses: list[list[int]] = [[] for _ in children]
        for user, used in by_pair:
            uses[children.index(user)].append(children.index(used))
        for circle in circles(uses):
            members = [children[at] for at in circle]
            findings.append(_module_cycle(model, parent, members, by_pair))
    return findings


def _siblings(model: Model, a: int, b: int) -> tuple[int, int, int] | None:
    parent = model.common_ancestor(a, b)
    if parent in (a, b):
        return None

    def child(of: int) -> int | None:
        return next((n for n in model.ancestors(of) if model.nodes[n].parent == parent), None)

    user, used = child(a), child(b)
    return None if user is None or used is None else (parent, user, used)


def _module_cycle(model, parent, members, by_pair) -> Finding:
    def name(module: int) -> str:
        return model.display(module).rsplit("/", 1)[-1]

    keys = sorted(model.display(m) for m in members)
    inside = [
        ((name(user), name(used)), tie)
        for (user, used), tie in by_pair.items()
        if user in members and used in members
    ]
    _, notes = circle_report(model, "uses", "module", len(members), inside)
    return Finding(
        "module-cycle",
        ",".join(keys),
        f"{counted(len(members), 'module')} in `{model.display(parent)}` use each other in a circle",
        (keys[0], None),
        [f"members: {listed(sorted(name(m) for m in members))}", *notes],
    )


def tangles(model: Model, graph: Graph) -> list[Finding]:
    """Things that know each other in a circle, written in more than one module, or more of them
    than a reader holds in mind. Where a tangle is written is its members' homes and the modules
    of the references that tie it."""
    written = [({graph.things[m].home for m in members}, {}) for members in graph.tangles]
    for use in graph.uses:
        used = graph.thing_of[use.item]
        if use.user is None or used is None or use.user == used:
            continue
        tangle = graph.tangle_of[use.user]
        if tangle is None or graph.tangle_of[used] != tangle:
            continue
        reference = model.references[use.reference]
        modules, ties = written[tangle]
        modules.add(reference.source)
        entry = ties.setdefault((use.user, used), Tie())
        entry.add(use.item, reference, reference.source)
    findings = []
    for members, (modules, ties) in zip(graph.tangles, written, strict=True):
        if len(modules) > 1 or len(members) > HELD_IN_MIND:
            findings.append(_tangle(model, graph, members, modules, ties))
    return findings


def _tangle(model, graph, members, modules, ties) -> Finding:
    names = sorted(full_name(model, graph, m) for m in members)
    pairs = [
        ((full_name(model, graph, user), full_name(model, graph, used)), tie)
        for (user, used), tie in ties.items()
    ]
    _, notes = circle_report(model, "knows", "thing", len(members), pairs)
    shown = sorted(model.display(m) for m in modules)
    message = (
        f"{len(names)} things know each other in a circle, all in `{shown[0]}`"
        if len(shown) == 1
        else f"{len(names)} things know each other in a circle, across "
        f"{counted(len(shown), 'module')}"
    )
    first = min(members, key=lambda m: full_name(model, graph, m))
    return Finding(
        "tangle",
        ",".join(names),
        message,
        _item_anchor(model, graph.things[first].item, graph.things[first].home),
        [
            f"members: {listed(names)}",
            *([f"written in: {listed(shown)}"] if len(shown) > 1 else []),
            *notes,
        ],
    )


def field_leaks(model: Model, graph: Graph) -> list[Finding]:
    """Code that works on a field of a type it is not part of. A class guards its fields when it
    keeps at least one of them to itself and has a method of its own, not a wrapper, that uses
    them through `this`. Then each of its fields that an outsider writes, reaches into, calls a
    method on, or holds a reference to, directly or through a getter or setter, is known outside
    it. Reading a value is no leak: a primitive, or a reference only tested. Neither is calling a
    method that passes the call on to a field. Its insiders are its own code and the things in its
    tangle. Visibility keywords play no part."""
    fields: dict[int, list[int]] = {}
    for index, item in enumerate(model.items):
        of_type = item.parent is not None and model.items[item.parent].kind == "type"
        thing = graph.thing_of[index]
        if item.kind == "field" and of_type and thing is not None:
            fields.setdefault(thing, []).append(index)
    outside: dict[int, list[Use]] = {}
    working: set[int] = set()
    for use in graph.uses:
        owner = graph.thing_of[use.item]
        if owner is None or model.items[use.item].kind != "field":
            continue
        tangle = graph.tangle_of[owner]
        insider = use.user is not None and (
            use.user == owner or (tangle is not None and graph.tangle_of[use.user] == tangle)
        )
        if not insider:
            outside.setdefault(use.item, []).append(use)
        elif use.user == owner and _works(model, use):
            working.add(owner)
    findings = []
    for thing, owned in sorted(fields.items()):
        kept = any(f not in outside for f in owned)
        if not kept or thing not in working:
            continue
        for field in owned:
            uses = [u for u in outside.get(field, []) if not u.copies]
            if uses:
                findings.append(
                    _leak(model, graph, thing, field, uses, _others(model, field, owned, outside))
                )
    return findings


def _works(model: Model, use: Use) -> bool:
    holder = model.references[use.reference].holder
    item = None if holder is None else model.items[holder]
    return item is not None and item.kind == "function" and item.takes_self


def _bare(model: Model, item: int) -> str:
    return model.items[item].name.rsplit(".", 1)[-1]


def _others(model, field, owned, outside) -> list[str]:
    known, kept = [], []
    for other in owned:
        if other == field:
            continue
        uses = outside.get(other)
        if not uses:
            kept.append(_bare(model, other))
        elif any(not u.copies for u in uses):
            known.append(_bare(model, other))
    return [
        *([f"also known outside: {listed(known)}"] if known else []),
        *([f"kept: {listed(kept)}"] if kept else []),
    ]


def _leak(model, graph, thing, field, uses, others) -> Finding:
    sites: dict[str, tuple[tuple[str, int], str]] = {}
    places: dict[int, set[str]] = {}
    for use in uses:
        reference = model.references[use.reference]
        holder = None if reference.holder is None else model.items[reference.holder]
        user = (
            f"{model.display(holder.owner)}::{holder.name}"
            if holder
            else model.display(reference.source)
        )
        through = "" if use.through is None else f", through `{model.items[use.through].name}`"
        at = (reference.file, reference.line)
        key = clickable(at)
        places.setdefault(reference.source, set()).add(key)
        sites.setdefault(key, (at, f"`{user}`{through}"))
    ordered = sorted(sites.values(), key=lambda s: s[0])
    notes = [f"{clickable(at)}: {user}" for at, user in ordered[:HELD_IN_MIND]]
    if len(ordered) > HELD_IN_MIND:
        notes.append(f"and {counted(len(ordered) - HELD_IN_MIND, 'more place')}")
    modules = sorted(
        ((len(at), model.display(m)) for m, at in places.items()),
        key=lambda p: (-p[0], locale_key(p[1])),
    )
    owner = graph.things[thing]
    type_name = model.items[owner.item].name
    field_name = model.items[field].name
    spread = ", ".join(f"{name} ({count})" for count, name in modules[:HELD_IN_MIND])
    if len(modules) > HELD_IN_MIND:
        spread += f", +{counted(len(modules) - HELD_IN_MIND, 'more module')}"
    return Finding(
        "field-leak",
        f"{model.display(owner.home)}::{field_name}",
        f"`{field_name}` is known outside `{type_name}`: {counted(len(ordered), 'place')} in "
        f"{counted(len(modules), 'module')}",
        _item_anchor(model, field, owner.home),
        [*notes, f"worked on in: {spread}", *others],
    )


def shallow_modules(model: Model, graph: Graph) -> list[Finding]:
    """The package, or a module with modules inside it (a directory), that shows more functions
    than a reader holds in mind, at least as many as it hides, and a list that long: more things,
    or more functions of one thing. A thing's functions are its methods and the module's free
    functions that use it; one that uses none of the module's types is a thing of its own. It
    counts its working functions, those that are not wrappers, each at its thing's home. It shows
    those that code outside it uses, through wrappers."""
    judged = {n for n in range(len(model.nodes)) if model.has_children(n)}

    def home(item: int) -> int | None:
        thing = graph.thing_of[item]
        return None if thing is None else graph.things[thing].home

    def working(item: int) -> bool:
        return model.items[item].kind == "function" and item not in model.wrappers

    total: dict[int, int] = {}
    for item in range(len(model.items)):
        at = home(item)
        if at is None or not working(item):
            continue
        for module in model.ancestors(at):
            if module in judged:
                total[module] = total.get(module, 0) + 1
    shown: dict[int, set[int]] = {}
    for use in graph.uses:
        at = home(use.item)
        if at is None or not working(use.item):
            continue
        reference = model.references[use.reference]
        user = reference.source if use.user is None else graph.things[use.user].home
        for module in model.ancestors(at):
            if model.is_within(user, module):
                break
            if module in judged:
                shown.setdefault(module, set()).add(use.item)
    known = _types_known(model, graph)
    findings = []
    for module in sorted(judged):
        functions = shown.get(module)
        if not functions:
            continue
        everything = total.get(module, 0)
        hidden = max(0, everything - len(functions))
        notes = _too_long(_lists(model, graph, known, module, functions))
        if len(functions) > HELD_IN_MIND and notes and hidden <= len(functions) * BREAK_EVEN:
            name = model.display(module)
            findings.append(
                Finding(
                    "shallow-module",
                    name,
                    f"`{name}` is shallow: it shows {len(functions)} of its "
                    f"{counted(everything, 'function')}",
                    (name, None),
                    [*notes, f"hides {hidden}: a deep module hides more than it shows"],
                )
            )
    return findings


def _types_known(model: Model, graph: Graph) -> dict[int, set[int]]:
    def kind(thing: int) -> str:
        return model.items[graph.things[thing].item].kind

    known: dict[int, set[int]] = {}
    for use in graph.uses:
        used = graph.thing_of[use.item]
        if (
            use.user is not None
            and used is not None
            and kind(use.user) == "function"
            and kind(used) == "type"
        ):
            known.setdefault(use.user, set()).add(used)
    return known


def _lists(model, graph, known, module, shown) -> list[tuple[str, list[str]]]:
    """The lists a reader learns what `module` shows by: each thing it shows, with the names of
    its functions there, widest first. A method is on its type's list, and a free function on the
    list of each type of `module` it knows, or on its own if it knows none."""
    by_thing: dict[int, list[str]] = {}
    for fn in sorted(shown):
        thing = graph.thing_of[fn]
        if thing is None:
            continue
        on = [thing]
        if graph.things[thing].item == fn:
            types = [
                t for t in known.get(thing, ()) if model.is_within(graph.things[t].home, module)
            ]
            if types:
                on = types
        for at in on:
            by_thing.setdefault(at, []).append(model.items[fn].name)
    result = [(model.items[graph.things[t].item].name, sorted(fns)) for t, fns in by_thing.items()]
    result.sort(key=lambda r: (locale_key(r[0]), locale_key(",".join(r[1]))))
    result.sort(key=lambda r: -len(r[1]))
    return result


def _too_long(lists: list[tuple[str, list[str]]]) -> list[str]:
    notes = []
    if len(lists) > HELD_IN_MIND:
        notes.append(f"shows {counted(len(lists), 'thing')}: {listed([t for t, _ in lists])}")
    for thing, fns in lists:
        if len(fns) > HELD_IN_MIND:
            notes.append(f"`{thing}` shows {counted(len(fns), 'function')}: {listed(fns)}")
    return notes


def _item_anchor(model: Model, item: int, home: int) -> tuple[str, int | None]:
    found = model.items[item]
    if found.file:
        return found.file, found.line
    return model.display(home), None
