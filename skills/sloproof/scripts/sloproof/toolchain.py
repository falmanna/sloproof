"""Where each linter comes from.

- The linters this standard owns are pinned in the skill's `assets/tools.toml` and fetched on first
  use, each kind into a directory of its own, never into the app: Python ones through
  `uv tool run`, or one cached virtual environment when uv is missing; Node ones with npm.
- Composer ones into one directory of their own, apart from the app.
- Standalone binaries (Trivy, Opengrep) downloaded from their releases into a directory per
  version, each checked against the sha256 pinned for its platform.
- The app's own toolchain (`tsc`, `eslint`, `oxlint`, `biome`, `vue-tsc`, `dart`, `phpstan` with Larastan) is never
  installed: it must be the app's.
"""

from __future__ import annotations

import hashlib
import os
import platform
import shutil
import sys
import tarfile
import time
import tomllib
import urllib.request
import zipfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import cache, wraps
from pathlib import Path
from threading import RLock
from typing import BinaryIO, ParamSpec, TypeVar

from .context import App, assets_dir, run
from .diagnostics import ToolError

P = ParamSpec("P")
T = TypeVar("T")


def one_at_a_time(function: Callable[P, T]) -> Callable[P, T]:
    """Checks run side by side, and so do runs on one machine: a second caller waits for the
    first, then finds what it installed or, over `cache`, its answer."""
    lock = RLock()

    @wraps(function)
    def call(*args: P.args, **kwargs: P.kwargs) -> T:
        with lock, _machine_lock(function.__name__):
            return function(*args, **kwargs)

    return call


@contextmanager
def _machine_lock(name: str) -> Iterator[None]:
    """Held by one process at a time; the system frees it when its holder dies. A cache this
    process cannot write is one it cannot install into either, so there is nothing to lock."""
    try:
        cache_dir().mkdir(parents=True, exist_ok=True)
        handle = (cache_dir() / f"{name}.lock").open("a+b")
    except OSError:
        yield
        return
    with handle:
        _lock(handle)
        try:
            yield
        finally:
            _unlock(handle)


if os.name == "nt":
    import msvcrt

    def _lock(handle: BinaryIO) -> None:
        while True:
            handle.seek(0)
            try:
                return msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except PermissionError:
                time.sleep(0.2)

    def _unlock(handle: BinaryIO) -> None:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def _lock(handle: BinaryIO) -> None:
        fcntl.flock(handle, fcntl.LOCK_EX)

    def _unlock(handle: BinaryIO) -> None:
        fcntl.flock(handle, fcntl.LOCK_UN)


@cache
def pins() -> dict[str, dict]:
    with (assets_dir() / "tools.toml").open("rb") as handle:
        return tomllib.load(handle)


def cache_dir() -> Path:
    if os.environ.get("SLOPROOF_CACHE"):
        return Path(os.environ["SLOPROOF_CACHE"])
    base = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(base) / "sloproof"


def python_tool(name: str, *beside: str) -> list[str]:
    """argv for a pinned Python-packaged linter, with the pinned linters it runs itself
    (`beside`) installed next to it; `python_path()` puts them first on its PATH."""
    python = pins()["python"]
    if _uv():
        extras = [arg for tool in beside for arg in ("--with", python[tool])]
        return ["uv", "tool", "run", "--quiet", "--from", python[name], *extras, name]
    return [str(_venv_bin(name))]


def python_path() -> dict[str, str]:
    """The environment that finds the pinned Python linters before any the machine has: uv puts
    them on PATH itself, the shared venv needs its bin directory first."""
    if _uv():
        return {}
    scripts = _venv_bin("ruff").parent
    return {"PATH": f"{scripts}{os.pathsep}{os.environ.get('PATH', '')}"}


def _uv() -> bool:
    return bool(shutil.which("uv")) and not os.environ.get("SLOPROOF_NO_UV")


@one_at_a_time
def _venv_bin(name: str) -> Path:
    specs = sorted(pins()["python"].values())
    digest = hashlib.sha256("\n".join(specs).encode()).hexdigest()[:12]
    venv = cache_dir() / f"venv-{digest}"
    scripts = venv / ("Scripts" if os.name == "nt" else "bin")
    binary = scripts / (f"{name}.exe" if os.name == "nt" else name)
    if not binary.exists():
        print(f"sloproof: installing {', '.join(specs)} into {venv}", file=sys.stderr)
        run([sys.executable, "-m", "venv", "--clear", str(venv)], Path.cwd(), {0})
        run(
            [
                str(scripts / "python"),
                "-m",
                "pip",
                "install",
                "--quiet",
                "--disable-pip-version-check",
                *specs,
            ],
            Path.cwd(),
            {0},
        )
    if not binary.exists():
        raise ToolError(f"`{name}` is not in {venv} after installing it")
    return binary


