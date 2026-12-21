"""`docs`: every tracked doc lives in one of a fact's homes.

A fact lives in the code, the infrastructure and config files, an `AGENTS.md` or a `README.md`;
docs beside those (plans, guides, lessons learned, hand-written references) restate the code and
drift from it, and every agent that touches them grows them. Each other doc file is a
`stray-doc`, unless the root config keeps it because another party reads it:

    [docs]
    keep = ["docs/erp-handbook.md"]   # the ERP team works from it

Instruction files and templates are not docs: `AGENTS.md`, `CLAUDE.md`, `README.md`, `LICENSE`,
`SECURITY.md`, anything under `.github/`, a `skills/` directory at the root, and the skills,
subagents, commands and path-scoped rules an agent loads (`.claude/` or `.agents/` `skills/`,
`agents/`, `commands/`, `rules/`). Anything else under `.claude/` or `.agents/` is a doc like any
other.

A skill is exempt because an agent loads it, so one the repository wrote must be loadable: its
`SKILL.md` opens with the `name` and `description` the Agent Skills specification requires, or it
is a `skill-invalid`.
"""

from __future__ import annotations

import json
import re
from fnmatch import fnmatchcase
from pathlib import PurePosixPath

from .. import changes
from ..agents import own
from ..context import App, installed_skills
from ..diagnostics import Diagnostic
from ..globs import matches
from .tools import _tracked

DOCS = ("*.md", "*.mdx", "*.rst", "*.adoc")
HOMES = {"AGENTS.md", "CLAUDE.md", "README.md", "LICENSE.md", "SECURITY.md"}
AGENT_DIRS = {".claude", ".agents"}
LOADED = {"skills", "agents", "commands", "rules"}
"""What an agent loads from its directory: instructions, not docs."""


SKILL_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
NAME_MAX, DESCRIPTION_MAX = 64, 1024
"""The Agent Skills specification's limits (agentskills.io/specification)."""


def check(app: App) -> list[Diagnostic]:
    keep = app.section("docs").get("keep", [])
    return _skills(app) + [
        Diagnostic(
            path,
            "stray-doc",
            "a doc outside a fact's homes: move what is still true and not said by the code to "
            "its one home (the code, an AGENTS.md, a README.md), then delete this file; or list "
            "it under [docs] keep with the reason another party reads it",
        )
        for path in sorted(_tracked(app, *DOCS))
        if not _allowed(path, keep)
    ]


def _allowed(path: str, keep: list[str]) -> bool:
    parts = PurePosixPath(path).parts
    loaded = any(part in AGENT_DIRS and parts[i + 1] in LOADED for i, part in enumerate(parts[:-2]))
    return (
        parts[-1] in HOMES
        or ".github" in parts[:-1]
        or parts[0] == "skills"
        or loaded
        or any(matches(path, k) for k in keep)
    )


def _skills(app: App) -> list[Diagnostic]:
    vendored = _vendored(app)
    found = []
    for path in sorted(_tracked(app, "SKILL.md", "*/SKILL.md")):
        parts = PurePosixPath(path).parts
        if len(parts) < 3 or parts[-3] != "skills" or any(path.startswith(v) for v in vendored):
            continue
        try:
            text = (app.dir / path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        problem = _unloadable(_frontmatter(text), parts[-2])
        if problem:
            found.append(Diagnostic(path, "skill-invalid", problem))
    return found


def _unloadable(fields: dict[str, str], folder: str) -> str | None:
    name, description = fields.get("name", ""), fields.get("description", "")
    if name != folder or len(name) > NAME_MAX or not SKILL_NAME.fullmatch(name):
        return (
            f"an agent finds a skill by its `name`, which must be its folder's (`{folder}`): "
            f"lowercase letters, digits and single hyphens, at most {NAME_MAX} characters"
        )
    if not description:
        return (
            "no `description`, so no agent knows when to load it: say what it covers and when "
            "to use it"
        )
    if len(description) > DESCRIPTION_MAX:
        return (
            f"a {len(description)}-character `description`; agents read at most "
            f"{DESCRIPTION_MAX}: say what it covers and when to use it in fewer"
        )
    return None


def _frontmatter(text: str) -> dict[str, str]:
    """The top-level scalars of a Markdown file's YAML front matter, a folded or block value
    joined into one line."""
    match = re.match(r"---\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)", text, re.DOTALL)
    fields: dict[str, str] = {}
    key = None
    for line in match[1].splitlines() if match else []:
        top = re.match(r"([\w-]+):[ \t]*(.*)$", line)
        if top:
            key, value = top[1], top[2].strip()
            fields[key] = "" if re.fullmatch(r"[>|][+-]?", value) else value.strip("'\"")
        elif key and line.strip():
            fields[key] = f"{fields[key]} {line.strip()}".strip()
    return fields


def growth(app: App) -> list[Diagnostic]:
    """`doc-grew`: a doc the change edits ends longer than it was on the change's base.

    Less is better while a doc still says what its reader needs, but a word count cannot tell
    padding from content, and failing on it pushes a writer to compress the text instead. So the
    finding is a notice (`NOTICES`): the reviewer sees how much each doc grew and judges whether
    the words earn their place. Only the words a repository wrote count (not the sections `sync`
    writes), and a new doc is judged by `docs` and its reviewer instead. A skill installed from
    elsewhere is not the repository's writing.
    """
    base = changes.merge_base(app)
    vendored = _vendored(app)
    found = []
    for before, now in changes.modified(app, base):
        if now is None or not _is_doc(now) or any(now.startswith(v) for v in vendored):
            continue
        try:
            text = (app.dir / now).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        was, words = _words(changes.show(app, base, before)), _words(text)
        if words > was:
            message = (
                f"grew from {was} to {words} words: keep what the change needs, written "
                "plainly, and cut what the code or another file already says"
            )
            found.append(Diagnostic(now, "doc-grew", message))
    return found


def _is_doc(path: str) -> bool:
    return any(fnmatchcase(PurePosixPath(path).name, pattern) for pattern in DOCS)


def _words(text: str) -> int:
    return len(re.findall(r"\w+", own(text)))


def _vendored(app: App) -> list[str]:
    """The directories of skills installed from elsewhere: the sloproof skills, and those `skills-lock.json`
    pins, wherever an agent loads them from."""
    found = [f"{skill}/" for skill in installed_skills(app.dir)]
    try:
        lock = json.loads((app.dir / "skills-lock.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return found
    for name in lock.get("skills", {}):
        found += [f"{home}/skills/{name}/" for home in sorted(AGENT_DIRS)]
    return found
