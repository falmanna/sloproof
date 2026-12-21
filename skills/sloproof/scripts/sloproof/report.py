"""What a run prints: a terminal report, GitHub annotations on the lines that broke
the baseline, and a table in the job summary."""

from __future__ import annotations

import os
from pathlib import Path

from .baseline import Outcome
from .context import App
from .diagnostics import Diagnostic

SHOWN_PER_CHECK = 200


def _escape(text: str, property_value: bool = False) -> str:
    text = text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    if property_value:
        text = text.replace(":", "%3A").replace(",", "%2C")
    return text


def note(title: str, message: str) -> None:
    """A line of the run's output; in GitHub Actions, a notice on the run too."""
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::notice title={_escape(title, True)}::{_escape(message)}")
    else:
        print(f"{title}: {message}")


class Report:
    def __init__(self, app: App, stacks: str, github: bool):
        self.app = app
        self.stacks = stacks
        self.github = github
        self.failed = False
        self.rows: list[str] = []
        print(f"sloproof: {stacks} checks on {app.prefix or './'}")

    def outcome(self, check: str, outcome: Outcome) -> None:
        if outcome.over:
            self.failed = True
            print(f"\n✘ {check}: {len(outcome.over)} file/rule pairs over the baseline")
            for (path, rule), (found, allowed) in sorted(outcome.over.items())[:SHOWN_PER_CHECK]:
                print(f"  {path or 'the change'}  {rule}: {found} found, {allowed} allowed")
            for diagnostic in outcome.new[:SHOWN_PER_CHECK]:
                where = diagnostic.where() or "the change"
                print(f"    {where}  {diagnostic.rule}  {diagnostic.message}")
                self._annotate("error", check, diagnostic)
            print(
                f"  fix them, or, if the user accepts them as debt, rerun with "
                f"`--only {check} --update --path <file>`"
            )
            status = f"✘ {len(outcome.new)} new"
        else:
            print(f"✔ {check}: {outcome.findings} findings, none over the baseline")
            status = "✔"
        if outcome.prunable:
            print(f"  ↓ {outcome.prunable} baselined findings are fixed")
            if self.github:
                print(
                    f"::notice title={check}::{outcome.prunable} baselined findings are fixed; "
                    "a local run of the check lowers the baseline, to commit with the change"
                )
        self.rows.append(
            f"| {check} | {status} | {outcome.findings} | {outcome.baselined} | {outcome.prunable} |"
        )

    def notices(self, check: str, found: list[Diagnostic]) -> None:
        """Findings for the reviewer to weigh; they never fail the run."""
        if not found:
            print(f"✔ {check}: nothing to note")
            self.rows.append(f"| {check} | ✔ | 0 | | |")
            return
        print(f"\n• {check}: {len(found)} for the reviewer to weigh; the run does not fail on them")
        for diagnostic in found[:SHOWN_PER_CHECK]:
            print(f"    {diagnostic.where()}  {diagnostic.rule}  {diagnostic.message}")
            self._annotate("notice", check, diagnostic)
        self.rows.append(f"| {check} | • {len(found)} to weigh | {len(found)} | | |")

    def scoped(self, check: str) -> None:
        print(
            f"• {check}: only the files this change touches (all of them weekly, and on the base)"
        )

    def written(self, check: str, count: int, path: Path) -> None:
        print(f"• {check}: baseline holds {count} findings ({path.relative_to(self.app.dir)})")
        self.rows.append(f"| {check} | baseline written | {count} | {count} | 0 |")

    def lowered(self, check: str, path: Path) -> None:
        print(
            f"  ↓ {check}: lowered {path.relative_to(self.app.dir).as_posix()} to what the code "
            "needs; commit it with the change"
        )

    def unmatched(self, given: str) -> None:
        self.failed = True
        print(f"\n✘ --path {given} holds no finding of these checks: paths are relative to the app")

    def error(self, check: str, message: str) -> None:
        self.failed = True
        print(f"\n✘ {check} could not run: {message}")
        if self.github:
            print(f"::error title={check} could not run::{_escape(message)}")
        self.rows.append(f"| {check} | ✘ could not run | | | |")

    def _annotate(self, level: str, check: str, d: Diagnostic) -> None:
        if not self.github:
            return
        props = [f"file={_escape(self.app.prefix + d.path, True)}"] if d.path else []
        if d.path and d.line:
            props.append(f"line={d.line}")
        if d.col:
            props.append(f"col={d.col}")
        props.append(f"title={_escape(f'{check}/{d.rule}', True)}")
        print(f"::{level} {','.join(props)}::{_escape(d.message)}")

    def finish(self) -> None:
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if not summary:
            return
        lines = [
            f"### {self.stacks} — `{self.app.prefix or './'}`",
            "",
            "| Check | Result | Findings | Baseline | Fixed, prunable |",
            "|---|---|---|---|---|",
            *self.rows,
            "",
        ]
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
