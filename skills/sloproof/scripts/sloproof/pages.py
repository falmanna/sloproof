"""The scripts an app's HTML pages load, which no import shows: `depcruise` and `knip` count them
as used."""

from __future__ import annotations

import os
import posixpath
import re
from html.parser import HTMLParser
from itertools import islice
from pathlib import PurePosixPath
from urllib.parse import unquote, urlsplit

from . import changes
from .context import App

SCRIPT = re.compile(r"<!--.*?(?:-->|\Z)|<script\b.*?(?:</script|\Z)", re.DOTALL | re.IGNORECASE)
"""A page's comments and scripts: parsing only its scripts reads a large site in a fraction of the
time, and a script in a comment is not one."""
IMPORT = re.compile(r"""\b(?:import|from)\b\s*(?:\(\s*)?(['"])(\.{0,2}/[^'"]+)\1""")
"""An inline script's import of a file, static or dynamic; a bare name is a package's."""


def scripts(app: App) -> list[str]:
    """The app's files its pages load, relative to it."""
    found: set[str] = set()
    for page in changes.tracked(app, "*.html", "*.htm"):
        text = (app.dir / page).read_text(encoding="utf-8", errors="replace")
        for url in urls(text):
            files = (p for p in candidates(page, url) if os.path.isfile(app.dir / p))
            found.update(islice(files, 1))
    return sorted(found)


def urls(text: str) -> list[str]:
    """What a page's scripts load: each `src`, and each file an inline script imports."""
    parser = _Scripts()
    for match in SCRIPT.finditer(text):
        if not match.group().startswith("<!--"):
            parser.feed(f"{match.group()}>")
    parser.close()
    return parser.urls


class _Scripts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls: list[str] = []
        self.inline = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.inline = tag == "script"
        if self.inline and (src := dict(attrs).get("src")):
            self.urls.append(src)

    def handle_endtag(self, tag: str) -> None:
        self.inline = False

    def handle_data(self, data: str) -> None:
        if self.inline:
            self.urls += [match.group(2) for match in IMPORT.finditer(data)]


def candidates(page: str, url: str) -> list[str]:
    """Where in the app the file a page asks for may be, likeliest first. The page does not say
    which folder its server takes for `/`: it is one above the page, or the `public/` of one."""
    try:
        parts = urlsplit(url.strip())
    except ValueError:  # a template's placeholder where the host goes
        return []
    if parts.scheme or parts.netloc:
        return []
    path = unquote(parts.path)
    folders = [PurePosixPath(page).parent]
    if path.startswith("/"):
        above = PurePosixPath(page).parents
        folders = [place for folder in above for place in (folder, folder / "public")]
    found = [posixpath.normpath(f"{folder}/{path}") for folder in folders]
    return [place for place in found if not place.startswith("../")]
