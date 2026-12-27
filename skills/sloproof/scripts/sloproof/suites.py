"""`sloproof test [dir]`: run the test suites an app declares under `[[tests]]` in its
`.sloproof/config.toml`, the same command on a laptop and in CI. sloproof only decides what runs:
each suite's command is the app's own, and the services it needs come from the repository's
compose file, started as a project of their own with `.env.example`'s values, so no test reads
the development stack, its data or a secret.

With `--changed`, a suite runs only when the change reaches an app it tests or what the suite
watches, and then only the tests of the parts the change touches, the test files it changes and,
for other code, the tests the runner finds importing it, where the suite's `parts`, `files` and
`related` say how to pick them; whatever they cannot pick runs the whole suite. A part none of
the suite's tests covers is skipped, as the runner would find nothing to run for it, and so is a
change to sloproof's own files, its baselines and config, unless it changes the suite.

A suite's `covers` says which files each part's tests rely on, wherever they are, so any stack and
any folder structure can be linked to its tests; with it, code in an app's folders that no part
holds runs none of the suite."""

from __future__ import annotations

import os
import posixpath
import re
import shutil
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from . import agents, changes
from .context import SKIP_DIRS, App, read_config
from .diagnostics import ToolError
from .globs import matches
from .report import note

COMPOSE_FILES = ("compose.yaml", "compose.yml", "docker-compose.yaml", "docker-compose.yml")
"""The names `docker compose` looks for, upwards from where it runs."""

NAME = re.compile(r"[A-Za-z0-9_-]+")
"""A suite's name, which names its job and its output in the generated workflow."""


@dataclass(frozen=True)
class Suite:
    """One `[[tests]]` entry. Its directory and apps are relative to the repository root, its
    `paths` to its directory."""

    name: str
    dir: str
    command: tuple[str, ...]
    paths: tuple[str, ...]
    apps: tuple[str, ...]
    services: tuple[str, ...] = ()
    parts: tuple[str, ...] = ()
    join: str | None = None
    files: tuple[str, ...] = ()
    related: tuple[str, ...] = ()
    watch: tuple[str, ...] = ()
    covers: tuple[tuple[str, tuple[str, ...]], ...] = ()
    """Each part's name with the files its tests rely on, as globs from the repository root."""
    browsers: tuple[str, ...] = ()
    """The browsers CI installs for Playwright; none named: all of its default ones."""
    reports: tuple[str, ...] = ()
    """What CI keeps of a failed run, as paths from the repository root."""
    every_push: bool = False
    """Whether CI runs it on every push, in its app's workflow, and not once review is requested."""
    config: str = "."
    """The directory whose config declares the suite, from the repository root."""

    @property
    def playwright(self) -> bool:
        return bool(self.browsers) or any("playwright" in arg for arg in self.command)

    @property
    def label(self) -> str:
        return self.name if self.dir == "." else f"{self.dir}: {self.name}"

    def owns(self, path: str) -> str | None:
        """The path, relative to the suite's directory, when the suite's `paths` hold it."""
        inside = path if self.dir == "." else _inside(path, self.dir)
        return (
            inside if inside is not None and any(matches(inside, p) for p in self.paths) else None
        )

    def covering(self, path: str) -> set[str]:
        """The parts whose `covers` hold the path, given from the repository root."""
        return {
            part
            for part, patterns in self.covers
            if any(matches(path, pattern) for pattern in patterns)
        }


