"""`handover`: what a change asks of the person who reviews it.

Reviewing costs as much as it ever did, however cheaply the change was made, so a change is
handed over in a shape a person can read in one sitting. Against the change's base, it reports:

- `pr-title`, `pr-description`: in a pull request's workflow run, a title that is no Conventional
  Commits header naming the change, and a description with no words of its own (or fewer than
  `[handover] description-words`) once a template's headings, comments and checklists are left
  out;
- `pr-description-code`, `pr-description-long`: a description holding a fenced code block, and,
  only where the repository sets `[handover] max-description-words`, one longer than that. A
  description tells a reviewer what changes and why; the code is in the diff;
- `commit-message`: where the repository merges commits as they are (`[handover] merge` is
  `"merge"` or `"rebase"`), the same for each commit. Under `"squash"`, the default, only the
  title lands on the base, so only the title is read;
- `change-too-large`: only where the repository sets `[handover] max-lines`, more lines added
  than that. Lockfiles, baselines, generated code (and files `.gitattributes` marks
  `linguist-generated`), the sections `sync` writes and an installed copy of this skill are left
  out. The standard sets no limit of its own: the right size is the team's to agree.

What the user accepts holds only in the change that commits it (`CHANGES` in `__init__.py`).
"""

from __future__ import annotations

import re

from .. import changes
from ..agents import BLOCK
from ..context import App, installed_skills
from ..diagnostics import Diagnostic
from . import layout

TYPES = [
    "feat",
    "fix",
    "refactor",
    "perf",
    "docs",
    "test",
    "build",
    "ci",
    "chore",
    "style",
    "revert",
]
MAX_SUBJECT = 100
"""commitlint's conventional default (`header-max-length`)."""
DESCRIPTION_WORDS = 1
"""A description is not empty: a template left as it came says nothing."""
GENERATED = [
    "**/package-lock.json",
    "**/pnpm-lock.yaml",
    "**/yarn.lock",
    "**/composer.lock",
    "**/pubspec.lock",
    "**/poetry.lock",
    "**/uv.lock",
    "**/Cargo.lock",
    "**/Gemfile.lock",
    "**/go.sum",
    "**/.sloproof/*.baseline.json",
    ".github/workflows/sloproof*.yml",
    "**/*.gen.*",
    "**/*.g.dart",
    "**/*.freezed.dart",
    "**/__snapshots__/**",
]
"""Lines nobody reviews line by line: lockfiles, baselines and generated code."""
VAGUE = {
    "update",
    "updates",
    "updated",
    "change",
    "changes",
    "changed",
    "fix",
    "fixes",
    "fixed",
    "wip",
    "misc",
    "stuff",
    "cleanup",
    "clean up",
    "refactor",
    "improvements",
    "improve",
    "tweak",
    "tweaks",
    "minor",
    "minor changes",
    "minor fixes",
    "more",
    "again",
    "temp",
    "tmp",
    "test",
    "tests",
    "try",
    "work",
    "progress",
    "review",
    "address review",
    "address comments",
    "review comments",
    "review feedback",
    "pr feedback",
    "feedback",
    "code review",
    "done",
}
"""Subjects that tell a reader nothing the type did not."""


def check(app: App) -> list[Diagnostic]:
    section = app.section("handover")
    base = changes.merge_base(app)
    found = _size(app, base, section) if "max-lines" in section else []
    if section.get("merge", "squash") != "squash":
        for commit in changes.commits(app, base):
            problem = header_problem(commit.subject, section)
            if problem:
                message = f"{commit.sha[:10]} {commit.subject!r}: {problem}"
                found.append(Diagnostic("", "commit-message", message))
    pull = changes.pull_request()
    if pull:
        problem = header_problem(pull.get("title") or "", section)
        if problem:
            found.append(Diagnostic("", "pr-title", f"{pull.get('title')!r}: {problem}"))
        found += _description(pull.get("body") or "", section)
    return found


