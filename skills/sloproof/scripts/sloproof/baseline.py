"""The ratchet: findings that existed when a check was adopted are recorded per file
and rule, and only findings above those counts fail. Fixing one never fails, and the
next local run lowers the baseline to match."""

from __future__ import annotations

import json
import posixpath
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .diagnostics import PHPSTAN_CONTEXT, Diagnostic, ToolError

Counts = dict[str, dict[str, int]]


def counts(diagnostics: list[Diagnostic]) -> Counts:
    tally = Counter((d.path, d.rule) for d in diagnostics)
    result: Counts = {}
    for (path, rule), n in sorted(tally.items()):
        result.setdefault(path, {})[rule] = n
    return result


def accepted(diagnostics: list[Diagnostic], recorded: Counts, paths: list[str]) -> Counts:
    """The baseline that accepts every current finding; with `paths` (files or directories,
    relative to the app), only the findings in them, the rest kept as recorded."""
    found = counts(diagnostics)
    if not paths:
        return found
    kept = {path: rules for path, rules in recorded.items() if not within(path, paths)}
    return {**kept, **{path: rules for path, rules in found.items() if within(path, paths)}}


def within(path: str, paths: list[str]) -> bool:
    """Whether `path` is one of `paths` or inside one, any of them written with backslashes."""
    for given in paths:
        named = posixpath.normpath(given.replace("\\", "/"))
        if named == "." or path == named or path.startswith(named + "/"):
            return True
    return False


def load(path: Path) -> Counts:
    if not path.exists():
        return {}
    return parsed(path.read_text(encoding="utf-8"), path)


def parsed(text: str, path: Path) -> Counts:
    """A baseline's counts from its text; `path` names it in an error."""
    try:
        data = json.loads(text)
    except ValueError as error:
        raise ToolError(
            f"{path.name} is not JSON ({error}): resolve its merge conflict with `sloproof resolve`"
        ) from error
    # Up to 0.17 the phpstan baseline kept a trait's findings once per class using it, under
    # `T.php (in context of class X)`: they are T.php's, which the next local run lowers to fit.
    contexts = {file: file.split(PHPSTAN_CONTEXT)[0] for file in data if PHPSTAN_CONTEXT in file}
    return carried({file: dict(rules) for file, rules in data.items()}, contexts)


def save(path: Path, baseline: Counts) -> None:
    if not baseline:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = {file: dict(sorted(baseline[file].items())) for file in sorted(baseline)}
    path.write_text(
        json.dumps(ordered, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )


def total(baseline: Counts) -> int:
    return sum(n for rules in baseline.values() for n in rules.values())


@dataclass
class Outcome:
    findings: int
    baselined: int
    new: list[Diagnostic] = field(default_factory=list)
    """Every finding of a (file, rule) pair that is over its baseline count."""
    over: dict[tuple[str, str], tuple[int, int]] = field(default_factory=dict)
    """(file, rule) -> (found, allowed) for the pairs over the baseline."""
    prunable: int = 0
    """How far the baseline is above what the code needs."""


def compare(diagnostics: list[Diagnostic], baseline: Counts) -> Outcome:
    found = counts(diagnostics)
    outcome = Outcome(findings=len(diagnostics), baselined=total(baseline))
    for path, rules in found.items():
        for rule, n in rules.items():
            allowed = baseline.get(path, {}).get(rule, 0)
            if n > allowed:
                outcome.over[(path, rule)] = (n, allowed)
    outcome.new = [d for d in sorted(diagnostics) if (d.path, d.rule) in outcome.over]
    for path, rules in baseline.items():
        for rule, allowed in rules.items():
            outcome.prunable += max(0, allowed - found.get(path, {}).get(rule, 0))
    return outcome


def merged(base: Counts | None, ours: Counts, theirs: Counts) -> Counts:
    """Two sides' edits of one baseline joined: the count both sides kept, plus what each side
    raised over the base (debt it accepted). Where both lowered a count it takes the lower, still
    at or above what the merged code needs, and the next local run lowers it further. With no
    base (both sides created the file) a count is the higher side's, as both measured the same
    code. Counts cannot show a side that fixed and accepted findings under one rule in one file,
    nor a file the other side renamed: there the check after the merge reports the findings."""
    result: Counts = {}
    for path in sorted({*ours, *theirs}):
        for rule in sorted({*ours.get(path, {}), *theirs.get(path, {})}):
            a, b = ours.get(path, {}).get(rule, 0), theirs.get(path, {}).get(rule, 0)
            was = min(a, b) if base is None else base.get(path, {}).get(rule, 0)
            n = min(a, b, was) + max(0, a - was) + max(0, b - was)
            if n:
                result.setdefault(path, {})[rule] = n
    return result


def carried(baseline: Counts, moves: dict[str, str]) -> Counts:
    """The baseline with each moved file's counts under its new path: a file keeps its debt
    wherever it goes."""
    result: Counts = {}
    for path, rules in baseline.items():
        target = result.setdefault(moves.get(path, path), {})
        for rule, n in rules.items():
            target[rule] = target.get(rule, 0) + n
    return result


def pruned(diagnostics: list[Diagnostic], baseline: Counts) -> Counts:
    """The baseline lowered to what the code needs, never raised."""
    found = counts(diagnostics)
    result: Counts = {}
    for path, rules in baseline.items():
        for rule, allowed in rules.items():
            keep = min(allowed, found.get(path, {}).get(rule, 0))
            if keep:
                result.setdefault(path, {})[rule] = keep
    return result