def declared(app_dir: Path, root: Path) -> list[Suite]:
    """The suites the directory's config declares, each checked for the keys it needs."""
    prefix = app_dir.resolve().relative_to(root.resolve()).as_posix()
    found: list[Suite] = []
    for index, entry in enumerate(read_config(app_dir).get("tests", [])):
        where = f"[[tests]] {index + 1} in {prefix}/.sloproof/config.toml"
        if not isinstance(entry, dict) or not NAME.fullmatch(str(entry.get("name", ""))):
            raise ToolError(f"{where}: each suite needs a `name` of letters, digits, - and _")
        if any(s.name == entry["name"] for s in found):
            raise ToolError(f"{where}: two suites are called {entry['name']}")
        join = entry.get("join")
        if join is not None and not isinstance(join, str):
            raise ToolError(f"{where}: `join` is a string")
        related = _strings(entry, "related", where)
        if related and not any("{source}" in arg for arg in related):
            raise ToolError(f"{where}: `related` is a command with an argument holding {{source}}")
        browsers = _strings(entry, "browsers", where)
        if not all(NAME.fullmatch(browser) for browser in browsers):
            raise ToolError(f"{where}: `browsers` are names Playwright installs, such as chromium")
        folder = _from_root(prefix, entry.get("dir", "."), where)
        every_push = entry.get("every-push", False)
        if type(every_push) is not bool:
            raise ToolError(f"{where}: `every-push` is true or false")
        reports = _strings(entry, "reports", where)
        found.append(
            Suite(
                name=entry["name"],
                dir=folder,
                command=_strings(entry, "command", where, required=True),
                paths=_strings(entry, "paths", where, required=True),
                apps=tuple(_from_root(".", app, where) for app in _strings(entry, "apps", where))
                or (prefix,),
                services=_strings(entry, "services", where),
                parts=_strings(entry, "parts", where),
                join=join,
                files=_strings(entry, "files", where),
                related=related,
                watch=_strings(entry, "watch", where),
                covers=_covers(entry, where),
                browsers=browsers,
                reports=tuple(_from_root(folder, path, where) for path in reports),
                every_push=every_push,
                config=prefix or ".",
            )
        )
        if every_push and (found[-1].services or found[-1].playwright or folder != prefix):
            raise ToolError(
                f"{where}: a suite with `every-push` runs in its app's checks, so it needs no "
                "`services`, no browser and no `dir` of its own"
            )
    return found


def everywhere(root: Path) -> list[tuple[str, Suite]]:
    """Every suite the repository declares, at its root or in an app, with the directory whose
    config declares it."""
    folders = dict.fromkeys([".", *agents.app_configs(root)])
    return [(folder, suite) for folder in folders for suite in declared(root / folder, root)]


def plan(suite: Suite, root: Path, changed: bool) -> list[list[str]]:
    """The commands that run the suite, none when the change does not reach it."""
    if not changed:
        return [list(suite.command)]
    reach = _reached(suite, root)
    if reach is None:
        return []
    if reach.uncovered:
        named = _some(sorted(reach.uncovered))
        note(suite.label, f"runs no test for {named}, which none of its `covers` holds")
    if reach.whole:
        return [list(suite.command)]
    parts = reach.parts
    if parts and suite.parts:
        parts = {part for part in parts if any(picks(suite, part, test) for test in reach.tests)}
    if not (parts or reach.files or reach.sources):
        return []
    return invocations(suite, parts, sorted(reach.files), sorted(reach.sources))


def test_files(app: App) -> list[str]:
    """The repository's test files, relative to the app at its root: by the usual names
    (`changes.TEST_FILE`) or a pattern its config adds in `[tamper] tests`."""
    extra = app.section("tamper").get("tests", [])
    return [
        path
        for path in changes.tracked(app)
        if (changes.TEST_FILE.search(path) or any(matches(path, p) for p in extra))
        and not SKIP_DIRS.intersection(PurePosixPath(path).parts)
    ]


def invocations(
    suite: Suite, parts: set[str] | None, files: list[str], sources: list[str] = ()
) -> list[list[str]]:
    """The suite's command for these parts (None: all of them), test files and source files: one
    run picking the parts, one picking the files, one the tests related to the sources, or the
    whole suite where it says no way to pick them."""
    command = list(suite.command)
    if (
        parts is None
        or (parts and not suite.parts)
        or (files and not suite.files)
        or (sources and not suite.related)
    ):
        return [command]
    runs = []
    if parts:
        runs.append(command + _expand(suite.parts, "{part}", sorted(parts), suite.join))
    if files:
        runs.append(command + _expand(suite.files, "{file}", sorted(files), None))
    if sources:
        runs.append(_expand(suite.related, "{source}", sorted(sources), None))
    return runs


