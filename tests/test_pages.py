"""Which files an app's HTML pages load, on a small repository."""

import subprocess
import tempfile
import unittest
from pathlib import Path

from sloproof import pages
from sloproof.context import App

FILES = ("src/web/page.js", "src/page.js", "src/main.ts", "public/config.js", "src/web/a b.js")

CASES = [  # what it is, the page, what the page holds, the files it loads
    ("beside the page", "src/web/i.html", '<script src="page.js"></script>', ["src/web/page.js"]),
    ("above the page", "src/web/i.html", '<script src="../page.js"></script>', ["src/page.js"]),
    (
        "from the server's root, the nearest folder that has it",
        "src/web/admin/i.html",
        '<script src="/page.js"></script>',
        ["src/web/page.js"],
    ),
    ("from the app's root", "i.html", '<script src="/src/main.ts"></script>', ["src/main.ts"]),
    ("from public/", "i.html", '<script src="/config.js"></script>', ["public/config.js"]),
    (
        "a query, an escaped name, capitals and no quotes",
        "src/web/i.htm",
        "<SCRIPT defer SRC=a%20b.js?v=1></SCRIPT>",
        ["src/web/a b.js"],
    ),
    (
        "an inline script's imports",
        "src/web/i.html",
        '<script type="module">import { a } from "./page.js";\nawait import("/src/main.ts");</script>',
        ["src/main.ts", "src/web/page.js"],
    ),
    ("commented out", "src/web/i.html", '<!-- <script src="page.js"></script> -->', []),
    ("text, not a script", "src/web/i.html", '<p>import "./page.js"</p>', []),
    ("another host", "src/web/i.html", '<script src="//cdn.example.com/page.js"></script>', []),
    ("a template's host", "src/web/i.html", '<script src="//[{{ host }}/page.js"></script>', []),
    ("no such file", "src/web/i.html", '<script src="{{ entry }}"></script>', []),
    ("outside the app", "i.html", '<script src="../outside.js"></script>', []),
]


class PagesTest(unittest.TestCase):
    def test_the_files_a_page_loads(self):
        for what, page, html, loaded in CASES:
            with self.subTest(what), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp) / "app"
                for path, text in [*((path, "") for path in FILES), (page, html)]:
                    (root / path).parent.mkdir(parents=True, exist_ok=True)
                    (root / path).write_text(text, encoding="utf-8")
                (Path(tmp) / "outside.js").touch()
                subprocess.run(["git", "init", "-q"], cwd=tmp, check=True)
                self.assertEqual(pages.scripts(App(root, "node")), loaded)


if __name__ == "__main__":
    unittest.main()
