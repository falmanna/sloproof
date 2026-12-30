"""`sloproof sync`: the files the standard keeps current inside a repository, the shared
sections of its `AGENTS.md` files and its sloproof workflows, written by one command and
checked by the `sync` check of the `platform` stack."""

from __future__ import annotations

from pathlib import Path

from . import agents, workflows
from .context import App, app_configs, apps, vendored_skill
from .diagnostics import Diagnostic


def _workflows(root: Path) -> dict[str, str]:
    return workflows.expected(root, apps(root), app_configs(root))


def _generated(root: Path) -> set[str]:
    directory = root / ".github" / "workflows"
    if not directory.is_dir():
        return set()
    return {
        path.relative_to(root).as_posix()
        for path in directory.glob("sloproof*.yml")
        if path.read_text(encoding="utf-8", errors="replace").startswith(workflows.GENERATED)
    }


def write(root: Path, move_claude_md: bool = False) -> list[str]:
    """Write every managed file that is missing or stale, first moving each `CLAUDE.md`'s
    instructions into its `AGENTS.md` when asked; the paths changed."""
    moved = agents.move_claude_md(root) if move_claude_md else []
    changed = list(dict.fromkeys(moved + agents.write(root)))
    wanted = _workflows(root)
    for rel, content in wanted.items():
        path = root / rel
        if not path.exists() or path.read_text(encoding="utf-8", errors="replace") != content:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8", newline="\n")
            changed.append(rel)
    if vendored_skill(root) is not None:
        for rel in sorted(_generated(root) - wanted.keys()):
            (root / rel).unlink()
            changed.append(rel)
    return changed


def check(app: App) -> list[Diagnostic]:
    root = app.dir
    diagnostics = agents.check(app)
    wanted = _workflows(root)
    for rel, content in wanted.items():
        path = root / rel
        if not path.exists():
            diagnostics.append(Diagnostic(rel, "missing-workflow", "run `sloproof sync`"))
        elif path.read_text(encoding="utf-8", errors="replace") != content:
            diagnostics.append(
                Diagnostic(
                    rel,
                    "stale-workflow",
                    "differs from what `sloproof sync` generates: run it",
                )
            )
    if vendored_skill(root) is not None:
        for rel in sorted(_generated(root) - wanted.keys()):
            diagnostics.append(
                Diagnostic(
                    rel,
                    "orphan-workflow",
                    "no app generates it any more: run `sloproof sync`",
                )
            )
    return diagnostics
