"""`sloproof init [dir]`: a first `.sloproof/config.toml` for an app, written from what
its files show, so a repository of any shape gets going in one command. It names the app's stacks
and the settings that differ from each stack's defaults; every other key keeps its default
(`references/config.md`) and can be added, or given for one run with `--set`, at any time."""

from __future__ import annotations

from pathlib import Path

from .context import CONFIG_DIR, SKIP_DIRS, STACKS, detect

SOURCE = {"react": "src", "vue": "src", "nextjs": "src", "node": "src", "flutter": "lib"}
"""Where each stack keeps its source by default."""


def suggest(app: Path, stacks: list[str]) -> list[str]:
    """The config lines for an app with these stacks, from what is on disk."""
    lines = [f"stack = {_toml(stacks[0] if len(stacks) == 1 else stacks)}"]
    for stack in stacks:
        section = []
        if stack == "odoo":
            addons = _addons_dirs(app)
            if addons and addons != ["."]:
                section.append(f"addons = {_toml(addons)}")
        default = SOURCE.get(stack)
        if stack == "vue" and "laravel" in stacks and (app / "resources" / "js").is_dir():
            section.append('src = "resources/js"')
        elif default and not (app / default).is_dir():
            found = _web_source(app) if stack != "flutter" else None
            if found:
                section.append(f"src = {_toml(found)}")
        if section:
            lines += ["", f"[{stack}]", *section]
            source = next((line for line in section if line.startswith("src = ")), None)
            if source and len(stacks) > 1:
                lines += ["", f"[{stack}.layout]", f"roots = [{source.removeprefix('src = ')}]"]
            elif source:
                lines += ["", "[layout]", f"roots = [{source.removeprefix('src = ')}]"]
    return lines


def run(app: Path, named: list[str]) -> int:
    path = app / CONFIG_DIR / "config.toml"
    if path.exists():
        print(f"{path} exists: edit it, or give a setting for one run with `--set`")
        return 1
    stacks = named or detect(app)
    unknown = [s for s in stacks if s not in STACKS]
    if not stacks or unknown:
        print(
            f"sloproof: {'no stack ' + ', '.join(unknown) if unknown else 'no stack shows'}"
            f" in {app}; name it: `init {app} --stack <one of {', '.join(STACKS)}>`"
        )
        return 2
    lines = suggest(app, stacks)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {path}:\n")
    print("\n".join(f"  {line}" for line in lines))
    print("\nEvery other key keeps its default; the keys are in the skill's references/config.md.")
    print("Next: `sloproof check` on it, and `sloproof sync` at the repository root.")
    return 0


def _addons_dirs(app: Path) -> list[str]:
    found = set()
    for manifest in app.rglob("__manifest__.py"):
        parts = manifest.relative_to(app).parts
        if any(p in SKIP_DIRS or p.startswith(".") for p in parts):
            continue
        found.add(Path(*parts[:-2]).as_posix() if len(parts) > 2 else ".")
    return sorted(found)


def _web_source(app: Path) -> str | None:
    """Where a web app keeps its code when it has no `src/`: Next.js's `app/` at the root."""
    return "." if (app / "app").is_dir() or (app / "pages").is_dir() else None


def _toml(value) -> str:
    if isinstance(value, list):
        return "[" + ", ".join(_toml(v) for v in value) + "]"
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'
