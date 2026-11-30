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

USE = re.compile(r"^\s*use\s+\\?([A-Z][\w\\]*)(?:\s+as\s+\w+)?\s*;", re.MULTILINE)
FQCN = re.compile(r"\\(App(?:\\[A-Z]\w*)+)\b")
NAMESPACE = re.compile(r"^\s*namespace\s+([\w\\]+)\s*;", re.MULTILINE)
STRICT = re.compile(r"declare\s*\(\s*strict_types\s*=\s*1\s*\)")
INLINE_VALIDATION = re.compile(r"\$request->validate\(|\bValidator::make\(|\bvalidator\(")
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
    """Comments blanked line for line, so line numbers still hold."""
    text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.DOTALL)
    return re.sub(r"(?m)^\s*(//|#(?!\[)).*$", "", text)


def _uses(code: str) -> list[tuple[str, int]]:
    found = {}
    for pattern in (USE, FQCN):
        for match in pattern.finditer(code):
            found.setdefault(match.group(1), code.count("\n", 0, match.start()) + 1)
    return sorted(found.items(), key=lambda item: item[1])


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
