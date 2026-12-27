"""`test-growth`: how many tests a change adds, and to which suite, for the reviewer to weigh.

Every test is run and read for as long as it exists, and agents write them easily, so a change
shows what it adds:

- `tests-grew`: a test file that holds more tests than on the change's base, when the change holds
  more in all, so a test that was moved or renamed is no growth;
- `mocks-added`: a test file with more mocks than on the base. A small test that needs one tests
  how the code is wired, which an E2E test proves, and not what it decides.

No pattern can tell that two tests prove the same case, or that a mock stands in for what a
framework expects to be mocked, so both are notices (`NOTICES`): the reviewer judges them, and
nothing fails.
"""

from __future__ import annotations

import re

from .. import agents, changes, suites
from ..context import App
from ..diagnostics import Diagnostic
from . import testing

# A replaced clock, environment or random value is an input, not code standing in for code.
INPUT = r"[^)\n]{0,80}\b(?:environ|time|sleep|now|utcnow|today|random|uuid4)\b"
MOCKS = {
    testing.SCRIPT: r"\b(?:vi|jest)\.(?:do)?[mM]ock\(",
    testing.PYTHON: rf"(?<![\w.])(?:mock\.|self\.)?patch(?:\.object|\.multiple)?\((?!{INPUT})"
    r"|\b(?:Magic|Async)?Mock\(",
    testing.PHP: r"\bMockery::(?:mock|spy)\("
    r"|->(?:createMock|createPartialMock|createStub|getMockBuilder|mock|partialMock|spy)\(",
    testing.DART: r"\bextends\s+Mock\w*|@Generate(?:Nice)?Mocks\(",
}


def check(app: App) -> list[Diagnostic]:
    base = changes.merge_base(app)
    extra = app.section("tamper").get("tests", [])
    read = []
    for old, new in [*changes.modified(app, base), *((p, p) for p in changes.added(app, base))]:
        if not any(path and testing.is_test(path, extra) for path in (old, new)):
            continue
        if new and not (app.dir / new).is_file():
            continue  # not a file of the repository's: a submodule, or one deleted since
        after = (app.dir / new).read_text(encoding="utf-8", errors="replace") if new else ""
        read.append((new or old, changes.show(app, base, old), after))
    return tests_grew(read, _declared(app)) + mocks_added(read)


def tests_grew(read: list[tuple[str, str, str]], declared: list[suites.Suite]) -> list[Diagnostic]:
    counts = [(p, len(testing.cases(p, was)), len(testing.cases(p, now))) for p, was, now in read]
    if sum(now for *_, now in counts) <= sum(was for _, was, _ in counts):
        return []
    return [
        Diagnostic(
            path,
            "tests-grew",
            f"from {was} to {now} tests, in {_suite(path, declared)}: each must prove a case that no "
            "other test proves",
        )
        for path, was, now in counts
        if now > was
    ]


def mocks_added(read: list[tuple[str, str, str]]) -> list[Diagnostic]:
    found = []
    for path, was, now in read:
        before, after = _mocks(path, was), _mocks(path, now)
        if after > before:
            message = (
                f"from {before} to {after} mocks: a small test gives the code that decides its values; what "
                "needs a mock is how the code is wired, which an E2E test proves"
            )
            found.append(Diagnostic(path, "mocks-added", message))
    return found


def _mocks(path: str, text: str) -> int:
    return sum(len(re.findall(p, text)) for files, p in MOCKS.items() if re.search(files, path))


def _suite(path: str, declared: list[suites.Suite]) -> str:
    return next((f"`{s.label}`" for s in declared if s.owns(path) is not None), "no suite")


def _declared(app: App) -> list[suites.Suite]:
    folders = dict.fromkeys([".", *agents.app_configs(app.dir)])
    return [suite for folder in folders for suite in suites.declared(app.dir / folder, app.dir)]
