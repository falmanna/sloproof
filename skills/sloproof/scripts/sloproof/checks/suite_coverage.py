"""`suites`: every test in the repository runs in one declared suite, so none sits where no
workflow runs it. A test file, by the usual names (`changes.TEST_FILE`) or a pattern the root config adds in
`[tamper] tests`, belongs to the suite
whose `paths` hold it: one an app's or the root's `.sloproof/config.toml` declares under
`[[tests]]`, which `sp test` runs and the generated tests workflow runs in CI.

- `test-not-run`: a test file no suite holds.
- `test-in-two-suites`: a test file two suites hold, which would run twice.
- `suite-without-tests`: a suite whose `paths` hold no test file, so it is declared wrong.
"""

from __future__ import annotations

from pathlib import PurePosixPath

from .. import agents, changes, suites
from ..context import CONFIG_DIR, SKIP_DIRS, App
from ..diagnostics import Diagnostic
from . import layout


def check(app: App) -> list[Diagnostic]:
    root = app.dir
    declared = [
        (folder, suite)
        for folder in dict.fromkeys([".", *agents.app_configs(root)])
        for suite in suites.declared(root / folder, root)
    ]
    extra = app.section("tamper").get("tests", [])
    tests = [
        path
        for path in changes.tracked(app)
        if (changes.TEST_FILE.search(path) or any(layout.matches(path, p) for p in extra))
        and not SKIP_DIRS.intersection(PurePosixPath(path).parts)
        and (root / path).is_file()
    ]
    found = []
    for path in sorted(tests):
        holding = [suite.label for _, suite in declared if suite.owns(path) is not None]
        if not holding:
            found.append(
                Diagnostic(
                    path,
                    "test-not-run",
                    "no suite runs it: declare the one that does under [[tests]] in its app's "
                    f"{CONFIG_DIR}/config.toml, or delete the test",
                )
            )
        elif len(holding) > 1:
            found.append(
                Diagnostic(
                    path,
                    "test-in-two-suites",
                    f"the suites {' and '.join(holding)} both hold it: narrow their `paths`",
                )
            )
    for folder, suite in declared:
        if not any(suite.owns(path) is not None for path in tests):
            config = (
                f"{CONFIG_DIR}/config.toml"
                if folder == "."
                else f"{folder}/{CONFIG_DIR}/config.toml"
            )
            found.append(
                Diagnostic(
                    config,
                    "suite-without-tests",
                    f"{suite.label}: its `paths` hold no test file; fix them, or remove the suite",
                )
            )
    return found
