"""Checks that run an existing linter and read its machine output.

Each `parse_*` turns one tool's output into diagnostics and has no side effects,
so it is tested on recorded output; each check function runs the tool."""

from __future__ import annotations

import hashlib
import json
import re
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

from .. import changes, init, pages
from ..context import (
    CONFIG_DIR,
    SKIP_DIRS,
    App,
    checked_project,
    json_file,
    read_jsonc,
    run,
    tsconfig,
)
from ..diagnostics import PHPSTAN_CONTEXT, Diagnostic, ToolError, relative
from ..globs import matches
from ..toolchain import (
    LARAVEL_DRIVERS,
    app_tool,
    cache_dir,
    node_tool,
    php_tool,
    python_path,
    python_tool,
)

ANY_EXIT = range(256)
PHPSTAN_LEVEL = 5
"""The lowest level that checks the types of arguments passed in, which *Type safety* needs."""


def _json(text: str, tool: str):
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        raise ToolError(f"{tool} printed no JSON: {text.strip()[:500]}") from error


# Python


def parse_ruff(text: str, root: Path) -> list[Diagnostic]:
    return [
        Diagnostic(
            relative(item["filename"], root),
            item.get("code") or "syntax-error",
            item["message"],
            item["location"]["row"],
            item["location"]["column"],
        )
        for item in _json(text, "ruff")
    ]


def ruff(app: App) -> list[Diagnostic]:
    cmd = [
        *python_tool("ruff"),
        "check",
        ".",
        "--output-format=json",
        "--no-cache",
        "--exit-zero",
        "--config",
        str(app.config_file("ruff.toml")),
    ]
    return parse_ruff(run(cmd, app.dir, {0}).stdout, app.dir)


def parse_ruff_format(text: str, root: Path) -> list[Diagnostic]:
    """One finding per unformatted file, however many places in it would change. A file ruff
    cannot parse is left to `ruff`, which reports it as `invalid-syntax`."""
    files = sorted(
        {
            relative(item["filename"], root)
            for item in _json(text or "[]", "ruff format")
            if item.get("code") == "unformatted"
        }
    )
    return [Diagnostic(path, "unformatted", "not formatted: run `ruff format`") for path in files]


def ruff_format(app: App) -> list[Diagnostic]:
    cmd = [
        *python_tool("ruff"),
        "format",
        ".",
        "--check",
        "--no-cache",
        "--output-format=json",
        "--config",
        str(app.config_file("ruff.toml")),
    ]
    result = run(cmd, app.dir, {0, 1, 2})
    # 2: a file it cannot parse, still listed in the JSON; or, with no JSON, that it did not run.
    if result.returncode == 2 and not result.stdout.strip():
        raise ToolError(f"ruff format failed:\n{result.stderr.strip()[-2000:]}")
    return parse_ruff_format(result.stdout, app.dir)


# PHP


def parse_pint(text: str, root: Path) -> list[Diagnostic]:
    """Pint ignores `--format` when it detects an AI agent and writes its own JSON instead."""
    return [
        Diagnostic(
            relative(item.get("path") or item["name"], root),
            fixer,
            f"not formatted: `{fixer}` (run `pint`)",
        )
        for item in _json(text, "pint").get("files", [])
        for fixer in item.get("fixers") or item.get("appliedFixers") or ["format"]
    ]


def pint(app: App) -> list[Diagnostic]:
    own = app.dir / "pint.json"
    config = app.config_file("pint.json")
    if config.parent != app.dir / CONFIG_DIR and own.exists():
        config = own
    cmd = [*php_tool("pint"), "--test", "--format=json", "-v", "--config", str(config)]
    return parse_pint(run(cmd, app.dir, {0, 1}).stdout, app.dir)


def parse_phpstan(text: str, root: Path) -> list[Diagnostic]:
    """Findings keyed by the file they are in. phpstan checks a trait once in each class that uses
    it, under `T.php (in context of class X)`, and names the class in the message: a finding
    there counts on its line as many times as in the class that has it most."""
    data = _json(text, "phpstan")
    diagnostics: list[Diagnostic] = []
    traits: dict[tuple, list[Diagnostic]] = {}
    for path, file in (data.get("files") or {}).items():
        own, context, _ = path.partition(PHPSTAN_CONTEXT)
        found = [
            Diagnostic(
                relative(own, root),
                message.get("identifier") or "phpstan",
                message["message"],
                message.get("line"),
            )
            for message in file["messages"]
        ]
        if not context:
            diagnostics += found
            continue
        lines: dict[tuple, list[Diagnostic]] = {}
        for diagnostic in found:
            lines.setdefault((diagnostic.path, diagnostic.rule, diagnostic.line), []).append(
                diagnostic
            )
        for key, same in lines.items():
            if len(same) > len(traits.get(key, [])):
                traits[key] = same
    diagnostics += [d for same in traits.values() for d in same]
    diagnostics += [Diagnostic(".", "phpstan-error", error) for error in data.get("errors", [])]
    return diagnostics


