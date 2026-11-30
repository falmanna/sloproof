"""How a finding is worded: its circles, places and lists, never longer than a reader holds in mind."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from .graph import Graph
from .model import Model, Reference

HELD_IN_MIND = 7
"""What a reader can hold in mind at once: seven (Miller, 1956). A circle of more than seven is too
much anywhere; an interface of up to seven things, each with up to seven functions, needs no
justification. A note lists no more than this either."""

RULES = ("module-cycle", "tangle", "field-leak", "shallow-module")

Location = tuple[str, int]


@dataclass
class Finding:
    rule: str
    key: str
    """What it is about, stable while the code it names stands: members, a field, a module."""
    message: str
    anchor: Location | tuple[str, None]
    """Where the ratchet counts it: a file or module that stays put while the finding does."""
    notes: list[str]


@dataclass
class Tie:
    """The references by which one member of a circle knows another."""

    items: set[int] = field(default_factory=set)
    holders: set[int] = field(default_factory=set)
    sites: list[Location] = field(default_factory=list)
    written: dict[int, Location] = field(default_factory=dict)
    """By each module it is written in, its first site there."""

    def add(self, item: int, reference: Reference, module: int) -> None:
        self.items.add(item)
        if reference.holder is not None:
            self.holders.add(reference.holder)
        site = (reference.file, reference.line)
        first = self.written.get(module)
        if first is None or site < first:
            self.written[module] = site
        if site not in self.sites:
            self.sites.append(site)

    def site(self) -> Location:
        return min(self.sites, default=("", 0))

    def note(self, model: Model, verb: str, pair: tuple[str, str]) -> str:
        site = self.site()
        elsewhere = [clickable(at) for at in sorted(set(self.written.values())) if at != site]
        also = f"; also at {listed(elsewhere)}" if elsewhere else ""
        return (
            f"{clickable(site)}: `{pair[0]}` {verb} `{pair[1]}` by "
            f"{counted(len(self.items), 'item')}: {listed(names(model, self.items))}{also}"
        )


def locale_key(text: str) -> tuple[str, str]:
    """Close to JavaScript's `localeCompare`: case folds first, lowercase before uppercase."""
    return text.casefold(), text.swapcase()


def clickable(location: Location) -> str:
    return f"{location[0]}:{location[1]}:1"


def listed(names: list[str]) -> str:
    shown = ", ".join(names[:HELD_IN_MIND])
    return f"{shown}, +{len(names) - HELD_IN_MIND} more" if len(names) > HELD_IN_MIND else shown


def counted(count: int, noun: str) -> str:
    return f"1 {noun}" if count == 1 else f"{count} {noun}s"


def names(model: Model, items: set[int]) -> list[str]:
    return [model.items[i].name for i in sorted(items)]


def full_name(model: Model, graph: Graph, thing: int) -> str:
    """`src/ai/core/evidence.ts::EvidenceRegistry`: where a thing is defined, and its name there."""
    t = graph.things[thing]
    return f"{model.display(t.home)}::{model.items[t.item].name}"


def circle_report(
    model: Model, verb: str, noun: str, members: int, ties: list[tuple[tuple[str, str], Tie]]
) -> tuple[Location | None, list[str]]:
    """Where a circle's cheapest tie is, a note for each tie (the ties of fewest items first: they
    are the cheapest to cut), and the shortest circle through the cheapest."""
    ties.sort(key=lambda t: (len(t[1].items), locale_key(t[0][0]), locale_key(t[0][1])))
    notes = [tie.note(model, verb, pair) for pair, tie in ties[:HELD_IN_MIND]]
    if len(ties) > HELD_IN_MIND:
        notes.append(f"and {counted(len(ties) - HELD_IN_MIND, 'more tie')}")
    circle = shortest_circle([pair for pair, _ in ties])
    if circle:
        path = [ties[at][0][0] for at in circle]
        notes.append(f"shortest circle: {' -> '.join(f'`{p}`' for p in [*path, path[0]])}")
    left = [
        counted(count, what)
        for count, what in (
            (members - len(circle), f"more {noun}"),
            (len(ties) - len(circle), "more tie"),
        )
        if count > 0
    ]
    if left and circle:
        notes[-1] += f" (not drawn: {', '.join(left)})"
    return (ties[0][1].site() if ties else None), notes


def shortest_circle(ties: list[tuple[str, str]]) -> list[int]:
    """The shortest circle through the first of `ties`: the indexes of the ties it takes, in order."""
    if not ties:
        return []
    start, end = ties[0]
    reached: dict[str, int | None] = {end: None}
    queue = deque([end])
    while queue:
        at = queue.popleft()
        if at == start:
            break
        for index, (user, used) in enumerate(ties):
            if user == at and used not in reached:
                reached[used] = index
                queue.append(used)
    circle = []
    at = start
    index = reached.get(at)
    while index is not None:
        circle.append(index)
        at = ties[index][0]
        index = reached.get(at)
    circle.append(0)
    return circle[::-1]
