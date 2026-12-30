"""The checks this package implements itself, on small apps written to a temp dir."""

import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

from sloproof.checks import (
    complexity,
    docs,
    duplication,
    flutter_layers,
    laravel_layers,
    layout,
    odoo_addons,
    opengrep,
    tools,
)
from sloproof.context import App
from sloproof.diagnostics import ToolError


def write(root: Path, files: dict[str, str]) -> None:
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(content), encoding="utf-8")


class Case(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def rules(self, diagnostics):
        return sorted((d.path, d.rule) for d in diagnostics)


class LayoutTest(Case):
    def test_long_files_and_wide_directories(self):
        files = {f"src/many/f{i}.ts": "x\n" for i in range(31)}
        files["src/long.ts"] = "x\n" * 2001
        files["src/routeTree.gen.ts"] = "x\n" * 5000
        write(self.root, files)
        found = layout.check(App(self.root, "react"))
        self.assertEqual(
            self.rules(found), [("src/long.ts", "long-file"), ("src/many", "wide-directory")]
        )

    def test_limits_and_excludes_come_from_config(self):
        write(
            self.root,
            {
                "src/a.ts": "x\n" * 11,
                "src/skip/b.ts": "x\n" * 50,
                ".sloproof/config.toml": '[layout]\nmax-lines = 10\nexclude = ["src/skip/**"]\n',
            },
        )
        self.assertEqual(
            self.rules(layout.check(App(self.root, "react"))), [("src/a.ts", "long-file")]
        )

    def test_a_check_with_no_source_to_read_fails(self):
        write(self.root, {"server/a.ts": "x\n", ".sloproof/config.toml": 'stack = "node"\n'})
        for check in (layout.check, complexity.check, duplication.check, opengrep.check):
            with self.subTest(check.__module__), self.assertRaisesRegex(ToolError, "none of src"):
                check(App(self.root, "node"))


class DepcruiseLayersTest(unittest.TestCase):
    def test_a_directory_in_two_layers_is_refused(self):
        tools.check_layers([["src/routes", "src/jobs"], ["src/services/"], ["src/db"]])
        for layers in (
            [["src/app"], ["src/app/db"]],
            [["src/features/*/ui"], ["src/features"]],
            [["src/db"], ["src/db/"]],
            [["src/*"], ["src/db"]],
        ):
            with self.subTest(layers), self.assertRaisesRegex(ToolError, "two layers"):
                tools.check_layers(layers)


class OdooAddonsTest(Case):
    def setUp(self):
        super().setUp()
        write(
            self.root,
            {
                "addons/base_lib/__manifest__.py": "{'name': 'lib', 'depends': ['base']}",
                "addons/base_lib/models/thing.py": """
                from odoo import models
                class Thing(models.Model):
                    _name = 'lib.thing'
                    def notify(self):
                        self.env['app.note'].create({})
            """,
                "addons/app/__manifest__.py": "{'name': 'app', 'depends': ['mid']}",
                "addons/app/models/note.py": """
                from odoo import fields, models
                from odoo.addons.base_lib.models import thing
                class Note(models.Model):
                    _name = 'app.note'
                    thing_id = fields.Many2one('lib.thing')
                class Partner(models.Model):
                    _inherit = 'res.partner'
            """,
                "addons/mid/__manifest__.py": "{'name': 'mid', 'depends': ['base_lib']}",
                "addons/app/views/note.xml": '<record id="x" model="lib.thing"><field name="a" ref="mid.y"/></record>',
                "addons/base_lib/tests/test_every_addon.py": """
                \"\"\"Runs against every addon built on base_lib, such as app.\"\"\"
                ADDONS = ['mid', 'app']
                TOURS = 'addons/app/static/tests/tours'
                REPORT = 'base_lib.report_thing'
                NOT_A_NAME = 'mid_report'
            """,
                "addons/mid/models/hook.py": "LOWER = 'base_lib'\n",
                "addons/loop_a/__manifest__.py": "{'depends': ['loop_b']}",
                "addons/loop_b/__manifest__.py": "{'depends': ['loop_a']}",
            },
        )

    def test_rules(self):
        found = odoo_addons.check(App(self.root, "odoo"))
        self.assertEqual(
            self.rules(found),
            [
                ("addons/app/models/note.py", "addon-undeclared-import"),
                ("addons/base_lib/models/thing.py", "addon-dependency"),
                ("addons/base_lib/tests/test_every_addon.py", "addon-upward-name"),
                ("addons/base_lib/tests/test_every_addon.py", "addon-upward-name"),
                ("addons/base_lib/tests/test_every_addon.py", "addon-upward-name"),
                ("addons/loop_b/__manifest__.py", "addon-cycle"),
            ],
        )
        named = [d.message.split("`")[3] for d in found if d.rule == "addon-upward-name"]
        self.assertEqual(sorted(named), ["app", "app", "mid"])
        upward = next(d for d in found if d.rule == "addon-dependency")
        self.assertIn("`base_lib` uses model `app.note` from `app`", upward.message)
        self.assertEqual(upward.line, 6)

    def test_a_manifest_that_cannot_be_read_is_named(self):
        write(self.root, {"addons/mid/__manifest__.py": "{'depends': [}"})
        with self.assertRaisesRegex(ToolError, r"mid[\\/]__manifest__\.py cannot be read"):
            odoo_addons.check(App(self.root, "odoo"))


class FlutterLayersTest(Case):
    def test_an_app_names_its_own_layout(self):
        write(
            self.root,
            {
                "pubspec.yaml": "name: demo\n",
                ".sloproof/config.toml": (
                    '[flutter]\nfeatures = "lib/modules"\nbelow = ["lib/common"]\n'
                    'layers = [["presentation"], ["domain"], ["infrastructure"]]\n'
                ),
                "lib/common/x.dart": "import 'package:demo/modules/auth/domain/a.dart';\n",
                "lib/modules/auth/infrastructure/r.dart": (
                    "import 'package:demo/modules/auth/presentation/p.dart';\n"
                ),
                "lib/modules/auth/domain/a.dart": "import 'package:flutter/material.dart';\n",
            },
        )
        found = flutter_layers.check(App(self.root, "flutter"))
        self.assertEqual(
            self.rules(found),
            [
                ("lib/common/x.dart", "core-not-to-features"),
                ("lib/modules/auth/domain/a.dart", "cubit-not-to-flutter"),
                ("lib/modules/auth/infrastructure/r.dart", "layer-direction"),
            ],
        )

    def test_rules(self):
        write(
            self.root,
            {
                "pubspec.yaml": "name: demo\n",
                ".sloproof/config.toml": (
                    '[flutter.feature-imports]\ndashboard = ["orders"]\n'
                    '[flutter.seams]\n"package:dio/" = ["lib/core/network/", "/data/"]\n'
                ),
                "lib/core/network/client.dart": "import 'package:dio/dio.dart';\n",
                "lib/core/util.dart": "import 'package:demo/features/auth/cubit/auth_cubit.dart';\n",
                "lib/features/auth/cubit/auth_cubit.dart": (
                    "import 'package:flutter/foundation.dart';\n"
                    "import 'package:flutter/material.dart';\n"
                    "import '../ui/login_page.dart';\n"
                ),
                "lib/features/auth/ui/login_page.dart": (
                    "import 'package:demo/features/auth/data/auth_repository.dart';\n"
                    "import '../data/models/user.dart';\n"
                    "import 'package:dio/dio.dart';\n"
                    "// import 'package:demo/features/orders/ui/x.dart';\n"
                ),
                "lib/features/dashboard/ui/home.dart": "import 'package:demo/features/orders/data/models/o.dart';\n",
                "lib/features/orders/ui/list.dart": "import 'package:demo/features/auth/cubit/auth_cubit.dart';\n",
            },
        )
        found = flutter_layers.check(App(self.root, "flutter"))
        self.assertEqual(
            self.rules(found),
            [
                ("lib/core/util.dart", "core-not-to-features"),
                ("lib/features/auth/cubit/auth_cubit.dart", "cubit-not-to-flutter"),
                ("lib/features/auth/cubit/auth_cubit.dart", "layer-direction"),
                ("lib/features/auth/ui/login_page.dart", "seam"),
                ("lib/features/auth/ui/login_page.dart", "ui-not-to-repository"),
                ("lib/features/orders/ui/list.dart", "no-cross-feature"),
            ],
        )


class LaravelLayersTest(Case):
    def test_rules(self):
        write(
            self.root,
            {
                "composer.json": '{"autoload": {"psr-4": {"App\\\\": "app/"}}}',
                ".sloproof/config.toml": (
                    '[laravel.seams]\n"Illuminate\\\\Support\\\\Facades\\\\Storage" = ["app/Services/Storage/"]\n'
                ),
                "app/Models/User.php": (
                    "<?php\ndeclare(strict_types=1);\nnamespace App\\Models;\n"
                    "use App\\Http\\Requests\\UserRequest;\n"
                ),
                "app/Services/Storage/Files.php": (
                    "<?php\ndeclare(strict_types=1);\nnamespace App\\Services\\Storage;\n"
                    "use Illuminate\\Support\\Facades\\Storage;\n"
                ),
                "app/Http/Controllers/UserController.php": (
                    "<?php\ndeclare(strict_types=1);\nnamespace App\\Http\\Controllers;\n"
                    "// Storage::disk('x') in a comment is not a use\n"
                    "class UserController {\n"
                    "  public function store($request) { $request->validate([]); DB::table('u'); Storage::put('a', 'b'); }\n"
                    "}\n"
                ),
                "app/Jobs/SendMail.php": (
                    "<?php\nnamespace App\\Jobs;\nuse App\\Services\\Mail\\Mailer;\n"
                ),
                "app/Services/Mail/Mailer.php": (
                    "<?php\ndeclare(strict_types=1);\nnamespace App\\Services\\Mail;\nuse App\\Jobs\\SendMail;\n"
                ),
                "app/Services/Billing.php": (
                    "<?php\ndeclare(strict_types=1);\nnamespace App\\Services;\n"
                    "use App\\Models\\{Invoice, Line as InvoiceLine};\n"
                    "use App\\Http\\Requests\\{StoreRequest as Store};\n"
                ),
                "app/Services/Orders.php": (
                    "<?php\ndeclare(strict_types=1);\nnamespace App\\Services;\n"
                    "use App\\Models\\Order, App\\Http\\Kernel;\n"
                ),
                "app/Http/Controllers/ExportController.php": (
                    "<?php\ndeclare(strict_types=1);\nnamespace App\\Http\\Controllers;\n"
                    "class ExportController {\n"
                    "  private array $headers = ['Accept' => 'text/csv, */*', 'X' => '#1 // not a comment'];\n"
                    "  public function store() { $this->validate(request(), []); }\n"
                    "  /** the export */\n"
                    "  public function show() { return DB::table('e')->get(); }\n"
                    "}\n"
                ),
            },
        )
        found = laravel_layers.check(App(self.root, "laravel"))
        self.assertEqual(
            self.rules(found),
            [
                ("app/Http/Controllers/ExportController.php", "controller-queries"),
                ("app/Http/Controllers/ExportController.php", "controller-validates"),
                ("app/Http/Controllers/UserController.php", "controller-queries"),
                ("app/Http/Controllers/UserController.php", "controller-validates"),
                ("app/Http/Controllers/UserController.php", "seam"),
                ("app/Jobs/SendMail.php", "strict-types"),
                ("app/Models/User.php", "layer-direction"),
                ("app/Services/Billing.php", "layer-direction"),
                ("app/Services/Orders.php", "layer-direction"),
            ],
        )


SKILL = "---\nname: {name}\ndescription: Use when testing.\n---\n\n# Skill\n"


class DocsTest(Case):
    def test_docs_outside_a_facts_homes(self):
        write(
            self.root,
            {
                "README.md": "x",
                "AGENTS.md": "x",
                "apps/api/CLAUDE.md": "@AGENTS.md",
                "apps/api/README.md": "x",
                ".github/pull_request_template.md": "x",
                ".claude/skills/a/SKILL.md": SKILL.format(name="a"),
                ".agents/skills/a/references/x.md": "x",
                "apps/web/.claude/rules/api.md": "x",
                "apps/web/.claude/CLAUDE.md": "@../AGENTS.md",
                "skills/b/SKILL.md": SKILL.format(name="b"),
                ".claude/plans/migration.md": "x",
                "docs/skills/notes.md": "x",
                "docs/plan.md": "x",
                "docs/api/contract.md": "x",
                "apps/api/LESSONS.md": "x",
                ".sloproof/config.toml": '[docs]\nkeep = ["docs/api/*.md"]\n',
            },
        )
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(["git", "add", "."], cwd=self.root, check=True)
        write(self.root, {"NEW.md": "not added yet", ".gitignore": "MINE.md", "MINE.md": "x"})
        (self.root / "docs/plan.md").unlink()
        self.assertEqual(
            self.rules(docs.check(App(self.root, "platform"))),
            [
                (".claude/plans/migration.md", "stray-doc"),
                ("NEW.md", "stray-doc"),
                ("apps/api/LESSONS.md", "stray-doc"),
                ("docs/skills/notes.md", "stray-doc"),
            ],
        )

    def test_a_skill_an_agent_cannot_load(self):
        long = "Use when testing. " * 60
        write(
            self.root,
            {
                ".claude/skills/good/SKILL.md": (
                    "---\nname: good\ndescription: >-\n  Use when\n  testing.\nmetadata:\n"
                    "  version: 1\n---\n"
                ),
                ".claude/skills/renamed/SKILL.md": SKILL.format(name="other"),
                ".agents/skills/Bad_Name/SKILL.md": SKILL.format(name="Bad_Name"),
                "apps/web/.claude/skills/bare/SKILL.md": "# Bare\n\nNo front matter.\n",
                "skills/quiet/SKILL.md": "---\nname: quiet\n---\n",
                "skills/wordy/SKILL.md": f"---\nname: wordy\ndescription: {long}\n---\n",
                ".claude/skills/pinned/SKILL.md": "x",
                "skills-lock.json": '{"skills": {"pinned": {}}}',
            },
        )
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(["git", "add", "."], cwd=self.root, check=True)
        found = docs.check(App(self.root, "platform"))
        self.assertEqual(
            self.rules(found),
            [
                (".agents/skills/Bad_Name/SKILL.md", "skill-invalid"),
                (".claude/skills/renamed/SKILL.md", "skill-invalid"),
                ("apps/web/.claude/skills/bare/SKILL.md", "skill-invalid"),
                ("skills/quiet/SKILL.md", "skill-invalid"),
                ("skills/wordy/SKILL.md", "skill-invalid"),
            ],
        )
        self.assertIn("1024", found[-1].message)


if __name__ == "__main__":
    unittest.main()
