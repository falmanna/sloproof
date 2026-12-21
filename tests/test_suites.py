import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sloproof import suites
from sloproof.cli import main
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
            self.plan(parts=("{part}",), files=("{file}",)), [["run", "orders"]], "its part's tests"
        )
        self.assertEqual(
            self.plan(files=("{file}",)), [["run", "src/features/orders/list.test.ts"]]
        )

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
        self.assertEqual(self.plan(parts=("{part}",)), [["run", "users"]], "a folder of tests")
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

    def test_the_repository_adds_test_names(self):
        (self.root / "e2e/cypress/order.cy.ts").parent.mkdir(parents=True)
        (self.root / "e2e/cypress/order.cy.ts").write_text("x\n", encoding="utf-8")
        self.config("apps/api", 'stack = "laravel"\n')
        self.assertNotIn(("e2e/cypress/order.cy.ts", "test-not-run"), self.found())
        self.config(".", '[tamper]\ntests = ["**/*.cy.ts"]\n')
        self.assertIn(("e2e/cypress/order.cy.ts", "test-not-run"), self.found())
