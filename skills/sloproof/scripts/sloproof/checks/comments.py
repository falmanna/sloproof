"""`comments`: comments a change adds that only make sense beside the change.

A comment is read by someone who sees the file but not the edit that wrote it. Against the
change's base, in the lines it adds, it reports:

- `edit-narration`: a comment about the edit rather than the code ("Updated to use the new
  client", "Now returns null", "Fixed: …", "as requested");
- `placeholder-comment`: a stand-in for code that is not there ("... rest of the code",
  "existing code unchanged");
- `commented-out-code`: a line of code left in a comment, in the `//` languages (ruff reports it
  in Python).

Only added lines are read, so existing comments are never findings (`CHANGES` in
`checks/__init__.py`).
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath

from .. import changes
from ..context import SKIP_DIRS, App
from ..diagnostics import Diagnostic
from . import layout

SLASH = {
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".mts",
    ".cts",
    ".vue",
    ".php",
    ".dart",
    ".scss",
}
HASH = {".py", ".sh", ".bash", ".yml", ".yaml", ".toml"}
MARKUP = {".vue", ".html", ".php", ".svelte"}

FULL_LINE = re.compile(r"^\s*(//+|/\*+|\*(?!/)|#+|<!--|\{\{--)\s?(.*?)\s*(?:\*/|-->|--\}\})?\s*$")
TRAILING_SLASH = re.compile(r"[;,){}\]]\s+//\s?(.*)$")
TRAILING_HASH = re.compile(r"\S\s{2,}#\s(.*)$")

EDIT_VERB = r"(?:added|removed|changed|updated|fixed|moved|renamed|refactored|replaced|reverted|rewrote|rewritten|switched|migrated)"
OPENING = re.compile(
    rf"^{EDIT_VERB}\s+(?:this|it|here|to\s+(?:use|call|read|return|handle|support|avoid))\b"
    rf"|^(?:i|we|i've|we've)\s+(?:have\s+)?{EDIT_VERB}\b"
    r"|^now\s+(?:uses?|returns?|handles?|supports?|calls?|correctly|properly)\b"
    r"|^(?:new|changed|updated|added|removed|refactored)\s*:",
    re.IGNORECASE,
)
"""How a comment about the edit opens: read only on a comment's first line."""
ANYWHERE = re.compile(
    r"\b(?:as requested|per (?:the |your )?(?:review|feedback)|per your request|was changed to"
    r"|has been (?:moved|replaced|refactored|rewritten|renamed)"
    r"|instead of the old|the (?:old|new) (?:code|implementation|approach|logic))\b",
    re.IGNORECASE,
)
PLACEHOLDER = re.compile(
    r"(?:\.\.\.\s*)?(?:(?:the )?rest of (?:the )?(?:code|file|implementation|class|function|method)"
    r"|(?:the )?existing code|(?:other|remaining) (?:code|methods|fields|properties))"
    r"(?:\s+(?:here|unchanged|as before|remains? (?:the same|unchanged)|goes here))?\s*(?:\.\.\.|…)?",
    re.IGNORECASE,
)
"""A comment that is nothing but a stand-in for code: matched against the whole comment."""
CODE = re.compile(
    r"^[})\]]+[;,)]*$|^(?:if|for|foreach|while|switch|catch)\s*\(.*\)\s*\{?$"
    r"|^(?:const|let|var|final)\s+(?:\w+|\{[^}]*\}|\[[^\]]*\])\s*=\s*(?:\S+;?|.*[(\[{'\"`;].*)$"
    r"|^\$\w+(?:->\w+)*\s*=[^=>]|^\$\w+(?:->\w+)+\(|^(?:return|await|throw)\b[^;]*;$"
    r"|^import\s+['\"]|^(?:import|export)\b.*(?:\bfrom\s+['\"]|;$)|^\w+(?:\.\w+)+\(.*\);?$"
)
WORD = re.compile(r"^[A-Za-z][a-z]*[,.:]?$")


def check(app: App) -> list[Diagnostic]:
    found = []
    for path, lines in changes.added_lines(app, changes.merge_base(app)).items():
        suffix = PurePosixPath(path).suffix
        if not (suffix in SLASH or suffix in HASH or suffix in MARKUP) or _skipped(app, path):
            continue
        previous = None
        for number, text in lines:
            follows = previous is not None and previous[0] == number - 1 and previous[1]
            for rule, message in classify(text, suffix, follows):
                found.append(Diagnostic(path, rule, message, number))
            previous = (number, _comment(text, suffix)[0] is not None)
    return found


def classify(line: str, suffix: str, follows: bool = False) -> list[tuple[str, str]]:
    """The findings for one added line of a file with this suffix; `follows` when the line above
    is a comment too, so this one continues it."""
    comment, slashed = _comment(line, suffix)
    if not comment:
        return []
    if (not follows and OPENING.search(comment)) or ANYWHERE.search(comment):
        return [
            (
                "edit-narration",
                "the comment describes the edit, not the code: say what the code does or why, or "
                "delete it (the commit and the pull request say what changed)",
            )
        ]
    if PLACEHOLDER.fullmatch(comment) or (slashed and comment in ("...", "…")):
        return [("placeholder-comment", "a placeholder for code that is not here: write it")]
    if slashed and _looks_like_code(comment):
        return [("commented-out-code", "code left in a comment: delete it (git keeps it)")]
    return []


def _looks_like_code(text: str) -> bool:
    if "`" in text:
        return False  # prose quoting code
    if CODE.search(text):
        return True
    tokens = text.split()
    return text.endswith((";", "{")) and sum(map(bool, map(WORD.match, tokens))) < len(tokens) / 2


def _comment(line: str, suffix: str) -> tuple[str | None, bool]:
    """The comment's text, and whether it is a `//` comment (not a `///` doc comment) filling
    the line, where code gets commented out."""
    stripped = line.strip()
    if stripped.startswith("#") and suffix not in HASH:
        return None, False  # a CSS id, a C preprocessor line, a Markdown heading
    if stripped.startswith(("//", "/*", "*")) and suffix not in SLASH:
        return None, False
    if stripped.startswith(("<!--", "{{--")) and suffix not in MARKUP:
        return None, False
    if match := FULL_LINE.match(line):
        marker = match.group(1)
        return match.group(2).strip(), marker.startswith(
            "//"
        ) and marker != "///" and suffix in SLASH
    trailing = TRAILING_SLASH if suffix in SLASH else TRAILING_HASH if suffix in HASH else None
    if (
        trailing
        and (match := trailing.search(line))
        and _outside_strings(line[: match.start() + 1])
    ):
        return match.group(1).strip(), False
    return None, False


def _outside_strings(code: str) -> bool:
    """Whether the end of this code is outside any string literal."""
    return all(code.count(quote) % 2 == 0 for quote in ("'", '"', "`"))


def _skipped(app: App, path: str) -> bool:
    parts = PurePosixPath(path).parts
    if any(part in SKIP_DIRS for part in parts):
        return True
    return any(
        layout.matches(path, pattern) for pattern in app.section("comments").get("exclude", [])
    )
