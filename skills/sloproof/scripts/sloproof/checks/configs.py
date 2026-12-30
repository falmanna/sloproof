"""What a change does to the configs that decide what is checked, for `tamper`:

- `lint-config-loosened`: a linter config the app owns now turns a rule off or leaves code out
  (ESLint, Oxlint, Biome, `tsconfig`, knip, Pint, `analysis_options.yaml`, and the copies in `.sloproof/` of
  the stack's ruff, Pint, PHPStan, dependency-cruiser and Opengrep configs, a new copy held
  against the stack's own);
- `config-loosened`: a `.sloproof/config.toml` key that turns a check or a rule off, leaves code
  out of one or raises a limit, which is the user's call (`references/config.md`).

Each compares the file on the change's base with the file now, so what was already there is
not reported again.
"""

from __future__ import annotations

import math
import re
import tomllib

from ..context import stacks_dir
from ..deslop.report import RULES as DESLOP_RULES
from ..diagnostics import Diagnostic
from ..init import SOURCE
from . import complexity, duplication, handover, layout, security, tools

LIST = r"\[[^\]]*\]"
YAML_LIST = r"(?:[ \t]*\[[^\]]*\]|(?:\n[ \t]*-[^\n]*)+)"
LINT_CONFIGS = [
    (re.compile(file), re.compile(pattern, re.MULTILINE), more)
    for file, pattern, more in (
        (
            r"(^|/)(eslint\.config\.[cm]?[jt]s|\.eslintrc(\.[cm]?js|\.json|\.ya?ml)?)$",
            rf"[\"']off[\"']|[\"'][\w@/-]+[\"']\s*:\s*0\b|\bignore(?:s|Patterns)[\"']?\s*:\s*(?P<items>{LIST})",
            True,
        ),
        (
            r"(^|/)(\.oxlintrc\.jsonc?|oxlint\.config\.[cm]?[jt]s)$",
            rf"[\"'](?:off|allow)[\"']|[\"'][\w@/-]+[\"']\s*:\s*0\b|\bignorePatterns[\"']?\s*:\s*(?P<items>{LIST})",
            True,
        ),
        (
            r"(^|/)(\.oxlintrc\.jsonc?|oxlint\.config\.[cm]?[jt]s)$",
            r"\btypeAware[\"']?\s*:\s*true",
            False,
        ),
        (
            r"(^|/)\.?biome\.jsonc?$",
            r":\s*\"(?:off|none)\"|\"recommended\"\s*:\s*false|\"!|\"linter\"\s*:\s*\{[^{}]*\"enabled\"\s*:\s*false",
            True,
        ),
        (
            r"(^|/)tsconfig[\w.-]*\.json$",
            rf"\"(?:strict\w*|no[A-Z]\w*|exactOptionalPropertyTypes)\"\s*:\s*false|\"exclude\"\s*:\s*(?P<items>{LIST})",
            True,
        ),
        (r"(^|/)tsconfig[\w.-]*\.json$", r"\"strict\"\s*:\s*true", False),
        (
            r"(^|/)\.?knip(\.config)?\.(jsonc?|[cm]?[jt]s)$",
            rf"\bignore\w*[\"']?\s*:\s*(?P<items>{LIST}|[\"'][^\"'\n]*[\"'])",
            True,
        ),
        (
            r"(^|/)pint\.json$",
            rf":\s*false\b|\"(?:exclude|notPath|notName)\"\s*:\s*(?P<items>{LIST})",
            True,
        ),
        (
            r"(^|/)analysis_options\.yaml$",
            rf":\s*(?:false|ignore)\b|^\s*exclude\s*:(?P<items>{YAML_LIST})",
            True,
        ),
        (
            r"(^|/)\.sloproof/dependency-cruiser\.cjs$",
            r"severity\s*:\s*[\"'](?:off|ignore|warn|info)[\"']",
            True,
        ),
        (r"(^|/)\.sloproof/dependency-cruiser\.cjs$", r"\bname\s*:", False),
        (r"(^|/)\.sloproof/opengrep\.ya?ml$", r"^\s*-\s*id\s*:", False),
        (
            r"(^|/)\.sloproof/phpstan\.neon$",
            rf"^\s*(?:ignoreErrors|excludePaths)\s*:(?P<items>{YAML_LIST})",
            True,
        ),
    )
]
"""A config file, what in it turns a rule off or leaves code out (a list of paths counting each
entry), and whether more of it is looser (True) or less of it (False)."""
ITEM = re.compile(r"[\"'][^\"'\n]*[\"']|^[ \t]*-[ \t]*[^\s\"']", re.MULTILINE)
RUFF_CONFIG = re.compile(r"(^|/)\.sloproof/ruff\.toml$")
PHPSTAN_CONFIG = re.compile(r"(^|/)\.sloproof/phpstan\.neon$")
PHPSTAN_LEVEL = re.compile(r"^\s*level\s*:\s*(\d+|max)\b", re.MULTILINE)
PHPSTAN_PATHS = re.compile(r"^([ \t]*)paths\s*:[ \t]*\n((?:\1[ \t]+-[^\n]*\n?)+)", re.MULTILINE)
STOCK = re.compile(r"(?:^|/)\.sloproof/((?:ruff\.toml|pint\.json|dependency-cruiser\.cjs))$")
CONFIG = re.compile(r"(^|/)\.sloproof/config\.toml$")

