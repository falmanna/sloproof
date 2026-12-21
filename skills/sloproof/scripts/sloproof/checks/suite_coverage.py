"""`suites`: every test in the repository runs in one declared suite, so none sits where no
workflow runs it. A test file, by the usual names (`changes.TEST_FILE`) or a pattern the root config adds in
`[tamper] tests`, belongs to the suite
whose `paths` hold it: one an app's or the root's `.sloproof/config.toml` declares under
`[[tests]]`, which `sp test` runs and the generated tests workflow runs in CI.

- `test-not-run`: a test file no suite holds.
- `test-in-two-suites`: a test file two suites hold, which would run twice.
- `suite-without-tests`: a suite whose `paths` hold no test file, so it is declared wrong.

In a suite with `covers`, where code no part holds runs no test, the links have to stay true:

- `cover-without-files`: a pattern that matches no file, as after a rename.
- `cover-without-tests`: a part none of the suite's tests carries, so its files run nothing.
- `test-without-cover`: a test no part picks, so no change to the code it tests runs it.
"""

from __future__ import annotations

from fnmatch import fnmatchcase
from pathlib import Path

from .. import agents, changes, suites
from ..context import CONFIG_DIR, App
from ..diagnostics import Diagnostic


def check(app: App) -> list[Diagnostic]:
    root = app.dir
    declared = [
        (folder, suite)
        for folder in dict.fromkeys([".", *agents.app_configs(root)])
        for suite in suites.declared(root / folder, root)
    ]
    tests = suites.test_files(app)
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
    tracked = changes.tracked(app)
    for folder, suite in declared:
        config = (
            f"{CONFIG_DIR}/config.toml" if folder == "." else f"{folder}/{CONFIG_DIR}/config.toml"
        )
        if suite.covers:
            found += _links(suite, root, config, tracked)
        if not any(suite.owns(path) is not None for path in tests):
            found.append(
                Diagnostic(
                    config,
                    "suite-without-tests",
                    f"{suite.label}: its `paths` hold no test file; fix them, or remove the suite",
                )
            )
    return found


def _links(suite: suites.Suite, root: Path, config: str, tracked: list[str]) -> list[Diagnostic]:
    """What breaks the links between the suite's tests and the code its `covers` name."""
    layouts = suites.app_layouts(suite, root)
    tests = suites.suite_tests(suite, root, layouts)
    found = []
    for part, patterns in suite.covers:
        for pattern in patterns:
            if not any(fnmatchcase(p, pattern) and (root / p).is_file() for p in tracked):
                message = f"{suite.label}: `{pattern}`, which `{part}` covers, matches no file"
                found.append(Diagnostic(config, "cover-without-files", message))
        if not any(suites.picks(suite, part, test) for test in tests):
            message = f"{suite.label}: none of its tests is picked by `{part}`, which it covers"
            found.append(Diagnostic(config, "cover-without-tests", message))
    parts = {part for part, _ in suite.covers} | _folder_parts(layouts, tracked)
    for test in tests:
        if not any(suites.picks(suite, part, test) for part in parts):
            path = test.path if suite.dir == "." else f"{suite.dir}/{test.path}"
            message = (
                f"{suite.label}: no part picks it, so no change to the code it tests runs it: "
                "give it its part's tag or folder, and the part its files in `covers`"
            )
            found.append(Diagnostic(path, "test-without-cover", message))
    return found


def _folder_parts(layouts: list[tuple[App, changes.Layout]], tracked: list[str]) -> set[str]:
    """The parts the apps' own folders show."""
    return {
        part
        for app, layout in layouts
        for path in tracked
        if path.startswith(app.prefix)
        and (part := changes.part_of(path[len(app.prefix) :], layout))
    }