def phpstan(app: App) -> list[Diagnostic]:
    """PHPStan with Larastan, from the app's vendor: it boots the app's own Laravel."""
    config = app.dir / CONFIG_DIR / "phpstan.neon"
    if not config.exists():
        if not (app.dir / "vendor" / "larastan" / "larastan").is_dir():
            raise ToolError(
                "Larastan is not installed: `composer require --dev larastan/larastan` in the app"
            )
        config = _phpstan_config(app)
    cmd = [
        *app_tool("phpstan", app),
        "analyse",
        "--error-format=json",
        "--no-progress",
        "--no-interaction",
        "--memory-limit=2G",
        "--configuration",
        str(config),
    ]
    return parse_phpstan(run(cmd, app.dir, {0, 1}, LARAVEL_DRIVERS).stdout, app.dir)


def _phpstan_config(app: App) -> Path:
    section = app.section("laravel")
    paths = [str(app.dir / p) for p in section.get("phpstan-paths", ["app"])]
    tmp = cache_dir() / "phpstan" / hashlib.sha256(str(app.dir).encode()).hexdigest()[:12]
    tmp.mkdir(parents=True, exist_ok=True)
    config = tmp / "phpstan.neon"
    config.write_text(
        "includes:\n"
        f"    - {app.dir / 'vendor/larastan/larastan/extension.neon'}\n"
        "parameters:\n"
        f"    level: {section.get('phpstan-level', PHPSTAN_LEVEL)}\n"
        "    paths:\n"
        + "".join(f"        - {p}\n" for p in paths)
        + f"    tmpDir: {tmp / 'cache'}\n",
        encoding="utf-8",
    )
    return config


# TypeScript


def parse_eslint(text: str, root: Path) -> list[Diagnostic]:
    return [
        Diagnostic(
            relative(item["filePath"], root),
            message.get("ruleId") or "parse-error",
            message["message"],
            message.get("line"),
            message.get("column"),
        )
        for item in _json(text, "eslint")
        for message in item["messages"]
    ]


LINTERS = {
    "eslint": ("eslint", ("eslint.config.*", ".eslintrc*")),
    "oxlint": ("oxlint", (".oxlintrc.json*", "oxlint.config.*")),
    "biome": ("@biomejs/biome", ("biome.json*", ".biome.json*")),
}
"""The linters a TypeScript app may choose, one or several: the package that installs each, and
the configs it reads."""


def _uses(app: App, linter: str) -> bool:
    """Whether the app's `package.json` names the linter or the app holds its config. A Biome whose
    config turns the linter off only formats."""
    package, configs = LINTERS[linter]
    manifest = json_file(app.dir / "package.json")
    named = {**manifest.get("dependencies", {}), **manifest.get("devDependencies", {})}
    if package not in named and not any(any(app.dir.glob(config)) for config in configs):
        return False
    return linter != "biome" or _biome_config(app).get("linter", {}).get("enabled") is not False


def _biome_config(app: App) -> dict:
    """The nearest Biome config, in the app or above it in the repository."""
    root = app.repo_root.resolve()
    for directory in (app.dir.resolve(), *app.dir.resolve().parents):
        for config in LINTERS["biome"][1]:
            for path in sorted(directory.glob(config)):
                return read_jsonc(path)
        if directory == root:
            break
    return {}


def _lint_targets(app: App) -> list[str]:
    section = app.section(app.stack)
    return section.get("lint", [init.source(section, app.stack)])


def eslint(app: App) -> list[Diagnostic]:
    """An app that uses neither Oxlint nor Biome needs ESLint, so that none goes unlinted."""
    if not _uses(app, "eslint") and (_uses(app, "oxlint") or _uses(app, "biome")):
        return []
    cmd = [*app_tool("eslint", app), "--format", "json", *_lint_targets(app)]
    return parse_eslint(run(cmd, app.dir, {0, 1}).stdout, app.dir)


