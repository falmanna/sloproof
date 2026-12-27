"""`debt`: the debt file holds what the checks cannot see, as the last survey judged it.

`sloproof-setup` surveys the tests, delivery, review, skills, docs and the source no structure
rule covers, and writes the gaps to `.sloproof/debt.toml` at the repository root, with the day it
ran (`surveyed`) and the commit it judged (`commit`); rerunning the survey re-judges what changed
since that commit. Nothing re-finds these entries, so the check holds the file to what it can
verify: its shape, and that each path it names is still there. A change that pays an entry
removes it.

The rules change too, and code the survey found right may be debt by the new ones. `rules` is the
last entry of `assets/upgrades.toml` the survey judged by; each later one is a `debt-outdated`
finding until `/sloproof-setup update` judges the code by it.
"""

from __future__ import annotations

import datetime
import tomllib

from ..context import CONFIG_DIR, App, assets_dir
from ..diagnostics import Diagnostic

FILE = f"{CONFIG_DIR}/debt.toml"
KINDS = {"test", "e2e", "delivery", "review", "skills", "docs", "structure"}
VERDICTS = {"add", "fix", "replace", "delete"}


def check(app: App) -> list[Diagnostic]:
    path = app.dir / FILE
    if not path.exists():
        return []
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        return [_invalid(f"not TOML the check can read: {error}")]
    found = [_invalid(problem) for problem in _header(data)] + _outdated(data)
    entries = data.get("debt", [])
    if not isinstance(entries, list):
        return [*found, _invalid("`debt` is not a list of [[debt]] entries")]
    for n, entry in enumerate(entries, 1):
        found += _entry(app, n, entry)
    return found


def entries(app: App) -> list[dict]:
    """The file's entries that are tables, for the commands that read the debt; the check reports
    the malformed ones."""
    try:
        data = tomllib.loads((app.repo_root / FILE).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return []
    listed = data.get("debt", [])
    return [e for e in listed if isinstance(e, dict)] if isinstance(listed, list) else []


def _header(data: dict) -> list[str]:
    problems = []
    if not isinstance(data.get("surveyed"), datetime.date):
        problems.append("no `surveyed` date (`surveyed = 2026-01-31`): the day the survey ran")
    if not isinstance(data.get("commit"), str) or not data["commit"].strip():
        problems.append("no `commit`: the commit on the base branch the survey judged")
    return problems


def _outdated(data: dict) -> list[Diagnostic]:
    judged = data.get("rules", 0)
    last = upgrades()[-1]["id"]
    if type(judged) is not int or not 0 <= judged <= last:
        return [_invalid(f"`rules` is not a number up to {last}, the last upgrade there is")]
    return [
        Diagnostic(
            FILE,
            "debt-outdated",
            f"the rules changed since the survey (upgrade {upgrade['id']}): run "
            f"`/sloproof-setup update`, which judges {upgrade['judge']}",
        )
        for upgrade in upgrades()
        if upgrade["id"] > judged
    ]


def upgrades() -> list[dict]:
    """The rule changes old code has to be judged by, oldest first."""
    text = (assets_dir() / "upgrades.toml").read_text(encoding="utf-8")
    return tomllib.loads(text)["upgrade"]


def _entry(app: App, n: int, entry: object) -> list[Diagnostic]:
    if not isinstance(entry, dict):
        return [_invalid(f"entry {n} is not a table")]
    problems = []
    kind, verdict = (
        v if isinstance(v, str) else None for v in (entry.get("kind"), entry.get("verdict"))
    )
    if kind not in KINDS:
        problems.append(f"`kind` is not one of {', '.join(sorted(KINDS))}")
    if not isinstance(entry.get("what"), str) or not entry["what"].strip():
        problems.append("no `what`: the gap, in one line")
    if kind == "test" and verdict not in VERDICTS:
        problems.append(f"a test's `verdict` is not one of {', '.join(sorted(VERDICTS))}")
    where = entry.get("path")
    if kind == "test" and not where:
        problems.append("a test has no `path`")
    if where is not None and not isinstance(where, str):
        problems.append("`path` is not a string")
    found = [_invalid(f"entry {n}: {problem}") for problem in problems]
    if isinstance(where, str) and where and not (app.dir / where).exists():
        found.append(
            Diagnostic(
                FILE,
                "debt-gone",
                f"entry {n} names {where}, which is gone: remove the entry if the change paid "
                "it, or give it the path the code moved to",
            )
        )
    return found


def _invalid(problem: str) -> Diagnostic:
    return Diagnostic(FILE, "debt-invalid", problem)
