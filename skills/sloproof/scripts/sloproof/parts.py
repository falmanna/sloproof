"""Where an app's code sits: each stack's source root, its features and the code they share, and
the part of the app a path falls in."""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass
from typing import Any

from .context import App, addon_dirs, stacks

SOURCE = {"react": "src", "vue": "src", "nextjs": "src", "node": "src", "flutter": "lib"}
"""Where each stack keeps its source by default."""

SHARED_DIRS = {
    "react": ("components", "hooks", "lib", "stores", "constants", "types", "utils"),
    "vue": (
        "components",
        "composables",
        "utils",
        "stores",
        "plugins",
        "layouts",
        "constants",
        "types",
    ),
    "nextjs": ("components", "hooks", "store", "lib"),
}
"""The directories under a web stack's source root that no feature owns, by default."""


def source(section: dict[str, Any], stack: str) -> str:
    """Where the stack's code is: its `src` setting, else the stack's default; "." is the app."""
    return posixpath.normpath(section.get("src", SOURCE[stack]))


def features(section: dict[str, Any], stack: str) -> list[str]:
    """Where the stack's features sit, as patterns, `*` standing for one directory name: its
    `features` setting (a directory holding them, or patterns, the first match winning), else
    `<src>/features`."""
    found = section.get("features", posixpath.join(source(section, stack), "features"))
    patterns = [
        posixpath.normpath(p).strip("/") for p in ([found] if isinstance(found, str) else found)
    ]
    return [pattern if "*" in pattern else f"{pattern}/*" for pattern in patterns]


def shared(section: dict[str, Any], stack: str) -> list[str]:
    """The directories no feature owns, even where a `features` pattern matches them: the
    `shared` setting, else the stack's under its source root."""
    defaults = [posixpath.join(source(section, stack), d) for d in SHARED_DIRS.get(stack, ())]
    return [posixpath.normpath(d).strip("/") for d in section.get("shared", defaults)]


@dataclass(frozen=True)
class Layout:
    """Where an app's parts sit: each pattern, `*` standing for one directory name, with the
    directory a part's name starts below, the first match winning; the directories no part owns;
    and the stacks' source roots."""

    parts: tuple[tuple[str, str], ...] = ()
    shared: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()


def part_layout(app: App) -> Layout:
    """The app's layout: each web or Flutter stack's `features`, named by their path below the
    directories every pattern shares, so `admin/users` and `shop/users` stay two parts, and its
    `shared` code; for Odoo, each addon, named by its folder as `--test-tags` names it, unless
    the app is one."""
    parts: list[tuple[str, str]] = []
    common: list[str] = []
    sources: list[str] = []
    for stack in stacks(app.dir):
        section = app.section(stack)
        if stack == "odoo":
            found = [path.relative_to(app.dir).as_posix() for path in addon_dirs(app)]
            parts += [(path, posixpath.dirname(path)) for path in found if path != "."]
        elif stack in SOURCE:
            patterns = features(section, stack)
            base = posixpath.commonpath([posixpath.dirname(p.split("*", 1)[0]) for p in patterns])
            parts += [(pattern, base) for pattern in patterns]
            common += shared(section, stack)
            sources.append(source(section, stack))
    return Layout(tuple(parts), tuple(common), tuple(sources))


def part_of(path: str, layout: Layout) -> str | None:
    """The name of the part a path in the app falls in, or None for one in no part or in
    `shared`."""
    if any(path.startswith(f"{d}/") for d in layout.shared):
        return None
    for pattern, base in layout.parts:
        regex = "[^/]+".join(map(re.escape, pattern.split("*")))
        if match := re.match(f"({regex})/", path):
            return match.group(1)[len(base) + 1 :] if base else match.group(1)
    return None


def in_source(path: str, layout: Layout) -> bool:
    """Whether a path in the app is code under a stack's source root; with the app as its root,
    in a folder of it, as the configs sit beside the folders."""
    return any(
        path.startswith(f"{root}/") if root != "." else "/" in path for root in layout.sources
    )