def parse_oxlint(text: str, root: Path) -> list[Diagnostic]:
    diagnostics = []
    for item in _json(text, "oxlint")["diagnostics"]:
        span = (item.get("labels") or [{}])[0].get("span", {})
        diagnostics.append(
            Diagnostic(
                relative(item["filename"], root),
                item.get("code") or "parse-error",
                item["message"],
                span.get("line"),
                span.get("column"),
            )
        )
    return diagnostics


def oxlint(app: App) -> list[Diagnostic]:
    if not _uses(app, "oxlint"):
        return []
    cmd = [*app_tool("oxlint", app), "--format", "json", *_lint_targets(app)]
    return parse_oxlint(run(cmd, app.dir, {0, 1}).stdout, app.dir)


def biome(app: App) -> list[Diagnostic]:
    """Biome's linter alone; its JSON output may change in any release, its SARIF is a standard."""
    if not _uses(app, "biome"):
        return []
    options = ["--reporter=sarif", "--max-diagnostics=none"]
    result = run([*app_tool("biome", app), "lint", *options, *_lint_targets(app)], app.dir, {0, 1})
    found = parse_sarif(result.stdout, app.dir)
    if result.returncode and all(d.rule.startswith("fs/") for d in found):
        raise ToolError(f"biome linted nothing:\n{result.stderr.strip()[-2000:]}")
    return found


TSC_LINE = re.compile(
    r"^(?P<file>.+?)\((?P<line>\d+),(?P<col>\d+)\): (?:error|warning) (?P<code>TS\d+): (?P<msg>.*)$"
)


def parse_tsc(text: str, root: Path) -> list[Diagnostic]:
    diagnostics = []
    for line in text.splitlines():
        match = TSC_LINE.match(line)
        if match:
            diagnostics.append(
                Diagnostic(
                    relative(match["file"], root),
                    match["code"],
                    match["msg"],
                    int(match["line"]),
                    int(match["col"]),
                )
            )
    return diagnostics


def typecheck(app: App) -> list[Diagnostic]:
    default = ["vue-tsc" if app.stack == "vue" else "tsc", "--noEmit", "--pretty", "false"]
    default += ["-p", project] if (project := checked_project(app)) else []
    argv = app.section(app.stack).get("typecheck", default)
    result = run([*app_tool(argv[0], app), *argv[1:]], app.dir, {0, 1, 2})
    diagnostics = parse_tsc(result.stdout, app.dir)
    if result.returncode and not diagnostics:
        raise ToolError(
            f"{argv[0]} failed without a diagnostic:\n{(result.stdout + result.stderr)[-2000:]}"
        )
    return diagnostics


def parse_depcruise(text: str) -> list[Diagnostic]:
    diagnostics = []
    for violation in _json(text, "dependency-cruiser")["summary"]["violations"]:
        rule = violation["rule"]["name"]
        source, target = violation["from"], violation["to"]
        if violation.get("cycle"):
            steps = [s["name"] if isinstance(s, dict) else s for s in violation["cycle"]]
            message = "cycle: " + " -> ".join([source, *steps])
        elif source == target:
            message = "nothing imports it"
        else:
            message = f"imports {target}"
        diagnostics.append(Diagnostic(source, rule, message))
    return diagnostics


def check_layers(layers: list[list[str]]) -> None:
    """A directory inside another layer's would be in both, so `layers` is refused."""
    dirs = [(level, d.rstrip("/")) for level, names in enumerate(layers) for d in names]
    for level, inner in dirs:
        for other, outer in dirs:
            if level != other and any(matches(inner, p) for p in (outer, f"{outer}/*")):
                raise ToolError(
                    f"`layers` puts {inner} in two layers, as it is in or under {outer}:"
                    " give each directory one layer"
                )