@one_at_a_time
def php_tool(name: str) -> list[str]:
    """argv for a pinned Composer-packaged linter, installed apart from any app."""
    specs = sorted(pins()["php"].values())
    digest = hashlib.sha256("\n".join(specs).encode()).hexdigest()[:12]
    home = cache_dir() / f"php-{digest}"
    binary = home / "vendor" / "bin" / name
    if not binary.exists():
        composer = shutil.which("composer")
        if not composer:
            raise ToolError("`composer` is not installed: the Laravel checks need PHP and Composer")
        print(f"sloproof: installing {', '.join(specs)} into {home}", file=sys.stderr)
        home.mkdir(parents=True, exist_ok=True)
        (home / "composer.json").write_text("{}\n", encoding="utf-8")
        run(
            [composer, "require", "--no-interaction", "--no-progress", "--quiet", *specs],
            home,
            {0},
        )
    if not binary.exists():
        raise ToolError(f"`{name}` is not in {home} after installing it")
    return _php_script(binary)


def _php_script(binary: Path) -> list[str]:
    """A Composer `vendor/bin` entry is a PHP script: run it with `php`, which Windows needs."""
    php = shutil.which("php")
    if not php:
        raise ToolError("`php` is not installed: the Laravel checks need PHP and Composer")
    return [php, str(binary)]


@one_at_a_time
def node_home() -> Path:
    """The directory the pinned Node packages are installed in, apart from any app."""
    specs = sorted([*pins()["node"].values(), *pins().get("node-support", {}).values()])
    digest = hashlib.sha256("\n".join(specs).encode()).hexdigest()[:12]
    home = cache_dir() / f"node-{digest}"
    if not (home / "node_modules" / ".installed").exists():
        npm = shutil.which("npm")
        if not npm:
            raise ToolError("`npm` is not installed: these checks need Node.js")
        print(f"sloproof: installing {', '.join(specs)} into {home}", file=sys.stderr)
        home.mkdir(parents=True, exist_ok=True)
        (home / "package.json").write_text('{"private": true}\n', encoding="utf-8")
        run([npm, "install", "--no-audit", "--no-fund", "--loglevel=error", *specs], home, {0})
        (home / "node_modules" / ".installed").write_text("\n".join(specs), encoding="utf-8")
    return home


def beside_node(source: Path, name: str) -> Path:
    """The skill's own file or folder `source` as `name` beside the pinned Node packages, which
    it imports."""
    return _placed(source, node_home() / name)


@one_at_a_time
@cache
def _placed(source: Path, target: Path) -> Path:
    """Only what differs is written, whole: another run may be reading the file."""
    if source.is_dir():
        shutil.copytree(source, target, dirs_exist_ok=True, copy_function=_copy_changed)
    else:
        _copy_changed(source, target)
    return target


def _copy_changed(source: str | Path, target: str | Path) -> None:
    data, target = Path(source).read_bytes(), Path(target)
    if not target.exists() or target.read_bytes() != data:
        _write(target, data)


def node_tool(name: str) -> list[str]:
    """argv for a pinned Node linter, installed apart from any app."""
    home = node_home()
    binary = home / "node_modules" / ".bin" / (f"{name}.cmd" if os.name == "nt" else name)
    if not binary.exists():
        raise ToolError(f"`{name}` is not in {home} after installing it")
    return [str(binary)]


@one_at_a_time
def binary_tool(name: str) -> list[str]:
    """argv for a pinned standalone binary, downloaded once and checked against its digest."""
    spec = pins()["binary"][name]
    where = _platform()
    if where not in spec["assets"]:
        raise ToolError(f"{name} {spec['version']} has no build for {where}")
    asset, digest = spec["assets"][where]
    home = cache_dir() / f"{name}-{spec['version']}"
    binary = home / (f"{name}.exe" if os.name == "nt" else name)
    if not binary.exists():
        url = spec["url"].format(version=spec["version"], asset=asset)
        print(
            f"sloproof: downloading {name} {spec['version']} into {home}",
            file=sys.stderr,
        )
        home.mkdir(parents=True, exist_ok=True)
        download = home / asset
        try:
            with urllib.request.urlopen(url, timeout=300) as response, download.open("wb") as out:
                shutil.copyfileobj(response, out)
        except OSError as error:
            hint = ""
            if sys.platform == "darwin" and "CERTIFICATE_VERIFY_FAILED" in str(error):
                hint = " (python.org's Python: run `Install Certificates.command` in its folder)"
            raise ToolError(f"could not download {url}: {error}{hint}") from error
        found = hashlib.sha256(download.read_bytes()).hexdigest()
        if found != digest:
            download.unlink()
            raise ToolError(f"{asset} has sha256 {found}, not the pinned {digest}")
        _unpack(download, binary)
    return [str(binary)]


def _platform() -> str:
    machine = platform.machine().lower()
    arch = {"amd64": "x86_64", "aarch64": "arm64"}.get(machine, machine)
    return f"{platform.system().lower()}-{arch}"


