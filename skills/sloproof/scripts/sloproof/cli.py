"""`sloproof check [dir]`: run an app's checks and hold each to its baseline in
`<dir>/.sloproof/`. The same command runs locally, in CI and from the agent skill.

Nothing here knows the repository it runs in: an app is any directory, its stacks come from
its `.sloproof/config.toml` or else from its own files, and a repository root also gets the
`platform` checks. Any setting can be given for one run with `--set section.key=value`."""

from __future__ import annotations

import argparse
import io
import os
import sys
from pathlib import Path

from . import baseline, changes, hotspots, init, suites, sync, workflows
from .checks import CHANGES, NOTICES, SCOPES, STACKS
from .context import (
    CONFIG_DIR,
    App,
    detect,
    installed_skills,
    merged,
    parse_override,
    vendored_skill,
)
from .diagnostics import ToolError
from .report import Report


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):  # Windows pipes default to cp1252
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="sloproof")
    commands = parser.add_subparsers(dest="command", required=True)

    check = commands.add_parser("check", help="run an app's checks")
    _target(check)
    check.add_argument(
        "--update",
        action="store_true",
        help="record every current finding as accepted debt (the user's decision)",
    )
    check.add_argument(
        "--path",
        action="append",
        default=[],
        help="with --update, accept only the findings in this file or directory, relative to "
        "the app (repeatable); the rest of the baseline stays as it is",
    )

    spots = commands.add_parser(
        "hotspots", help="rank an app's files by commits times findings and debt entries"
    )
    _target(spots)
    spots.add_argument("--since", default="12 months ago", help="the period (default: 12 months)")
    spots.add_argument("--top", type=int, default=20, help="how many files to list (default: 20)")

    starting = commands.add_parser(
        "init", help="write an app's .sloproof/config.toml from what its files show"
    )
    starting.add_argument("dir", nargs="?", default=".", help="the app directory (default: .)")
    starting.add_argument("--stack", help="comma-separated stacks, instead of detecting them")

    gate = commands.add_parser(
        "changed",
        help="whether the change touches what an app's checks read (the workflow's first job)",
    )
    gate.add_argument("dir", nargs="?", default=".", help="the app directory (default: .)")
    scope = gate.add_mutually_exclusive_group()
    scope.add_argument(
        "--files",
        action="store_true",
        help="instead, list the change's base and every file it touches under the directory",
    )
    scope.add_argument(
        "--parts",
        action="store_true",
        help="also name the parts of the app the change touches, or all, and the tests it changes",
    )

    testing = commands.add_parser("test", help="run the test suites an app declares")
    testing.add_argument("dir", nargs="?", default=".", help="the app directory (default: .)")
    testing.add_argument(
        "--suite", action="append", default=[], help="run only this suite (repeatable)"
    )
    testing.add_argument(
        "--changed",
        action="store_true",
        help="only the suites the change reaches, and of each the tests of the parts it touches "
        "and the test files it changes",
    )
    testing.add_argument(
        "--reached",
        action="store_true",
        help="run nothing: say which suites the change reaches, and give GitHub Actions "
        "<suite>=true|false (the tests workflow's first job)",
    )

    resolving = commands.add_parser(
        "resolve", help="merge the baselines a merge or rebase left conflicted, and stage them"
    )
    resolving.add_argument("dir", nargs="?", default=".", help="any directory of the repository")

    commands.add_parser("list", help="list the stacks and their checks")

    syncing = commands.add_parser(
        "sync", help="write the shared AGENTS.md sections and the sloproof workflows"
    )
    syncing.add_argument("dir", nargs="?", default=".", help="the repository root (default: .)")
    syncing.add_argument(
        "--move-claude-md",
        action="store_true",
        help="first move the instructions each CLAUDE.md holds into the AGENTS.md beside it",
    )

    args = parser.parse_args(argv)
    if getattr(args, "path", None) and not args.update:
        parser.error("--path goes with --update")
    if args.command == "list":
        for stack, checks in STACKS.items():
            print(f"{stack}: {', '.join(checks)}")
        return 0
    if args.command == "sync":
        return _sync(Path(args.dir).resolve(), args.move_claude_md)
    if args.command == "init":
        return init.run(Path(args.dir).resolve(), _split(args.stack))
    if args.command == "changed":
        if args.files:
            return _files(Path(args.dir).resolve())
        return _changed(Path(args.dir).resolve(), args.parts)
    if args.command == "test":
        return suites.run(Path(args.dir).resolve(), args.suite, args.changed, args.reached)
    if args.command == "resolve":
        return _resolve(Path(args.dir).resolve())
    try:
        apps = _apps(Path(args.dir).resolve(), args)
        runs = _runs(apps, args)
    except ToolError as error:
        print(f"sloproof: {error}", file=sys.stderr)
        return 2
    if args.command == "hotspots":
        return hotspots.run(apps[0], runs, args.since, args.top)
    return _check(apps, runs, args)