WIDENS = {
    "skip",
    "skip-rules",
    "leave-out",
    "exclude",
    "keep",
    "not-orphans",
    "composition-roots",
    "feature-entries",
    "types",
}
"""Lists where an item added leaves more unchecked."""
NARROWS = {
    ("deslop", "rules"): list(DESLOP_RULES),
    ("security", "severity"): security.SEVERITIES,
    ("layout", "roots"): None,
    ("layout", "extensions"): None,
    ("laravel", "phpstan-paths"): ["app"],
    ("odoo", "addons"): None,
    **{(stack, "lint"): None for stack in SOURCE},
}
"""Lists where an item removed leaves more unchecked, with their defaults (None: the stack's, and
where it has none, the first setting says where the code is)."""
LIMITS = {
    ("layout", "max-lines"): layout.MAX_LINES,
    ("layout", "max-entries"): layout.MAX_ENTRIES,
    **{("complexity", name): value for name, value in complexity.LIMITS.items()},
    ("duplication", "min-tokens"): duplication.MIN_TOKENS,
    ("handover", "max-subject"): handover.MAX_SUBJECT,
    ("handover", "max-lines"): math.inf,
    ("handover", "max-description-words"): math.inf,
}
"""Limits a higher value loosens, with their defaults (inf: unset, not checked)."""
FLOORS = {
    ("handover", "description-words"): handover.DESCRIPTION_WORDS,
    ("laravel", "phpstan-level"): tools.PHPSTAN_LEVEL,
}
"""Limits a lower value loosens, with their defaults."""
SWITCHES = {("laravel", "strict-types"), ("ci", "workflows")}
"""Settings that are on unless set to false."""


def compare(path: str, before: str, after: str) -> list[Diagnostic]:
    if CONFIG.search(path):
        keys = loosened_keys(_toml(before), _toml(after))
        if keys:
            names = ", ".join(f"`{key}`" for key in keys)
            message = f"loosens {names}: turning a check off or leaving code out is the user's call"
            return [Diagnostic(path, "config-loosened", message)]
        return []
    # A copy in `.sloproof/` replaces the stack's: one added or removed is held against it.
    olds = (not before and _stock(path)) or [before]
    news = (not after and _stock(path)) or [after]
    looser = min(_looser_file(path, old, new) for old in olds for new in news)
    if looser:
        message = f"{looser} rules turned off or paths left out in a linter's config"
        return [Diagnostic(path, "lint-config-loosened", message)]
    return []


def _looser_file(path: str, before: str, after: str) -> int:
    looser = _ruff_looser(before, after) if RUFF_CONFIG.search(path) else 0
    if PHPSTAN_CONFIG.search(path):
        looser += _phpstan_level(after) < _phpstan_level(before)
        was, now = _phpstan_paths(before), _phpstan_paths(after)
        looser += len(was - now) if was is not None and now is not None else 0
    for file, pattern, more in LINT_CONFIGS:
        if file.search(path):
            added = _count(pattern, after) - _count(pattern, before)
            looser += max(added if more else -added, 0)
    return looser


def _stock(path: str) -> list[str]:
    """The stacks' own copies of a config an app may replace in `.sloproof/`."""
    match = STOCK.search(path)
    if not match:
        return []
    return [
        copy.read_text(encoding="utf-8")
        for copy in sorted(stacks_dir().glob(f"*/{match.group(1)}"))
    ]


