"""`tamper` on a real repository: a branch that weakens its tests or CI, and `hotspots`."""

import contextlib
import io
import os
import subprocess
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

from sloproof import changes, hotspots
from sloproof.checks import STACKS, configs, tamper
from sloproof.cli import main
from sloproof.context import App, stacks_dir
from sloproof.diagnostics import Diagnostic, ToolError

PEST = """<?php
it('lists reports', function () {
    expect(true)->toBeTrue();
});

it('hides archived reports', function () {
    expect(true)->toBeTrue();
});
"""
PYTEST = """def test_totals():
    assert True


def test_rounding():
    assert True
"""
HELPERS = """

def _check_total(value):
    assert value == 3


def test_through_a_helper():
    _check_total(3)


def test_an_error_or_a_failure():
    try:
        int("x")
    except ValueError:
        return
    fail("no error")
"""
WORKFLOW = """on: pull_request
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - run: php artisan test
      - run: npx playwright test
"""


class TamperTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.git("init", "-q", "-b", "main")
        self.write("tests/Feature/ReportTest.php", PEST)
        self.write("addons/report/tests/test_totals.py", PYTEST)
        self.write("addons/report/tests/test_other.py", PYTEST)
        self.write(".github/workflows/ci.yml", WORKFLOW)
        self.write("src/report.py", "x = 1\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "base")
        self.git("checkout", "-qb", "change")
        self.env = mock.patch.dict(os.environ, {"SLOPROOF_BASE": "main", "GITHUB_BASE_REF": ""})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def git(self, *args):
        subprocess.run(
            ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=self.root, check=True
        )

    def write(self, path, text):
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).write_text(text, encoding="utf-8")

    def found(self):
        return sorted((d.path, d.rule) for d in tamper.check(App(self.root, "platform")))

    def test_an_ordinary_change_is_clean(self):
        self.write("src/report.py", "x = 2\n")
        self.write(
            "addons/report/tests/test_totals.py", PYTEST + "\n\ndef test_new():\n    assert True\n"
        )
        self.assertEqual(self.found(), [])

    def test_weakened_tests_and_ci_are_reported_committed_or_not(self):
        self.write(
            "tests/Feature/ReportTest.php",
            PEST.replace("expect", "$this->markTestSkipped('later');\n    expect", 1),
        )
        self.write("addons/report/tests/test_totals.py", PYTEST.split("\n\n\n")[0] + "\n")
        (self.root / "addons/report/tests/test_other.py").unlink()
        self.write(
            ".github/workflows/ci.yml",
            WORKFLOW.replace("php artisan test", "php artisan test || true").replace(
                "      - run: npx playwright test\n", ""
            ),
        )
        self.git("add", "-A")
        self.git("commit", "-qm", "quiet the tests")
        self.write("tests/Feature/ReportTest.php", PEST.replace("it('lists", "test.only('lists"))
        self.assertEqual(
            self.found(),
            [
                (".github/workflows/ci.yml", "ci-loosened"),
                (".github/workflows/ci.yml", "ci-tests-removed"),
                ("addons/report/tests/test_other.py", "test-file-deleted"),
                ("addons/report/tests/test_totals.py", "tests-removed"),
                ("tests/Feature/ReportTest.php", "test-focused"),
            ],
        )

    def test_playwright_waits_and_selectors_the_change_adds(self):
        self.write(
            "e2e/orders.spec.ts",
            "test('pays an order', async ({ page }) => {\n"
            "  await page.locator('.order-row > .pay').click();\n"
            "  await expect(page.getByText('Paid')).toBeVisible();\n"
            "});\n",
        )
        self.git("add", "-A")
        self.git("commit", "-qm", "e2e")
        self.git("branch", "-f", "main")
        self.write(
            "e2e/orders.spec.ts",
            "test('pays an order', async ({ page }) => {\n"
            "  await page.locator('.order-row > .pay').click();\n"
            "  await page.waitForTimeout(500);\n"
            "  await page.getByRole('button', { name: 'Refund' }).click();\n"
            "  await expect(page.locator('#status')).toHaveText('Refunded');\n"
            "  expect(await page.getByTestId('total').textContent()).toBe('0.00');\n"
            "  expect(await (await request.get('/api/orders/1')).json()).toMatchObject({});\n"
            "});\n",
        )
        self.assertEqual(
            self.found(),
            [
                ("e2e/orders.spec.ts", "test-fixed-wait"),
                ("e2e/orders.spec.ts", "test-markup-selector"),
                ("e2e/orders.spec.ts", "test-unretried-assertion"),
            ],
        )

    def test_a_test_config_that_leaves_tests_out(self):
        self.write(
            "phpunit.xml",
            "<phpunit><testsuites><testsuite><directory>tests</directory></testsuite></testsuites></phpunit>\n",
        )
        self.git("add", "-A")
        self.git("commit", "-qm", "config")
        self.git("branch", "-f", "main")
        self.write(
            "phpunit.xml",
            "<phpunit><testsuites><testsuite><directory>tests</directory><exclude>tests/Feature</exclude></testsuite></testsuites></phpunit>\n",
        )
        self.assertEqual(self.found(), [("phpunit.xml", "test-config-loosened")])

    def test_configs_that_turn_rules_off_and_not_those_that_tighten(self):
        self.write(
            "web/eslint.config.js", 'export default [{ rules: { "no-console": "error" } }];\n'
        )
        self.write("web/.sloproof/config.toml", "[complexity]\nmax-params = 10\n")
        self.write("addons/.sloproof/ruff.toml", '[lint]\nselect = ["E", "F"]\n')
        self.write("app/analysis_options.yaml", "linter:\n  rules:\n    - avoid_print\n")
        self.write("web/tsconfig.json", '{ "exclude": ["dist"] }\n')
        self.git("add", "-A")
        self.git("commit", "-qm", "configs")
        self.git("branch", "-f", "main")
        self.write(
            "web/eslint.config.js",
            'export default [{ rules: { "no-console": "off", eqeqeq: "error" } }];\n',
        )
        self.write(
            "web/.sloproof/config.toml",
            '[checks]\nskip = ["knip"]\n[complexity]\nmax-params = 12\n',
        )
        self.write("addons/.sloproof/ruff.toml", '[lint]\nselect = ["E"]\nignore = ["E741"]\n')
        self.write(
            "app/analysis_options.yaml",
            "linter:\n  rules:\n    - avoid_print\n    - prefer_final_locals\n",
        )
        self.write("web/tsconfig.json", '{ "exclude": ["dist", "src/legacy"] }\n')
        self.assertEqual(
            self.found(),
            [
                ("addons/.sloproof/ruff.toml", "lint-config-loosened"),
                ("web/.sloproof/config.toml", "config-loosened"),
                ("web/eslint.config.js", "lint-config-loosened"),
                ("web/tsconfig.json", "lint-config-loosened"),
            ],
        )

    def test_a_path_added_to_a_list_counts_and_one_rewritten_does_not(self):
        path = "app/analysis_options.yaml"
        before = 'analyzer:\n  exclude:\n    - "lib/gen/**"\nlinter:\n  rules: [avoid_print]\n'
        added = before.replace('"lib/gen/**"', '"lib/gen/**"\n    - lib/legacy/**')
        rewritten = 'analyzer:\n  exclude: ["lib/gen/**"]\nlinter:\n  rules: [avoid_print]\n'
        self.assertEqual(
            [d.rule for d in configs.compare(path, before, added)], ["lint-config-loosened"]
        )
        self.assertEqual(configs.compare(path, before, rewritten), [])

    def test_renamed_rewritten_and_moved_tests_are_kept(self):
        self.write(
            "addons/report/tests/test_totals.py",
            PYTEST.replace(
                "test_rounding():\n    assert True", "test_rounding_half_up():\n    assert 1"
            ),
        )
        (self.root / "addons/report/tests/test_other.py").unlink()
        self.write(
            "addons/report/tests/test_split.py",
            "def test_a():\n    assert 1\n\n\ndef test_b():\n    assert 2\n",
        )
        self.assertEqual(self.found(), [])

    def test_tests_added_or_changed_that_assert_nothing(self):
        self.write(
            "addons/report/tests/test_totals.py",
            PYTEST.replace("test_rounding():\n    assert True", "test_rounding():\n    pass")
            + HELPERS,
        )
        self.write(
            "tests/Feature/ExportTest.php",
            "<?php\n\nclass ExportTest extends TestCase\n{\n    public function test_export(): void\n"
            "    {\n        // TODO: Implement test.\n    }\n}\n",
        )
        found = tamper.check(App(self.root, "platform"))
        self.assertEqual(
            sorted((d.path, d.rule, d.message.rsplit(": ", 1)[1]) for d in found),
            [
                ("addons/report/tests/test_totals.py", "test-without-assertion", "test_rounding"),
                ("tests/Feature/ExportTest.php", "test-without-assertion", "test_export"),
            ],
        )

    def test_php_test_forms_queries_and_coverage_are_read_for_what_they_are(self):
        marked = (
            "<?php\nclass RefundTest extends TestCase\n{\n    #[Test]\n"
            "    public function it_refunds(): void\n    {\n        $this->assertTrue(true);\n    }\n\n"
            "    /** @test */\n    public function it_voids(): void\n    {\n        $this->assertTrue(true);\n    }\n}\n"
        )
        self.assertEqual(tamper._cases(marked), ["it_refunds", "it_voids"])
        pest = (
            "it('rejects a negative amount', function () {\n    Money::of(-1);\n})"
            "->throws(InvalidArgumentException::class);\n"
            "it('pages', function () {\n    expect(User::query()->skip(10)->take(10)->get())->toBeEmpty();\n});\n"
        )
        self.assertEqual(tamper.compare_tests("tests/Unit/MoneyTest.php", "", pest), [])
        # Built from parts, so this file holds no skip marker for tamper to find.
        skipped = "it('pages', function () {\n    expect(1)->toBe(1);\n})->" + "skip('flaky');\n"
        self.assertEqual(
            [d.rule for d in tamper.compare_tests("tests/Unit/PageTest.php", "", skipped)],
            ["test-skipped"],
        )
        config = (
            "export default defineConfig({ test: { coverage: { exclude: ['src/gen/**'] } } });\n"
        )
        self.assertEqual(tamper.compare_test_config("vitest.config.ts", "", config), [])

    def test_test_commands_in_a_run_block_count_as_run(self):
        one = "jobs:\n  t:\n    steps:\n      - run: npm ci\n      - run: npm test\n"
        block = "jobs:\n  t:\n    steps:\n      - run: |\n          npm ci\n          npm test\n"
        lint = "jobs:\n  t:\n    steps:\n      - run: |\n          npm ci\n          npm run lint\n"
        self.assertEqual(tamper.compare_workflow("ci.yml", one, block), [])
        self.assertEqual(
            [d.rule for d in tamper.compare_workflow("ci.yml", block, lint)], ["ci-tests-removed"]
        )

    def test_a_merge_in_progress_leaves_out_what_the_base_changed(self):
        self.git("checkout", "-q", "main")
        (self.root / "addons/report/tests/test_other.py").unlink()
        self.git("commit", "-qam", "drop a test on main")
        self.git("checkout", "-q", "change")
        self.write("src/report.py", "x = 2\n")
        self.git("commit", "-qam", "change")
        self.git("merge", "--no-commit", "-q", "main")
        self.assertEqual(self.found(), [])

    def test_a_renamed_test_file_is_not_a_deletion(self):
        self.git("mv", "addons/report/tests/test_other.py", "addons/report/tests/test_moved.py")
        self.assertEqual(self.found(), [])

    @unittest.skipIf(os.name == "nt", "Windows allows no quote in a file name")
    def test_paths_git_would_quote_and_submodules(self):
        self.write('tests/we"ird_test.py', PYTEST)
        self.git("add", "-A")
        self.git("commit", "-qm", "test: odd name")
        self.git("branch", "-f", "main")
        self.git("update-index", "--add", "--cacheinfo", f"160000,{'1' * 40},vendor/lib")
        self.git("commit", "-qm", "chore: pin a submodule")
        self.git("branch", "-f", "main")
        self.git("update-index", "--cacheinfo", f"160000,{'2' * 40},vendor/lib")
        self.write('tests/we"ird_test.py', "def test_totals():\n    assert True\n")
        self.write('src/un"tracked.py', "x = 1\n")
        self.assertEqual(self.found(), [('tests/we"ird_test.py', "tests-removed")])
        touched = changes.touched(App(self.root, "platform"), "main")
        self.assertEqual(touched, {'tests/we"ird_test.py', 'src/un"tracked.py', "vendor/lib"})

    def test_a_base_branch_named_with_a_slash(self):
        self.git("checkout", "-qb", "release/2.0", "main")
        with mock.patch.dict(os.environ, {"SLOPROOF_BASE": "release/2.0"}):
            app = App(self.root, "platform")
            self.assertTrue(changes.at_base(app, changes.merge_base(app)))

    def test_findings_with_and_without_a_place_sort(self):
        found = [
            Diagnostic("a", "r", "m", 1, 2),
            Diagnostic("a", "r", "m", 1),
            Diagnostic("a", "r", "m"),
        ]
        self.assertEqual([d.where() for d in sorted(found)], ["a", "a:1", "a:1:2"])

    def test_no_base_is_an_error(self):
        with (
            mock.patch.dict(os.environ, {"SLOPROOF_BASE": "nowhere"}),
            self.assertRaises(ToolError),
        ):
            tamper.check(App(self.root, "platform"))


