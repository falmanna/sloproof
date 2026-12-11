"""`opengrep`: the written rules no linter checks, as Opengrep patterns.

Each stack runs the skill's rule files for it (`assets/opengrep/`), and an app adds its own in
`.sloproof/opengrep.yml` or leaves one out with `[opengrep] skip-rules`. A stack scans only its
source roots (`[layout] roots`), so an app holding two stacks has each file read by its own
stack's rules, once. A rule file's
`{source}` and `{env-modules}` are filled in from the app's config, so no rule assumes where an
app keeps its code. A rule's id is the finding's rule, so it maps to its line in the written
standard and to its row in the fixing guide.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path, PurePosixPath

from ..context import CONFIG_DIR, SKIP_DIRS, App, assets_dir, run
from ..diagnostics import Diagnostic, ToolError, relative
from ..toolchain import binary_tool
from . import layout

RULE_FILES = {
    "laravel": ["laravel"],
    "react": ["web", "react"],
    "vue": ["web"],
    "nextjs": ["web", "nextjs"],
    "node": ["web"],
}


def parse(text: str, root) -> list[Diagnostic]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise ToolError(f"opengrep printed no JSON: {text.strip()[:500]}") from error
    errors = [e for e in data.get("errors", []) if e.get("level") == "error"]
    if errors and not data.get("results"):
        raise ToolError(f"opengrep failed: {errors[0].get('message', errors[0])}"[:2000])
    return [
        Diagnostic(
            relative(item["path"], root),
            item["check_id"],
            item["extra"]["message"],
            item["start"]["line"],
            item["start"]["col"],
        )
        for item in data.get("results", [])
    ]


ENV_MODULES = ["**/env.ts", "**/*-env.ts", "**/env/**"]
"""Where a Next.js app reads `process.env`, by default."""


def render(text: str, app: App) -> str:
    """A rule file with the app's own paths filled in."""
    source = app.section(app.stack).get("src", "src").strip("./")
    env_modules = app.section(app.stack).get("env-modules", ENV_MODULES)
    return text.replace("{source}", f"/{source}/**" if source else "**").replace(
        "{env-modules}", json.dumps(env_modules)
    )


def check(app: App) -> list[Diagnostic]:
    names = RULE_FILES.get(app.stack, [])
    own = app.dir / CONFIG_DIR / "opengrep.yml"
    if not names and not own.exists():
        return []
    targets = [root for root in layout.roots(app) if (app.dir / root).exists()]
    if not targets:
        raise ToolError(
            f"no {app.stack} source to scan: none of {', '.join(layout.roots(app))} exists;"
            f" set `[{app.stack}.layout] roots`"
        )
    cmd = [*binary_tool("opengrep"), "scan", "--json", "--quiet", "--no-rewrite-rule-ids"]
    for rule in app.section("opengrep").get("skip-rules", []):
        cmd += ["--exclude-rule", rule]
    for pattern in [*sorted(SKIP_DIRS), *layout.excluded(app)]:
        cmd += ["--exclude", pattern]
    # The scan starts at the app, where the rules' anchored paths (`/config/**`) are rooted.
    roots = [PurePosixPath(root).as_posix() for root in targets]
    if "." not in roots:
        for root in roots:
            cmd += ["--include", f"/{root}/**"]
    with tempfile.TemporaryDirectory() as tmp:
        for name in names:
            text = (assets_dir() / "opengrep" / f"{name}.yml").read_text(encoding="utf-8")
            rendered = Path(tmp) / f"{name}.yml"
            rendered.write_text(render(text, app), encoding="utf-8")
            cmd += ["--config", str(rendered)]
        if own.exists():
            cmd += ["--config", str(own)]
        return parse(run([*cmd, "."], app.dir, {0, 1}).stdout, app.dir)
