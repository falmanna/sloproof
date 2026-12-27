import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sloproof import changes, suites
from sloproof.cli import main
from sloproof.context import App
from sloproof.diagnostics import ToolError

RECORD = "import sys; open('ran.txt', 'a').write(' '.join(sys.argv[1:]) + chr(10))"
"""A suite command that writes the arguments it was given to ran.txt."""


def suite(**given):
    keys = {"name": "unit", "dir": ".", "command": ("run",), "paths": ("tests/**",), "apps": (".",)}
    return suites.Suite(**{**keys, **given})


class InvocationsTest(unittest.TestCase):
    def test_all_parts_run_the_whole_suite(self):
        self.assertEqual(suites.invocations(suite(parts=("{part}",)), None, ["a"]), [["run"]])

    def test_each_part_is_an_argument_or_one_joined_with_join(self):
        positional = suite(parts=("tests/{part}",))
        self.assertEqual(
            suites.invocations(positional, {"users", "orders"}, []),
            [["run", "tests/orders", "tests/users"]],
        )
        odoo = suite(parts=("--test-tags", "/{part}"), join=",")
        self.assertEqual(
            suites.invocations(odoo, {"sale_x", "stock_y"}, []),
            [["run", "--test-tags", "/sale_x,/stock_y"]],
        )

    def test_files_run_apart_from_the_parts(self):
        both = suite(parts=("--grep", "@{part}"), join="|", files=("{file}",))
        self.assertEqual(
            suites.invocations(both, {"orders"}, ["e2e/b.spec.ts", "e2e/a.spec.ts"]),
            [["run", "--grep", "@orders"], ["run", "e2e/a.spec.ts", "e2e/b.spec.ts"]],
        )

    def test_what_the_suite_cannot_pick_runs_it_whole(self):
        self.assertEqual(suites.invocations(suite(), {"orders"}, []), [["run"]])
        self.assertEqual(suites.invocations(suite(parts=("{part}",)), set(), ["x"]), [["run"]])


class PicksTest(unittest.TestCase):
    def test_a_path_picks_the_tests_under_it(self):
        vitest = suite(parts=("src/features/{part}",))
        test = suites.TestFile("src/features/auth/login.test.ts", "", "auth")
        self.assertTrue(suites.picks(vitest, "auth", test))
        elsewhere = suites.TestFile("src/lib/auth/token.test.ts", "auth", None)
        self.assertFalse(suites.picks(vitest, "auth", elsewhere))

    def test_an_option_picks_by_text_or_by_where_the_test_sits(self):
        odoo = suite(parts=("--test-tags", "/{part}"), join=",")
        test = suites.TestFile("addons/sale_x/tests/test_a.py", "", "sale_x")
        self.assertTrue(suites.picks(odoo, "sale_x", test))
        self.assertFalse(suites.picks(odoo, "stock_y", test))
        grep = suite(parts=("--grep=@{part}",))
        tagged = suites.TestFile("e2e/pay.spec.ts", "test('pays @billing')", None)
        self.assertTrue(suites.picks(grep, "billing", tagged))
        self.assertFalse(suites.picks(grep, "orders", tagged))