def run(directory: Path, names: list[str], changed: bool, reached: bool = False) -> int:
    """Runs the directory's suites, or those named, and reports each; with `reached`, only says
    which the change reaches, and gives GitHub Actions `<suite>=true|false`."""
    root = App(directory, "platform").repo_root
    outcomes, failed = [], False
    try:
        suites = declared(directory, root)
        if not suites:
            raise ToolError(
                f"{directory} declares no test suite: add them under [[tests]] in its "
                ".sloproof/config.toml (the skill's references/config.md)"
            )
        unknown = sorted(set(names) - {s.name for s in suites})
        if unknown:
            raise ToolError(
                f"no suite {', '.join(unknown)}; the suites are {', '.join(s.name for s in suites)}"
            )
        chosen = [s for s in suites if not names or s.name in names]
        if reached:
            return _say_reached(chosen, root)
        for suite in chosen:
            runs = plan(suite, root, changed)
            if not runs:
                outcomes.append(f"– {suite.label}: the change reaches none of its tests")
                continue
            print(f"\n▶ {suite.label}", flush=True)
            code = _run_suite(suite, root, runs)
            failed = failed or code != 0
            outcomes.append(f"✘ {suite.label}: failed" if code else f"✔ {suite.label}: passed")
    except ToolError as error:
        print(f"sloproof: {error}", file=sys.stderr)
        return 2
    print("\n" + "\n".join(outcomes))
    return 1 if failed else 0


def _say_reached(chosen: list[Suite], root: Path) -> int:
    outputs = []
    for suite in chosen:
        runs = bool(plan(suite, root, changed=True))
        print(
            f"{suite.label}: "
            + ("the change reaches it" if runs else "none of its tests reached, not run")
        )
        outputs.append(f"{suite.name}={'true' if runs else 'false'}\n")
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a", encoding="utf-8") as handle:
            handle.write("".join(outputs))
    return 0


@dataclass(frozen=True)
class TestFile:
    """One of the suite's test files: its path from the suite's directory, its text, and the part
    of an app it sits in."""

    path: str
    text: str
    part: str | None


@dataclass
class Reach:
    """What the change reaches of a suite: all of it (`whole`), or the parts it touches, the test
    files it changes that run alone, and the code outside every part whose related tests run;
    the code no part of a suite with `covers` holds, which runs nothing; with the suite's test
    files, to see which parts they cover."""

    whole: bool = False
    parts: set[str] = field(default_factory=set)
    files: set[str] = field(default_factory=set)
    sources: set[str] = field(default_factory=set)
    uncovered: set[str] = field(default_factory=set)
    tests: list[TestFile] = field(default_factory=list)


def picks(suite: Suite, part: str, test: TestFile) -> bool:
    """Whether the suite's run of the part picks the test file: a `{part}` argument names a path
    the file is in, or an option's `{part}` value (`--grep @{part}`, `--grep=@{part}`) is text the
    file holds; or that value picks the part's own files (Odoo's `--test-tags /{part}`) and the
    file sits in the part."""
    for index, arg in enumerate(suite.parts):
        if "{part}" not in arg:
            continue
        value = arg.replace("{part}", part)
        if arg.startswith("-"):
            value = value.split("=", 1)[-1]
        elif not (index and suite.parts[index - 1].startswith("-")):
            folder = posixpath.normpath(value)
            if test.path == folder or test.path.startswith(f"{folder}/"):
                return True
            continue
        if value in test.text or test.part == part:
            return True
    return False


def app_layouts(suite: Suite, root: Path) -> list[tuple[App, changes.Layout]]:
    """The apps the suite tests, each with where its parts sit."""
    apps = [App(root / name, "platform") for name in suite.apps]
    return [(app, changes.part_layout(app)) for app in apps]


