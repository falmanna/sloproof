"""The ratchet: findings that existed when a check was adopted are recorded per file
and rule, and only findings above those counts fail. Fixing one never fails, and the
next local run lowers the baseline to match."""

from __future__ import annotations

import json
import posixpath
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .diagnostics import Diagnostic, ToolError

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
    named = [posixpath.normpath(p) for p in paths]

    def chosen(path: str) -> bool:
        return any(path == p or path.startswith(p + "/") or p == "." for p in named)

    kept = {path: rules for path, rules in recorded.items() if not chosen(path)}
    return {**kept, **{path: rules for path, rules in found.items() if chosen(path)}}


def load(path: Path) -> Counts:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise ToolError(f"{path.name} is not JSON ({error}): resolve its merge conflict") from error
    # Before 0.18 the phpstan baseline kept a trait's findings once per class using it, under
    # `T.php (in context of class X)`: they are T.php's, which the next local run lowers to fit.
    contexts = {
        file: file.split(" (in context of ")[0] for file in data if " (in context of " in file
    }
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