def _sync(root: Path, move_claude_md: bool) -> int:
    try:
        changed = sync.write(root, move_claude_md)
    except ToolError as error:
        print(f"sloproof: {error}", file=sys.stderr)
        return 2
    for path in changed:
        print(f"{'updated' if (root / path).exists() else 'removed'} {path}")
    print(f"{len(changed)} files updated" if changed else "everything is current")
    return 0


def _target(command: argparse.ArgumentParser) -> None:
    command.add_argument("dir", nargs="?", default=".", help="the app directory (default: .)")
    command.add_argument(
        "--stack",
        help=f"comma-separated, of {', '.join(sorted(STACKS))}; default: the app's `stack`, "
        "else what its files show, and `platform` too at a repository root",
    )
    command.add_argument("--only", help="comma-separated checks to run")
    command.add_argument("--skip", help="comma-separated checks to leave out")
    command.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="SECTION.KEY=VALUE",
        help="a setting for this run only, over the config file's (repeatable); "
        "VALUE is TOML: --set complexity.max-params=5 --set react.src='\"client\"'",
    )


def _split(text: str | None) -> list[str]:
    return [s.strip() for s in (text or "").split(",") if s.strip()]


def _apps(directory: Path, args) -> list[App]:
    """One App per stack this run checks."""
    overrides: dict = {}
    for text in args.set:
        overrides = merged(overrides, parse_override(text))
    if not directory.is_dir():
        raise ToolError(f"{directory} is not a directory")
    named = _split(args.stack)
    probe = App(directory, "platform", overrides)
    configured = probe.config.get("stack", [])
    configured = [configured] if isinstance(configured, str) else list(configured)
    if named:
        found = named
    elif probe.dir.resolve() == probe.repo_root.resolve():
        # A repository root is an app only when its config names a stack, as `sync` reads it:
        # files a monorepo keeps at its root (a workspace's package.json) make no app.
        found = [*dict.fromkeys([*configured, "platform"])]
    else:
        found = configured or detect(directory)
    unknown = [s for s in found if s not in STACKS]
    if unknown:
        raise ToolError(f"no stack {', '.join(unknown)}; the stacks are {', '.join(STACKS)}")
    if not found:
        App(directory, "", overrides)  # raises, saying how to name the stack
    return [App(directory, stack, overrides) for stack in found]


def _runs(apps: list[App], args) -> list[tuple[App, str, str]]:
    """(app, check, label) for each check to run, less those the config or the command line
    leave out. Where two of the app's stacks have a check of the same name, its label and
    baseline carry the stack: `vue.layout`."""
    every = [(app, name) for app in apps for name in STACKS[app.stack]]
    names = [name for _, name in every]
    shared = {name for name in names if names.count(name) > 1}
    labelled = [
        (app, name, f"{app.stack}.{name}" if name in shared else name) for app, name in every
    ]
    known = {label for *_, label in labelled} | {name for _, name, _ in labelled}
    asked = set(_split(args.only)) | set(_split(args.skip))
    if asked - known:
        raise ToolError(
            f"no check {', '.join(sorted(asked - known))} here; the checks are: "
            + ", ".join(label for *_, label in labelled)
        )
    skipped = set(_split(args.skip))
    only = set(_split(args.only)) or known
    return [
        (app, name, label)
        for app, name, label in labelled
        if (label in only or name in only)
        and not {label, name} & (skipped | set(app.section("checks").get("skip", [])))
    ]


def _check(apps: list[App], runs: list[tuple[App, str, str]], args) -> int:
    app = apps[0]
    report = Report(
        app, " and ".join(a.stack for a in apps), os.environ.get("GITHUB_ACTIONS") == "true"
    )
    named = set(_split(args.only))
    moves: dict[str, dict[str, str]] = {}
    matched: set[str] = set()
    for target, name, label in runs:
        if name in NOTICES and args.update:
            continue
        path = target.dir / CONFIG_DIR / f"{label}.baseline.json"
        if args.update and name in CHANGES and not named & {name, label}:
            print(f"• {label}: not accepted unless named, with --only {label}")
            continue
        try:
            found = [d for d in STACKS[target.stack][name](target) if not _in_skill(target, d.path)]
            recorded = baseline.load(path)
        except ToolError as error:
            report.error(label, str(error))
            continue
        if name in NOTICES:
            report.notices(label, found)
            continue
        if args.update:
            if args.path:
                # Only the named files change: the rest must be what this change may keep.
                current = name not in CHANGES or _in_change(target, path)
                recorded = (
                    baseline.carried(recorded, _moves(target, path, moves)) if current else {}
                )
                keys = {*baseline.counts(found), *recorded}
                matched |= {p for p in args.path if any(baseline.within(k, [p]) for k in keys)}
            written = baseline.accepted(found, recorded, args.path)
            baseline.save(path, written)
            report.written(label, baseline.total(written), path)
            continue
        if name in CHANGES and not _in_change(target, path):
            allowed = {}
        else:
            allowed = baseline.carried(recorded, _moves(target, path, moves))
        kept: baseline.Counts = {}
        if name in SCOPES and (scope := SCOPES[name](target)) is not None:
            found = [d for d in found if d.path in scope]
            kept = {p: rules for p, rules in allowed.items() if p not in scope}
            allowed = {p: rules for p, rules in allowed.items() if p in scope}
            report.scoped(label)
        report.outcome(label, baseline.compare(found, allowed))
        lowered = {**kept, **baseline.pruned(found, allowed)}
        if not report.github and lowered != recorded:
            baseline.save(path, lowered)
            report.lowered(label, path)
    for given in sorted(set(args.path) - matched) if args.update else ():
        report.failed = True
        print(f"\n✘ --path {given} holds no finding of these checks: paths are relative to the app")
    report.finish()
    return 1 if report.failed else 0


