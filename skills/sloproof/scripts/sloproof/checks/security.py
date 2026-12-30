"""The repository's security checks: one Trivy run over the whole repository, read three ways.

- `vulnerabilities`: packages in the lockfiles with a known advisory that a newer version fixes.
- `secrets`: credentials written into files.
- `misconfig`: Dockerfiles and infrastructure files that run as root, expose what they should
  not, and the like.

They run at the repository root (the `platform` stack), so every app's lockfiles and Dockerfiles
are read once. A finding never repeats a secret's value.
"""

from __future__ import annotations

import json
import os
from functools import cache
from pathlib import Path

from .. import changes
from ..context import SKIP_DIRS, App, run
from ..diagnostics import Diagnostic, ToolError, relative
from ..toolchain import binary_tool, cache_dir, one_at_a_time

SEVERITIES = ["HIGH", "CRITICAL"]


def parse_vulnerabilities(
    data: dict, severities: list[str], root: Path = Path(".")
) -> list[Diagnostic]:
    """Only advisories a newer version fixes: one with no fix is nothing a change can act on."""
    diagnostics = []
    for result in data.get("Results") or []:
        for vuln in result.get("Vulnerabilities") or []:
            fixed = vuln.get("FixedVersion")
            if not fixed or vuln.get("Severity") not in severities:
                continue
            title = vuln.get("Title") or vuln.get("Description", "")[:120]
            diagnostics.append(
                Diagnostic(
                    relative(result["Target"], root),
                    vuln["VulnerabilityID"],
                    f"{vuln['PkgName']} {vuln['InstalledVersion']} ({vuln['Severity'].lower()}):"
                    f" {title}; fixed in {fixed}",
                )
            )
    return diagnostics


def parse_secrets(data: dict, root: Path = Path(".")) -> list[Diagnostic]:
    return [
        Diagnostic(
            relative(result["Target"], root),
            secret["RuleID"],
            f"{secret['Title']} written in the file: read it from the environment, and rotate it",
            secret.get("StartLine"),
        )
        for result in data.get("Results") or []
        for secret in result.get("Secrets") or []
    ]


def parse_misconfig(data: dict, severities: list[str], root: Path = Path(".")) -> list[Diagnostic]:
    diagnostics = []
    for result in data.get("Results") or []:
        for item in result.get("Misconfigurations") or []:
            if item.get("Status") == "PASS" or item.get("Severity") not in severities:
                continue
            resolution = item.get("Resolution", "").rstrip(".")
            diagnostics.append(
                Diagnostic(
                    relative(result["Target"], root),
                    item["ID"],
                    item["Title"] + (f": {resolution}" if resolution else ""),
                    (item.get("CauseMetadata") or {}).get("StartLine"),
                )
            )
    return diagnostics


def vulnerabilities(app: App) -> list[Diagnostic]:
    return parse_vulnerabilities(_scan(app.dir, _excluded(app)), _severities(app), app.dir)


def secrets(app: App) -> list[Diagnostic]:
    return parse_secrets(_scan(app.dir, _excluded(app)), app.dir)


def misconfig(app: App) -> list[Diagnostic]:
    return parse_misconfig(_scan(app.dir, _excluded(app)), _severities(app), app.dir)


def vulnerability_scope(app: App) -> set[str] | None:
    """In a pull request, or on a branch with changes, only the lockfiles the change touches: an
    advisory published today against an untouched lockfile is not the change's doing, and the
    weekly run reports it. None, for everything, on the scheduled run and on the base itself."""
    if os.environ.get("GITHUB_EVENT_NAME") in ("schedule", "workflow_dispatch"):
        return None
    try:
        base = changes.merge_base(app)
    except ToolError:
        return None
    return None if changes.at_base(app, base) else changes.touched(app, base)


def _severities(app: App) -> list[str]:
    return [s.upper() for s in app.section("security").get("severity", SEVERITIES)]


def _excluded(app: App) -> tuple[str, ...]:
    return (*(f"**/{d}" for d in sorted(SKIP_DIRS)), *app.section("security").get("exclude", []))


@one_at_a_time
@cache
def _scan(root: Path, excluded: tuple[str, ...]) -> dict:
    """One Trivy run with every scanner; the three checks each read their part of it."""
    cmd = [
        *binary_tool("trivy"),
        "fs",
        "--quiet",
        "--disable-telemetry",
        "--skip-version-check",
        "--scanners",
        "vuln,secret,misconfig",
        "--format",
        "json",
        "--cache-dir",
        str(cache_dir() / "trivy"),
    ]
    for pattern in excluded:
        cmd += ["--skip-dirs", pattern, "--skip-files", pattern]
    text = run([*cmd, "."], root, {0}).stdout
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        raise ToolError(f"trivy printed no JSON: {text.strip()[:500]}") from error
