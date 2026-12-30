"""What a check needs to know about the app it runs on."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Any

from .diagnostics import ToolError

CONFIG_DIR = ".sloproof"

SKIP_DIRS = {  # never source: dependencies, build output, caches
    ".git",
    "node_modules",
    "vendor",
    ".dart_tool",
    "build",
    "dist",
    ".next",
    "__pycache__",
    ".venv",
    "venv",
    ".sloproof",
    "coverage",
}


def skill_dir() -> Path:
    """The skill folder this code runs from (`scripts/sloproof/` inside it)."""
    return Path(__file__).resolve().parents[2]


def vendored_skill(root: Path) -> str | None:
    """Where this skill sits inside `root`, relative to it; None when the code runs from outside
    it, or as a package (`uvx`, a virtual environment) rather than from the skill's folder."""
    if not (skill_dir() / "SKILL.md").is_file():
        return None
    try:
        return skill_dir().resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return None


def installed_skill(repo_root: Path) -> str | None:
    """Where this skill sits in the repository, relative to its root, when it is an installed
    copy (under a hidden directory such as `.claude/`, or pinned in `skills-lock.json`) rather
    than the skill's own source; None otherwise."""
    path = vendored_skill(repo_root)
    if path is None:
        return None
    hidden = any(part.startswith(".") for part in path.split("/"))
    return path if hidden or (repo_root / "skills-lock.json").exists() else None


SKILLS = (
    "sloproof",
    "sloproof-setup",
    "sloproof-final-pass",
    "sloproof-pr-review",
    "sloproof-tests",
)
"""The skills `falmanna/sloproof` ships, installed side by side."""


def installed_skills(repo_root: Path) -> list[str]:
    """Where the sloproof skills sit in the repository when they are an installed copy, relative to
    its root; none for the skills' own source."""
    skill = installed_skill(repo_root)
    if skill is None:
        return []
    home = skill.rsplit("/", 1)[0]
    return [f"{home}/{name}" for name in SKILLS if (repo_root / home / name).is_dir()]


def assets_dir() -> Path:
    """`tools.toml` and `stacks/`: the skill's `assets/`, or the installed package's copy."""
    packaged = Path(__file__).resolve().parent / "assets"
    return packaged if packaged.is_dir() else skill_dir() / "assets"


def stacks_dir() -> Path:
    return assets_dir() / "stacks"


STACKS = ("odoo", "laravel", "nextjs", "react", "vue", "flutter", "node")
"""The app stacks."""
WEB_STACKS = ("react", "vue", "nextjs", "node")
"""Those written in TypeScript or JavaScript."""


LISTS = {
    "addons",
    "below",
    "composition-roots",
    "env-modules",
    "exclude",
    "extensions",
    "feature-entries",
    "keep",
    "layers",
    "leave-out",
    "lint",
    "not-orphans",
    "php-extensions",
    "phpstan-paths",
    "roots",
    "rules",
    "severity",
    "shared",
    "skip",
    "skip-rules",
    "tests",
    "typecheck",
    "types",
    "watch",
    "wiring",
}
LISTS_BY_NAME = {"feature-imports", "layers", "seams"}
"""The settings that hold a list, and the tables whose every value is one: a string in its place
would be read letter by letter, and its `*` match every path."""


def read_config(directory: Path) -> dict[str, Any]:
    path = directory / CONFIG_DIR / "config.toml"
    if not path.exists():
        return {}
    try:
        config = tomllib.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise ToolError(f"{path} cannot be read: {error}") from error
    return _well_formed(config, str(path))


def _well_formed(config: dict[str, Any], source: str) -> dict[str, Any]:
    def lists(table: dict[str, Any], where: tuple[str, ...]) -> None:
        for key, value in table.items():
            name = ".".join((*where, key))
            if isinstance(value, dict):
                lists(value, (*where, key))
            elif not where and key not in ("stack", "tests"):
                raise ToolError(f"{source}: `{name}` is a section of settings, not a value")
            elif isinstance(value, str) and (key in LISTS or where and where[-1] in LISTS_BY_NAME):
                raise ToolError(f'{source}: `{name}` is a list: write ["{value}"]')

    lists(config, ())
    return config


