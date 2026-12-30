"""Each check that runs a pinned tool or Dart, run with it on a small app that breaks its rule once:
installing the tool, running it and reading its output works on this platform. Each app also
breaks the rule under a path it excludes and outside its roots, and each app's tests run again
with the app in a subfolder of its repository, where a tool that roots paths at the git root
reads the wrong files.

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

from sloproof import deslop
from sloproof.checks import complexity, duplication, opengrep, security, tools
from sloproof.context import App
from sloproof.deslop import extract
from sloproof.diagnostics import ToolError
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


def rules(found) -> set[tuple[str, str]]:
    return {(d.path, d.rule) for d in found}


class ToolTest(unittest.TestCase):
    PLACE = "."
    """Where the app sits in its git repository."""

    def make_app(self, files: dict[str, str], stack: str) -> App:
        repo = Path(tempfile.mkdtemp(prefix="es-tools-"))
        self.addCleanup(shutil.rmtree, repo, ignore_errors=True)
        root = repo / self.PLACE
        for path, text in files.items():
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        return App(root, stack)

    def assertLeftOut(self, found, *prefixes: str):
        self.assertEqual([d.path for d in found if d.path.startswith(prefixes)], [])


def in_subfolder(test: type[ToolTest]) -> type[ToolTest]:
    """The same tests with the app in a subfolder of its repository, as in a monorepo."""
    return type(test.__name__.replace("Test", "InSubfolderTest"), (test,), {"PLACE": "apps/web"})


@unittest.skipUnless(ENABLED, "set SLOPROOF_TOOL_TESTS=1 to install and run the tools")
class OdooToolsTest(ToolTest):
    def test_ruff_complexity_and_duplication(self):
        wide = COPIED_PY + "\n\ndef wide(a, b, c, d, e, f, g, h, i, j, k):\n    return a\n"
        app = self.make_app(
            {
                ".sloproof/config.toml": '[layout]\nexclude = ["addons/legacy/**"]\n',
                "addons/sale_x/models/a.py": wide,
                "addons/sale_x/models/b.py": COPIED_PY,
                "addons/sale_x/migrations/1.0/pre-migrate.py": wide,
                "addons/legacy/models/c.py": wide,
            },
            "odoo",
        )
        excluded = ("addons/legacy/", "addons/sale_x/migrations/")
        found = complexity.check(app)
        self.assertIn(("addons/sale_x/models/a.py", "PLR0913"), rules(found))
        self.assertLeftOut(found, *excluded)
        found = duplication.check(app)
        self.assertIn(("addons/sale_x/models/b.py", "duplicate-code"), rules(found))
        self.assertLeftOut(found, *excluded)
        self.assertEqual(tools.ruff(app), [])

    def test_a_file_ruff_cannot_parse_is_one_finding(self):
        app = self.make_app({"addons/old/a.py": 'print "x"\n', "addons/b.py": "x=1\n"}, "odoo")
        self.assertEqual([d.path for d in tools.ruff_format(app)], ["addons/b.py"])
        self.assertIn(("addons/old/a.py", "invalid-syntax"), rules(tools.ruff(app)))

    def test_a_config_ruff_refuses_is_no_clean_app(self):
        config = "line-length = 'wide'\n"
        app = self.make_app({".sloproof/ruff.toml": config, "addons/b.py": "x=1\n"}, "odoo")
        with self.assertRaisesRegex(ToolError, "line-length"):
            tools.ruff_format(app)


@unittest.skipUnless(ENABLED, "set SLOPROOF_TOOL_TESTS=1 to install and run the tools")
class WebToolsTest(ToolTest):
    def test_react(self):
        wide = (
            COPIED_TS
            + "\nexport const wide = (a: any, b: 1, c: 1, d: 1, e: 1, f: 1, g: 1, h: 1, i: 1, j: 1, k: 1) => a;\n"
        )
        app = self.make_app(
            {
                ".sloproof/config.toml": '[layout]\nexclude = ["src/legacy/**"]\n',
                "src/a.ts": wide,
                "src/b.ts": COPIED_TS,
                "src/legacy/old.ts": wide,
                "scripts/build.ts": wide,
            },
            "react",
        )
        found = complexity.check(app)
        self.assertIn(("src/a.ts", "max-params"), rules(found))
        self.assertLeftOut(found, "src/legacy/", "scripts/")
        found = duplication.check(app)
        self.assertIn(("src/b.ts", "duplicate-code"), rules(found))
        self.assertLeftOut(found, "src/legacy/", "scripts/")
        found = opengrep.check(app)
        self.assertIn(("src/a.ts", "explicit-any"), rules(found))
        self.assertLeftOut(found, "src/legacy/", "scripts/")

    def test_deslop_reads_an_overloaded_function_as_one_and_leaves_out_tests(self):
        app = self.make_app(
            {
                "tsconfig.json": '{"compilerOptions": {"strict": true}, "include": ["src"]}',
                "src/a/f.ts": """
                    import { g } from "../b/g";
                    export function f(x: string): string;
                    export function f(x: number): string;
                    export function f(x: string | number): string {
                      return g(String(x));
                    }
                """,
                "src/b/g.ts": """
                    import { f } from "../a/f";
                    export const g = (x: string): string => (x.length > 3 ? x : f(x.length + 1));
                """,
                "src/cart/cart.ts": """
                    export class Cart {
                      items: string[] = [];
                      add(item: string) {
                        this.items.push(item);
                        return this.items.length;
                      }
                    }
                """,
                "src/cart/cart.test.ts": """
                    import { Cart } from "./cart";
                    const cart = new Cart();
                    cart.items.push("x");
                """,
            },
            "node",
        )
        found = [(d.rule, d.path) for d in deslop.check(app)]
        self.assertEqual(found, [("module-cycle", "src/a"), ("tangle", "src/a/f.ts")])
        read = [f.path for f in extract.model(app).files]
        self.assertEqual(read, ["src/a/f.ts", "src/b/g.ts", "src/cart/cart.ts"])

    def test_deslop_takes_a_call_on_some_of_the_parameters_in_any_order_for_a_forwarder(self):
        core = "".join(
            f"export function m{i}(a: number, b: number) {{\n  return a - b + {i};\n}}\n"
            for i in range(8)
        )
        api = "".join(
            f"export function f{i}(a: number, b: number, c = 0) {{\n  return m{i}(b, a);\n}}\n"
            for i in range(8)
        )
        names = ", ".join(f"m{i}" for i in range(8))
        used = ", ".join(f"f{i}" for i in range(8))
        calls = "".join(f"  f{i}(1, 2);\n" for i in range(8))
        app = self.make_app(
            {
                "tsconfig.json": '{"compilerOptions": {"strict": true}, "include": ["src"]}',
                "src/store/core.ts": core,
                "src/store/api.ts": f'import {{ {names} }} from "./core";\n{api}',
                "src/app.ts": f'import {{ {used} }} from "./store/api";\nexport function run() {{\n{calls}}}\n',
            },
            "node",
        )
        [shallow] = [d for d in deslop.check(app) if d.rule == "shallow-module"]
        self.assertTrue(
            shallow.message.startswith("`src/store` is shallow: it shows 8 of its 8 functions")
        )

    def test_node_layers(self):
        app = self.make_app(
            {
                ".sloproof/config.toml": """
                    stack = "node"
                    [node]
                    layers = [["src/routes"], ["src/services/"], ["src/db"]]
                """,
                "src/main.ts": 'import { list } from "./routes/orders";\nlist();\n',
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

    def test_depcruise_reads_an_app_without_a_src_folder(self):
        app = self.make_app(
            {
                ".sloproof/config.toml": 'stack = "nextjs"\n[nextjs]\nsrc = "."\n',
                "app/page.tsx": 'import { a } from "../features/orders/a";\nexport default a;\n',
                "features/orders/a.ts": 'import { b } from "../users/b";\nexport const a = b;\n',
                "features/users/b.ts": "export const b = 1;\n",
                "orphan.ts": "export const o = 1;\n",
                "next.config.mjs": "export default {};\n",
                ".next/server/chunk.js": "module.exports = 1;\n",
                "dist/out.js": "module.exports = 1;\n",
            },
            "nextjs",
        )
        found = [(d.path, d.rule) for d in tools.depcruise(app)]
        self.assertEqual(
            found, [("features/orders/a.ts", "no-cross-feature"), ("orphan.ts", "no-orphans")]
        )

    def test_a_script_only_an_html_page_loads_is_used(self):
        app = self.make_app(
            {
                "package.json": '{"name": "web", "private": true, "main": "src/server.js"}',
                "src/server.js": 'import { port } from "./port.js";\nconsole.log(port);\n',
                "src/port.js": "export const port = 3000;\n",
                "src/public/index.html": '<script src="/page.js"></script>\n'
                '<script src="[a](b)+{c}.js"></script>\n'
                '<script type="module" src="menu.js"></script>\n',
                "src/public/page.js": "document.title = 'Shop';\n",
                "src/public/[a](b)+{c}.js": "document.title = 'Shop';\n",
                "src/public/menu.js": 'import { open } from "./open.js";\nopen();\n',
                "src/public/open.js": "export const open = () => {};\n",
                "src/public/old.js": "document.title = 'Old';\n",
            },
            "node",
        )
        old = "src/public/old.js"
        self.assertEqual([(d.path, d.rule) for d in tools.depcruise(app)], [(old, "no-orphans")])
        self.assertEqual([(d.path, d.rule) for d in tools.knip(app)], [(old, "files")])

    def test_depcruise_reads_packages_built_into_folders_it_skips_in_the_app(self):
        app = self.make_app(
            {
                ".sloproof/config.toml": """
                    stack = "react"
                    [react.seams]
                    bullmq = ["src/lib/queue.ts"]
                """,
                "package.json": '{"dependencies": {"bullmq": "1.0.0", "shim": "1.0.0"}}',
                "node_modules/bullmq/package.json": '{"name": "bullmq", "main": "dist/index.js"}',
                "node_modules/bullmq/dist/index.js": "exports.Queue = class {};\n",
                "node_modules/shim/package.json": '{"name": "shim", "main": "build/index.js"}',
                "node_modules/shim/build/index.js": "globalThis.shimmed = true;\n",
                "src/main.ts": 'import "./lib/queue";\nimport "./features/orders/a";\n',
                "src/lib/queue.ts": 'import { Queue } from "bullmq";\nexport const queue = new Queue();\n',
                "src/features/orders/a.ts": 'import { Queue } from "bullmq";\n'
                "export const a = new Queue();\n",
                "src/polyfills.ts": 'import "shim";\n',
            },
            "react",
        )
        found = [(d.path, d.rule) for d in tools.depcruise(app)]
        self.assertEqual(found, [("src/features/orders/a.ts", "seam")])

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
        app = self.make_app(
            {
                ".sloproof/config.toml": '[layout]\nroots = ["resources/js"]\n',
                "resources/js/pages/Page.vue": page,
                "src/pages/Page.vue": page,
            },
            "vue",
        )
        found = complexity.check(app)
        self.assertIn(("resources/js/pages/Page.vue", "complexity"), rules(found))
        self.assertLeftOut(found, "src/")
        found = opengrep.check(app)
        self.assertIn(("resources/js/pages/Page.vue", "unsafe-html-vue"), rules(found))
        self.assertLeftOut(found, "src/")

    def test_knip_keeps_its_entries_and_adds_vue_pages_and_layouts(self):
        app = self.make_app(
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
class LaravelToolsTest(ToolTest):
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
        app = self.make_app(
            {
                ".sloproof/config.toml": '[layout]\nexclude = ["app/Legacy/**"]\n',
                "app/Services/ReportService.php": service,
                "app/Legacy/ReportService.php": service,
                "database/migrations/2024_01_01_000000_report.php": service,
            },
            "laravel",
        )
        found = complexity.check(app)
        self.assertIn(("app/Services/ReportService.php", "ExcessiveParameterList"), rules(found))
        self.assertLeftOut(found, "app/Legacy/", "database/migrations/")
        found = opengrep.check(app)
        self.assertIn(("app/Services/ReportService.php", "env-outside-config"), rules(found))
        self.assertLeftOut(found, "app/Legacy/")

    def test_pint(self):
        app = self.make_app({"app/Total.php": "<?php\n$a = array(1);\n"}, "laravel")
        self.assertIn(("app/Total.php", "array_syntax"), rules(tools.pint(app)))

    def test_phpmd_measures_a_rewritten_method_as_it_is_now(self):
        # PDepend served the old method from its cache while an unchanged file extended its class.
        branches = "\n".join(f"if ($m == {i}) {{ return {i}; }}" for i in range(16))
        path = "app/Services/Label.php"
        method = "<?php\nclass Label\n{\n    public function of($m)\n    {\n%s\n    }\n}\n"
        child = "<?php\nclass ShortLabel extends Label\n{\n}\n"
        files = {path: method % f"{branches}\nreturn 0;", "app/Services/ShortLabel.php": child}
        app = self.make_app(files, "laravel")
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
class FlutterToolsTest(ToolTest):
    def test_dart_complexity(self):
        branches = "\n".join(f"  if (m == {i}) return '{i}';" for i in range(16))
        label = f"String label(int m) {{\n{branches}\n  return '';\n}}\n"
        app = self.make_app({"lib/label.dart": label, "lib/generated/label.dart": label}, "flutter")
        found = complexity.check(app)
        self.assertIn(("lib/label.dart", "complexity"), rules(found))
        self.assertLeftOut(found, "lib/generated/")

    def test_dart_format_and_analyze(self):
        app = self.make_app(
            {
                "pubspec.yaml": "name: shop\nenvironment:\n  sdk: ^3.0.0\n",
                "lib/total.dart": "int total( int a ) => 'a';\n",
            },
            "flutter",
        )
        subprocess.run(
            ["dart", "pub", "get", "--offline"], cwd=app.dir, check=True, capture_output=True
        )
        self.assertEqual(rules(tools.dart_format(app)), {("lib/total.dart", "format")})
        found = rules(tools.dart_analyze(app))
        self.assertIn(("lib/total.dart", "return_of_invalid_type"), found)

    def test_deslop_takes_a_call_on_some_of_the_parameters_in_any_order_for_a_forwarder(self):
        core = "".join(f"int m{i}(int a, int b) => a - b + {i};\n" for i in range(8))
        api = "".join(f"int f{i}(int a, int b, [int c = 0]) => m{i}(b, a);\n" for i in range(8))
        calls = "".join(f"  f{i}(1, 2);\n" for i in range(8))
        app = self.make_app(
            {
                "pubspec.yaml": "name: shop\nenvironment:\n  sdk: ^3.0.0\n",
                "lib/store/core.dart": core,
                "lib/store/api.dart": f"import 'core.dart';\n{api}",
                "lib/app.dart": f"import 'store/api.dart';\nvoid run() {{\n{calls}}}\n",
            },
            "flutter",
        )
        subprocess.run(
            ["dart", "pub", "get", "--offline"], cwd=app.dir, check=True, capture_output=True
        )
        [shallow] = [d for d in deslop.check(app) if d.rule == "shallow-module"]
        self.assertTrue(
            shallow.message.startswith("`lib/store` is shallow: it shows 8 of its 8 functions")
        )


@unittest.skipUnless(ENABLED, "set SLOPROOF_TOOL_TESTS=1 to install and run the tools")
class PlatformToolsTest(ToolTest):
    def test_actionlint_with_the_pinned_shellcheck_and_zizmor(self):
        workflow = """
        on: push
        jobs:
          a:
            runs-on: ubuntu-latest
            steps:
              - run: BUMP=patch
        """
        app = self.make_app({".github/workflows/a.yml": workflow}, "platform")
        found = tools.actionlint(app)
        self.assertIn(("shellcheck", ".github/workflows/a.yml"), {(d.rule, d.path) for d in found})
        self.assertIn("SC2209", " ".join(d.message for d in found))
        found = rules(tools.zizmor(app))
        self.assertIn((".github/workflows/a.yml", "zizmor/excessive-permissions"), found)

    def test_shellcheck(self):
        app = self.make_app({"deploy.sh": "#!/bin/sh\ncd $1\n"}, "platform")
        self.assertIn(("deploy.sh", "SC2086"), rules(tools.shellcheck(app)))

    def test_misconfig_vulnerabilities_and_secrets(self):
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
        # Built from parts, so this file holds no token for the check to find.
        token = "ghp_" + "a1B2c3D4e5F6" * 3
        app = self.make_app(
            {
                ".sloproof/config.toml": '[security]\nexclude = ["docs/samples/**"]\n',
                "Dockerfile": "FROM alpine:3.20\nRUN echo hi\n",
                "web/token.ts": f'export const token = "{token}";\n',
                "docs/samples/token.ts": f'export const token = "{token}";\n',
                "web/package-lock.json": lock,
                "docs/samples/package-lock.json": lock,
            },
            "platform",
        )
        self.assertIn(("Dockerfile", "DS-0002"), rules(security.misconfig(app)))
        found = security.vulnerabilities(app)
        self.assertIn("web/package-lock.json", {d.path for d in found})
        self.assertLeftOut(found, "docs/samples/")
        found = security.secrets(app)
        self.assertIn(("web/token.ts", "github-pat"), rules(found))
        self.assertLeftOut(found, "docs/samples/")


# The platform checks read the repository itself, so they have no subfolder case.
OdooToolsInSubfolderTest = in_subfolder(OdooToolsTest)
WebToolsInSubfolderTest = in_subfolder(WebToolsTest)
LaravelToolsInSubfolderTest = in_subfolder(LaravelToolsTest)
FlutterToolsInSubfolderTest = in_subfolder(FlutterToolsTest)


if __name__ == "__main__":
    unittest.main()
