"""What the change under check is: where it left its base, and which files it touches.

The base is `SLOPROOF_BASE` when set, else the pull request's base in GitHub Actions, else
`main` (or `master`), local or fetched. The change is everything since that point, uncommitted
edits included; during a merge, since the point the merge will leave once committed.
"""

from __future__ import annotations

import json
import os
import posixpath
import re
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath

from . import init
from .context import App, addon_dirs, read_config, stacks
from .diagnostics import ToolError
from .globs import matches

TEST_FILE = re.compile(
    r"(^|/)test_[^/]+\.py$|_test\.(py|dart)$|Test\.php$|\.(test|spec)\.[cm]?[jt]sx?$"
)
"""A file of test cases, by the usual names; a helper or fixture beside them is not one."""


def _git(app: App, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-c", "core.quotepath=off", *args],
        cwd=app.dir,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def merge_base(app: App) -> str:
    named = os.environ.get("SLOPROOF_BASE")
    if not named and os.environ.get("GITHUB_BASE_REF"):
        named = f"origin/{os.environ['GITHUB_BASE_REF']}"
    candidates = [named] if named else ["origin/main", "main", "origin/master", "master"]
    merging = _git(app, "rev-parse", "-q", "--verify", "MERGE_HEAD").returncode == 0
    heads = ["HEAD", "MERGE_HEAD"] if merging else ["HEAD"]
    for ref in candidates:
        found = _git(app, "merge-base", ref, *heads)
        if found.returncode == 0:
            return found.stdout.strip()
    raise ToolError(
        f"no base to compare with ({', '.join(candidates)}): fetch it, or set "
        "SLOPROOF_BASE (in CI, check out with `fetch-depth: 0`)"
    )


def split_paths(output: str) -> list[str]:
    """The paths of a `-z` listing: separated by NUL, so no path is quoted or split."""
    return [name.strip("\n") for name in output.split("\0") if name.strip("\n")]


def tracked(app: App, *patterns: str) -> list[str]:
    """The files git tracks and the new ones it does not ignore, relative to the app, less those
    deleted since; with git `patterns` (`*.md`), only the ones they match."""
    wanted = ("-z", "--cached", "--others", "--exclude-standard")
    listed = split_paths(_git(app, "ls-files", *wanted, "--", *patterns).stdout)
    # A conflicted file is listed once per side.
    return [path for path in dict.fromkeys(listed) if (app.dir / path).is_file()]


def untracked(app: App, *where: str) -> list[str]:
    """New files git does not ignore, relative to the app (or under `where`, from the root)."""
    return split_paths(_git(app, *where, "ls-files", "-z", "--others", "--exclude-standard").stdout)


def modified(app: App, base: str) -> list[tuple[str, str | None]]:
    """(path on the base, path now or None when deleted) for every modified, renamed or deleted
    file, uncommitted changes included; submodules left out."""
    result = _git(
        app,
        "diff",
        "--name-status",
        "-z",
        "-M",
        "--diff-filter=MRD",
        "--ignore-submodules",
        *DIFF,
        base,
        "--",
        ".",
    )
    if result.returncode:
        raise ToolError(f"`git diff` failed: {result.stderr.strip()[:500]}")
    tokens, changed = split_paths(result.stdout), []
    while tokens:
        status = tokens.pop(0)
        old = tokens.pop(0)
        if status[0] in "RC":
            changed.append((old, tokens.pop(0)))
        else:
            changed.append((old, None if status.startswith("D") else old))
    return changed


def renames(app: App, since: str) -> dict[str, str]:
    """Each path renamed since `since`, old to the path it has now: a file renamed in several
    commits, uncommitted ones included, maps from every name it had."""
    result = _git(
        app,
        "log",
        "--reverse",
        "-M",
        "--diff-filter=R",
        "--name-status",
        "-z",
        "--format=",
        *DIFF,
        f"{since}..HEAD",
        "--",
        ".",
    )
    if result.returncode:
        raise ToolError(f"`git log` failed: {result.stderr.strip()[:500]}")
    tokens = split_paths(result.stdout)
    steps = [(tokens[i + 1], tokens[i + 2]) for i in range(0, len(tokens) - 2, 3)]
    steps += [(old, new) for old, new in modified(app, "HEAD") if new and new != old]
    current: dict[str, str] = {}
    for old, new in steps:
        current = {name: new if now == old else now for name, now in current.items()}
        current[old] = new
    return {old: new for old, new in current.items() if old != new}


def added(app: App, base: str) -> list[str]:
    """Every file the change adds, committed or untracked, relative to the app."""
    result = _git(
        app,
        "diff",
        "--name-only",
        "-z",
        "-M",
        "--diff-filter=A",
        "--ignore-submodules",
        *DIFF,
        base,
        "--",
        ".",
    )
    if result.returncode:
        raise ToolError(f"`git diff` failed: {result.stderr.strip()[:500]}")
    return [*split_paths(result.stdout), *untracked(app)]


def touched(app: App, base: str) -> set[str]:
    """Every path the change adds, modifies, renames or deletes, untracked files included."""
    diff = _git(app, "diff", "--name-only", "-z", *DIFF, base, "--", ".")
    return {*split_paths(diff.stdout), *untracked(app)}


PROSE = ("*.md", "*.rst", "*.adoc")
"""Docs no app check reads (MDX is code): a change to them alone reaches no app."""

SHARED = (
    "package.json",
    "package-lock.json",
    "npm-shrinkwrap.json",
    "pnpm-lock.yaml",
    "pnpm-workspace.yaml",
    "yarn.lock",
    ".yarnrc.yml",
    ".npmrc",
    "bun.lock",
    "bun.lockb",
    "tsconfig*.json",
    "eslint.config.*",
    ".eslintrc*",
    ".oxlintrc.json*",
    "oxlint.config.*",
    "biome.json*",
    ".biome.json*",
    "prettier.config.*",
    ".prettierrc*",
    "composer.json",
    "composer.lock",
    "pubspec.yaml",
    "pubspec.lock",
    "analysis_options.yaml",
)
"""The files a workspace shares with the apps below it, unless the root's or the app's `[ci] shared`
names others: the manifests and lockfiles the install step reads, and the configs the TypeScript
linters, tsc and the Dart analyzer look for upwards."""


def app_reaching(app: App, also: list[str], watch: Sequence[str] = ()) -> list[str] | None:
    """`reaching` with the app's `[ci] watch` and `watch`, and its `shared`, the root's `shared` else
    `SHARED` standing in for an app's own."""
    ci = app.config.get("ci", {})
    shared = read_config(app.repo_root).get("ci", {}).get("shared", SHARED)
    return reaching(app, also, [*ci.get("watch", []), *watch], ci.get("shared", shared))


def reaching(
    app: App, also: list[str], watch: list[str], shared: Sequence[str]
) -> list[str] | None:
    """The change's paths, from the repository root, that the app's checks read: a file in the
    app, one directly in a directory above it whose name `shared` matches (a root lockfile or base
    config), or one `also` matches, unless it is prose; or one `watch` matches, prose too (globs
    from the repository root). None on the base branch, or with no base: everything does."""
    try:
        base = merge_base(app)
    except ToolError:
        return None
    if at_base(app, base):
        return None
    root = str(app.repo_root)
    diff = _git(app, "-C", root, "diff", "--name-only", "-z", "--no-renames", base)
    if diff.returncode:
        raise ToolError(f"`git diff` failed: {diff.stderr.strip()[:500]}")
    above = {"" if p == "." else p for p in map(str, PurePosixPath(app.prefix).parents)}
    return [
        path
        for path in [*split_paths(diff.stdout), *untracked(app, "-C", root)]
        if any(matches(path, pattern) for pattern in watch)
        or not any(fnmatchcase(posixpath.basename(path), prose) for prose in PROSE)
        and (
            path.startswith(app.prefix)
            or posixpath.dirname(path) in above
            and any(fnmatchcase(posixpath.basename(path), name) for name in shared)
            or any(matches(path, pattern) for pattern in also)
        )
    ]


@dataclass(frozen=True)
class Layout:
    """Where an app's parts sit: each pattern, `*` standing for one directory name, with the
    directory a part's name starts below, the first match winning; the directories no part owns;
    and the stacks' source roots."""

    parts: tuple[tuple[str, str], ...] = ()
    shared: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()


def part_layout(app: App) -> Layout:
    """The app's layout: each web or Flutter stack's `features`, named by their path below the
    directories every pattern shares, so `admin/users` and `shop/users` stay two parts, and its
    `shared` code; for Odoo, each addon, named by its folder as `--test-tags` names it, unless
    the app is one."""
    parts: list[tuple[str, str]] = []
    shared: list[str] = []
    sources: list[str] = []
    for stack in stacks(app.dir):
        section = app.section(stack)
        if stack == "odoo":
            found = [path.relative_to(app.dir).as_posix() for path in addon_dirs(app)]
            parts += [(path, posixpath.dirname(path)) for path in found if path != "."]
        elif stack in init.SOURCE:
            patterns = init.features(section, stack)
            base = posixpath.commonpath([posixpath.dirname(p.split("*", 1)[0]) for p in patterns])
            parts += [(pattern, base) for pattern in patterns]
            shared += init.shared(section, stack)
            sources.append(init.source(section, stack))
    return Layout(tuple(parts), tuple(shared), tuple(sources))


def part_of(path: str, layout: Layout) -> str | None:
    """The name of the part a path in the app falls in, or None for one in no part or in
    `shared`."""
    if any(path.startswith(f"{d}/") for d in layout.shared):
        return None
    for pattern, base in layout.parts:
        regex = "[^/]+".join(map(re.escape, pattern.split("*")))
        if match := re.match(f"({regex})/", path):
            return match.group(1)[len(base) + 1 :] if base else match.group(1)
    return None


def in_source(path: str, layout: Layout) -> bool:
    """Whether a path in the app is code under a stack's source root; with the app as its root,
    in a folder of it, as the configs sit beside the folders."""
    return any(
        path.startswith(f"{root}/") if root != "." else "/" in path for root in layout.sources
    )


def last_commit(app: App, path: Path) -> str | None:
    """The last commit that wrote `path`, or None when none has."""
    found = _git(app, "log", "-1", "--format=%H", "--", str(path)).stdout.strip()
    return found or None


def at_base(app: App, base: str) -> bool:
    """True on the base branch itself (`main`, edits or not): there is no change to scope to. A
    new branch that has not committed yet is a change, though it still points at the base."""
    if _git(app, "rev-parse", "HEAD").stdout.strip() != base:
        return False
    branch = _git(app, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    named = [os.environ.get("SLOPROOF_BASE"), os.environ.get("GITHUB_BASE_REF")]
    return branch in {"main", "master", "HEAD", *(n.removeprefix("origin/") for n in named if n)}


@dataclass(frozen=True)
class Commit:
    sha: str
    subject: str
    body: str


def commits(app: App, base: str) -> list[Commit]:
    """The change's own commits, oldest first, merges left out."""
    result = _git(
        app, "log", "--no-merges", "--reverse", "--format=%H%x1f%s%x1f%b%x1e", f"{base}..HEAD"
    )
    if result.returncode:
        raise ToolError(f"`git log` failed: {result.stderr.strip()[:500]}")
    found = []
    for record in result.stdout.split("\x1e"):
        if record.strip():
            sha, subject, body = (record.strip("\n").split("\x1f") + ["", ""])[:3]
            found.append(Commit(sha, subject, body.strip()))
    return found


HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
DIFF = ("--relative", "--no-color", "--no-ext-diff", "--src-prefix=a/", "--dst-prefix=b/")
"""Paths relative to the app, and the same output whatever the user's git config says."""


def _diff_path(header: str) -> str | None:
    """The path a `+++ ` header names, or None for a deleted file."""
    path = header[4:].rstrip("\t")
    if path.startswith('"'):
        path = _unquote(path[1:-1])
    return path[2:] if path.startswith("b/") else None


ESCAPES = {"a": 7, "b": 8, "t": 9, "n": 10, "v": 11, "f": 12, "r": 13, '"': 34, "\\": 92}


def _unquote(text: str) -> str:
    """A path git quoted: C escapes, and octal bytes for anything outside ASCII."""
    out, i = bytearray(), 0
    while i < len(text):
        if text[i] == "\\" and i + 1 < len(text):
            if text[i + 1] in ESCAPES:
                out.append(ESCAPES[text[i + 1]])
                i += 2
                continue
            out.append(int(text[i + 1 : i + 4], 8))
            i += 4
            continue
        out += text[i].encode()
        i += 1
    return out.decode("utf-8", "replace")


def added_lines(app: App, base: str) -> dict[str, list[tuple[int, str]]]:
    """Per file the change adds or edits, its added lines as (line number, text), uncommitted
    and untracked files included. Renamed lines are not added."""
    result = _git(app, "diff", "-U0", "-M", *DIFF, base, "--", ".")
    if result.returncode:
        raise ToolError(f"`git diff` failed: {result.stderr.strip()[:500]}")
    lines: dict[str, list[tuple[int, str]]] = {}
    path, number, header = None, 0, False
    for line in result.stdout.split("\n"):
        if line.startswith("diff --git "):
            path, header = None, True
        elif header and line.startswith("+++ "):
            path = _diff_path(line)
        elif match := HUNK.match(line):
            number, header = int(match.group(1)), False
        elif path and not header and line.startswith("+"):
            lines.setdefault(path, []).append((number, line[1:]))
            number += 1
    for path in untracked(app):
        try:
            text = (app.dir / path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue  # binary or unreadable: no lines to read
        lines[path] = list(enumerate(text.removesuffix("\n").split("\n"), 1)) if text else []
    return lines


def check_attr(app: App, attribute: str, paths: list[str]) -> dict[str, str]:
    """Each path's value of a `.gitattributes` attribute (`set`, `unset`, `unspecified`, …)."""
    result = subprocess.run(
        ["git", "check-attr", "-z", "--stdin", attribute],
        cwd=app.dir,
        input="\0".join(paths) + "\0",
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    fields = result.stdout.split("\0")
    return {fields[i]: fields[i + 2] for i in range(0, len(fields) - 2, 3)}


def pull_request() -> dict | None:
    """The pull request a GitHub Actions run checks (its title and body), or None."""
    path = os.environ.get("GITHUB_EVENT_PATH")
    if not path or not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle).get("pull_request")
    except (OSError, ValueError, AttributeError) as error:
        raise ToolError(f"cannot read the GitHub event at {path}: {error}") from error


def conflicted(app: App) -> list[str]:
    """The files a merge or rebase left conflicted, relative to the repository root."""
    result = _git(app, "-C", str(app.repo_root), "diff", "--name-only", "-z", "--diff-filter=U")
    if result.returncode:
        raise ToolError(f"`git diff` failed: {result.stderr.strip()[:500]}")
    return sorted(set(split_paths(result.stdout)))


def stage(app: App, number: int, path: str) -> str:
    """A conflicted file's text on one side (1 the base, 2 ours, 3 theirs), or "" when that side
    has no such file."""
    result = _git(app, "-C", str(app.repo_root), "show", f":{number}:{path}")
    return result.stdout if result.returncode == 0 else ""


def resolved(app: App, path: str) -> None:
    """Stages the file as it now is, written or deleted, which marks its conflict resolved."""
    result = _git(app, "-C", str(app.repo_root), "add", "-A", "--", path)
    if result.returncode:
        raise ToolError(f"`git add` failed: {result.stderr.strip()[:500]}")


def texts(app: App) -> list[tuple[str, str | None, str, str]]:
    """Every file the change adds, edits, renames or deletes: its path on the base, its path now
    (None when it is deleted), and its text on each side."""
    base = merge_base(app)
    found = []
    for old, new in [*modified(app, base), *((path, path) for path in added(app, base))]:
        if new and not (app.dir / new).is_file():
            continue  # not a file of the repository's: a submodule, or one deleted since
        after = (app.dir / new).read_text(encoding="utf-8", errors="replace") if new else ""
        found.append((old, new, show(app, base, old), after))
    return found


def show(app: App, base: str, path: str) -> str:
    """The file's text on the base (`path` relative to the app), or "" when it did not exist
    there."""
    result = _git(app, "show", f"{base}:./{path}")
    return result.stdout if result.returncode == 0 else ""
