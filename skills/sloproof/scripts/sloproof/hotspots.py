"""`sloproof hotspots [dir]`: where paying down the baseline pays back first.

A file that changes often and holds many findings costs something on every change; one that
never changes costs nothing, however many findings it holds. Each file's score is its commits in
the period times its findings from the app's checks and its entries in the debt file.
"""

from __future__ import annotations

import subprocess
from collections import Counter
from dataclasses import dataclass, field

from . import changes
from .checks import CHANGES, STACKS, debt
from .context import App
from .diagnostics import ToolError


@dataclass
class Hotspot:
    path: str
    commits: int
    findings: Counter = field(default_factory=Counter)
    """Findings per check."""

    @property
    def score(self) -> int:
        return self.commits * sum(self.findings.values())


def churn(app: App, since: str) -> Counter:
    """Commits per file of the app in the period, for files that still exist."""
    result = subprocess.run(
        [
            "git",
            "-c",
            "core.quotepath=off",
            "log",
            f"--since={since}",
            "--format=",
            "--name-only",
            "-z",
            "--relative",
            "--",
            ".",
        ],
        cwd=app.dir,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode:
        raise ToolError(f"`git log` failed: {result.stderr.strip()[:500]}")
    paths = Counter(changes.split_paths(result.stdout))
    return Counter({p: n for p, n in paths.items() if (app.dir / p).is_file()})


def rank(commits: Counter, findings: dict[str, Counter]) -> list[Hotspot]:
    spots = [Hotspot(path, commits[path], findings[path]) for path in findings if commits[path]]
    return sorted(spots, key=lambda s: (-s.score, s.path))


def run(app: App, runs: list[tuple[App, str, str]], since: str, top: int) -> int:
    """`runs`: (app, check, label) as `check` would run them."""
    findings: dict[str, Counter] = {}
    for target, name, label in runs:
        if name in CHANGES:
            continue  # about the change under way, not the debt the files hold
        try:
            found = STACKS[target.stack][name](target)
        except ToolError as error:
            print(f"✘ {label} could not run, so it counts for nothing: {error}".splitlines()[0])
            continue
        for d in found:
            findings.setdefault(d.path, Counter())[label] += 1
    for entry in debt.entries(app):
        path = entry.get("path")
        if isinstance(path, str) and path.startswith(app.prefix):
            findings.setdefault(path.removeprefix(app.prefix), Counter())["debt"] += 1
    spots = rank(churn(app, since), findings)[:top]
    if not spots:
        print(f"no file with findings changed since {since}")
        return 0
    print(f"Hotspots in {app.prefix or './'} since {since}: commits × findings\n")
    width = max(len(s.path) for s in spots)
    print(f"{'score':>6}  {'commits':>7}  {'findings':>8}  {'file':<{width}}  by check")
    for s in spots:
        checks = ", ".join(f"{c} {n}" for c, n in s.findings.most_common())
        total = sum(s.findings.values())
        print(f"{s.score:>6}  {s.commits:>7}  {total:>8}  {s.path:<{width}}  {checks}")
    return 0