def detect(directory: Path) -> list[str]:
    """The stacks a directory's own files show, for an app that names none."""
    found = []
    composer = json_file(directory / "composer.json")
    package = json_file(directory / "package.json")
    dependencies = {**package.get("dependencies", {}), **package.get("devDependencies", {})}
    pubspec = directory / "pubspec.yaml"
    if any(directory.glob("*/__manifest__.py")) or any(directory.glob("*/*/__manifest__.py")):
        found.append("odoo")
    if "laravel/framework" in composer.get("require", {}):
        found.append("laravel")
    if "next" in dependencies:
        found.append("nextjs")
    elif "vue" in dependencies:
        found.append("vue")
    elif "react" in dependencies:
        found.append("react")
    if pubspec.is_file() and "flutter:" in pubspec.read_text(encoding="utf-8", errors="replace"):
        found.append("flutter")
    if not found and (directory / "package.json").is_file():
        # A package.json beside another stack's files only builds its assets.
        found.append("node")
    return found


def stacks(directory: Path) -> list[str]:
    """An app's stacks: `stack` in its config (one name or a list), else what its files show."""
    return named_stacks(read_config(directory)) or detect(directory)


def named_stacks(config: dict[str, Any]) -> list[str]:
    """What a config's `stack` names: one stack or a list."""
    named = config.get("stack", [])
    return [named] if isinstance(named, str) else list(named)


def walk(root: Path) -> Iterator[tuple[Path, list[str]]]:
    """Each directory of the repository that may hold its own files, and their names."""
    for current, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        yield Path(current), names


def app_configs(root: Path) -> dict[str, dict]:
    """App directory (relative, `.` for the root) -> its `.sloproof/config.toml`, for each that
    names a stack."""
    found = {}
    for current, _ in walk(root):
        config = read_config(current)
        if config.get("stack"):
            found[current.relative_to(root).as_posix()] = config
    return found


def apps(root: Path) -> dict[str, list[str]]:
    """App directory -> its stacks (`stack` names one or a list)."""
    return {app: named_stacks(config) for app, config in app_configs(root).items()}


