"""What the instruction files say, read as prose: a sentence written twice, and a link that points
nowhere."""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import unquote

from .diagnostics import Diagnostic

LINK = re.compile(r"\]\((?P<target>[^)\s]+)(?:\s+\"[^\"]*\")?\)")


def repeated(written: list[tuple[str, str]], shared: set[str]) -> list[Diagnostic]:
    """Each sentence a repository wrote that it wrote elsewhere too,
    or that restates the shared rules."""
    seen: dict[str, list[tuple[str, int]]] = {}
    for rel, content in written:
        for line, sentence in sentences(content):
            seen.setdefault(sentence, []).append((rel, line))
    diagnostics = []
    for sentence, places in seen.items():
        if sentence in shared:
            for rel, line in places:
                message = (
                    "restates the shared rules, which this repository already carries: delete it"
                )
                diagnostics.append(Diagnostic(rel, "repeated-text", message, line))
        elif len(places) > 1:
            for rel, line in places:
                others = ", ".join(f"{r}:{n}" for r, n in places if (r, n) != (rel, line))
                message = f"also written in {others}: keep it in its one home and link to it there"
                diagnostics.append(Diagnostic(rel, "repeated-text", message, line))
    return diagnostics


def sentences(text: str) -> list[tuple[int, str]]:
    """(line, sentence) for each sentence of a Markdown text's prose, normalized so formatting
    and wrapping do not hide a repeat. Code blocks, headings, imports, labels (`**Features:**`, a
    lone `(check)`) and table headers say nothing of their own and are left out."""
    found = []
    fenced = False
    block: list[tuple[int, str]] = []
    lines = text.splitlines()

    def flush():
        if block:
            found.extend(_split(block))
            block.clear()

    for number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.startswith(("```", "~~~")):
            fenced = not fenced
            flush()
            continue
        following = lines[number].strip() if number < len(lines) else ""
        header = stripped.startswith("|") and re.match(r"^\|?[\s:|-]+\|?$", following)
        imports = re.match(r"^@\S+$", stripped)
        if fenced or not stripped or stripped.startswith("#") or header or imports:
            flush()
            continue
        if stripped.startswith("|"):
            flush()
            found.extend(_split([(number, stripped)], whole=True))
            continue
        stripped = re.sub(r"^(>\s*)+", "", stripped)
        if re.match(r"^([-*+]|\d+[.)])\s", stripped):
            flush()
            stripped = re.sub(r"^([-*+]|\d+[.)])\s+", "", stripped)
        block.append((number, stripped))
    flush()
    return found


def _split(block: list[tuple[int, str]], whole: bool = False) -> list[tuple[int, str]]:
    """The sentences of a paragraph or list item; a table row (`whole`) is one."""
    text, starts = "", []
    for number, line in block:
        starts.append((len(text), number))
        text += line + " "
    found = []
    for match in re.finditer(r"\S.*$" if whole else r"\S.*?(?:[.!?](?=\s|$)|$)", text):
        raw = match.group(0).strip()
        sentence = _normalize(raw)
        label = re.search(r":\**$", raw) or re.fullmatch(r"\(.*\)", sentence)
        if re.search(r"[^\W\d_]", sentence) and not label:
            line = max(n for offset, n in starts if offset <= match.start())
            found.append((line, sentence))
    return found


def _normalize(sentence: str) -> str:
    sentence = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", sentence)
    sentence = re.sub(r"<!--.*?-->|[`*|>]", " ", sentence)
    return " ".join(sentence.lower().split()).rstrip(".!?:;, ")


def broken_links(root: Path, path: Path, content: str) -> list[Diagnostic]:
    diagnostics, fenced = [], False
    for number, line in enumerate(content.splitlines(), start=1):
        if line.strip().startswith(("```", "~~~")):
            fenced = not fenced
        if fenced:
            continue
        for match in LINK.finditer(re.sub(r"`[^`]*`", "", line)):
            target = unquote(match["target"].split("#", 1)[0])
            if not target or re.match(r"^[a-z][a-z0-9+.-]*:", target, re.IGNORECASE):
                continue
            resolved = (
                (root / target.lstrip("/")) if target.startswith("/") else path.parent / target
            )
            if not resolved.exists():
                diagnostics.append(
                    Diagnostic(
                        path.relative_to(root).as_posix(),
                        "broken-link",
                        f"links to `{match['target']}`, which does not exist",
                        number,
                    )
                )
    return diagnostics