def _reached(suite: Suite, root: Path) -> Reach | None:
    """What the change reaches of the suite, or None when it reaches none of it."""
    config = posixpath.normpath(f"{suite.config}/.sloproof/config.toml")
    also = [config] + ([] if suite.dir == "." else [f"{suite.dir}/**"])
    also += [pattern for _, patterns in suite.covers for pattern in patterns]
    layouts = app_layouts(suite, root)
    watched = [*suite.watch, *(p for app, _ in layouts for p in app.section("ci").get("watch", []))]
    reach, touched = Reach(), False
    for app, layout in layouts:
        paths = changes.app_reaching(app, also, suite.watch)
        if paths is None:
            return Reach(whole=True)
        for path in paths:
            if path == config and _entry_changed(suite, root):
                return Reach(whole=True)
            if ".sloproof" in PurePosixPath(path).parts:
                continue  # baselines, debt and config, which no test reads
            touched = True
            holding = [pair for pair in layouts if path.startswith(pair[0].prefix)]
            home = max(holding, key=lambda pair: len(pair[0].prefix), default=(app, layout))
            if not _place(suite, root, reach, path, home, watched):
                return Reach(whole=True)
    if not touched:
        return None
    if suite.parts:
        reach.tests = suite_tests(suite, root, layouts)
    for own in sorted(reach.files):
        test = next((t for t in reach.tests if t.path == own), None)
        if test and test.part and suite.parts and picks(suite, test.part, test):
            reach.files.discard(own)
            reach.parts.add(test.part)
    return reach


def _place(
    suite: Suite,
    root: Path,
    reach: Reach,
    path: str,
    home: tuple[App, changes.Layout],
    watched: list[str],
) -> bool:
    """Adds a changed path to what the change reaches of the suite, read against the app it is in
    (`home`; for one in none, any of the suite's); False when the suite can pick nothing smaller
    than all of it for it."""
    app, layout = home
    inside = _inside(path, app.prefix.rstrip("/")) if app.prefix else path
    own, parts = suite.owns(path), suite.covering(path)
    if changes.TEST_FILE.search(path) and (own is not None or inside is not None or parts):
        if own is not None and (root / path).is_file():
            reach.files.add(own)
        return True  # another suite's test, or a deleted one, leaves nothing to run
    if own is None and inside is not None and (part := changes.part_of(inside, layout)):
        parts.add(part)
    if parts and suite.parts:
        reach.parts |= parts
    elif own is not None or inside is None:
        return False  # a fixture or config every test reads, or watched or shared from outside
    elif suite.related and changes.in_source(inside, layout) and (root / path).is_file():
        reach.sources.add(posixpath.relpath(path, suite.dir))
    elif suite.covers and "/" in inside and not any(matches(path, p) for p in watched):
        reach.uncovered.add(path)  # in a folder: the app's manifests and configs sit beside them
    else:
        return False  # shared code, or a part's with no way to pick it
    return True


def suite_tests(
    suite: Suite, root: Path, layouts: list[tuple[App, changes.Layout]]
) -> list[TestFile]:
    """The suite's test files, each with the part of an app it sits in."""
    found = []
    for path in test_files(App(root, "platform")):
        own = suite.owns(path)
        if own is None:
            continue
        part = None
        for app, layout in layouts:
            inside = _inside(path, app.prefix.rstrip("/")) if app.prefix else path
            if inside is not None and (part := changes.part_of(inside, layout)):
                break
        text = (root / path).read_text(encoding="utf-8", errors="replace")
        found.append(TestFile(own, text, part))
    return found


def _entry_changed(suite: Suite, root: Path) -> bool:
    """Whether the change edits the suite's own `[[tests]]` entry."""
    app = App(root / suite.config, "platform")
    try:
        before = tomllib.loads(changes.show(app, changes.merge_base(app), ".sloproof/config.toml"))
    except (ToolError, tomllib.TOMLDecodeError):
        return True

    def entry(config: dict) -> list:
        return [
            e
            for e in config.get("tests", [])
            if isinstance(e, dict) and e.get("name") == suite.name
        ]

    return entry(before) != entry(read_config(app.dir))


