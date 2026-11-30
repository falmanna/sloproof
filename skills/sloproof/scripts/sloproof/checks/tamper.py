"""`tamper`: what a change does to the tests and CI that would let broken code through.

It compares the working tree with where the branch left its base (`SLOPROOF_BASE`, else
the pull request's base, else `main`) and reports, per file:

- `test-file-deleted`, `tests-removed`: test cases that existed on the base and are gone;
- `test-skipped`, `test-focused`: skip or focus markers the change added;
- `test-config-loosened`: a test runner's config that now leaves tests out (PHPUnit
  `<exclude>`, pytest `--ignore`/`--deselect`, Playwright/Vitest/Jest ignore patterns, Dart
  `skip:`);
- `ci-loosened`, `ci-tests-removed`: workflow steps that can no longer fail, or test commands
  the workflows no longer run.

A deletion the user approved is accepted like any finding: `check . --only tamper --update`,
once the check reports only that deletion, committed with the change (`CHANGES` in
`checks/__init__.py`).
"""

from __future__ import annotations

import re
from collections import Counter

from .. import changes
from ..context import App
from ..diagnostics import Diagnostic
from . import layout

TEST_PATH = re.compile(
    r"(^|/)(tests?|e2e|integration_test|__tests__)/"
    r"|(^|/)test_[^/]+\.py$|_test\.(py|dart)$|Test\.php$|\.(test|spec)\.[cm]?[jt]sx?$"
)
WORKFLOW_PATH = re.compile(r"^\.github/workflows/[^/]+\.ya?ml$")

TEST_CASE = re.compile(
    r"^\s*(?:async\s+)?def\s+(test\w*)"  # Python
    r"|function\s+(test\w*)\s*\("  # PHPUnit
    r"|^\s*(?:it|test)\(\s*['\"]([^'\"]+)"  # Pest
    r"|\b(?:it|test)(?:\.(?:only|skip|todo|fixme|each\([^)]*\)))?\(\s*[`'\"]([^`'\"]+)"  # Jest, Playwright
    r"|\b(?:testWidgets|patrolTest)\(\s*['\"]([^'\"]+)",  # Flutter
    re.MULTILINE,
)
SKIP = re.compile(
    r"@unittest\.skip|@pytest\.mark\.(?:skip|xfail)|\bskipTest\(|\bpytest\.skip\("
    r"|markTest(?:Skipped|Incomplete)\(|->(?:skip|todo)\(|#\[Skip"
    r"|\b(?:it|test|describe)\.(?:skip|todo|fixme)\(|\bx(?:it|describe|test)\("
    r"|\bskip:\s*(?:true|['\"])|@Skip\("
)
FOCUS = re.compile(r"\b(?:it|test|describe)\.only\(|\bf(?:it|describe)\(")
LOOSE = re.compile(
    r"continue-on-error:\s*true|\|\|\s*(?:true|:)\s*$|\bif:\s*false\b"
    r"|--passWithNoTests|--pass-with-no-tests|\bexit 0\b",
    re.MULTILINE,
)
TEST_CONFIGS = [  # a runner's config file, and what in it leaves tests out
    (re.compile(r"(^|/)phpunit\.xml(\.dist)?$"), re.compile(r"<exclude>")),
    (
        re.compile(r"(^|/)(pytest\.ini|tox\.ini|setup\.cfg|pyproject\.toml)$"),
        re.compile(r"--ignore|--deselect|\bnorecursedirs\b|-k\s+['\"]?not\b"),
    ),
    (
        re.compile(r"(^|/)(playwright|vitest|jest)\.config\.[cm]?[jt]s$"),
        re.compile(
            r"testIgnore|testPathIgnorePatterns|modulePathIgnorePatterns|\bexclude\s*:|passWithNoTests|grepInvert"
        ),
    ),
    (re.compile(r"(^|/)dart_test\.yaml$"), re.compile(r"\bskip\s*:")),
]
TEST_COMMAND = re.compile(
    r"^\s*(?:-\s*)?run:.*\b(?:test|tests|pytest|phpunit|pest|playwright|vitest|jest"
    r"|--test-enable|sloproof)\b",
    re.MULTILINE,
)


def is_test(path: str, extra: list[str]) -> bool:
    """A test file by the usual conventions, or by a pattern the repository names in
    `[tamper] tests`."""
    return bool(TEST_PATH.search(path)) or any(layout.matches(path, p) for p in extra)


def check(app: App) -> list[Diagnostic]:
    base = changes.merge_base(app)
    extra = app.section("tamper").get("tests", [])
    diagnostics = []
    for old, new in changes.modified(app, base):
        if new and not (app.dir / new).is_file():
            continue  # not a file of the repository's: a submodule, or one deleted since
        before = changes.show(app, base, old)
        after = (app.dir / new).read_text(encoding="utf-8", errors="replace") if new else ""
        path = new or old
        if is_test(path, extra) or is_test(old, extra):
            diagnostics += compare_tests(path, before, after, deleted=new is None)
        if WORKFLOW_PATH.match(old) or (new and WORKFLOW_PATH.match(new)):
            diagnostics += compare_workflow(path, before, after)
        diagnostics += compare_test_config(path, before, after)
    return diagnostics


def compare_tests(path: str, before: str, after: str, deleted: bool = False) -> list[Diagnostic]:
    gone = Counter(_cases(before)) - Counter(_cases(after))
    diagnostics = []
    if gone:
        names = ", ".join(sorted(gone.elements())[:10])
        if deleted:
            message = f"deleted with {gone.total()} tests: {names}"
            diagnostics.append(Diagnostic(path, "test-file-deleted", message))
        else:
            message = f"{gone.total()} tests removed: {names}"
            diagnostics.append(Diagnostic(path, "tests-removed", message))
    for rule, pattern, what in (
        ("test-skipped", SKIP, "skip markers added: a broken test is fixed, not skipped"),
        ("test-focused", FOCUS, "focus markers added: they skip every other test"),
    ):
        added = len(pattern.findall(after)) - len(pattern.findall(before))
        if added > 0:
            diagnostics.append(Diagnostic(path, rule, f"{added} {what}"))
    return diagnostics


def compare_workflow(path: str, before: str, after: str) -> list[Diagnostic]:
    diagnostics = []
    loosened = len(LOOSE.findall(after)) - len(LOOSE.findall(before))
    if loosened > 0:
        message = f"{loosened} steps can no longer fail (continue-on-error, `|| true`, `if: false`)"
        diagnostics.append(Diagnostic(path, "ci-loosened", message))
    dropped = len(TEST_COMMAND.findall(before)) - len(TEST_COMMAND.findall(after))
    if dropped > 0:
        message = f"{dropped} test or check commands no longer run"
        diagnostics.append(Diagnostic(path, "ci-tests-removed", message))
    return diagnostics


def compare_test_config(path: str, before: str, after: str) -> list[Diagnostic]:
    for file, excludes in TEST_CONFIGS:
        if file.search(path):
            added = len(excludes.findall(after)) - len(excludes.findall(before))
            if added > 0:
                message = f"{added} ways to leave tests out added to the test runner's config"
                return [Diagnostic(path, "test-config-loosened", message)]
    return []


def _cases(text: str) -> list[str]:
    return [next(g for g in match.groups() if g) for match in TEST_CASE.finditer(text)]
