"""`tamper`: what a change does to the tests and CI that would let broken code through.

It compares the working tree with where the branch left its base (`SLOPROOF_BASE`, else
the pull request's base, else `main`) and reports, per file:

- `test-file-deleted`, `tests-removed`: test files that hold fewer tests than on the base, when
  the change holds fewer tests in all. A test is known by its name, so the total keeps a test
  that was renamed, rewritten or moved, and the review judges whether it still holds;
- `test-skipped`, `test-focused`: skip or focus markers the change added;
- `test-config-loosened`: a test runner's config that now leaves tests out (PHPUnit
  `<exclude>`, pytest `--ignore`/`--deselect`, Playwright/Vitest/Jest ignore patterns, Dart
  `skip:`);
- `ci-loosened`, `ci-tests-removed`: workflow steps that can no longer fail, or test commands
  the workflows no longer run;
- `lint-config-loosened`, `config-loosened`: a linter's config, or sloproof's, that now turns a
  rule or a check off or leaves code out of one (`configs.py`).

A deletion the user approved is accepted like any finding: `check . --only tamper --update`,
once the check reports only that deletion, committed with the change (`CHANGES` in
`checks/__init__.py`). How a test is written is `test-code`'s (`testing.py`).
"""

from __future__ import annotations

import re
from collections import Counter

from .. import changes
from ..context import App
from ..diagnostics import Diagnostic
from . import configs, testing

WORKFLOW_PATH = re.compile(r"^\.github/workflows/[^/]+\.ya?ml$")

SKIP = re.compile(
    r"@unittest\.skip|@pytest\.mark\.(?:skip|xfail)|\bskipTest\(|\bpytest\.skip\("
    r"|markTest(?:Skipped|Incomplete)\(|->todo\(|#\[Skip"
    # Pest's `->skip()`, with a reason or a condition; a query's `->skip(10)` is no marker.
    r"|->skip\(\s*(?:\)|['\"]|true\b|false\b|fn\b|function\b|static\b)"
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
RUN = re.compile(r"^([ \t]*)(?:-[ \t]*)?run:[ \t]*(.*)$", re.MULTILINE)
TEST_COMMAND = re.compile(
    r"\b(?:test|tests|pytest|phpunit|pest|playwright|vitest|jest|test-enable|sloproof)\b"
)
COVERAGE = re.compile(r"\bcoverage\s*:\s*\{")


def check(app: App) -> list[Diagnostic]:
    base = changes.merge_base(app)
    extra = app.section("tamper").get("tests", [])
    diagnostics, tests = [], []
    for old, new in [*changes.modified(app, base), *((p, p) for p in changes.added(app, base))]:
        if new and not (app.dir / new).is_file():
            continue  # not a file of the repository's: a submodule, or one deleted since
        before = changes.show(app, base, old)
        after = (app.dir / new).read_text(encoding="utf-8", errors="replace") if new else ""
        path = new or old
        if testing.is_test(path, extra) or testing.is_test(old, extra):
            tests.append((path, before, after, new is None))
            diagnostics += compare_tests(path, before, after)
        if WORKFLOW_PATH.match(old) or (new and WORKFLOW_PATH.match(new)):
            diagnostics += compare_workflow(path, before, after)
        diagnostics += compare_test_config(path, before, after)
        diagnostics += configs.compare(path, before, after)
    return diagnostics + removed_tests(tests)


def removed_tests(tests: list[tuple[str, str, str, bool]]) -> list[Diagnostic]:
    """The files that lost tests, when the change as a whole holds fewer than its base."""
    counts = [
        (path, _cases(path, before), _cases(path, after), gone)
        for path, before, after, gone in tests
    ]
    if sum(len(c[2]) for c in counts) >= sum(len(c[1]) for c in counts):
        return []
    diagnostics = []
    for path, before, after, deleted in counts:
        if len(after) < len(before):
            names = ", ".join(sorted((Counter(before) - Counter(after)).elements())[:10])
            if deleted:
                message = f"deleted with {len(before)} tests the change does not make up: {names}"
                diagnostics.append(Diagnostic(path, "test-file-deleted", message))
            else:
                message = (
                    f"{len(before) - len(after)} fewer tests, not made up elsewhere; gone: {names}"
                )
                diagnostics.append(Diagnostic(path, "tests-removed", message))
    return diagnostics


def compare_tests(path: str, before: str, after: str) -> list[Diagnostic]:
    diagnostics = []
    markers = [
        ("test-skipped", SKIP, "skip markers added: a broken test is fixed, not skipped"),
        ("test-focused", FOCUS, "focus markers added: they skip every other test"),
    ]
    for rule, pattern, what in markers:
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
    dropped = _test_commands(before) - _test_commands(after)
    if dropped > 0:
        message = f"{dropped} test or check commands no longer run"
        diagnostics.append(Diagnostic(path, "ci-tests-removed", message))
    return diagnostics


def _test_commands(workflow: str) -> int:
    """The lines of the workflow's `run` steps, a `run: |` block's included, that run a test or
    a check."""
    lines = workflow.splitlines()
    commands = []
    for match in RUN.finditer(workflow):
        value = match.group(2)
        if not value.startswith(("|", ">")):
            commands.append(value)
            continue
        at = workflow.count("\n", 0, match.start()) + 1
        depth = len(match.group(1))
        for line in lines[at:]:
            if line.strip() and len(line) - len(line.lstrip()) <= depth:
                break
            commands.append(line)
    return sum(1 for command in commands if TEST_COMMAND.search(command))


def compare_test_config(path: str, before: str, after: str) -> list[Diagnostic]:
    for file, excludes in TEST_CONFIGS:
        if file.search(path):
            before, after = _without_coverage(before), _without_coverage(after)
            added = len(excludes.findall(after)) - len(excludes.findall(before))
            if added > 0:
                message = f"{added} ways to leave tests out added to the test runner's config"
                return [Diagnostic(path, "test-config-loosened", message)]
    return []


def _without_coverage(text: str) -> str:
    """The config without its `coverage: {...}` blocks, whose `exclude` leaves no test out."""
    while match := COVERAGE.search(text):
        depth, end = 0, len(text)
        for at in range(match.end() - 1, len(text)):
            depth += {"{": 1, "}": -1}.get(text[at], 0)
            if depth == 0:
                end = at + 1
                break
        text = text[: match.start()] + text[end:]
    return text


def _cases(path: str, text: str) -> list[str]:
    return [case.name for case in testing.cases(path, text)]