def _run_suite(suite: Suite, root: Path, runs: list[list[str]]) -> int:
    """The exit code of the first run that fails, else 0, between starting the suite's services
    and removing them with their data. A failure ends the suite: Playwright empties its results
    folder when it starts, so a later run would delete what the failed one left to read."""
    folder = root / suite.dir
    compose = _compose_dir(folder, root) if suite.services else None
    project = re.sub(r"[^a-z0-9_-]+", "-", f"{root.name}-sloproof-tests".lower()).strip("-_")
    try:
        if compose and _call(
            _compose(compose, project, "up", "--detach", "--wait", "--build", *suite.services),
            compose,
        ):
            raise ToolError(f"{suite.label}: its services did not start")
        return next((code for command in runs if (code := _call(command, folder))), 0)
    finally:
        if compose:
            _call(_compose(compose, project, "down", "--volumes", "--remove-orphans"), compose)


def _compose_dir(start: Path, root: Path) -> Path:
    """The nearest directory, from the suite's up to the repository root, with a compose file."""
    for folder in [start, *start.parents]:
        if any((folder / name).is_file() for name in COMPOSE_FILES):
            return folder
        if folder == root:
            break
    raise ToolError(f"{start} names services, but no compose file is above it")


def _compose(folder: Path, project: str, *args: str) -> list[str]:
    """A `docker compose` command in its own project, interpolating `.env.example`'s values
    instead of the developer's `.env`."""
    example = ["--env-file", ".env.example"] if (folder / ".env.example").is_file() else []
    return ["docker", "compose", "--project-name", project, *example, *args]


def _call(command: list[str], cwd: Path) -> int:
    program = command[0] if "/" in command[0] else shutil.which(command[0])
    if program is None:
        raise ToolError(f"`{command[0]}` is not installed")
    print(f"$ {' '.join(command)}", flush=True)
    try:
        return subprocess.run([program, *command[1:]], cwd=cwd).returncode
    except OSError as error:
        raise ToolError(f"`{command[0]}` could not start: {error}") from error


def _expand(template: tuple[str, ...], key: str, values: list[str], join: str | None) -> list[str]:
    """The template's arguments, each holding `key` repeated once per value, or joined into one
    with `join`."""
    args: list[str] = []
    for arg in template:
        if key not in arg:
            args.append(arg)
            continue
        each = [arg.replace(key, value) for value in values]
        args += [join.join(each)] if join is not None else each
    return args


def _covers(entry: dict, where: str) -> tuple[tuple[str, tuple[str, ...]], ...]:
    covers = entry.get("covers", {})
    if not isinstance(covers, dict):
        raise ToolError(f"{where}: `covers` is a table of parts, each a list of globs")
    if covers and not entry.get("parts"):
        raise ToolError(f"{where}: `covers` needs `parts`, which says how to run a part's tests")
    return tuple((part, _strings(covers, part, where, required=True)) for part in covers)


def _some(paths: list[str]) -> str:
    """The first few paths, and how many more there are."""
    more = f" and {len(paths) - 5} more" if len(paths) > 5 else ""
    return ", ".join(paths[:5]) + more


def _strings(entry: dict, key: str, where: str, required: bool = False) -> tuple[str, ...]:
    value = entry.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ToolError(f"{where}: `{key}` is a list of strings")
    if required and not value:
        raise ToolError(f"{where}: `{key}` is required")
    return tuple(value)


def _from_root(prefix: str, path: str, where: str) -> str:
    joined = posixpath.normpath(posixpath.join(prefix, path))
    if joined == ".." or joined.startswith("../") or posixpath.isabs(joined):
        raise ToolError(f"{where}: {path} is outside the repository")
    return joined


def _inside(path: str, folder: str) -> str | None:
    return path[len(folder) + 1 :] if path.startswith(f"{folder}/") else None