class ConfigLoosenedTest(unittest.TestCase):
    def test_keys_that_leave_more_unchecked(self):
        before = {
            "react": {"seams": {"bullmq": ["src/lib/queue/"], "axios": ["src/lib/http/"]}},
            "laravel": {"phpstan-level": 6},
            "handover": {"max-lines": 800, "merge": "rebase"},
        }
        after = {
            "react": {
                "seams": {"bullmq": ["src/lib/queue/", "src/jobs/"]},
                "feature-imports": {"setup": ["users"]},
            },
            "laravel": {"phpstan-level": 5, "strict-types": False},
            "deslop": {"rules": ["module-cycle", "tangle"]},
            "vue": {"layout": {"max-lines": 3000}},
        }
        self.assertEqual(
            configs.loosened_keys(before, after),
            [
                "deslop.rules",
                "handover.max-lines",
                "handover.merge",
                "laravel.phpstan-level",
                "laravel.strict-types",
                "react.feature-imports.setup",
                "react.seams.axios",
                "react.seams.bullmq",
                "vue.layout.max-lines",
            ],
        )

    def test_a_first_setting_is_held_against_the_default(self):
        after = {
            "stack": "react",
            "layout": {"roots": ["src/tiny"]},
            "vue": {"layout": {"extensions": [".vue"]}},
            "laravel": {"phpstan-paths": ["app/Models"]},
        }
        self.assertEqual(
            configs.loosened_keys({}, after),
            ["laravel.phpstan-paths", "layout.roots", "vue.layout.extensions"],
        )
        wider = {"stack": "react", "layout": {"roots": ["src", "scripts"]}}
        self.assertEqual(configs.loosened_keys({}, wider), [])

    def test_a_tool_config_copied_into_sloproof_is_held_against_the_stacks(self):
        def rules(path, before, after):
            return [d.rule for d in configs.compare(path, before, after)]

        stock = (stacks_dir() / "odoo/ruff.toml").read_text(encoding="utf-8")
        self.assertEqual(rules(".sloproof/ruff.toml", "", stock), [])
        self.assertEqual(rules(".sloproof/ruff.toml", stock, ""), [])
        loose = '[lint]\nselect = ["E9"]\n'
        self.assertEqual(rules(".sloproof/ruff.toml", "", loose), ["lint-config-loosened"])
        self.assertEqual(rules(".sloproof/phpstan.neon", "", "parameters:\n    level: 5\n"), [])
        neon = "parameters:\n    level: 0\n    ignoreErrors:\n        - '#.*#'\n"
        self.assertEqual(rules(".sloproof/phpstan.neon", "", neon), ["lint-config-loosened"])
        paths = "parameters:\n    level: 5\n    paths:\n        - %currentWorkingDirectory%/app/Models\n"
        self.assertEqual(rules(".sloproof/phpstan.neon", "", paths), ["lint-config-loosened"])
        wider = "parameters:\n    level: 5\n    paths:\n        - app\n        - routes\n"
        self.assertEqual(rules(".sloproof/phpstan.neon", "", wider), [])
        self.assertEqual(rules(".sloproof/phpstan.neon", wider, paths), ["lint-config-loosened"])
        strict = '{"compilerOptions": {"strict": true}}'
        self.assertEqual(
            rules("tsconfig.json", strict, '{"compilerOptions": {}}'), ["lint-config-loosened"]
        )

    def test_keys_that_tighten_or_change_nothing_checked(self):
        before = {"layout": {"max-lines": 3000}, "checks": {"skip": ["knip"]}}
        after = {
            "layout": {"max-lines": 1500},
            "checks": {"skip": []},
            "react": {"seams": {"bullmq": ["src/lib/queue/"]}},
            "security": {"severity": ["MEDIUM", "HIGH", "CRITICAL"]},
            "ci": {"watch": ["packages/ui/**"]},
            "handover": {"max-lines": 600},
            "laravel": {"phpstan-level": "max"},
        }
        self.assertEqual(configs.loosened_keys(before, after), [])