def _description(body: str, section: dict) -> list[Diagnostic]:
    found = []
    words = description_words(body)
    wanted = section.get("description-words", DESCRIPTION_WORDS)
    if words < wanted:
        message = (
            f"the description has {words} words of its own, under {wanted}: say what "
            "changes and why, the decisions a reviewer might question, and what to test"
        )
        found.append(Diagnostic("", "pr-description", message))
    limit = section.get("max-description-words")
    if limit is not None and words > limit:
        message = (
            f"the description has {words} words of its own, over the repository's limit of "
            f"{limit}: keep what changes and why, the decisions and what to test"
        )
        found.append(Diagnostic("", "pr-description-long", message))
    if has_code_block(body):
        message = (
            "the description holds a code block: say in words what the change does and why; "
            "the code is in the diff"
        )
        found.append(Diagnostic("", "pr-description-code", message))
    return found


def header_problem(header: str, section: dict) -> str | None:
    """Why a commit subject or pull request title is no Conventional Commits header a reader can
    use, or None."""
    types = section.get("types", TYPES)
    if header.startswith(("fixup!", "squash!", "amend!")):
        return (
            "squash it into the commit it fixes before the change merges: "
            "`GIT_SEQUENCE_EDITOR=: git rebase -i --autosquash <base>`"
        )
    if header.startswith(('Revert "', "Merge ")):
        return None  # git's own subjects for a revert and a merge
    match = re.match(rf"^({'|'.join(map(re.escape, types))})(\([^()]+\))?!?: (\S.*)$", header)
    if not match:
        return f"not `type(scope): what changed`, with a type of {', '.join(types)}"
    limit = section.get("max-subject", MAX_SUBJECT)
    if len(header) > limit:
        return f"{len(header)} characters, over {limit}: put the detail in the body"
    if match.group(3).strip().rstrip(".!").lower() in VAGUE:
        return "it says nothing a reader can use: name what changed"
    return None


def description_words(body: str) -> int:
    """Words of the description's own, without a template's comments, headings and checkboxes."""
    kept = [
        line
        for line in _uncommented(body).splitlines()
        if not re.match(r"^\s*(#|[-*] \[[ xX]\]|---|🤖|https://claude\.ai/)", line)
    ]
    return len(re.findall(r"\w+", "\n".join(kept)))


def has_code_block(body: str) -> bool:
    """Whether a description holds a fenced code block outside a template's comments."""
    return re.search(r"^ {0,3}(```|~~~)", _uncommented(body), flags=re.M) is not None


def _uncommented(body: str) -> str:
    return re.sub(r"<!--.*?-->", "", body, flags=re.S)


def _counted(app: App, base: str, section: dict) -> dict[str, int]:
    """Lines added per file, less what nobody reviews line by line."""
    skipped = [*GENERATED, *section.get("exclude", [])]
    skipped += [f"{skill}/**" for skill in installed_skills(app.repo_root)]
    lines = {
        path: found
        for path, found in changes.added_lines(app, base).items()
        if not any(layout.matches(path, pattern) for pattern in skipped)
    }
    generated = _linguist_generated(app, list(lines))
    counted = {}
    for path, found in lines.items():
        if path in generated:
            continue
        if path.endswith("AGENTS.md"):
            found = _outside_managed(app, path, found)
        counted[path] = len(found)
    return counted


def _size(app: App, base: str, section: dict) -> list[Diagnostic]:
    limit = section["max-lines"]
    added = _counted(app, base, section)
    total = sum(added.values())
    if total <= limit:
        return []
    largest = ", ".join(
        f"{path} ({n})" for path, n in sorted(added.items(), key=lambda kv: -kv[1])[:3]
    )
    message = (
        f"{total} lines added across {len(added)} files, over the repository's limit of {limit} "
        f"(largest: {largest}): split it into pull requests that each work, or ask the user to "
        "accept it"
    )
    return [Diagnostic("", "change-too-large", message)]


def _linguist_generated(app: App, paths: list[str]) -> set[str]:
    """The paths `.gitattributes` marks as generated, which GitHub folds away in a diff too."""
    if not paths:
        return set()
    result = changes.check_attr(app, "linguist-generated", paths)
    return {path for path, value in result.items() if value in ("set", "true")}


def _outside_managed(app: App, path: str, lines: list[tuple[int, str]]) -> list:
    """An AGENTS.md's added lines outside the shared sections `sync` writes."""
    try:
        text = (app.dir / path).read_text(encoding="utf-8")
    except OSError:
        return lines
    managed = set()
    for match in BLOCK.finditer(text):
        first = text.count("\n", 0, match.start()) + 1
        managed.update(range(first, first + match.group(0).rstrip("\n").count("\n") + 1))
    return [(number, line) for number, line in lines if number not in managed]
