"""Each check that runs a tool, run with that tool on a small app that breaks its rule once:
installing the tool, running it and reading its output works on this platform.

They download and install the pinned tools, so they run only with SLOPROOF_TOOL_TESTS=1
(CI sets it on Linux, macOS and Windows). A stack whose runtime is missing (PHP and Composer, Dart)
is skipped, never passed.
"""

import os
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

from sloproof.checks import complexity, duplication, opengrep, security, tools
from sloproof.context import App
from sloproof.toolchain import cache_dir

ENABLED = bool(os.environ.get("SLOPROOF_TOOL_TESTS"))

COPIED_TS = """
export function totals(rows: { price: number; qty: number; tax: number }[]) {
  let sum = 0;
  for (const row of rows) {
    const net = row.price * row.qty;
    const gross = net + net * row.tax;
    sum += Math.round(gross * 100) / 100;
  }
  return { sum, count: rows.length, average: rows.length ? sum / rows.length : 0 };
}

export function discounted(rows: { price: number; qty: number; off: number }[]) {
  let sum = 0;
  for (const row of rows) {
    const net = row.price * row.qty;
    sum += net - net * row.off;
  }
  return rows.length > 10 ? sum * 0.95 : sum;
}
"""
COPIED_PY = """
def totals(rows):
    total = 0
    for row in rows:
        net = row["price"] * row["qty"]
        gross = net + net * row["tax"]
        total += round(gross * 100) / 100
    average = total / len(rows) if rows else 0
    return {"sum": total, "count": len(rows), "average": average}


def discounted(rows):
    total = 0
    for row in rows:
        net = row["price"] * row["qty"]
        total += net - net * row["off"]
    return total * 0.95 if len(rows) > 10 else total
"""


def make_app(files: dict[str, str], stack: str) -> App:
    root = Path(tempfile.mkdtemp(prefix="es-tools-"))
    for path, text in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    return App(root, stack)


def rules(found) -> set[tuple[str, str]]:
    return {(d.path, d.rule) for d in found}


@unittest.skipUnless(ENABLED, "set SLOPROOF_TOOL_TESTS=1 to install and run the tools")
class OdooToolsTest(unittest.TestCase):
    def test_ruff_complexity_and_duplication(self):
        app = make_app(
            {
                "addons/sale_x/models/a.py": COPIED_PY
                + "\n\ndef wide(a, b, c, d, e, f, g, h, i, j, k):\n    return a\n",
                "addons/sale_x/models/b.py": COPIED_PY,
            },
            "odoo",
        )
        self.assertIn(("addons/sale_x/models/a.py", "PLR0913"), rules(complexity.check(app)))
        self.assertIn(
            ("addons/sale_x/models/b.py", "duplicate-code"), rules(duplication.check(app))
        )
        self.assertEqual(tools.ruff(app), [])


@unittest.skipUnless(ENABLED, "set SLOPROOF_TOOL_TESTS=1 to install and run the tools")
class WebToolsTest(unittest.TestCase):
    def test_react(self):
        app = make_app(
            {
                "src/a.ts": COPIED_TS
                + "\nexport const wide = (a: any, b: 1, c: 1, d: 1, e: 1, f: 1, g: 1, h: 1, i: 1, j: 1, k: 1) => a;\n",
                "src/b.ts": COPIED_TS,
            },
            "react",
        )
        self.assertIn(("src/a.ts", "max-params"), rules(complexity.check(app)))
        self.assertIn(("src/b.ts", "duplicate-code"), rules(duplication.check(app)))
        self.assertIn(("src/a.ts", "explicit-any"), rules(opengrep.check(app)))

    def test_node_layers(self):
        app = make_app(
            {
                ".sloproof/config.toml": """
                    stack = "node"
                    [node]
                    layers = [["src/routes"], ["src/services/"], ["src/db"]]
                """,
                "src/index.ts": 'import { list } from "./routes/orders";\nlist();\n',
                "src/routes/orders.ts": 'import { total } from "../services/orders";\n'
                "export const list = () => total();\n",
                "src/routes/paths.ts": 'export const ORDERS = "/orders";\n',
                "src/services/orders.ts": 'import { ORDERS } from "../routes/paths";\n'
                'import { rows } from "../db/orders";\n'
                "export const total = () => rows(ORDERS).length;\n",
                "src/db/orders.ts": "export const rows = (path: string) => [path];\n",
            },
            "node",
        )
        found = [(d.path, d.rule, d.message) for d in tools.depcruise(app)]
        self.assertEqual(
            found, [("src/services/orders.ts", "layer-direction", "imports src/routes/paths.ts")]
        )

    def test_vue(self):
        page = """
        <template>
          <div v-html="body" />
        </template>
        <script setup lang="ts">
        const props = defineProps<{ body: string; mode: number }>();
        function label(m: number) {
          if (m === 1) return "a";
          if (m === 2) return "b";
          if (m === 3) return "c";
          if (m === 4) return "d";
          if (m === 5) return "e";
          if (m === 6) return "f";
          if (m === 7) return "g";
          if (m === 8) return "h";
          if (m === 9) return "i";
          if (m === 10) return "j";
          if (m === 11) return "k";
          if (m === 12) return "l";
          if (m === 13) return "m";
          if (m === 14) return "n";
          if (m === 15) return "o";
          return "z";
        }
        </script>
        """
        app = make_app({"src/pages/Page.vue": page}, "vue")
        self.assertIn(("src/pages/Page.vue", "complexity"), rules(complexity.check(app)))
        self.assertIn(("src/pages/Page.vue", "unsafe-html-vue"), rules(opengrep.check(app)))

    def test_knip_keeps_its_entries_and_adds_vue_pages_and_layouts(self):
        app = make_app(
            {
                "package.json": '{"name": "web", "private": true, "dependencies": {"vue": "^3"}}',
                "src/pages/index.vue": """
                <script setup lang="ts">
                import UsedCard from "../components/UsedCard.vue";
                </script>
                <template><UsedCard /></template>
                """,
                "src/layouts/admin/wide.vue": "<template><slot /></template>\n",
                "src/main.ts": 'import { format } from "./format";\nconsole.log(format);\n',
                "src/format.ts": "export const format = 1;\n",
                "src/components/UsedCard.vue": "<template><p>used</p></template>\n",
                "src/components/UnusedCard.vue": "<template><p>unused</p></template>\n",
            },
            "vue",
        )
        unused = {d.path for d in tools.knip(app) if d.rule == "files"}
        self.assertEqual(unused, {"src/components/UnusedCard.vue"})


