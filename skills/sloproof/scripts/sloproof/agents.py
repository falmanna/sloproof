"""Instruction files: every repository keeps its own `AGENTS.md` files, and this module keeps the
shared parts in them current.

- The root `AGENTS.md` carries the shared rules (`assets/stacks/rules.md`), with `{skill}` read
  as where the skill sits in this repository.
- Each app, a directory whose `.sloproof/config.toml` names its `stack`, has an `AGENTS.md`
  carrying that stack's rules (`assets/stacks/<stack>/rules.md`).

A repository leaves out a shared rule that does not fit it with `[rules] leave-out` in the
config beside the `AGENTS.md` (the root's for the shared rules, the app's for its stack's): a
section's heading or a rule's bold title. The part then names what it leaves out, so a reader
knows it was decided.

Beside each of them, a `CLAUDE.md` holding only `@AGENTS.md` makes Claude Code read it too;
`sync --move-claude-md` moves the instructions a `CLAUDE.md` holds into its `AGENTS.md`.
A shared part sits between markers and is replaced as a whole; everything outside the markers
belongs to the repository. `sloproof sync` inserts or refreshes the parts, and the
`sync` check fails when one is missing or stale, when a relative link points nowhere, when a `CLAUDE.md` holds more than imports, or when a sentence a
repository wrote in one of these files (or a `README.md`) is written again in another, or
restates the shared rules.
"""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

from .context import CONFIG_DIR, SKIP_DIRS, App, read_config, stacks_dir, vendored_skill
from .diagnostics import Diagnostic

INSTRUCTIONS = ("AGENTS.md", "CLAUDE.md", "README.md")
"""The files whose sentences are compared for repeats."""


BLOCK = re.compile(
    r"<!-- sloproof:begin (?P<name>[\w-]+) -->\n.*?<!-- sloproof:end (?P=name) -->\n?",
    re.DOTALL,
)
LINK = re.compile(r"\]\((?P<target>[^)\s]+)(?:\s+\"[^\"]*\")?\)")


@dataclass(frozen=True)
class Part:
    name: str
    text: str
    unknown: tuple[str, ...] = ()
    """Names under `[rules] leave-out` that match no section or rule of it."""
    asked: tuple[str, ...] = ()
    """The names it was given to leave out."""

    def render(self) -> str:
        return (
            f"<!-- sloproof:begin {self.name} -->\n{self.text.rstrip()}\n"
            f"<!-- sloproof:end {self.name} -->\n"
        )


SKILL_HOME = "https://github.com/falmanna/sloproof/blob/main/skills/sloproof"
"""Where to read the skill in a repository that runs it from elsewhere and holds no copy."""
CLAUDE_MD = "@AGENTS.md\n"


def shared_part(root: Path) -> Part:
    text = (stacks_dir() / "rules.md").read_text(encoding="utf-8", errors="replace")
    skill = vendored_skill(root) or SKILL_HOME
    text = text.replace("{skills}", skill.rsplit("/", 1)[0]).replace("{skill}", skill)
    return _part("rules", text, read_config(root).get("rules", {}).get("leave-out", []))


def stack_part(stack: str, config: dict | None = None) -> Part | None:
    path = stacks_dir() / stack / "rules.md"
    if not path.exists():
        return None
    config = config or {}
    names = [
        *config.get("rules", {}).get("leave-out", []),
        *config.get(stack, {}).get("rules", {}).get("leave-out", []),
    ]
    return _part(f"{stack}-rules", path.read_text(encoding="utf-8", errors="replace"), names)


def _part(name: str, text: str, leave_out: list[str]) -> Part:
    kept, left, unknown = without(text, leave_out)
    if left:
        kept = kept.rstrip() + (
            "\n\nLeft out in this repository (`[rules] leave-out`): " + "; ".join(left) + ".\n"
        )
    return Part(name, kept, tuple(unknown), tuple(leave_out))


def _title(text: str) -> str:
    return " ".join(text.lower().split()).strip(" .,:")