class PartsTest(unittest.TestCase):
    """Which part of an app, a feature or an addon, a changed file is in."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def parts(self, config, *paths):
        """The part of an app with this config that each path is in."""
        file = self.root / ".sloproof/config.toml"
        file.parent.mkdir(exist_ok=True)
        file.write_text(config, encoding="utf-8")
        layout = changes.part_layout(App(self.root, "platform"))
        return [changes.part_of(path, layout) for path in paths]

    def test_parts_name_the_features(self):
        found = self.parts('stack = "react"\n', "src/features/orders/list.ts", "src/a.ts")
        self.assertEqual(found, ["orders", None])

    def test_part_patterns_take_the_first_that_matches(self):
        config = 'stack = "react"\n[react]\nfeatures = ["src/modules/admin/*", "src/modules/*"]\n'
        found = self.parts(config, "src/modules/admin/users/a.ts", "src/modules/billing/b.ts")
        self.assertEqual(found, ["admin/users", "billing"], "named below what the patterns share")

    def test_shared_code_among_the_features_is_in_none(self):
        config = (
            'stack = "react"\n[react]\nfeatures = ["src/management/*", "src/*"]\n'
            'shared = ["src/management/shared", "src/layout"]\n'
        )
        paths = (
            "src/management/users/a.ts",
            "src/management/shared/api.ts",
            "src/layout/Shell.tsx",
        )
        self.assertEqual(self.parts(config, *paths), ["management/users", None, None])

    def test_the_stacks_shared_code_is_no_feature(self):
        config = 'stack = "react"\n[react]\nfeatures = "src"\n'
        found = self.parts(config, "src/orders/a.ts", "src/components/Button.tsx")
        self.assertEqual(found, ["orders", None])

    def test_odoo_parts_are_its_addons_wherever_they_are(self):
        for addon in ("addons/sale_x", "custom/stock_x"):
            manifest = self.root / addon / "__manifest__.py"
            manifest.parent.mkdir(parents=True)
            manifest.write_text("{}\n", encoding="utf-8")
        paths = ("addons/sale_x/models.py", "custom/stock_x/models.py", "addons/scripts/load.py")
        self.assertEqual(self.parts('stack = "odoo"\n', *paths), ["sale_x", "stock_x", None])
        config = 'stack = "odoo"\n[odoo]\naddons = ["addons"]\n'
        self.assertEqual(self.parts(config, *paths), ["sale_x", None, None])

    def test_a_stack_without_features_has_no_parts(self):
        self.assertEqual(self.parts('stack = "laravel"\n', "app/Models/Order.php"), [None])


class DeclaredTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "apps/api/.sloproof").mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def declare(self, text):
        (self.root / "apps/api/.sloproof/config.toml").write_text(text, encoding="utf-8")
        return suites.declared(self.root / "apps/api", self.root)

    def test_dir_is_the_apps_unless_given_and_the_app_is_what_it_tests(self):
        unit, e2e = self.declare(
            '[[tests]]\nname = "unit"\ncommand = ["vendor/bin/pest"]\npaths = ["tests/**"]\n'
            '[[tests]]\nname = "e2e"\ndir = "../../e2e"\ncommand = ["npx", "playwright", "test"]\n'
            'paths = ["**/*.spec.ts"]\napps = ["apps/api", "apps/web"]\n'
        )
        self.assertEqual((unit.dir, unit.apps), ("apps/api", ("apps/api",)))
        self.assertEqual((e2e.dir, e2e.apps), ("e2e", ("apps/api", "apps/web")))
        self.assertEqual(e2e.owns("e2e/orders/list.spec.ts"), "orders/list.spec.ts")
        self.assertIsNone(unit.owns("apps/api/app/Order.php"))

    def test_every_push_is_for_a_suite_that_runs_in_its_apps_checks(self):
        unit = '[[tests]]\nname = "u"\ncommand = ["x"]\npaths = ["t"]\nevery-push = true\n'
        self.assertTrue(self.declare(unit)[0].every_push)
        for needs in ('services = ["db"]', 'browsers = ["chromium"]', 'dir = "../../e2e"'):
            with self.subTest(needs), self.assertRaisesRegex(ToolError, "needs no `services`"):
                self.declare(f"{unit}{needs}\n")
        with self.assertRaisesRegex(ToolError, "true or false"):
            self.declare(unit.replace("true", '"yes"'))

    def test_related_needs_a_source_argument(self):
        with self.assertRaisesRegex(ToolError, "holding {source}"):
            self.declare('[[tests]]\nname = "u"\ncommand = ["x"]\npaths = ["t"]\nrelated = ["x"]\n')

    def test_covers_name_files_per_part_and_need_a_way_to_pick_it(self):
        entry = '[[tests]]\nname = "u"\ncommand = ["x"]\npaths = ["t"]\n'
        covers = '[tests.covers]\norders = ["apps/api/app/**"]\n'
        found = self.declare(entry + 'parts = ["{part}"]\n' + covers)
        self.assertEqual(found[0].covers, (("orders", ("apps/api/app/**",)),))
        with self.assertRaisesRegex(ToolError, "`covers` needs `parts`"):
            self.declare(entry + covers)
        with self.assertRaisesRegex(ToolError, "`orders` is a list of strings"):
            self.declare(entry + 'parts = ["{part}"]\n[tests.covers]\norders = "x"\n')

    def test_a_suite_without_a_command_or_paths_is_refused(self):
        with self.assertRaisesRegex(ToolError, "`command` is required"):
            self.declare('[[tests]]\nname = "unit"\npaths = ["tests/**"]\n')
        with self.assertRaisesRegex(ToolError, "`paths` is a list of strings"):
            self.declare('[[tests]]\nname = "unit"\ncommand = ["x"]\npaths = "tests/**"\n')
        with self.assertRaisesRegex(ToolError, "outside the repository"):
            self.declare(
                '[[tests]]\nname = "u"\ncommand = ["x"]\npaths = ["t"]\ndir = "../../.."\n'
            )


class ChangedTest(unittest.TestCase):
    """`sp test --changed`: what of each suite the change reaches."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.write("apps/web/.sloproof/config.toml", 'stack = "react"\n')
        self.write("apps/web/src/features/orders/list.ts", "x\n")
        self.write("apps/web/src/features/orders/list.test.ts", "x\n")
        self.write("apps/web/src/features/users/form.ts", "x\n")
        self.write("apps/web/src/features/users/form.test.ts", "x\n")
        self.write("apps/web/src/features/billing/pay.ts", "x\n")
        self.write("apps/web/src/lib/http.ts", "x\n")
        self.write("apps/api/main.py", "x\n")
        self.write("e2e/orders.spec.ts", "// @orders\n")
        self.write("e2e/fixtures.ts", "x\n")
        self.git("init", "-q", "-b", "main")
        self.git("add", "-A")
        self.git("commit", "-qm", "base")
        self.git("checkout", "-qb", "change")
        hidden = {"GITHUB_BASE_REF": "", "GITHUB_OUTPUT": "", "SLOPROOF_BASE": "main"}
        self.env = mock.patch.dict(os.environ, hidden)
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def write(self, path, text):
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).write_text(text, encoding="utf-8")

    def git(self, *args):
        identity = ["-c", "user.email=t@t", "-c", "user.name=t"]
        subprocess.run(["git", *identity, *args], cwd=self.root, check=True)

    def on_base(self):
        """Commits what is written to the base, under the change."""
        self.git("checkout", "-q", "main")
        self.git("add", "-A")
        self.git("commit", "-qm", "base")
        self.git("checkout", "-qB", "change")

    def plan(self, **given):
        keys = {"dir": "apps/web", "apps": ("apps/web",), "paths": ("src/**/*.test.ts",)}
        return suites.plan(suite(**{**keys, **given}), self.root, changed=True)

    def test_a_change_elsewhere_runs_nothing(self):
        self.write("apps/api/main.py", "y\n")
        self.assertEqual(self.plan(), [])

    def test_reached_tells_the_workflow_which_suites_to_run(self):
        self.git("checkout", "-q", "main")
        self.write(
            "apps/web/.sloproof/config.toml",
            'stack = "react"\n[[tests]]\nname = "vitest"\ncommand = ["x"]\npaths = ["src/**"]\n'
            '[[tests]]\nname = "e2e"\ndir = "../../e2e"\ncommand = ["x"]\npaths = ["*.ts"]\n',
        )
        self.git("add", "-A")
        self.git("commit", "-qm", "suites")
        self.git("checkout", "-qB", "change")
        self.write("e2e/orders.spec.ts", "y\n")
        output = self.root / "github-output"
        with (
            mock.patch.dict(os.environ, {"GITHUB_OUTPUT": str(output)}),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(main(["test", str(self.root / "apps/web"), "--reached"]), 0)
        self.assertEqual(output.read_text(encoding="utf-8"), "vitest=false\ne2e=true\n")

    def test_a_part_runs_its_tests_and_shared_code_runs_them_all(self):
        picks = {"parts": ("src/features/{part}",), "files": ("{file}",)}
        self.write("apps/web/src/features/users/form.ts", "y\n")
        self.assertEqual(self.plan(**picks), [["run", "src/features/users"]])
        self.assertEqual(self.plan(), [["run"]], "a suite that cannot pick a part runs whole")
        self.write("apps/web/src/lib/http.ts", "y\n")
        self.assertEqual(self.plan(**picks), [["run"]])

    def test_a_changed_test_runs_with_its_part_or_alone(self):
        self.write("apps/web/src/features/orders/list.test.ts", "y\n")
        self.assertEqual(
            self.plan(parts=("src/features/{part}",), files=("{file}",)),
            [["run", "src/features/orders"]],
            "its part's tests",
        )
        self.assertEqual(
            self.plan(parts=("tests/{part}",), files=("{file}",)),
            [["run", "src/features/orders/list.test.ts"]],
            "a part's run that would not pick it",
        )
        self.assertEqual(
            self.plan(files=("{file}",)), [["run", "src/features/orders/list.test.ts"]]
        )

    def test_an_app_without_parts_runs_its_suite_whole_but_a_changed_test_alone(self):
        self.write("apps/api/.sloproof/config.toml", 'stack = "laravel"\n')
        self.write("apps/api/tests/Feature/OrderTest.php", "x\n")
        self.on_base()
        api = {
            "dir": "apps/api",
            "apps": ("apps/api",),
            "paths": ("tests/**",),
            "parts": ("tests/{part}",),
            "files": ("{file}",),
        }
        self.write("apps/api/tests/Feature/OrderTest.php", "y\n")
        self.assertEqual(self.plan(**api), [["run", "tests/Feature/OrderTest.php"]])
        self.write("apps/api/app/Order.php", "y\n")
        self.assertEqual(self.plan(**api), [["run"]])

    def test_a_suite_outside_the_apps_it_tests(self):
        e2e = {"dir": "e2e", "apps": ("apps/web", "apps/api"), "paths": ("**/*.ts",)}
        picks = {"parts": ("--grep", "@{part}"), "join": "|", "files": ("{file}",)}
        self.write("apps/web/src/features/orders/list.ts", "y\n")
        self.assertEqual(self.plan(**e2e, **picks), [["run", "--grep", "@orders"]])
        self.git("checkout", "-q", "--", ".")
        self.write("e2e/orders.spec.ts", "// @orders y\n")
        self.assertEqual(self.plan(**e2e, **picks), [["run", "orders.spec.ts"]])
        self.write("e2e/fixtures.ts", "y\n")
        self.assertEqual(self.plan(**e2e, **picks), [["run"]], "a fixture every test reads")
        self.git("checkout", "-q", "--", ".")
        self.write("apps/api/main.py", "y\n")
        self.assertEqual(self.plan(**e2e, **picks), [["run"]], "an app with no parts")

    def test_a_part_no_test_covers_is_skipped(self):
        e2e = {"dir": "e2e", "apps": ("apps/web",), "paths": ("**/*.ts",)}
        self.write("apps/web/src/features/users/form.ts", "y\n")
        self.write("apps/web/src/features/billing/pay.ts", "y\n")
        self.assertEqual(self.plan(**e2e, parts=("--grep", "@{part}")), [], "no test is tagged")
        self.assertEqual(
            self.plan(parts=("src/features/{part}",)),
            [["run", "src/features/users"]],
            "a folder of tests",
        )
        self.write("apps/web/src/features/orders/list.ts", "y\n")
        self.assertEqual(
            self.plan(**e2e, parts=("--grep=@{part}",)), [["run", "--grep=@orders"]], "tagged"
        )
        self.write("e2e/billing.spec.ts", "// @billing\n")
        self.assertEqual(
            self.plan(**e2e, parts=("--grep", "@{part}"), join="|", files=("{file}",)),
            [["run", "--grep", "@billing|@orders"], ["run", "billing.spec.ts"]],
            "a new test counts",
        )

    def test_a_part_counts_as_tested_only_where_its_run_picks_a_test(self):
        self.write("apps/web/src/lib/billing/rates.test.ts", "// billing @billing\n")
        self.write("apps/web/e2e/billing/pay.spec.ts", "// src/features/billing\n")
        self.on_base()
        self.write("apps/web/src/features/billing/pay.ts", "y\n")
        self.assertEqual(self.plan(parts=("src/features/{part}",)), [], "a folder of its name")
        e2e = {"paths": ("e2e/**",), "parts": ("--grep", "@{part}")}
        self.assertEqual(self.plan(**e2e), [], "a folder of its name, untagged")
        self.write("apps/web/e2e/billing/pay.spec.ts", "// @billing\n")
        self.assertEqual(
            self.plan(**e2e, files=("{file}",)),
            [["run", "--grep", "@billing"], ["run", "e2e/billing/pay.spec.ts"]],
            "tagged",
        )

    def test_parts_in_two_places_keep_their_paths_as_names(self):
        self.write(
            "apps/web/.sloproof/config.toml",
            'stack = "react"\n[react]\nfeatures = ["src/management/*", "src/companies/*"]\n',
        )
        self.write("apps/web/src/management/dashboard/view.ts", "x\n")
        self.write("apps/web/src/management/dashboard/view.test.ts", "x\n")
        self.write("apps/web/src/companies/dashboard/view.ts", "x\n")
        self.write("apps/web/src/companies/dashboard/view.test.ts", "x\n")
        self.on_base()
        self.write("apps/web/src/management/dashboard/view.ts", "y\n")
        self.assertEqual(self.plan(parts=("src/{part}",)), [["run", "src/management/dashboard"]])

    def test_sloproofs_own_files_reach_no_test_unless_they_change_the_suite(self):
        entry = '[[tests]]\nname = "unit"\ncommand = ["run"]\npaths = ["src/**/*.test.ts"]\n'
        self.write("apps/web/.sloproof/config.toml", f'stack = "react"\n{entry}')
        self.on_base()
        self.write("apps/web/.sloproof/react.complexity.baseline.json", "{}\n")
        self.write(
            "apps/web/.sloproof/config.toml", f'stack = "react"\n[checks]\nskip = []\n{entry}'
        )
        unit = suites.declared(self.root / "apps/web", self.root)[0]
        self.assertEqual(suites.plan(unit, self.root, changed=True), [])
        self.write(
            "apps/web/.sloproof/config.toml", f'stack = "react"\n{entry}files = ["{{file}}"]\n'
        )
        unit = suites.declared(self.root / "apps/web", self.root)[0]
        self.assertEqual(suites.plan(unit, self.root, changed=True), [["run"]])

    def test_a_suites_watch_reaches_it_alone(self):
        self.write("apps/api/main.py", "y\n")
        self.assertEqual(self.plan(), [])
        self.assertEqual(self.plan(watch=("apps/api/**",)), [["run"]])

    def test_code_outside_the_parts_runs_the_tests_related_to_it(self):
        related = {"parts": ("src/features/{part}",), "related": ("rel", "{source}")}
        self.write("apps/web/src/lib/http.ts", "y\n")
        self.write("apps/web/src/features/users/form.ts", "y\n")
        self.assertEqual(
            self.plan(**related),
            [["run", "src/features/users"], ["rel", "src/lib/http.ts"]],
        )
        self.assertEqual(
            self.plan(related=("rel", "{source}")),
            [["rel", "src/features/users/form.ts", "src/lib/http.ts"]],
            "with no way to pick a part, its code too",
        )
        self.write("apps/web/vite.config.ts", "x\n")
        self.assertEqual(self.plan(**related), [["run"]], "a config beside the code")

    def covered(self, **given):
        """What runs of an E2E suite that says which files its flows rely on, and what it said."""
        keys = {
            "dir": "e2e",
            "apps": ("apps/web", "apps/api"),
            "paths": ("**/*.ts",),
            "parts": ("--grep", "@{part}"),
            "join": "|",
            "covers": (
                ("orders", ("apps/api/app/*/Order*", "packages/money/**")),
                ("billing", ("apps/api/app/*/Invoice*", "packages/money/**")),
            ),
        }
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            return self.plan(**{**keys, **given}), out.getvalue()

    def test_covers_link_code_anywhere_to_the_tests_of_its_parts(self):
        self.write("e2e/billing.spec.ts", "// @billing\n")
        self.on_base()
        self.write("apps/api/app/Services/OrderService.php", "y\n")
        self.assertEqual(self.covered()[0], [["run", "--grep", "@orders"]], "a layer's file")
        self.write("packages/money/round.ts", "y\n")
        self.assertEqual(
            self.covered()[0], [["run", "--grep", "@billing|@orders"]], "code of two parts"
        )
        self.write("apps/web/src/features/users/form.ts", "y\n")
        self.write("apps/api/tests/Order/OrderTest.php", "y\n")
        self.assertEqual(
            self.covered()[0],
            [["run", "--grep", "@billing|@orders"]],
            "a feature with no test, and another suite's test",
        )

    def test_code_no_part_covers_runs_nothing_and_is_named(self):
        self.write("apps/web/src/lib/http.ts", "y\n")
        self.write("apps/api/app/Services/UserService.php", "y\n")
        runs, said = self.covered()
        self.assertEqual(runs, [])
        self.assertIn("apps/api/app/Services/UserService.php, apps/web/src/lib/http.ts", said)
        self.assertEqual(self.covered(covers=())[0], [["run"]], "without covers, everything")
        self.assertEqual(
            self.covered(watch=("apps/web/src/lib/**",))[0], [["run"]], "what every test uses"
        )

    def test_code_no_part_covers_is_a_notice_in_github(self):
        self.write("apps/web/src/lib/http.ts", "y\n")
        with mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "true"}):
            _, said = self.covered()
        self.assertRegex(
            said, r"(?m)^::notice title=.*::runs no test for apps/web/src/lib/http\.ts"
        )

    def test_what_every_test_reads_runs_a_suite_with_covers_whole(self):
        for path in ("e2e/fixtures.ts", "apps/api/composer.lock", "package-lock.json"):
            with self.subTest(path):
                self.write(path, "y\n")
                self.assertEqual(self.covered()[0], [["run"]])
                self.git("stash", "-qu")

    def test_a_suite_inside_one_of_its_apps_reads_each_file_by_its_own_app(self):
        inside = {
            "dir": "apps/web",
            "apps": ("apps/web", "apps/api"),
            "paths": ("e2e/**",),
            "parts": ("--grep", "@{part}"),
        }
        self.write("apps/web/e2e/orders.spec.ts", "// @orders\n")
        self.on_base()
        self.write("apps/web/src/features/orders/list.ts", "y\n")
        self.assertEqual(self.plan(**inside), [["run", "--grep", "@orders"]])

    def test_covers_place_a_flows_own_fixture(self):
        self.write("e2e/orders/seed.ts", "y\n")
        self.assertEqual(
            self.covered(covers=(("orders", ("e2e/orders/**",)),))[0],
            [["run", "--grep", "@orders"]],
        )

    def test_a_deleted_test_leaves_nothing_to_run(self):
        (self.root / "apps/web/src/features/orders/list.test.ts").unlink()
        self.assertEqual(self.plan(files=("{file}",)), [])


class RunTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.config = self.root / ".sloproof/config.toml"
        self.config.parent.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)

    def tearDown(self):
        self.tmp.cleanup()

    def declare(self, *entries):
        self.config.write_text("".join(f"[[tests]]\n{e}\n" for e in entries), encoding="utf-8")

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["test", str(self.root), *args])
        return code, out.getvalue() + err.getvalue()

    def test_each_suite_runs_and_a_failing_one_fails_the_run(self):
        command = f"command = [{sys.executable!r}, '-c', {RECORD!r}, 'ok']"
        self.declare(
            f'name = "unit"\n{command}\npaths = ["tests/**"]',
            f"name = \"broken\"\ncommand = [{sys.executable!r}, '-c', 'raise SystemExit(3)']\n"
            'paths = ["e2e/**"]',
        )
        code, out = self.run_cli()
        self.assertEqual(code, 1)
        self.assertIn("✔ unit: passed\n✘ broken: failed", out)
        self.assertEqual((self.root / "ran.txt").read_text(encoding="utf-8"), "ok\n")
        self.assertEqual(self.run_cli("--suite", "unit")[0], 0)

    def test_no_suite_or_a_missing_program_cannot_pass(self):
        code, out = self.run_cli()
        self.assertEqual(code, 2)
        self.assertIn("declares no test suite", out)
        self.declare('name = "unit"\ncommand = ["no-such-runner-here"]\npaths = ["tests/**"]')
        self.assertEqual(
            self.run_cli(), (2, "\n▶ unit\nsloproof: `no-such-runner-here` is not installed\n")
        )
        self.assertIn("no suite e2e; the suites are unit", self.run_cli("--suite", "e2e")[1])

    def test_a_failed_run_ends_the_suite_and_leaves_its_report(self):
        with mock.patch.object(suites, "_call", side_effect=[0, 3, 0]) as call:
            code = suites._run_suite(suite(), self.root, [["part"], ["file"], ["related"]])
        self.assertEqual(code, 3)
        self.assertEqual([c.args[0] for c in call.call_args_list], [["part"], ["file"]])

    def test_services_start_in_a_project_of_their_own_and_are_removed(self):
        (self.root / "compose.yaml").write_text("services: {}\n", encoding="utf-8")
        (self.root / ".env.example").write_text("DB_PASSWORD=test\n", encoding="utf-8")
        self.declare('name = "unit"\ncommand = ["pest"]\npaths = ["tests/**"]\nservices = ["db"]')
        calls = []

        def call(command, cwd):
            calls.append(command)
            return 1 if command == ["pest"] else 0

        with mock.patch.object(suites, "_call", call):
            self.assertEqual(self.run_cli()[0], 1)
        project = ["docker", "compose", "--project-name", mock.ANY, "--env-file", ".env.example"]
        self.assertEqual(
            calls,
            [
                [*project, "up", "--detach", "--wait", "--build", "db"],
                ["pest"],
                [*project, "down", "--volumes", "--remove-orphans"],
            ],
        )
        self.assertTrue(calls[0][3].endswith("-sloproof-tests"))


