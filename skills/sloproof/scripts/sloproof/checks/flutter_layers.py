"""The Flutter stack's layering, read from import directives.

The layout, by default (each part a `[flutter]` key, so an app laid out otherwise names its own):

    lib/app/        wiring: routes, dependency injection          wiring = ["lib/app"]
    lib/core/       infrastructure no feature owns                 below = ["lib/core", "lib/shared"]
    lib/shared/     widgets no feature owns
    lib/features/<feature>/{ui,cubit,data}/                        features = "lib/features"
                                                                   layers = [["ui"], ["cubit", "bloc"], ["data"]]

Rules:
- `core-not-to-features`: what sits below features never imports a feature or the wiring.
- `no-cross-feature`: a feature never imports another feature (exceptions in `feature-imports`).
- `layer-direction`: a feature's layers point down `layers`, never back up.
- `ui-not-to-repository`: the top layer reaches data through the state layer, never a repository.
- `cubit-not-to-flutter`: the state layer (the second of `layers`) holds state, not widgets;
  only `flutter/foundation.dart`.
- `seam`: a package listed in `[flutter.seams]` is imported only where it is wrapped.

    [flutter.feature-imports]
    dashboard = ["work_orders"]
    [flutter.seams]
    "package:dio/" = ["lib/core/network/", "/data/"]
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from ..context import SKIP_DIRS, App
from ..diagnostics import Diagnostic

DIRECTIVE = re.compile(r"""^\s*(?:import|export)\s+['"]([^'"]+)['"]""", re.MULTILINE)


@dataclass(frozen=True)
class Layout:
    features: str = "lib/features"
    below: tuple[str, ...] = ("lib/core", "lib/shared")
    wiring: tuple[str, ...] = ("lib/app",)
    layers: tuple[tuple[str, ...], ...] = (("ui",), ("cubit", "bloc"), ("data",))

    @classmethod
    def of(cls, config: dict) -> Layout:
        default = cls()
        return cls(
            features=config.get("features", default.features).rstrip("/"),
            below=tuple(d.rstrip("/") for d in config.get("below", default.below)),
            wiring=tuple(d.rstrip("/") for d in config.get("wiring", default.wiring)),
            layers=tuple(tuple(level) for level in config.get("layers", default.layers)),
        )

    def rank(self, layer: str | None) -> int | None:
        """0 for the top layer, counting down; None for a directory that is no layer."""
        return next((i for i, level in enumerate(self.layers) if layer in level), None)

    def feature(self, path: str) -> tuple[str, str | None] | None:
        """(feature, its layer directory) for a path inside a feature."""
        if not path.startswith(self.features + "/"):
            return None
        parts = path[len(self.features) + 1 :].split("/")
        if len(parts) < 2:
            return None  # a file beside the features, in none of them
        return parts[0], parts[1] if len(parts) > 2 else None


def check(app: App) -> list[Diagnostic]:
    package = _package_name(app.dir)
    config = app.section("flutter")
    exceptions = config.get("feature-imports", {})
    seams = config.get("seams", {})
    layout = Layout.of(config)
    diagnostics = []
    for path in _dart_files(app.dir / "lib", app.dir):
        text = (app.dir / path).read_text(encoding="utf-8", errors="replace")
        code = "\n".join(
            "" if line.lstrip().startswith("//") else line for line in text.splitlines()
        )
        for match in DIRECTIVE.finditer(code):
            line = code.count("\n", 0, match.start()) + 1
            uri = match.group(1)
            target = _resolve(uri, path, package)
            for rule, message in _judge(path, uri, target, exceptions, seams, layout):
                diagnostics.append(Diagnostic(path, rule, message, line))
    return diagnostics


def _package_name(app_dir: Path) -> str | None:
    pubspec = app_dir / "pubspec.yaml"
    if not pubspec.exists():
        return None
    match = re.search(r"^name:\s*(\S+)", pubspec.read_text(encoding="utf-8"), re.MULTILINE)
    return match.group(1) if match else None


def _dart_files(root: Path, app_dir: Path):
    for current, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(names):
            if name.endswith(".dart") and not name.endswith((".g.dart", ".freezed.dart")):
                yield (Path(current) / name).relative_to(app_dir).as_posix()


def _resolve(uri: str, source: str, package: str | None) -> str | None:
    """The `lib/...` path an import of this app points at, or None for another package."""
    if package and uri.startswith(f"package:{package}/"):
        return "lib/" + uri.removeprefix(f"package:{package}/")
    if ":" in uri:
        return None
    joined = PurePosixPath(source).parent / uri
    parts: list[str] = []
    for part in joined.parts:
        if part == "..":
            if parts:
                parts.pop()
        elif part != ".":
            parts.append(part)
    return "/".join(parts)


def _judge(source: str, uri: str, target: str | None, exceptions, seams, layout: Layout):
    here = layout.feature(source)
    if target is None:
        yield from _seam(source, uri, seams)
        if (
            here
            and len(layout.layers) > 1
            and layout.rank(here[1]) == 1
            and uri.startswith("package:flutter/")
            and uri != "package:flutter/foundation.dart"
        ):
            yield (
                "cubit-not-to-flutter",
                f"`{here[1]}/` imports `{uri}`: keep widgets in the top layer",
            )
        return

    if _under(source, layout.below) and _under(target, (layout.features, *layout.wiring)):
        yield (
            "core-not-to-features",
            f"`{source.split('/')[1]}/` imports `{target}`: it sits below features",
        )
        return

    there = layout.feature(target)
    if here and there and here[0] != there[0]:
        if there[0] not in exceptions.get(here[0], []):
            yield (
                "no-cross-feature",
                (
                    f"feature `{here[0]}` imports `{target}` from feature `{there[0]}`: "
                    "move what both need below the features"
                ),
            )
        return

    if here and there:
        source_rank, target_rank = layout.rank(here[1]), layout.rank(there[1])
        if source_rank is not None and target_rank is not None and target_rank < source_rank:
            yield (
                "layer-direction",
                f"`{here[1]}/` imports `{target}` from `{there[1]}/`, above it",
            )
        if (
            source_rank == 0
            and target_rank == len(layout.layers) - 1
            and target.endswith("_repository.dart")
        ):
            yield (
                "ui-not-to-repository",
                f"`{here[1]}/` imports `{target}`: go through the state layer",
            )


def _under(path: str, roots) -> bool:
    return any(path == root or path.startswith(root + "/") for root in roots)


def _seam(source: str, uri: str, seams):
    for package, homes in seams.items():
        if uri.startswith(package) and not any(home in source for home in homes):
            yield "seam", f"`{package}` is imported only in {', '.join(homes)}"