def without(text: str, names: list[str]) -> tuple[str, list[str], list[str]]:
    """The rules text less each section (by its heading) and rule (a list item, by its leading
    bold title) that `names` names; the titles left out; the names that match nothing."""
    wanted = {_title(n): n for n in names}
    kept, left = [], []
    dropping: tuple[str, int] | None = None  # ("section", level) or ("rule", 0)
    for line in text.splitlines():
        heading = re.match(r"^(#{2,6})\s+(.*)$", line)
        item = re.match(r"^[-*]\s+\*\*(.+?)\*\*", line)
        if (
            dropping
            and dropping[0] == "section"
            and not (heading and len(heading[1]) <= dropping[1])
        ):
            continue
        if dropping and dropping[0] == "rule" and line.startswith((" ", "\t")) and line.strip():
            continue
        dropping = None
        if heading and _title(heading[2]) in wanted:
            dropping = ("section", len(heading[1]))
            left.append(heading[2].strip())
            wanted.pop(_title(heading[2]))
            continue
        if item and _title(item[1]) in wanted:
            dropping = ("rule", 0)
            left.append(item[1].strip(" .,:"))
            wanted.pop(_title(item[1]))
            continue
        kept.append(line)
    return "\n".join(kept) + "\n", left, list(wanted.values())


def _walk(root: Path):
    for current, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        yield Path(current), names


def app_configs(root: Path) -> dict[str, dict]:
    """App directory (relative, `.` for the root) -> its `.sloproof/config.toml`, for each that
    names a stack."""
    found = {}
    for current, _ in _walk(root):
        path = current / CONFIG_DIR / "config.toml"
        if path.exists():
            with path.open("rb") as handle:
                config = tomllib.load(handle)
            if config.get("stack"):
                found[current.relative_to(root).as_posix()] = config
    return found


def apps(root: Path) -> dict[str, list[str]]:
    """App directory -> its stacks (`stack` names one or a list)."""
    return {
        app: [config["stack"]] if isinstance(config["stack"], str) else list(config["stack"])
        for app, config in app_configs(root).items()
    }


def expected(root: Path) -> dict[str, list[Part]]:
    """`AGENTS.md` path (relative) -> the shared parts it must carry."""
    wanted: dict[str, list[Part]] = {"AGENTS.md": [shared_part(root)]}
    configs = app_configs(root)
    for app_dir, app_stacks in apps(root).items():
        path = "AGENTS.md" if app_dir == "." else f"{app_dir}/AGENTS.md"
        for stack in app_stacks:
            part = stack_part(stack, configs.get(app_dir))
            if part:
                wanted.setdefault(path, []).append(part)
    return wanted


def unknown(parts: list[Part]) -> list[str]:
    """The names left out of one file's parts that none of the parts given them has: the root
    config's `[rules]` reaches both the shared part and the root app's stack parts."""
    asked = dict.fromkeys(name for part in parts for name in part.asked)
    return [name for name in asked if all(name in p.unknown for p in parts if name in p.asked)]


def apply(content: str, parts: list[Part]) -> str:
    """`content` with each part replaced in place, or appended when it is not there yet."""
    for part in parts:
        pattern = re.compile(
            rf"<!-- sloproof:begin {re.escape(part.name)} -->\n.*?"
            rf"<!-- sloproof:end {re.escape(part.name)} -->\n?",
            re.DOTALL,
        )
        if pattern.search(content):
            content = pattern.sub(lambda _, p=part: p.render(), content, count=1)
        else:
            content = content.rstrip("\n") + ("\n\n" if content.strip() else "") + part.render()
    return content


def write(root: Path) -> list[str]:
    """Insert or refresh every shared part; the files it changed or created."""
    changed = []
    for rel, parts in expected(root).items():
        path = root / rel
        before = path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""
        if not before:
            title = root.name if rel == "AGENTS.md" else Path(rel).parent.name
            before = f"# {title}\n"
        after = apply(before, parts)
        if after != (path.read_text(encoding="utf-8", errors="replace") if path.exists() else None):
            path.write_text(after, encoding="utf-8", newline="\n")
            changed.append(rel)
        claude = path.with_name("CLAUDE.md")
        if not claude.exists():
            claude.write_text(CLAUDE_MD, encoding="utf-8", newline="\n")
            changed.append(claude.relative_to(root).as_posix())
    return changed


def move_claude_md(root: Path) -> list[str]:
    """Move each `CLAUDE.md`'s instructions into the `AGENTS.md` beside it, ahead of the shared
    parts, leaving the `CLAUDE.md` its imports with `@AGENTS.md` first; the files it changed."""
    changed = []
    for current, names in _walk(root):
        claude, agents_md = current / "CLAUDE.md", current / "AGENTS.md"
        if "CLAUDE.md" not in names or claude.is_symlink() or agents_md.is_symlink():
            continue
        if agents_md.exists() and agents_md.samefile(claude):
            continue
        lines = claude.read_text(encoding="utf-8", errors="replace").splitlines()
        flags = _imports(lines)
        own = "\n".join(
            line for line, imported in zip(lines, flags, strict=True) if not imported
        ).strip("\n")
        if not own.strip():
            continue
        imports = [
            line
            for line, imported in zip(lines, flags, strict=True)
            if imported and line != "@AGENTS.md"
        ]
        before = (
            agents_md.read_text(encoding="utf-8", errors="replace") if agents_md.exists() else ""
        )
        agents_md.write_text(_own_text_added(before, own), encoding="utf-8", newline="\n")
        claude.write_text(
            "\n".join(["@AGENTS.md", *imports]) + "\n", encoding="utf-8", newline="\n"
        )
        changed += [path.relative_to(root).as_posix() for path in (agents_md, claude)]
    return changed


