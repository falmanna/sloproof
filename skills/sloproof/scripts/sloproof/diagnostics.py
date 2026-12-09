"""One finding from any check, in the shape every check and the ratchet share."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Diagnostic:
    path: str
    """Relative to the app directory, with forward slashes."""
    rule: str
    message: str
    line: int | None = None
    col: int | None = None

    def __lt__(self, other: Diagnostic) -> bool:
        return self._key() < other._key()

    def _key(self) -> tuple:
        """A finding without a line or column sorts before those with one."""
        line, col = -1 if self.line is None else self.line, -1 if self.col is None else self.col
        return (self.path, self.rule, self.message, line, col)

    def where(self) -> str:
        if self.line is None:
            return self.path
        if self.col is None:
            return f"{self.path}:{self.line}"
        return f"{self.path}:{self.line}:{self.col}"


class ToolError(Exception):
    """A check could not run: its tool is missing, crashed, or printed nothing it understood."""


LONG_PATH = ("//?/", "\\\\?\\")
"""Windows' long-path prefix, which some tools put before an absolute path."""
PHPSTAN_CONTEXT = " (in context of "
"""What phpstan adds to a trait's path for each class that uses it: `T.php (in context of class X)`."""


def relative(path: str | os.PathLike[str], root: Path) -> str:
    """`path` relative to `root` with forward slashes; paths outside `root` stay as given."""
    path = os.fspath(path)
    for prefix in LONG_PATH:
        path = path.removeprefix(prefix)
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = root / candidate
    try:
        return candidate.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return Path(path).as_posix()