@unittest.skipUnless(ENABLED, "set SLOPROOF_TOOL_TESTS=1 to install and run the tools")
@unittest.skipUnless(shutil.which("composer"), "PHP and Composer are not installed")
class LaravelToolsTest(unittest.TestCase):
    def test_phpmd_and_opengrep(self):
        service = """
        <?php

        namespace App\\Services;

        class ReportService
        {
            public function run($a, $b, $c, $d, $e, $f, $g, $h, $i, $j, $k)
            {
                return env('REPORT_KEY');
            }
        }
        """
        app = make_app({"app/Services/ReportService.php": service}, "laravel")
        found = rules(complexity.check(app))
        self.assertIn(("app/Services/ReportService.php", "ExcessiveParameterList"), found)
        found = rules(opengrep.check(app))
        self.assertIn(("app/Services/ReportService.php", "env-outside-config"), found)

    def test_phpmd_measures_a_rewritten_method_as_it_is_now(self):
        # PDepend served the old method from its cache while an unchanged file extended its class.
        branches = "\n".join(f"if ($m == {i}) {{ return {i}; }}" for i in range(16))
        path = "app/Services/Label.php"
        method = "<?php\nclass Label\n{\n    public function of($m)\n    {\n%s\n    }\n}\n"
        child = "<?php\nclass ShortLabel extends Label\n{\n}\n"
        files = {path: method % f"{branches}\nreturn 0;", "app/Services/ShortLabel.php": child}
        app = make_app(files, "laravel")
        shared = {"SLOPROOF_CACHE": str(cache_dir())}
        with (
            tempfile.TemporaryDirectory() as pdepend,
            mock.patch.dict(os.environ, {**shared, "XDG_CACHE_HOME": pdepend}),
        ):
            self.assertIn((path, "CyclomaticComplexity"), rules(complexity.check(app)))
            (app.dir / path).write_text(method % "return $m;", encoding="utf-8")
            self.assertEqual(rules(complexity.check(app)), set())


@unittest.skipUnless(ENABLED, "set SLOPROOF_TOOL_TESTS=1 to install and run the tools")
@unittest.skipUnless(shutil.which("dart"), "Dart is not installed")
class FlutterToolsTest(unittest.TestCase):
    def test_dart_complexity(self):
        branches = "\n".join(f"  if (m == {i}) return '{i}';" for i in range(16))
        app = make_app(
            {"lib/label.dart": f"String label(int m) {{\n{branches}\n  return '';\n}}\n"}, "flutter"
        )
        self.assertIn(("lib/label.dart", "complexity"), rules(complexity.check(app)))


@unittest.skipUnless(ENABLED, "set SLOPROOF_TOOL_TESTS=1 to install and run the tools")
class PlatformToolsTest(unittest.TestCase):
    def test_actionlint_runs_the_pinned_shellcheck(self):
        workflow = """
        on: push
        jobs:
          a:
            runs-on: ubuntu-latest
            steps:
              - run: BUMP=patch
        """
        app = make_app({".github/workflows/a.yml": workflow}, "platform")
        found = tools.actionlint(app)
        self.assertIn(("shellcheck", ".github/workflows/a.yml"), {(d.rule, d.path) for d in found})
        self.assertIn("SC2209", " ".join(d.message for d in found))

    def test_misconfig_and_vulnerabilities(self):
        lock = """
        {
          "name": "web",
          "lockfileVersion": 3,
          "packages": {
            "": {"name": "web", "dependencies": {"lodash": "4.17.15"}},
            "node_modules/lodash": {"version": "4.17.15"}
          }
        }
        """
        app = make_app(
            {"Dockerfile": "FROM alpine:3.20\nRUN echo hi\n", "web/package-lock.json": lock},
            "platform",
        )
        self.assertIn(("Dockerfile", "DS-0002"), rules(security.misconfig(app)))
        self.assertIn("web/package-lock.json", {d.path for d in security.vulnerabilities(app)})


if __name__ == "__main__":
    unittest.main()