def _resolve(directory: Path) -> int:
    """Merges each conflicted baseline from its three sides and stages it; the next local check
    lowers it to what the code needs."""
    app = App(directory, "platform")
    try:
        paths = [
            p
            for p in changes.conflicted(app)
            if p.endswith(".baseline.json") and Path(p).parent.name == CONFIG_DIR
        ]
        for path in paths:
            file = app.repo_root / path
            base, ours, theirs = (changes.stage(app, n, path) for n in (1, 2, 3))
            sides = [baseline.parsed(text or "{}", file) for text in (ours, theirs)]
            was = baseline.parsed(base, file) if base else None
            baseline.save(file, baseline.merged(was, *sides))
            changes.resolved(app, path)
            print(f"merged {path}")
    except ToolError as error:
        print(f"sloproof: {error}", file=sys.stderr)
        return 2
    print(
        "now run `sloproof check` on each app to lower them to what the code needs"
        if paths
        else "no baseline is conflicted"
    )
    return 0


def _changed(directory: Path, parts: bool = False) -> int:
    """Prints whether the change touches what the app's checks read: the app, the shared files
    above it, the skill, its workflow and `[ci] watch`; and gives GitHub Actions
    `run=true|false`. With `parts`, also the parts it touches (`parts=a b`), or `all` when it
    touches what is outside them, and the test files it changes (`tests=`), which run alone."""
    app = App(directory, "platform")
    own = workflows.workflow_path(app.prefix.rstrip("/") or ".")
    also = [own]
    if skill := vendored_skill(app.repo_root):
        also.append(f"{skill}/**")
    try:
        paths = changes.app_reaching(app, also)
    except ToolError as error:
        print(f"sloproof: {error}", file=sys.stderr)
        return 2
    run = paths is None or bool(paths)
    print(f"{app.prefix or '.'}: " + ("the change reaches it" if run else "untouched, not checked"))
    outputs = [f"run={'true' if run else 'false'}"]
    if parts:
        names, tests = changes.parts_of(paths, app.prefix, *changes.part_layout(app))
        tests = [test for test in tests if (app.dir / test).is_file()]
        touched = "all" if names is None else " ".join(names)
        print(f"parts: {touched or 'none'}\ntests: {' '.join(tests) or 'none'}")
        outputs += [f"parts={touched}", f"tests={' '.join(tests)}"]
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a", encoding="utf-8") as handle:
            handle.write("".join(f"{line}\n" for line in outputs))
    return 0


def _files(directory: Path) -> int:
    """Prints the change's base and every file it adds, edits, renames or deletes under the
    directory, uncommitted and untracked ones included: what a review of the change reads."""
    app = App(directory, "platform")
    try:
        base = changes.merge_base(app)
        paths = sorted(changes.touched(app, base))
    except ToolError as error:
        print(f"sloproof: {error}", file=sys.stderr)
        return 2
    print(f"base {base}")
    for path in paths:
        print(path if (app.dir / path).exists() else f"{path} (deleted)")
    return 0


def _moves(app: App, baseline_file: Path, seen: dict[str, dict[str, str]]) -> dict[str, str]:
    """Each file moved since the baseline was last committed, old path to new, relative to the
    app: a file keeps its counts wherever it goes, before the move merges and after."""
    commit = changes.last_commit(app, baseline_file)
    if commit and commit not in seen:
        try:
            seen[commit] = changes.renames(app, commit)
        except ToolError:
            seen[commit] = {}
    return seen.get(commit, {}) if commit else {}


def _in_change(app: App, path: Path) -> bool:
    """Whether the change under check writes this baseline file."""
    try:
        written = changes.touched(app, changes.merge_base(app))
        return path.resolve().relative_to(app.dir.resolve()).as_posix() in written
    except (ToolError, ValueError):
        return False


def _in_skill(app: App, path: str) -> bool:
    """A finding inside an installed copy of the sloproof skills, which the repository does not own."""
    for skill in installed_skills(app.repo_root):
        try:
            inside = (app.repo_root / skill).resolve().relative_to(app.dir.resolve()).as_posix()
        except ValueError:
            continue
        if path == inside or path.startswith(inside + "/"):
            return True
    return False


if __name__ == "__main__":
    sys.exit(main())