def depcruise(app: App) -> list[Diagnostic]:
    own = app.section(app.stack)
    section = {
        **own,
        "tsconfig": tsconfig(app),
        "src": init.source(own, app.stack),
        "features": init.features(own, app.stack),
        "shared": init.shared(own, app.stack),
        # node_modules stays in: the dependency rules read the packages, without following them.
        "skip-dirs": sorted(SKIP_DIRS - {"node_modules"}),
    }
    check_layers(section.get("layers", []))
    env = {
        "SLOPROOF_APP": json.dumps(section),
        "SLOPROOF_STACK": app.stack,
    }
    cmd = [
        *node_tool("depcruise"),
        section["src"],
        "--config",
        str(app.config_file("dependency-cruiser.cjs")),
        "--output-type",
        "json",
    ]
    found = parse_depcruise(run(cmd, app.dir, ANY_EXIT, env).stdout)
    if not any(d.rule == "no-orphans" for d in found):
        return found
    loaded = pages.scripts(app)
    return [d for d in found if d.rule != "no-orphans" or d.path not in loaded]


KNIP_LABELS = {
    "exports": "unused export",
    "types": "unused exported type",
    "nsExports": "unused export",
    "nsTypes": "unused exported type",
    "enumMembers": "unused enum member",
    "namespaceMembers": "unused namespace member",
    "subpaths": "unused subpath export",
    "dependencies": "unused dependency",
    "devDependencies": "unused devDependency",
    "optionalPeerDependencies": "unused peer dependency",
    "unlisted": "dependency not in package.json",
    "binaries": "binary not in package.json",
    "unresolved": "unresolved import",
    "catalog": "unused catalog entry",
    "catalogReferences": "catalog entry not in the workspace",
    "duplicates": "exported twice",
    "cycles": "import cycle",
}


def parse_knip(text: str) -> list[Diagnostic]:
    """knip's JSON reporter: per file, a list per issue type of `{name, namespace, line, col}`,
    or, for `duplicates` and `cycles`, of lists of them."""
    data = _json(text, "knip")
    diagnostics = [Diagnostic(path, "files", "unused file") for path in data.get("files", [])]
    for issue in data.get("issues", []):
        path = issue["file"]
        for kind, items in issue.items():
            if kind in ("file", "owners") or not isinstance(items, list):
                continue
            if kind == "files":
                diagnostics += [Diagnostic(path, "files", "unused file")] if items else []
                continue
            for item in items:
                diagnostics += _knip_issue(path, kind, item if isinstance(item, list) else [item])
    return diagnostics


def _knip_issue(path: str, kind: str, symbols: list) -> list[Diagnostic]:
    """One finding naming its symbols; an enum or namespace member with what holds it."""
    names = [
        f"{s['namespace']}.{s['name']}" if s.get("namespace") else s["name"]
        for s in symbols
        if isinstance(s, dict) and s.get("name")
    ]
    if not names:
        return []
    label = KNIP_LABELS.get(kind, kind)
    first = symbols[0]
    return [
        Diagnostic(path, kind, f"{label}: {', '.join(names)}", first.get("line"), first.get("col"))
    ]


KNIP_CONFIGS = (
    "knip.json",
    "knip.jsonc",
    ".knip.json",
    ".knip.jsonc",
    "knip.js",
    "knip.ts",
    "knip.config.js",
    "knip.config.ts",
)
SCRIPTS = "{js,mjs,cjs,jsx,ts,tsx,mts,cts}"
KNIP_ENTRIES = [f"{{index,cli,main}}.{SCRIPTS}", f"src/{{index,cli,main}}.{SCRIPTS}"]
"""knip's own entries, which a config's replace."""
VUE_ENTRIES = ["**/pages/**/*.vue", "**/layouts/**/*.vue"]
"""What a Vue app's router and layout plugins load by file name, so nothing imports them: the
files depcruise takes as no orphans."""
GLOB_CHARACTER = re.compile(r"[\\*?|(){}\[\]!+@]")
"""What a pattern may read as more than itself. `?` stands for each, as on Windows a backslash
separates folders."""


def knip(app: App) -> list[Diagnostic]:
    cmd = [*node_tool("knip"), "--reporter", "json", "--no-progress", "--no-exit-code"]
    entries = [] if _own_knip_config(app) else _loaded_entries(app)
    if not entries:
        return parse_knip(run(cmd, app.dir, {0}).stdout)
    with tempfile.TemporaryDirectory() as tmp:
        config = Path(tmp) / "knip.json"
        config.write_text(json.dumps({"entry": [*KNIP_ENTRIES, *entries]}), encoding="utf-8")
        return parse_knip(run([*cmd, "--config", str(config)], app.dir, {0}).stdout)