class HotspotsTest(unittest.TestCase):
    def test_files_that_change_and_hold_findings_rank_first(self):
        commits = Counter({"a.py": 10, "b.py": 1, "c.py": 5})
        findings = {"a.py": Counter(lint=2), "b.py": Counter(lint=30), "d.py": Counter(lint=9)}
        ranked = hotspots.rank(commits, findings)
        self.assertEqual([(s.path, s.score) for s in ranked], [("b.py", 30), ("a.py", 20)])


if __name__ == "__main__":
    unittest.main()


class VulnerabilityScopeTest(unittest.TestCase):
    """A pull request answers for the lockfiles it touches; the base and `--update` see all."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for lock in ("a/package-lock.json", "b/composer.lock"):
            (self.root / lock).parent.mkdir(parents=True)
            (self.root / lock).write_text("{}\n", encoding="utf-8")
        TamperTest.git(self, "init", "-q", "-b", "main")
        TamperTest.git(self, "add", "-A")
        TamperTest.git(self, "commit", "-qm", "base")
        found = [
            Diagnostic("a/package-lock.json", "CVE-1", "x"),
            Diagnostic("b/composer.lock", "CVE-2", "y"),
        ]
        env = {
            "SLOPROOF_BASE": "main",
            "GITHUB_BASE_REF": "",
            "GITHUB_EVENT_NAME": "",
            "GITHUB_ACTIONS": "",
        }
        self.patches = [
            mock.patch.dict(os.environ, env),
            mock.patch.dict(STACKS["platform"], {"vulnerabilities": lambda app: found}),
        ]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in reversed(self.patches):
            patch.stop()
        self.tmp.cleanup()

    def run_cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(
                ["check", str(self.root), "--stack", "platform", "--only", "vulnerabilities", *args]
            )
        return code, out.getvalue()

    def test_on_the_base_everything_counts(self):
        code, out = self.run_cli()
        self.assertEqual(code, 1)
        self.assertIn("2 file/rule pairs over the baseline", out)

    def test_a_change_answers_only_for_the_lockfiles_it_touches(self):
        self.assertEqual(self.run_cli("--update")[0], 0)
        TamperTest.git(self, "checkout", "-qb", "change")
        (self.root / "a/package-lock.json").write_text('{"v": 2}\n', encoding="utf-8")
        with mock.patch.dict(
            STACKS["platform"],
            {
                "vulnerabilities": lambda app: [
                    Diagnostic("a/package-lock.json", "CVE-1", "x"),
                    Diagnostic("b/composer.lock", "CVE-2", "y"),
                    Diagnostic("b/composer.lock", "CVE-3", "published today"),
                ]
            },
        ):
            recorded = self.root / ".sloproof/vulnerabilities.baseline.json"
            before = recorded.read_text()
            code, out = self.run_cli()
            self.assertEqual(code, 0, out)
            self.assertEqual(recorded.read_text(), before, "untouched lockfiles keep their debt")
            with mock.patch.dict(os.environ, {"GITHUB_EVENT_NAME": "schedule"}):
                self.assertEqual(self.run_cli()[0], 1)
        with mock.patch.dict(
            STACKS["platform"],
            {"vulnerabilities": lambda app: [Diagnostic("b/composer.lock", "CVE-2", "y")]},
        ):
            self.assertEqual(self.run_cli()[0], 0)
        self.assertNotIn(
            "package-lock", recorded.read_text(), "the touched lockfile's fix lowers it"
        )
        self.assertIn('"CVE-2": 1', recorded.read_text())


class ChangeScopeTest(unittest.TestCase):
    """An app's workflow checks it only when the change reaches it, and a moved file keeps its
    baselined findings."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.write("apps/web/src/a.ts", "x\n")
        self.write("apps/api/main.py", "x\n")
        self.write("packages/ui/button.ts", "x\n")
        self.write("README.md", "x\n")
        self.write(".github/workflows/sloproof-app-apps-web.yml", "x\n")
        TamperTest.git(self, "init", "-q", "-b", "main")
        TamperTest.git(self, "add", "-A")
        TamperTest.git(self, "commit", "-qm", "base")
        TamperTest.git(self, "checkout", "-qb", "change")
        self.outside = tempfile.TemporaryDirectory()
        self.output = Path(self.outside.name) / "github-output"
        self.env = mock.patch.dict(
            os.environ,
            {
                "SLOPROOF_BASE": "main",
                "GITHUB_BASE_REF": "",
                "GITHUB_OUTPUT": "",
                "GITHUB_ACTIONS": "",
            },
        )
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()
        self.outside.cleanup()

    write = TamperTest.write

    def reaches(self, app="apps/web"):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"GITHUB_OUTPUT": str(self.output)}):
            self.output.write_text("", encoding="utf-8")
            with contextlib.redirect_stdout(out):
                self.assertEqual(main(["changed", str(self.root / app)]), 0)
        return self.output.read_text(encoding="utf-8").strip() == "run=true"

    def parts(self, app="apps/web"):
        """The parts and the tests `sp changed --parts` gives the workflow, as `parts | tests`."""
        with mock.patch.dict(os.environ, {"GITHUB_OUTPUT": str(self.output)}):
            self.output.write_text("", encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["changed", str(self.root / app), "--parts"]), 0)
        lines = self.output.read_text(encoding="utf-8").splitlines()
        given = dict(line.split("=", 1) for line in lines)
        return f"{given['parts']} | {given['tests']}"

    def on_base(self, files):
        TamperTest.git(self, "checkout", "-q", "main")
        for path, text in files.items():
            self.write(path, text)
        TamperTest.git(self, "add", "-A")
        TamperTest.git(self, "commit", "-qm", "base")
        TamperTest.git(self, "checkout", "-qB", "change")

    def test_parts_name_the_features_the_change_touches(self):
        self.on_base(
            {
                "apps/web/.sloproof/config.toml": 'stack = "react"\n',
                "apps/web/src/features/orders/list.ts": "x\n",
                "apps/web/src/features/users/form.ts": "x\n",
            }
        )
        self.assertEqual(self.parts(), " | ", "the change does not reach the app")
        self.write("apps/web/src/features/orders/list.ts", "y\n")
        self.assertEqual(self.parts(), "orders | ")
        self.write("apps/web/src/features/users/new.ts", "new\n")
        self.assertEqual(self.parts(), "orders users | ")
        self.write("apps/web/src/a.ts", "y\n")
        self.assertEqual(self.parts(), "all | ", "code every feature builds on")
        TamperTest.git(self, "checkout", "-q", "--", "apps/web/src/a.ts")
        self.write("package-lock.json", "{}\n")
        self.assertEqual(self.parts(), "all | ", "a root lockfile")

    def test_part_patterns_take_the_first_that_matches(self):
        self.on_base(
            {
                "apps/web/.sloproof/config.toml": (
                    'stack = "react"\n[react]\nfeatures = ["src/modules/admin/*", "src/modules/*"]\n'
                ),
                "apps/web/src/modules/admin/users/a.ts": "x\n",
                "apps/web/src/modules/billing/b.ts": "x\n",
            }
        )
        self.write("apps/web/src/modules/admin/users/a.ts", "y\n")
        self.assertEqual(self.parts(), "admin/users | ", "named below what the patterns share")
        self.write("apps/web/src/modules/billing/b.ts", "y\n")
        self.assertEqual(self.parts(), "admin/users billing | ")

    def test_shared_code_among_the_features_reaches_them_all(self):
        self.on_base(
            {
                "apps/web/.sloproof/config.toml": (
                    'stack = "react"\n[react]\nfeatures = ["src/management/*", "src/*"]\n'
                    'shared = ["src/management/shared", "src/layout"]\n'
                ),
                "apps/web/src/management/users/a.ts": "x\n",
                "apps/web/src/management/shared/api.ts": "x\n",
                "apps/web/src/layout/Shell.tsx": "x\n",
                "apps/web/src/components/Button.tsx": "x\n",
            }
        )
        self.write("apps/web/src/management/users/a.ts", "y\n")
        self.assertEqual(self.parts(), "management/users | ")
        self.write("apps/web/src/management/shared/api.ts", "y\n")
        self.assertEqual(self.parts(), "all | ", "shared code inside a features pattern")
        TamperTest.git(self, "checkout", "-q", "--", "apps/web/src/management/shared/api.ts")
        self.write("apps/web/src/layout/Shell.tsx", "y\n")
        self.assertEqual(self.parts(), "all | ")

    def test_the_stacks_shared_code_is_no_feature(self):
        self.on_base(
            {
                "apps/web/.sloproof/config.toml": 'stack = "react"\n[react]\nfeatures = "src"\n',
                "apps/web/src/orders/a.ts": "x\n",
                "apps/web/src/components/Button.tsx": "x\n",
            }
        )
        self.write("apps/web/src/orders/a.ts", "y\n")
        self.assertEqual(self.parts(), "orders | ")
        self.write("apps/web/src/components/Button.tsx", "y\n")
        self.assertEqual(self.parts(), "all | ", "src/components is the stack's shared code")

    def test_a_changed_test_runs_alone(self):
        self.on_base(
            {
                "apps/web/.sloproof/config.toml": 'stack = "react"\n',
                "apps/web/e2e/orders.spec.ts": "x\n",
                "apps/web/e2e/old.spec.ts": "x\n",
                "apps/web/e2e/fixtures.ts": "x\n",
                "apps/web/src/features/orders/list.ts": "x\n",
            }
        )
        self.write("apps/web/e2e/orders.spec.ts", "y\n")
        self.write("apps/web/e2e/new.spec.ts", "y\n")
        (self.root / "apps/web/e2e/old.spec.ts").unlink()
        self.assertEqual(
            self.parts(), " | e2e/new.spec.ts e2e/orders.spec.ts", "a deleted one runs nothing"
        )
        self.write("apps/web/src/features/orders/list.ts", "y\n")
        self.assertEqual(self.parts(), "orders | e2e/new.spec.ts e2e/orders.spec.ts")
        self.write("apps/web/e2e/fixtures.ts", "y\n")
        self.assertEqual(self.parts(), "all | ", "a fixture every test may use")

    def test_odoo_parts_are_its_addons(self):
        self.on_base(
            {
                "apps/erp/.sloproof/config.toml": 'stack = "odoo"\n[odoo]\naddons = ["addons"]\n',
                "apps/erp/addons/sale_x/__manifest__.py": "{}\n",
                "apps/erp/addons/sale_x/models.py": "x\n",
                "apps/erp/addons/stock_x/__manifest__.py": "{}\n",
                "apps/erp/addons/stock_x/models.py": "x\n",
                "apps/erp/addons/scripts/load.py": "x\n",
            }
        )
        self.write("apps/erp/addons/sale_x/models.py", "y\n")
        self.write("apps/erp/addons/stock_x/tests/test_move.py", "y\n")
        self.assertEqual(self.parts("apps/erp"), "sale_x | addons/stock_x/tests/test_move.py")
        self.write("apps/erp/addons/scripts/load.py", "y\n")
        self.assertEqual(self.parts("apps/erp"), "all | ", "a directory that is no addon")

    def test_odoo_addons_are_found_anywhere_by_default(self):
        self.on_base(
            {
                "apps/erp/.sloproof/config.toml": 'stack = "odoo"\n',
                "apps/erp/custom/sale_x/__manifest__.py": "{}\n",
                "apps/erp/custom/sale_x/models.py": "x\n",
                "apps/erp/docker/odoo.conf": "x\n",
            }
        )
        self.write("apps/erp/custom/sale_x/models.py", "y\n")
        self.assertEqual(self.parts("apps/erp"), "sale_x | ")
        self.write("apps/erp/docker/odoo.conf", "y\n")
        self.assertEqual(self.parts("apps/erp"), "all | ")

    def test_an_app_without_parts_runs_them_all_but_a_changed_test_alone(self):
        self.on_base({"apps/api/.sloproof/config.toml": 'stack = "laravel"\n'})
        self.write("apps/api/tests/Feature/OrderTest.php", "y\n")
        self.assertEqual(self.parts("apps/api"), " | tests/Feature/OrderTest.php")
        self.write("apps/api/main.py", "y\n")
        self.assertEqual(self.parts("apps/api"), "all | ")

    def test_what_reaches_an_app(self):
        self.assertFalse(self.reaches())
        self.write("apps/api/main.py", "y\n")
        self.assertFalse(self.reaches(), "another app")
        self.write("apps/web/src/b.ts", "new\n")
        self.assertTrue(self.reaches(), "a new file in the app")

    def test_files_above_the_app_its_workflow_and_watched_paths_reach_it(self):
        self.write("README.md", "y\n")
        self.write("apps/web/docs/guide.md", "y\n")
        self.assertFalse(self.reaches(), "prose: no app check reads it")
        self.write("setup.sh", "y\n")
        self.write("apps/compose.yaml", "y\n")
        self.assertFalse(self.reaches(), "a root script or compose file: no app check reads it")
        self.write("package-lock.json", "{}\n")
        self.assertTrue(self.reaches(), "a root lockfile: the install step reads it")
        (self.root / "package-lock.json").unlink()
        self.write("apps/tsconfig.base.json", "{}\n")
        self.assertTrue(self.reaches(), "a base config the app's own tools look for")
        TamperTest.git(self, "checkout", "-q", "--", "README.md")
        for path in ("setup.sh", "apps/compose.yaml", "apps/tsconfig.base.json"):
            (self.root / path).unlink()
        (self.root / "apps/web/docs/guide.md").unlink()
        self.write(".github/workflows/sloproof-app-apps-web.yml", "y\n")
        self.assertTrue(self.reaches())
        self.assertFalse(self.reaches("apps/api"))
        TamperTest.git(self, "checkout", "-q", "--", ".github")
        self.write("packages/ui/button.ts", "y\n")
        self.assertFalse(self.reaches())
        self.write("apps/web/.sloproof/config.toml", '[ci]\nwatch = ["packages/ui/**"]\n')
        self.assertTrue(self.reaches())
        TamperTest.git(self, "checkout", "-q", "--", "packages")
        self.write("packages/ui/notes.md", "watched prose\n")
        self.assertTrue(self.reaches(), "a watched path counts, prose too")

    def test_shared_names_the_files_above_the_app_that_reach_it(self):
        TamperTest.git(self, "checkout", "-q", "main")
        self.write(".sloproof/config.toml", "[ci]\nshared = []\n")
        self.write("apps/web/.sloproof/config.toml", '[ci]\nshared = ["setup.sh"]\n')
        TamperTest.git(self, "add", "-A")
        TamperTest.git(self, "commit", "-qm", "config")
        TamperTest.git(self, "checkout", "-qB", "change")
        self.write("package-lock.json", "{}\n")
        self.assertFalse(self.reaches(), "the default no longer applies")
        self.assertFalse(self.reaches("apps/api"), "the root's setting applies to every app")
        self.write("setup.sh", "y\n")
        self.assertTrue(self.reaches(), "an app's own setting wins over the root's")
        self.assertFalse(self.reaches("apps/api"))

    def test_an_app_at_the_root_is_reached_by_any_change_but_prose(self):
        self.write("CHANGELOG.md", "y\n")
        self.assertFalse(self.reaches("."))
        self.write("packages/ui/button.ts", "y\n")
        self.assertTrue(self.reaches("."))

    def test_a_file_moved_out_of_the_app_reaches_it(self):
        TamperTest.git(self, "mv", "apps/web/src/a.ts", "packages/ui/a.ts")
        self.assertTrue(self.reaches())

    def test_on_the_base_branch_every_app_is_checked(self):
        TamperTest.git(self, "checkout", "-q", "main")
        self.assertTrue(self.reaches())

    def test_a_moved_file_keeps_its_baseline(self):
        app = self.root / "apps/web"
        self.write("apps/web/.sloproof/layout.baseline.json", '{"src/a.ts": {"r": 1}}\n')
        TamperTest.git(self, "add", "-A")
        TamperTest.git(self, "commit", "-qm", "baseline")
        TamperTest.git(self, "mv", "apps/web/src/a.ts", "apps/web/src/moved.ts")
        found = [Diagnostic("src/moved.ts", "r", "legacy")]

        def run(*args):
            out = io.StringIO()
            with (
                mock.patch.dict(STACKS["react"], {"layout": lambda _: found}),
                contextlib.redirect_stdout(out),
            ):
                code = main(["check", str(app), "--stack", "react", "--only", "layout", *args])
            return code, out.getvalue()

        recorded = app / ".sloproof/layout.baseline.json"
        self.assertEqual(run()[0], 0)
        self.assertEqual(recorded.read_text(), '{\n  "src/moved.ts": {\n    "r": 1\n  }\n}\n')
        found.append(Diagnostic("src/moved.ts", "r", "new"))
        self.assertEqual(run()[0], 1)
        self.assertIn('"r": 1', recorded.read_text(), "a failing run never raises the baseline")
        found.pop()
        TamperTest.git(self, "checkout", "-q", "--", "apps/web/.sloproof")
        TamperTest.git(self, "commit", "-qm", "refactor: move a")
        TamperTest.git(self, "checkout", "-qB", "main")  # merged, the baseline as it was
        self.assertEqual(run()[0], 0)
        self.assertIn('"src/moved.ts"', recorded.read_text())