def _imports(lines: list[str]) -> list[bool]:
    """Whether each line of a `CLAUDE.md` imports a file: an `@path` line outside code fences."""
    flags, fenced = [], False
    for line in lines:
        if line.strip().startswith(("```", "~~~")):
            fenced = not fenced
        flags.append(not fenced and line.startswith("@"))
    return flags


def _own_text_added(content: str, text: str) -> str:
    """`content` with `text` added to the repository's own part: after it, before the shared parts."""
    first = BLOCK.search(content)
    head, tail = (content[: first.start()], content[first.start() :]) if first else (content, "")
    head = head.rstrip("\n")
    return (head + "\n\n" if head else "") + text + "\n" + ("\n" + tail if tail else "")


def check(app: App) -> list[Diagnostic]:
    root = app.dir
    diagnostics = []
    for rel, parts in expected(root).items():
        path = root / rel
        if not path.exists():
            diagnostics.append(Diagnostic(rel, "missing", "no AGENTS.md: run `sloproof sync`"))
            continue
        if not path.with_name("CLAUDE.md").exists():
            claude = path.with_name("CLAUDE.md").relative_to(root).as_posix()
            message = (
                "no CLAUDE.md importing it, so Claude Code does not read it: run `sloproof sync`"
            )
            diagnostics.append(Diagnostic(claude, "missing", message))
        content = path.read_text(encoding="utf-8", errors="replace")
        for name in unknown(parts):
            message = (
                f"`[rules] leave-out` names `{name}`, which is no section heading or rule "
                f"title of the shared sections here: correct it or remove it"
            )
            diagnostics.append(Diagnostic(rel, "unknown-rule", message))
        for part in parts:
            if part.render() not in content:
                diagnostics.append(
                    Diagnostic(
                        rel,
                        "stale-part",
                        f"the shared `{part.name}` section is missing or out of date: "
                        "run `sloproof sync`",
                    )
                )

    written = []
    read = set()
    for current, names in _walk(root):
        for name in (name for name in INSTRUCTIONS if name in names):
            path = current / name
            if path.resolve() in read:
                continue  # a link to a file already read, such as CLAUDE.md -> AGENTS.md
            read.add(path.resolve())
            rel = path.relative_to(root).as_posix()
            content = path.read_text(encoding="utf-8", errors="replace")
            written.append((rel, content))
            if name == "README.md":
                continue
            if name == "CLAUDE.md":
                lines = content.splitlines()
                extra = [
                    line
                    for line, imported in zip(lines, _imports(lines), strict=True)
                    if line.strip() and not imported
                ]
                if extra:
                    diagnostics.append(
                        Diagnostic(
                            rel,
                            "claude-md-content",
                            "CLAUDE.md holds instructions: move them to AGENTS.md and keep only `@AGENTS.md`",
                        )
                    )
            diagnostics.extend(_broken_links(root, path, content))
    diagnostics.extend(repeated(written, _shared_sentences()))
    return diagnostics


def repeated(written: list[tuple[str, str]], shared: set[str]) -> list[Diagnostic]:
    """Each sentence a repository wrote (outside the shared parts) that it wrote elsewhere too,
    or that restates the shared rules."""
    seen: dict[str, list[tuple[str, int]]] = {}
    for rel, content in written:
        for line, sentence in sentences(own(content)):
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


def own(content: str) -> str:
    """The text outside the shared parts, with their lines left blank so line numbers hold."""
    return BLOCK.sub(lambda match: "\n" * match.group(0).count("\n"), content)


def _shared_sentences() -> set[str]:
    texts = [(stacks_dir() / "rules.md").read_text(encoding="utf-8", errors="replace")]
    texts += [
        path.read_text(encoding="utf-8", errors="replace")
        for path in sorted(stacks_dir().glob("*/rules.md"))
    ]
    return {sentence for text in texts for _, sentence in sentences(text)}


def _broken_links(root: Path, path: Path, content: str) -> list[Diagnostic]:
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