def _loaded_entries(app: App) -> list[str]:
    """The files that something other than an import loads, as knip's patterns."""
    loaded = [GLOB_CHARACTER.sub("?", path) for path in pages.scripts(app)]
    return [*(VUE_ENTRIES if app.stack == "vue" else []), *loaded]


def _own_knip_config(app: App) -> bool:
    if any((app.dir / name).exists() for name in KNIP_CONFIGS):
        return True
    return "knip" in json_file(app.dir / "package.json")


# Dart


def parse_dart_analyze(text: str, root: Path) -> list[Diagnostic]:
    diagnostics = []
    for line in text.splitlines():
        fields = line.split("|", 7)
        if len(fields) != 8 or fields[0] not in ("ERROR", "WARNING", "INFO"):
            continue
        _, _, code, path, row, col, _, message = fields
        diagnostics.append(
            Diagnostic(
                relative(path, root),
                code.lower(),
                message.replace("\\|", "|"),
                int(row),
                int(col),
            )
        )
    return diagnostics


def dart_analyze(app: App) -> list[Diagnostic]:
    result = run(
        [*app_tool("dart", app), "analyze", "--format=machine", "."], app.dir, {0, 1, 2, 3}
    )
    found = parse_dart_analyze(result.stdout + "\n" + result.stderr, app.dir)
    if result.returncode and not found:
        output = (result.stdout + result.stderr).strip()
        raise ToolError(f"dart analyze failed without a diagnostic:\n{output[-2000:]}")
    return found


def parse_dart_format(text: str, root: Path) -> list[Diagnostic]:
    return [
        Diagnostic(
            relative(line.removeprefix("Changed ").strip(), root),
            "format",
            "not formatted: run `dart format`",
        )
        for line in text.splitlines()
        if line.startswith("Changed ")
    ]


def dart_format(app: App) -> list[Diagnostic]:
    roots = [
        r for r in ("lib", "test", "integration_test", "bin", "tool") if (app.dir / r).is_dir()
    ]
    cmd = [*app_tool("dart", app), "format", "--output=none", "--set-exit-if-changed", *roots]
    return parse_dart_format(run(cmd, app.dir, {0, 1}).stdout, app.dir)


# Platform: the files every repository has


def parse_actionlint(text: str, root: Path) -> list[Diagnostic]:
    return [
        Diagnostic(
            relative(item["filepath"], root),
            item.get("kind") or "actionlint",
            item["message"],
            item.get("line"),
            item.get("column"),
        )
        for item in _json(text or "[]", "actionlint")
    ]


def actionlint(app: App) -> list[Diagnostic]:
    if not (app.dir / ".github" / "workflows").is_dir():
        return []
    cmd = [*python_tool("actionlint", "shellcheck"), "-format", "{{json .}}", "-no-color"]
    return parse_actionlint(run(cmd, app.dir, {0, 1}, python_path()).stdout, app.dir)


def parse_shellcheck(text: str) -> list[Diagnostic]:
    return [
        Diagnostic(item["file"], f"SC{item['code']}", item["message"], item["line"], item["column"])
        for item in _json(text, "shellcheck")["comments"]
    ]


def shellcheck(app: App) -> list[Diagnostic]:
    files = changes.tracked(app, "*.sh", "*.bash")
    if not files:
        return []
    cmd = [*python_tool("shellcheck"), "--format", "json1", *files]
    return parse_shellcheck(run(cmd, app.dir, {0, 1}).stdout)


def parse_sarif(text: str, root: Path) -> list[Diagnostic]:
    diagnostics = []
    for sarif_run in _json(text, "SARIF")["runs"]:
        for result in sarif_run.get("results", []):
            location = (result.get("locations") or [{}])[0].get("physicalLocation", {})
            region = location.get("region", {})
            uri = location.get("artifactLocation", {}).get("uri", ".")
            path = url2pathname(urlparse(uri).path) if uri.startswith("file:") else unquote(uri)
            diagnostics.append(
                Diagnostic(
                    relative(path, root),
                    result.get("ruleId", "sarif"),
                    result["message"]["text"],
                    region.get("startLine"),
                    region.get("startColumn"),
                )
            )
    return diagnostics


def zizmor(app: App) -> list[Diagnostic]:
    if not (app.dir / ".github").is_dir():
        return []
    cmd = [*python_tool("zizmor"), "--offline", "--format", "sarif", "."]
    return parse_sarif(run(cmd, app.dir, ANY_EXIT).stdout, app.dir)