def _phpstan_level(text: str) -> float:
    """The level a PHPStan config sets; a new one is held to the level sloproof runs."""
    match = PHPSTAN_LEVEL.search(text)
    level = match.group(1) if match else (tools.PHPSTAN_LEVEL if not text else 0)
    return math.inf if level == "max" else int(level)


def _phpstan_paths(text: str) -> set[str] | None:
    """The paths a PHPStan config analyses, relative to the app; a new one is held to those
    sloproof analyses. None for a config that names none, which PHPStan refuses to run."""
    if not text:
        return set(NARROWS[("laravel", "phpstan-paths")])
    match = PHPSTAN_PATHS.search(text)
    if not match:
        return None
    items = match.group(2).splitlines()
    paths = {item.strip().lstrip("-").strip().strip("'\"") for item in items}
    return {re.sub(r"^%\w+%/|^\./", "", item).rstrip("/") for item in paths if item}


def _count(pattern: re.Pattern, text: str) -> int:
    """Matches of `pattern`, a list of paths counting as one per entry."""
    return sum(
        len(ITEM.findall(items)) if (items := match.groupdict().get("items")) else 1
        for match in pattern.finditer(text)
    )


def loosened_keys(before: dict, after: dict) -> list[str]:
    """The dotted keys of a sloproof config that leave more unchecked in `after`."""
    was, now = dict(_flat(before)), dict(_flat(after))
    named = after.get("stack", [])
    stacks = [named] if isinstance(named, str) else list(named)
    return sorted(
        ".".join(key)
        for key in was.keys() | now.keys()
        if _looser(key, was.get(key), now.get(key), stacks)
    )


def _looser(key: tuple[str, ...], was, now, stacks: list[str]) -> bool:
    where = (key[-2] if len(key) > 1 else "", key[-1])
    if "seams" in key[:-1]:  # a package's wrappers: one dropped, or another place allowed
        return was is not None and (now is None or bool(set(now) - set(was)))
    if "feature-imports" in key[:-1] or key[-1] in WIDENS:
        return bool(set(now or []) - set(was or []))
    if where in NARROWS:
        default = NARROWS[where] or _stack_default(key, stacks)
        was, now = (default if value is None else value for value in (was, now))
        return was is not None and now is not None and any(not _within(i, now) for i in was)
    if where in LIMITS:
        return _number(now, LIMITS[where]) > _number(was, LIMITS[where])
    if where in FLOORS:
        return _number(now, FLOORS[where]) < _number(was, FLOORS[where])
    if where in SWITCHES:
        return was is not False and now is False
    if where == ("handover", "merge"):  # squashed, only the title is read, not each commit
        return (was or "squash") != "squash" and (now or "squash") == "squash"
    return False


def _within(item: str, items: list[str]) -> bool:
    """Whether a list still holds an item, itself or as a folder above it."""
    return any(kept in (".", item) or item.startswith(f"{kept.rstrip('/')}/") for kept in items)


def _stack_default(key: tuple[str, ...], stacks: list[str]) -> list[str] | None:
    """A `[layout]` list's default: its stack's (`[vue.layout]`), else that of the stacks the
    config names."""
    owners = [key[0]] if key[0] in layout.STACKS else stacks
    found = [item for stack in owners for item in layout.STACKS.get(stack, {}).get(key[-1], [])]
    return found or None


def _number(value, default) -> float:
    if value == "max":  # PHPStan's highest level
        return math.inf
    return default if value is None else value


def _ruff_looser(before: str, after: str) -> int:
    """Rules ignored or dropped from the selection, and paths excluded, in a ruff config."""

    def read(text: str) -> tuple[set[str], set[str]]:
        data = _toml(text)
        lint = data.get("lint", {})
        off = {*lint.get("ignore", []), *lint.get("extend-ignore", [])}
        off |= {f"{p}:{r}" for p, rules in lint.get("per-file-ignores", {}).items() for r in rules}
        off |= {*data.get("exclude", []), *data.get("extend-exclude", [])}
        return off, {*lint.get("select", []), *lint.get("extend-select", [])}

    (off_was, on_was), (off_now, on_now) = read(before), read(after)
    return len(off_now - off_was) + len(on_was - on_now)


def _toml(text: str) -> dict:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return {}


def _flat(table: dict, prefix: tuple[str, ...] = ()):
    for name, value in table.items():
        if isinstance(value, dict):
            yield from _flat(value, (*prefix, name))
        else:
            yield (*prefix, name), value