if __name__ == "__main__":
    unittest.main()


class CoverageTest(unittest.TestCase):
    """The `suites` check: every test file runs in one declared suite."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        for path in (
            "apps/api/tests/OrderTest.php",
            "apps/api/vendor/x/tests/LibTest.php",
            "apps/web/src/a.test.ts",
            "e2e/tests/orders.spec.ts",
        ):
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_text("x\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def config(self, folder, text):
        (self.root / folder / ".sloproof").mkdir(parents=True, exist_ok=True)
        (self.root / folder / ".sloproof/config.toml").write_text(text, encoding="utf-8")

    def found(self):
        from sloproof.checks import suite_coverage
        from sloproof.context import App

        return sorted((d.path, d.rule) for d in suite_coverage.check(App(self.root, "platform")))

    def test_each_test_file_needs_one_suite(self):
        self.config("apps/api", 'stack = "laravel"\n')
        self.assertEqual(
            self.found(),
            [
                ("apps/api/tests/OrderTest.php", "test-not-run"),
                ("apps/web/src/a.test.ts", "test-not-run"),
                ("e2e/tests/orders.spec.ts", "test-not-run"),
            ],
            "dependencies are no tests of the repository's",
        )
        suite = '[[tests]]\nname = "{}"\ncommand = ["x"]\npaths = [{}]\n'
        self.config("apps/api", 'stack = "laravel"\n' + suite.format("pest", '"tests/**"'))
        self.config(
            "apps/web",
            'stack = "react"\n' + suite.format("vitest", '"src/**"') + suite.format("x", '"x/**"'),
        )
        self.config(".", suite.format("e2e", '"e2e/**", "apps/web/src/**"'))
        self.assertEqual(
            self.found(),
            [
                ("apps/web/.sloproof/config.toml", "suite-without-tests"),
                ("apps/web/src/a.test.ts", "test-in-two-suites"),
            ],
        )

    def test_the_links_covers_make_stay_true(self):
        for app, stack in (("apps/api", "laravel"), ("apps/web", "react")):
            tests = '[[tests]]\nname = "unit"\ncommand = ["x"]\npaths = ["**"]\n'
            self.config(app, f'stack = "{stack}"\n{tests}')
        for path, text in (
            ("e2e/tests/orders.spec.ts", "@orders"),
            ("e2e/tests/users.spec.ts", "@users"),
            ("e2e/tests/login.spec.ts", "untagged"),
            ("apps/web/src/features/users/form.ts", "x"),
            ("apps/api/app/Order.php", "x"),
        ):
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_text(text, encoding="utf-8")
        e2e = (
            '[[tests]]\nname = "e2e"\ndir = "e2e"\napps = ["apps/web", "apps/api"]\n'
            'command = ["x"]\npaths = ["tests/**"]\nparts = ["--grep", "@{part}"]\n'
        )
        self.config(".", e2e)
        self.assertEqual(self.found(), [], "without covers there is no link to keep")
        covers = '[tests.covers]\norders = ["apps/api/app/Order*", "apps/api/app/Gone*"]\n'
        self.config(".", f'{e2e}{covers}stock = ["apps/api/app/Order*"]\n')
        self.assertEqual(
            self.found(),
            [
                (".sloproof/config.toml", "cover-without-files"),
                (".sloproof/config.toml", "cover-without-tests"),
                ("e2e/tests/login.spec.ts", "test-without-cover"),
            ],
        )

    def test_the_repository_adds_test_names(self):
        (self.root / "e2e/cypress/order.cy.ts").parent.mkdir(parents=True)
        (self.root / "e2e/cypress/order.cy.ts").write_text("x\n", encoding="utf-8")
        self.config("apps/api", 'stack = "laravel"\n')
        self.assertNotIn(("e2e/cypress/order.cy.ts", "test-not-run"), self.found())
        self.config(".", '[tamper]\ntests = ["**/*.cy.ts"]\n')
        self.assertIn(("e2e/cypress/order.cy.ts", "test-not-run"), self.found())