def _unpack(download: Path, binary: Path) -> None:
    """Puts the executable named like `binary` from `download` (an archive or the binary itself)
    at `binary`; a zip's other top-level files (Windows DLLs) go beside it."""
    if download.name.endswith(".zip"):
        with zipfile.ZipFile(download) as archive:
            for name in archive.namelist():
                if "/" not in name and "\\" not in name and name not in ("", "..", "."):
                    _write(binary.parent / name, archive.read(name))
        download.unlink()
        if not binary.exists() and binary.with_suffix("").exists():
            binary.with_suffix("").rename(binary)
    elif download.name.endswith(".tar.gz"):
        with tarfile.open(download) as archive:
            names = set(archive.getnames())
            name = next((n for n in (binary.name, binary.stem) if n in names), None)
            member = archive.extractfile(name) if name else None
            if member is None:
                raise ToolError(f"{download.name} holds no `{binary.name}`")
            _write(binary, member.read())
        download.unlink()
    else:
        download.rename(binary)
    if not binary.exists():
        raise ToolError(f"{download.name} holds no `{binary.name}`")
    binary.chmod(0o755)


def _write(path: Path, data: bytes) -> None:
    """Writes `path` whole or not at all: an interrupted install leaves no binary to trust."""
    part = path.with_name(path.name + ".part")
    part.write_bytes(data)
    os.replace(part, path)


LARAVEL_DRIVERS = {
    "CACHE_STORE": "array",
    "CACHE_DRIVER": "array",
    "SESSION_DRIVER": "array",
    "QUEUE_CONNECTION": "sync",
    "BROADCAST_CONNECTION": "null",
    "BROADCAST_DRIVER": "null",
}
"""The environment Larastan boots the app's Laravel in: drivers that need no PHP extension or
running service, where the app's `.env` may name Redis that this machine's PHP cannot reach.
Laravel keeps a variable that is already set over its `.env`, and the analysis uses none of them."""


def app_tool(name: str, app: App) -> list[str]:
    """argv for a tool from the app's own toolchain: its node_modules or vendor (Dart from PATH).
    Never a global copy: its version and config must be the app's."""
    if name == "dart":
        found = shutil.which(name)
        if not found:
            raise ToolError("`dart` is not installed: install Flutter")
        return [found]
    if _node_bin(name, app).exists():
        return [str(_node_bin(name, app))]
    if (app.dir / "vendor" / "bin" / name).exists():
        return _php_script(app.dir / "vendor" / "bin" / name)
    where = "composer.json" if name == "phpstan" else "package.json"
    raise ToolError(
        f"the app has no `{name}`: install its dependencies, or add it to its {where}, "
        "or list the check under `[checks] skip` in .sloproof/config.toml"
    )


def larastan_config(
    app: App, name: str, paths: list[str], level: int | str, extension: Path | None = None
) -> Path:
    """A PHPStan config, kept under the cache's `name`, that runs the app's own Larastan over
    `paths` at `level`; with `extension`, only the rules and collectors it adds."""
    larastan = app.dir / "vendor" / "larastan" / "larastan"
    if not larastan.is_dir():
        raise ToolError(
            "Larastan is not installed: `composer require --dev larastan/larastan` in the app"
        )
    home = cache_dir() / name / hashlib.sha256(str(app.dir).encode()).hexdigest()[:12]
    home.mkdir(parents=True, exist_ok=True)
    includes = [larastan / "extension.neon", *([extension] if extension else [])]
    config = home / "phpstan.neon"
    config.write_text(
        "includes:\n"
        + "".join(f"    - {path}\n" for path in includes)
        + f"parameters:\n    level: {level}\n"
        + ("    customRulesetUsed: true\n" if extension else "")
        + "    paths:\n"
        + "".join(f"        - {app.dir / path}\n" for path in paths)
        + f"    tmpDir: {home / 'cache'}\n",
        encoding="utf-8",
    )
    return config


@one_at_a_time
def dart_program(app: App, package: Path, entry: str) -> list[str]:
    """argv for `bin/<entry>.dart` of one of this skill's Dart packages, run with the app's Dart;
    the package is compiled once into the cache, keyed on its sources and the Dart SDK, which
    loads only a kernel it compiled itself."""
    dart = app_tool("dart", app)
    sources = [
        package / "pubspec.yaml",
        package / "pubspec.lock",
        *sorted(package.glob("bin/*.dart")),
    ]
    sdk = _dart_version(tuple(dart)).encode()
    digest = hashlib.sha256(sdk + b"".join(f.read_bytes() for f in sources)).hexdigest()[:12]
    home = cache_dir() / f"dart-{digest}"
    kernel = home / f"{entry}.dill"
    if not kernel.exists():
        print(
            f"sloproof: building {package.name}/{entry}.dart into {home}",
            file=sys.stderr,
        )
        shutil.copytree(package, home, dirs_exist_ok=True)
        if not (home / ".dart_tool" / "package_config.json").exists():
            run([*dart, "pub", "get"], home, {0})
        run([*dart, "compile", "kernel", f"bin/{entry}.dart", "-o", str(kernel)], home, {0})
    return [*dart, str(kernel)]


@cache
def _dart_version(dart: tuple[str, ...]) -> str:
    result = run([*dart, "--version"], Path.cwd(), {0})
    return result.stdout + result.stderr


def _node_bin(name: str, app: App) -> Path:
    return app.dir / "node_modules" / ".bin" / (f"{name}.cmd" if os.name == "nt" else name)
