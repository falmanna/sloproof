"""The Laravel stack's structure, read from `use` statements and class references.

Cycles between directories are the `deslop` check's `module-cycle`.

Rules:
- `layer-direction`: a namespace uses one it sits below (`[laravel.layers]`; by default nothing
  under `App\\Models`, `App\\Services`, `App\\Repositories`, `App\\Jobs` or `App\\Enums` knows
  `App\\Http`, and models know no service or repository).
- `seam`: a class or facade listed in `[laravel.seams]` is used outside the code that wraps it.
- `controller-validates`: a controller validates inline instead of through a FormRequest.
- `controller-queries`: a controller queries through `DB::` instead of a service.
- `strict-types`: a PHP file under `app/` lacks `declare(strict_types=1)` (off with
  `strict-types = false`).

    [laravel.layers]
    "App\\Http\\Controllers\\API\\V2" = ["App\\Models"]
    [laravel.seams]
    "Illuminate\\Support\\Facades\\Storage" = ["app/Services/Storage/"]
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from ..context import SKIP_DIRS, App
from ..diagnostics import Diagnostic

USE = re.compile(r"^\s*use\s+(?:function\s+|const\s+)?([\w\\\s,{}]+?)\s*;", re.MULTILINE)
"""A `use` statement: one name, a list (`use A, B;`) or a group (`use App\\Http\\{A, B};`)."""
NAME = re.compile(r"\\?([A-Z][\w\\]*)(?:\s+as\s+\w+)?")
FQCN = re.compile(r"\\(App(?:\\[A-Z]\w*)+)\b")
NAMESPACE = re.compile(r"^\s*namespace\s+([\w\\]+)\s*;", re.MULTILINE)
STRICT = re.compile(r"declare\s*\(\s*strict_types\s*=\s*1\s*\)")
INLINE_VALIDATION = re.compile(
    r"(?:\$\w+|\brequest\(\))->validate(?:WithBag)?\(|\bValidator::make\(|\bvalidator\("
)
CODE = re.compile(
    r"""('(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")|/\*.*?\*/|(?://|#(?!\[))[^\n]*""", re.DOTALL
)
"""A string, kept, or a comment: a `#[Attribute]` is code."""
RAW_QUERY = re.compile(r"\bDB::")
LAYERS = {
    "App\\Models": ["App\\Http", "App\\Services", "App\\Repositories"],
    "App\\Services": ["App\\Http"],
    "App\\Repositories": ["App\\Http", "App\\Services"],
    "App\\Jobs": ["App\\Http"],
    "App\\Enums": ["App\\Http", "App\\Services", "App\\Repositories", "App\\Models"],
}


def check(app: App) -> list[Diagnostic]:
    config = app.section("laravel")
    layers = config.get("layers", LAYERS)
    seams = config.get("seams", {})
    strict = config.get("strict-types", True)

    diagnostics: list[Diagnostic] = []
    for path in _php_files(app.dir / "app", app.dir):
        text = (app.dir / path).read_text(encoding="utf-8", errors="replace")
        code = _strip_comments(text)
        namespace = (NAMESPACE.search(code) or [None, ""])[1]
        uses = _uses(code)

        if strict and not STRICT.search(code):
            diagnostics.append(
                Diagnostic(path, "strict-types", "add `declare(strict_types=1);`", 1)
            )
        for name, line in uses:
            for owner, forbidden in layers.items():
                if _under(namespace, owner):
                    hit = next((f for f in forbidden if _under(name, f)), None)
                    if hit and not _under(name, owner):
                        diagnostics.append(
                            Diagnostic(
                                path,
                                "layer-direction",
                                f"`{namespace}` uses `{name}`, from `{hit}` above it",
                                line,
                            )
                        )
        diagnostics.extend(_seams(path, code, seams))
        if path.startswith("app/Http/Controllers/"):
            diagnostics.extend(
                _matches(
                    path,
                    code,
                    INLINE_VALIDATION,
                    "controller-validates",
                    "validates inline: move the rules to a FormRequest",
                )
            )
            diagnostics.extend(
                _matches(
                    path,
                    code,
                    RAW_QUERY,
                    "controller-queries",
                    "queries through `DB::`: move the query behind a service",
                )
            )
    return diagnostics


def _php_files(root: Path, app_dir: Path):
    for current, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(names):
            if name.endswith(".php"):
                yield (Path(current) / name).relative_to(app_dir).as_posix()


def _strip_comments(text: str) -> str:
    """Comments blanked line for line, so line numbers still hold; strings kept whole, so a
    `/*` or `//` inside one starts no comment."""
    return CODE.sub(lambda m: m.group(1) or "\n" * m.group(0).count("\n"), text)


def _uses(code: str) -> list[tuple[str, int]]:
    found = {}
    for match in USE.finditer(code):
        line = code.count("\n", 0, match.start()) + 1
        for name in _imported(match.group(1)):
            found.setdefault(name, line)
    for match in FQCN.finditer(code):
        found.setdefault(match.group(1), code.count("\n", 0, match.start()) + 1)
    return sorted(found.items(), key=lambda item: item[1])


def _imported(clause: str) -> list[str]:
    """The names a `use` clause imports, a group's each with its prefix."""
    prefix, _, group = clause.partition("{")
    parts = (
        [prefix + part.strip() for part in group.rstrip("}").split(",")]
        if group
        else clause.split(",")
    )
    names = [NAME.fullmatch(part.strip()) for part in parts]
    return [name.group(1) for name in names if name]


def _under(name: str, namespace: str) -> bool:
    return name == namespace or name.startswith(namespace + "\\")


def _seams(path: str, code: str, seams: dict[str, list[str]]):
    for fqcn, homes in seams.items():
        if any(home in path for home in homes):
            continue
        short = fqcn.rsplit("\\", 1)[-1]
        pattern = re.compile(
            rf"^\s*use\s+\\?{re.escape(fqcn)}\b|\\?\b{re.escape(short)}::", re.MULTILINE
        )
        for match in pattern.finditer(code):
            yield Diagnostic(
                path,
                "seam",
                f"`{short}` is used only in {', '.join(homes)}",
                code.count("\n", 0, match.start()) + 1,
            )


def _matches(path: str, code: str, pattern: re.Pattern, rule: str, message: str):
    for match in pattern.finditer(code):
        yield Diagnostic(path, rule, message, code.count("\n", 0, match.start()) + 1)
