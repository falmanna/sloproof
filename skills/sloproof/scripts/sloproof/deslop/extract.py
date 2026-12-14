"""Each stack's extractor: the app's code described as the model the rules read."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path, PurePosixPath

from ..context import App, run, tsconfig
from ..diagnostics import ToolError
from ..toolchain import node_home
from .model import Model, read

HERE = Path(__file__).resolve().parent / "extractors"


def model(app: App) -> Model:
    extractor = EXTRACTORS.get(app.stack)
    if extractor is None:
        raise ToolError(f"deslop has no extractor for the `{app.stack}` stack")
    with tempfile.TemporaryDirectory(prefix="sloproof-deslop-") as tmp:
        output = Path(tmp) / "model.json"
        extractor(app, output)
        if not output.exists():
            raise ToolError("the deslop extractor wrote no model")
        built = read(output)
    if not built.files:
        raise ToolError("deslop found no source files: set `src` under [deslop]")
    return built


def _source(app: App, default: str) -> str:
    return _directory(app, app.section("deslop").get("src", default))


def _directory(app: App, given: str) -> str:
    """A source directory written as the extractors compare paths: `src`, never `./src/`."""
    directory = PurePosixPath(given.replace("\\", "/")).as_posix()
    if not (app.dir / directory).is_dir():
        raise ToolError(f"{given} is not a directory of the app: set `src` under [deslop]")
    return directory


def _typescript(app: App, output: Path) -> None:
    source = _source(app, app.section(app.stack).get("src", "src"))
    project = tsconfig(app)
    if not (app.dir / project).exists():
        raise ToolError(f"{project} not found: set `tsconfig` under [{app.stack}]")
    home = node_home()
    code = home / "deslop-typescript"
    shutil.copytree(HERE / "typescript", code, dirs_exist_ok=True)
    run(
        [
            "node",
            "--experimental-strip-types",
            "--no-warnings",
            str(code / "extract.ts"),
            str(app.dir),
            source,
            project,
            str(output),
        ],
        app.dir,
        {0},
    )


def _laravel(app: App, output: Path) -> None:
    """PHPStan with Larastan from the app's vendor, which boots the app's own Laravel, running
    only the extractor's collectors."""
    import hashlib

    from ..toolchain import LARAVEL_DRIVERS, app_tool, cache_dir

    if not (app.dir / "vendor" / "larastan" / "larastan").is_dir():
        raise ToolError(
            "Larastan is not installed: `composer require --dev larastan/larastan` in the app"
        )
    source = _source(app, "app")
    tmp = cache_dir() / "deslop-php" / hashlib.sha256(str(app.dir).encode()).hexdigest()[:12]
    tmp.mkdir(parents=True, exist_ok=True)
    config = tmp / "phpstan.neon"
    config.write_text(
        "includes:\n"
        f"    - {app.dir / 'vendor/larastan/larastan/extension.neon'}\n"
        f"    - {HERE / 'php' / 'extension.neon'}\n"
        "parameters:\n"
        "    level: 0\n"
        "    customRulesetUsed: true\n"
        f"    paths:\n        - {app.dir / source}\n"
        f"    tmpDir: {tmp / 'cache'}\n",
        encoding="utf-8",
    )
    result = run(
        [
            *app_tool("phpstan", app),
            "analyse",
            "--autoload-file",
            str(HERE / "php" / "Deslop.php"),
            "--no-progress",
            "--no-interaction",
            "--error-format=raw",
            "--memory-limit=2G",
            "--configuration",
            str(config),
        ],
        app.dir,
        {0, 1},
        env={
            **LARAVEL_DRIVERS,
            "SLOPROOF_DESLOP_OUTPUT": str(output),
            "SLOPROOF_DESLOP_APP": str(app.dir.resolve()),
            "SLOPROOF_DESLOP_SRC": source,
        },
    )
    if not output.exists():
        raise ToolError(f"phpstan wrote no model:\n{(result.stderr or result.stdout)[-2000:]}")


def _flutter(app: App, output: Path) -> None:
    """The Dart analyzer over the app, resolved through its own `.dart_tool/package_config.json`
    (`flutter pub get`); the extractor is compiled once into the cache."""
    from ..toolchain import dart_program

    program = dart_program(app, HERE / "dart", "extract")
    if not (app.dir / ".dart_tool" / "package_config.json").exists():
        raise ToolError("the app has no .dart_tool/package_config.json: run `flutter pub get`")
    source = _source(app, "lib")
    run([*program, str(app.dir), source, str(output)], app.dir, {0})


def _odoo(app: App, output: Path) -> None:
    import json

    from . import odoo

    roots = app.section("deslop").get("src") or app.section("odoo").get("addons", ["."])
    roots = [roots] if isinstance(roots, str) else roots
    built = odoo.build(app.dir, [_directory(app, root) for root in roots])
    output.write_text(json.dumps(_as_json(built)), encoding="utf-8")


def _as_json(built: Model) -> dict:
    from dataclasses import asdict

    def item(i):
        return {
            **{k: v for k, v in asdict(i).items() if k != "takes_self"},
            "takesSelf": i.takes_self,
        }

    def reference(r):
        data = asdict(r)
        data["from"] = data.pop("source")
        return data

    return {
        "nodes": [asdict(n) for n in built.nodes],
        "files": [asdict(f) for f in built.files],
        "items": [item(i) for i in built.items],
        "references": [reference(r) for r in built.references],
        "wrappers": [{"item": k, **asdict(w)} for k, w in built.wrappers.items()],
    }


EXTRACTORS = {
    "react": _typescript,
    "vue": _typescript,
    "nextjs": _typescript,
    "node": _typescript,
    "laravel": _laravel,
    "flutter": _flutter,
    "odoo": _odoo,
}
