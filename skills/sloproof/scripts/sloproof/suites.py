"""`sloproof test [dir]`: run the test suites an app declares under `[[tests]]` in its
`.sloproof/config.toml`, the same command on a laptop and in CI. sloproof only decides what runs:
each suite's command is the app's own, and the services it needs come from the repository's
compose file, started as a project of their own with `.env.example`'s values, so no test reads
the development stack, its data or a secret.

With `--changed`, a suite runs only when the change reaches an app it tests, and then only the
tests of the parts the change touches and the test files it changes, where the suite's `parts`
and `files` say how to pick them; whatever they cannot pick runs the whole suite. A part none of
the suite's tests covers is skipped, as the runner would find nothing to run for it."""

from __future__ import annotations

import os
import posixpath
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from . import changes
from .checks.layout import matches
from .context import SKIP_DIRS, App, read_config
from .diagnostics import ToolError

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

    @property
    def label(self) -> str:
        return self.name if self.dir == "." else f"{self.dir}: {self.name}"

    def owns(self, path: str) -> str | None:
        """The path, relative to the suite's directory, when the suite's `paths` hold it."""
        inside = path if self.dir == "." else _inside(path, self.dir)
        return (
            inside if inside is not None and any(matches(inside, p) for p in self.paths) else None
        )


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
        found.append(
            Suite(
                name=entry["name"],
                dir=_from_root(prefix, entry.get("dir", "."), where),
                command=_strings(entry, "command", where, required=True),
                paths=_strings(entry, "paths", where, required=True),
                apps=tuple(_from_root(".", app, where) for app in _strings(entry, "apps", where))
                or (prefix,),
                services=_strings(entry, "services", where),
                parts=_strings(entry, "parts", where),
                join=join,
                files=_strings(entry, "files", where),
            )
        )
    return found


def plan(suite: Suite, root: Path, changed: bool) -> list[list[str]]:
    """The commands that run the suite, none when the change does not reach it."""
    if not changed:
        return [list(suite.command)]
    reached = _reached(suite, root)
    if reached is None:
        return []
    parts, files = reached
    if parts and suite.parts:
        parts = _tested(suite, root, parts)
        if not parts and not files:
            return []
    return invocations(suite, parts, files)


def test_files(app: App) -> list[str]:
    """The repository's test files, relative to the app at its root: by the usual names
    (`changes.TEST_FILE`) or a pattern its config adds in `[tamper] tests`."""
    extra = app.section("tamper").get("tests", [])
    return [
        path
        for path in changes.tracked(app)
        if (changes.TEST_FILE.search(path) or any(matches(path, p) for p in extra))
        and not SKIP_DIRS.intersection(PurePosixPath(path).parts)
        and (app.dir / path).is_file()
    ]


def invocations(suite: Suite, parts: set[str] | None, files: list[str]) -> list[list[str]]:
    """The suite's command for these parts (None: all of them) and test files: one run picking
    the parts, one picking the files, or the whole suite where it says no way to pick them."""
    command = list(suite.command)
    if parts is None or (parts and not suite.parts) or (files and not suite.files):
        return [command]
    runs = []
    if parts:
        runs.append(command + _expand(suite.parts, "{part}", sorted(parts), suite.join))
    if files:
        runs.append(command + _expand(suite.files, "{file}", sorted(files), None))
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


def _tested(suite: Suite, root: Path, parts: set[str]) -> set[str]:
    """The parts that one of the suite's test files covers: it sits in a folder named after the
    part, or holds the text its `{part}` argument picks it by (`@{part}` is `@orders`; in
    `--grep=@{part}`, what follows `=`)."""
    marks = [
        arg.split("=", 1)[-1] if arg.startswith("-") else arg
        for arg in suite.parts
        if "{part}" in arg
    ]
    owned = [
        own for path in test_files(App(root, "platform")) if (own := suite.owns(path)) is not None
    ]
    folders = {name for own in owned for name in PurePosixPath(own).parts[:-1]}
    texts = [
        (root / suite.dir / own).read_text(encoding="utf-8", errors="replace") for own in owned
    ]
    return {
        part
        for part in parts
        if part in folders
        or any(mark.replace("{part}", part) in text for mark in marks for text in texts)
    }


def _reached(suite: Suite, root: Path) -> tuple[set[str] | None, list[str]] | None:
    """What the change reaches of the suite: the parts it touches, None for all of them, and the
    suite's test files it changes that no picked part runs; None when it reaches none of it."""
    also = [] if suite.dir == "." else [f"{suite.dir}/**"]
    parts: set[str] = set()
    files: set[str] = set()
    for name in suite.apps:
        app = App(root / name, "platform")
        paths = changes.app_reaching(app, also)
        if paths is None:
            return None, []
        layout = changes.part_layout(app)
        others = []
        for path in paths:
            own = suite.owns(path)
            if own is None:
                others.append(path)
                continue
            if not changes.TEST_FILE.search(own):
                return None, []  # a fixture, helper or config every test reads
            inside = _inside(path, app.prefix.rstrip("/")) if app.prefix else path
            part = changes.part_of(inside, *layout) if inside is not None else None
            if part and suite.parts:
                parts.add(part)
            else:
                files.add(own)
        touched, _ = changes.parts_of(others, app.prefix, *layout)
        if touched is None:
            return None, []
        parts.update(touched)
    return (parts, sorted(files)) if parts or files else None


def _run_suite(suite: Suite, root: Path, runs: list[list[str]]) -> int:
    """Each run's exit code, the first that fails, between starting the suite's services and
    removing them with their data."""
    folder = root / suite.dir
    compose = _compose_dir(folder, root) if suite.services else None
    project = re.sub(r"[^a-z0-9_-]+", "-", f"{root.name}-sloproof-tests".lower()).strip("-_")
    try:
        if compose and _call(
            _compose(compose, project, "up", "--detach", "--wait", "--build", *suite.services),
            compose,
        ):
            raise ToolError(f"{suite.label}: its services did not start")
        codes = [_call(command, folder) for command in runs]
        return next((code for code in codes if code), 0)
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