def json_file(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


@dataclass
class App:
    """One app directory, checked as one stack; an app with several stacks is one App per stack.
    `overrides` are settings given for this run only (`--set`), over the config file's."""

    dir: Path
    stack: str = ""
    overrides: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        """The stack is the one given, else the app's only stack, else `platform` at a
        repository root."""
        if not self.stack:
            found = stacks(self.dir)
            if len(found) > 1:
                raise ToolError(f"{self.dir} has the stacks {', '.join(found)}: name one")
            self.stack = found[0] if found else ""
        if not self.stack and self.dir.resolve() == self.repo_root.resolve():
            self.stack = "platform"
        if not self.stack:
            raise ToolError(
                f"{self.dir} names no stack and none shows from its files: run "
                f"`sloproof init {self.dir}`, or pass `--stack`"
            )

    @cached_property
    def config(self) -> dict[str, Any]:
        return _well_formed(merged(read_config(self.dir), self.overrides), "--set")

    def section(self, name: str) -> dict[str, Any]:
        """A config section, with the stack's own `[<stack>.<name>]` over the shared `[<name>]`:
        an app with two stacks can give each its own `layout`, `complexity` and so on."""
        own = self.config.get(self.stack, {}).get(name) if name != self.stack else None
        base = self.config.get(name, {})
        return {**base, **own} if isinstance(own, dict) else base

    @property
    def stack_dir(self) -> Path:
        return stacks_dir() / self.stack

    def config_file(self, name: str) -> Path:
        """The app's own copy in `.sloproof/` when it has one, else the stack's."""
        own = self.dir / CONFIG_DIR / name
        return own if own.exists() else self.stack_dir / name

    @cached_property
    def repo_root(self) -> Path:
        try:
            top = subprocess.run(
                ["git", "rev-parse", "--show-toplevel"],
                cwd=self.dir,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=True,
            ).stdout.strip()
            return Path(top)
        except (OSError, subprocess.CalledProcessError):
            return self.dir

    @property
    def prefix(self) -> str:
        """The app directory relative to the repository root, for annotations."""
        rel = self.dir.resolve().relative_to(self.repo_root.resolve()).as_posix()
        return "" if rel == "." else rel + "/"


def addon_dirs(app: App) -> list[Path]:
    """The Odoo addons under the app's `[odoo] addons` roots, anywhere under the app by default:
    each directory holding a `__manifest__.py`, searched no deeper."""
    found = []
    for root in app.section("odoo").get("addons", ["."]):
        for current, dirs, names in os.walk(app.dir / root):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
            if "__manifest__.py" in names:
                found.append(Path(current))
                dirs[:] = []
    return found


def tsconfig(app: App) -> str:
    """The TypeScript project depcruise and deslop read: the app's `tsconfig`, else the project a
    solution-style `tsconfig.json` points at, else `tsconfig.json`."""
    return app.section(app.stack).get("tsconfig") or checked_project(app) or "tsconfig.json"


def checked_project(app: App) -> str | None:
    """The project that holds the source when `tsconfig.json` only lists references (`"files": []`),
    which a plain `--noEmit` run would check nothing of."""
    path = app.dir / "tsconfig.json"
    if not path.exists():
        return None
    config = read_jsonc(path)
    if config.get("files") != [] or not config.get("references"):
        return None
    refs = [ref["path"] for ref in config["references"]]
    chosen = next((r for r in refs if "app" in r), refs[0])
    return chosen if chosen.endswith(".json") else f"{chosen}/tsconfig.json"


JSONC = re.compile(r'("(?:[^"\\\n]|\\.)*")|//[^\n]*|/\*.*?\*/|,(?=\s*[}\]])', re.DOTALL)
"""A string, kept whole, or what JSON with comments adds to JSON: a comment or a trailing comma."""


def read_jsonc(path: Path) -> Any:
    """A JSON file that may hold comments and trailing commas, as `tsconfig.json` does."""
    text = JSONC.sub(lambda m: m.group(1) or "", path.read_text(encoding="utf-8-sig"))
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        raise ToolError(f"{path.name} cannot be read: {error}") from error


def run(
    cmd: list[str], cwd: Path, ok: set[int] | range, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """`cmd`'s result; an exit code outside `ok` means the tool failed rather than found problems."""
    environment = {**os.environ, **(env or {})}
    try:
        result = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=environment,
        )
    except OSError as error:
        raise ToolError(f"`{cmd[0]}` could not start: {error}") from error
    if result.returncode not in ok:
        detail = (result.stderr or result.stdout).strip()[-2000:]
        raise ToolError(f"`{' '.join(cmd[:3])}` exited with {result.returncode}:\n{detail}")
    return result


def tool_json(text: str, tool: str) -> Any:
    """What a tool printed or wrote as JSON; anything else means that it failed."""
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        raise ToolError(f"{tool} printed no JSON: {text.strip()[:500]}") from error


def github_output(**values: bool) -> None:
    """Gives a GitHub Actions step its outputs, as `true` or `false`; nothing elsewhere."""
    if path := os.environ.get("GITHUB_OUTPUT"):
        with open(path, "a", encoding="utf-8") as handle:
            handle.writelines(f"{name}={str(value).lower()}\n" for name, value in values.items())


def merged(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    """`base` with `over` laid on it, table by table."""
    result = dict(base)
    for key, value in over.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merged(result[key], value)
        else:
            result[key] = value
    return result


def parse_override(text: str) -> dict[str, Any]:
    """`section.key=value` as a nested dict; the value is read as TOML, else taken as text."""
    if "=" not in text:
        raise ToolError(f"`--set {text}`: write it as section.key=value")
    path, raw = text.split("=", 1)
    try:
        value = tomllib.loads(f"v = {raw}")["v"]
    except tomllib.TOMLDecodeError:
        value = raw
    result: dict[str, Any] = {}
    node = result
    keys = [k for k in path.strip().split(".") if k]
    if not keys:
        raise ToolError(f"`--set {text}`: write it as section.key=value")
    for key in keys[:-1]:
        node = node.setdefault(key, {})
    node[keys[-1]] = value
    return result
