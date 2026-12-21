"""What a glob in a config means, the same in every section."""

from __future__ import annotations

from fnmatch import fnmatchcase


def matches(path: str, pattern: str) -> bool:
    """Whether the path is the one named, or fits the glob: `*` crosses directories, and a
    leading `**/` also matches at the top."""
    return (
        path == pattern
        or fnmatchcase(path, pattern)
        or (pattern.startswith("**/") and fnmatchcase(path, pattern[3:]))
    )
