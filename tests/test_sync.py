import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sloproof import context, sync
from sloproof.context import App
from sloproof.diagnostics import ToolError


class SyncTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        for app, config in {
            "apps/api": 'stack = "odoo"\n',
            "apps/web": 'stack = "react"\n[react]\nnode-version = "24"\n',
            "apps/mobile": 'stack = "flutter"\n[flutter]\nflutter-version = "3.47.0"\n',
            "apps/backend": 'stack = "laravel"\n[laravel]\nphp-version = "8.4"\n',
        }.items():
            (self.root / app / ".sloproof").mkdir(parents=True)
            (self.root / app / ".sloproof/config.toml").write_text(config, encoding="utf-8")
        skill = self.root / ".claude/skills/sloproof"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("---\nname: sloproof\n---\n", encoding="utf-8")
        self.skill_at(skill)

    def skill_at(self, skill: Path):
        """The skill run from `skill`, its assets still read from this repository."""
        for name, value in [("assets_dir", context.assets_dir()), ("skill_dir", skill)]:
            patcher = mock.patch.object(context, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def tearDown(self):
        self._tmp.cleanup()

    def found(self):
        return sorted((d.path, d.rule) for d in sync.check(App(self.root, "platform")))

    def test_an_app_with_two_stacks_and_apps_that_share_a_name(self):
        (self.root / "apps/backend/.sloproof/config.toml").write_text(
            'stack = ["laravel", "vue"]\n', encoding="utf-8"
        )
        (self.root / "packages/web/.sloproof").mkdir(parents=True)
        (self.root / "packages/web/.sloproof/config.toml").write_text(
            'stack = "react"\n', encoding="utf-8"
        )
        sync.write(self.root)
        workflows_dir = self.root / ".github/workflows"
        backend = (workflows_dir / "sloproof-app-apps-backend.yml").read_text(encoding="utf-8")
        self.assertIn("setup-php", backend)
        self.assertIn("setup-node", backend)
        self.assertTrue((workflows_dir / "sloproof-app-apps-web.yml").exists())
        self.assertTrue((workflows_dir / "sloproof-app-packages-web.yml").exists())
        agents = (self.root / "apps/backend/AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("sloproof:begin laravel-rules", agents)
        self.assertIn("sloproof:begin vue-rules", agents)
        self.assertEqual(self.found(), [])

    def test_a_node_app_gets_its_toolchain_and_its_rules(self):
        (self.root / "apps/server/.sloproof").mkdir(parents=True)
        (self.root / "apps/server/.sloproof/config.toml").write_text(
            'stack = "node"\n', encoding="utf-8"
        )
        sync.write(self.root)
        workflow = (self.root / ".github/workflows/sloproof-app-apps-server.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("setup-node", workflow)
        agents = (self.root / "apps/server/AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("sloproof:begin node-rules", agents)
        self.assertEqual(self.found(), [])

    def test_writes_one_workflow_per_app_and_one_for_the_platform(self):
        (self.root / "apps/backend/composer.json").write_text(
            '{"require": {"ext-gd": "*"}}', encoding="utf-8"
        )
        changed = sync.write(self.root)
        backend = (self.root / ".github/workflows/sloproof-app-apps-backend.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn('php-version: "8.4"', backend)
        self.assertIn("extensions: gd\n", backend)
        self.assertIn(
            "composer install --no-interaction --no-progress --prefer-dist --no-scripts", backend
        )
        self.assertEqual(
            sorted(p for p in changed if p.startswith(".github")),
            [
                ".github/workflows/sloproof-app-apps-api.yml",
                ".github/workflows/sloproof-app-apps-backend.yml",
                ".github/workflows/sloproof-app-apps-mobile.yml",
                ".github/workflows/sloproof-app-apps-web.yml",
                ".github/workflows/sloproof.yml",
            ],
        )
        web = (self.root / ".github/workflows/sloproof-app-apps-web.yml").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("paths:", web)
        types = "    types: [opened, synchronize, reopened, ready_for_review"
        self.assertIn(types + "]\n", web)
        ready = "    if: ${{ !github.event.pull_request.draft }}\n"
        self.assertIn("    name: what the change reaches\n" + ready, web)
        self.assertIn(
            "run: python3 .claude/skills/sloproof/scripts/run changed apps/web",
            web,
        )
        self.assertIn(
            "    needs: scope\n    if: ${{ !cancelled() && !github.event.pull_request.draft"
            " && needs.scope.outputs.run != 'false' }}\n",
            web,
        )
        self.assertIn('node-version: "24"', web)
        self.assertIn("working-directory: apps/web", web)
        self.assertIn(
            "run: python3 .claude/skills/sloproof/scripts/run check apps/web",
            web,
        )
        mobile = (self.root / ".github/workflows/sloproof-app-apps-mobile.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn('flutter-version: "3.47.0"', mobile)
        platform = (self.root / ".github/workflows/sloproof.yml").read_text(encoding="utf-8")
        self.assertNotIn("paths:", platform)
        self.assertIn(types + ", edited]", platform)
        self.assertIn("    name: sloproof check .\n" + ready, platform)
        self.assertIn(
            "run: python3 .claude/skills/sloproof/scripts/run check . --stack platform\n",
            platform,
        )
        self.assertEqual(sync.write(self.root), [])
        self.assertEqual(self.found(), [])

    def test_stale_and_orphan_workflows(self):
        sync.write(self.root)
        api = self.root / ".github/workflows/sloproof-app-apps-api.yml"
        api.write_text(api.read_text(encoding="utf-8") + "# hand edit\n")
        (self.root / "apps/mobile/.sloproof/config.toml").unlink()
        self.assertEqual(
            [f for f in self.found() if f[0].startswith(".github")],
            [
                (".github/workflows/sloproof-app-apps-api.yml", "stale-workflow"),
                (".github/workflows/sloproof-app-apps-mobile.yml", "orphan-workflow"),
            ],
        )
        sync.write(self.root)
        self.assertFalse((self.root / ".github/workflows/sloproof-app-apps-mobile.yml").exists())
        self.assertEqual(self.found(), [])

    def test_an_app_at_the_root_gets_its_own_workflow_with_its_package_manager(self):
        (self.root / ".sloproof").mkdir()
        (self.root / ".sloproof/config.toml").write_text('stack = "nextjs"\n', encoding="utf-8")
        (self.root / "pnpm-lock.yaml").write_text("", encoding="utf-8")
        sync.write(self.root)
        app = (self.root / ".github/workflows/sloproof-app.yml").read_text(encoding="utf-8")
        self.assertIn("pnpm/action-setup@", app)
        self.assertIn("package_json_file: ./package.json", app)
        self.assertIn("run: pnpm install --frozen-lockfile", app)
        self.assertIn("sloproof check .\n", app)
        self.assertIn("changed .\n", app)
        self.assertIn(
            "--stack platform",
            (self.root / ".github/workflows/sloproof.yml").read_text(encoding="utf-8"),
        )

    def test_each_yarn_installs_from_its_lockfile_unchanged(self):
        web = self.root / "apps/web"
        (web / "yarn.lock").write_text("# yarn lockfile v1\n", encoding="utf-8")
        sync.write(self.root)
        workflow = self.root / ".github/workflows/sloproof-app-apps-web.yml"
        self.assertIn("run: yarn install --frozen-lockfile", workflow.read_text(encoding="utf-8"))
        (web / "yarn.lock").write_text("__metadata:\n  version: 8\n", encoding="utf-8")
        sync.write(self.root)
        self.assertIn("yarn install --immutable", workflow.read_text(encoding="utf-8"))

    def test_a_workspace_installs_from_its_root_lockfile(self):
        (self.root / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n", encoding="utf-8")
        sync.write(self.root)
        workflow = (self.root / ".github/workflows/sloproof-app-apps-web.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("run: pnpm install --frozen-lockfile", workflow)
        self.assertIn("package_json_file: ./package.json", workflow)

    def test_no_stack_caches_its_packages_or_tools(self):
        for lock in ("package-lock.json", "apps/web/yarn.lock"):
            (self.root / lock).write_text("{}", encoding="utf-8")
        sync.write(self.root)
        for workflow in (self.root / ".github/workflows").glob("*.yml"):
            text = workflow.read_text(encoding="utf-8")
            self.assertNotIn("actions/cache", text, workflow.name)
            self.assertNotRegex(text, r"\n +cache: ", workflow.name)
            self.assertEqual(
                text.count("setup-node@"), text.count("package-manager-cache: false"), workflow.name
            )

    def test_a_root_app_leaves_out_shared_and_stack_rules_in_one_list(self):
        (self.root / ".sloproof").mkdir()
        (self.root / ".sloproof/config.toml").write_text(
            'stack = "vue"\n[rules]\nleave-out = ["Pure core", "Auto-import only what is truly '
            'global", "No such rule"]\n',
            encoding="utf-8",
        )
        sync.write(self.root)
        root = (self.root / "AGENTS.md").read_text(encoding="utf-8")
        self.assertNotIn("**Pure core:**", root)
        self.assertNotIn("**Auto-import only what is truly global:**", root)
        unknown = [
            d.message for d in sync.check(App(self.root, "platform")) if d.rule == "unknown-rule"
        ]
        self.assertEqual(len(unknown), 1)
        self.assertIn("`No such rule`", unknown[0])

    def test_a_skill_outside_the_repository_manages_no_workflow(self):
        self.skill_at(Path("/elsewhere"))
        self.assertFalse(any(p.startswith(".github") for p in sync.write(self.root)))

    def test_a_package_installed_in_the_repository_is_no_skill_of_it(self):
        packaged = self.root / ".venv/lib/python3.12"
        (packaged / "site-packages/sloproof").mkdir(parents=True)
        self.skill_at(packaged)
        self.assertFalse(any(p.startswith(".github") for p in sync.write(self.root)))

    def test_rules_and_workflows_a_repository_leaves_out(self):
        (self.root / ".sloproof").mkdir()
        (self.root / ".sloproof/config.toml").write_text(
            '[rules]\nleave-out = ["Delivery", "write plainly", "No such rule"]\n',
            encoding="utf-8",
        )
        (self.root / "apps/web/.sloproof/config.toml").write_text(
            'stack = "react"\n[ci]\nworkflows = false\n'
            '[rules]\nleave-out = ["Every user-visible string is translated"]\n',
            encoding="utf-8",
        )
        sync.write(self.root)
        root = (self.root / "AGENTS.md").read_text(encoding="utf-8")
        self.assertNotIn("### Delivery", root)
        self.assertNotIn("**Write plainly,**", root)
        self.assertIn(
            "Left out in this repository (`[rules] leave-out`): Write plainly; Delivery.", root
        )
        web = (self.root / "apps/web/AGENTS.md").read_text(encoding="utf-8")
        self.assertNotIn("**Every user-visible string is translated**", web)
        self.assertIn("**Routes are thin:**", web)
        self.assertFalse((self.root / ".github/workflows/sloproof-app-apps-web.yml").exists())
        self.assertTrue((self.root / ".github/workflows/sloproof-app-apps-api.yml").exists())
        self.assertEqual(self.found(), [("AGENTS.md", "unknown-rule")])

        (self.root / ".sloproof/config.toml").write_text(
            "[ci]\nworkflows = false\n", encoding="utf-8"
        )
        sync.write(self.root)
        self.assertEqual(list((self.root / ".github/workflows").glob("*.yml")), [])
        self.assertIn("### Delivery", (self.root / "AGENTS.md").read_text(encoding="utf-8"))
        self.assertEqual(self.found(), [])

    def test_one_tests_workflow_runs_each_suite_once_ready_for_review(self):
        sync.write(self.root)
        self.assertFalse((self.root / ".github/workflows/sloproof-tests.yml").exists())
        with (self.root / "apps/web/.sloproof/config.toml").open("a", encoding="utf-8") as config:
            config.write(
                '[[tests]]\nname = "vitest"\ncommand = ["npx", "vitest"]\npaths = ["src/**"]\n'
            )
        (self.root / ".sloproof").mkdir()
        (self.root / ".sloproof/config.toml").write_text(
            '[[tests]]\nname = "e2e"\ndir = "e2e"\napps = ["apps/web"]\n'
            'command = ["npx", "playwright", "test"]\npaths = ["tests/**"]\n',
            encoding="utf-8",
        )
        (self.root / "e2e").mkdir()
        (self.root / "e2e/package.json").write_text("{}", encoding="utf-8")
        self.assertIn(".github/workflows/sloproof-tests.yml", sync.write(self.root))
        tests = (self.root / ".github/workflows/sloproof-tests.yml").read_text(encoding="utf-8")
        self.assertIn(
            "on:\n  pull_request:\n    types: [opened, synchronize, reopened, ready_for_review]\n"
            "  workflow_dispatch:\n\n",
            tests,
            "tests run before a merge, never after one or on a schedule",
        )
        self.assertIn(
            "      test-apps-web-vitest: ${{ steps.app-apps-web.outputs.vitest }}\n",
            tests,
        )
        self.assertIn("  cancel-in-progress: true\n", tests, "a push stops the run it outdates")
        self.assertIn("run test apps/web --changed --reached\n", tests)
        self.assertIn(
            '  test-apps-web-vitest:\n    name: "test apps/web: vitest"\n    needs: scope\n'
            "    if: ${{ !cancelled() && !github.event.pull_request.draft"
            " && needs.scope.outputs.test-apps-web-vitest != 'false' }}\n",
            tests,
        )
        self.assertIn('node-version: "24"', tests, "the app's toolchain")
        self.assertIn("run test apps/web --suite vitest --changed\n", tests)
        self.assertIn(
            "      - run: npm ci\n        working-directory: e2e\n"
            "      - run: npx playwright install --with-deps\n        working-directory: e2e\n"
            "      - run: python3 .claude/skills/sloproof/scripts/run test . --suite e2e --changed\n"
            "      - if: ${{ failure() }}\n",
            tests,
            "a suite outside the apps installs where it runs",
        )
        self.assertIn(
            "          name: test-root-e2e-${{ github.run_attempt }}\n          path: |\n"
            "            e2e/playwright-report\n            e2e/test-results\n",
            tests,
        )
        self.assertEqual(tests.count("upload-artifact"), 1, "Vitest names no report")
        self.assertEqual(self.found(), [])

        (self.root / "apps/web/.sloproof/config.toml").write_text(
            'stack = "react"\n[ci]\nworkflows = false\n[[tests]]\nname = "vitest"\n'
            'command = ["npx", "vitest"]\npaths = ["src/**"]\n',
            encoding="utf-8",
        )
        sync.write(self.root)
        tests = (self.root / ".github/workflows/sloproof-tests.yml").read_text(encoding="utf-8")
        self.assertNotIn("vitest", tests, "an app whose CI runs another way")

    def test_a_suite_names_its_browsers_and_reports(self):
        config = self.root / "apps/web/.sloproof/config.toml"
        suite = (
            '[[tests]]\nname = "e2e"\ncommand = ["npm", "run", "e2e"]\npaths = ["e2e/**"]\n'
            'browsers = ["chromium", "webkit"]\nreports = ["out/report"]\n'
        )
        config.write_text(f'stack = "react"\n{suite}', encoding="utf-8")
        sync.write(self.root)
        tests = (self.root / ".github/workflows/sloproof-tests.yml").read_text(encoding="utf-8")
        self.assertIn("run: npx playwright install --with-deps chromium webkit\n", tests)
        self.assertIn("          path: |\n            apps/web/out/report\n          ret", tests)

        unsafe = suite.replace("webkit", "x; rm -rf .")
        config.write_text(f'stack = "react"\n{unsafe}', encoding="utf-8")
        with self.assertRaisesRegex(ToolError, "`browsers` are names"):
            sync.write(self.root)

    def test_an_app_named_with_a_digit_or_a_space_gets_steps_that_run(self):
        self.declare_suite("3d viewer")
        sync.write(self.root)
        text = (self.root / ".github/workflows/sloproof-tests.yml").read_text(encoding="utf-8")
        self.assertIn("- id: app-3d-viewer\n", text)
        self.assertIn("steps.app-3d-viewer.outputs.unit", text)
        self.assertIn("run test '3d viewer' --suite unit", text)

    def test_two_apps_that_would_share_a_job_are_refused(self):
        for app in ("apps/a.b", "apps/a-b"):
            self.declare_suite(app)
        with self.assertRaisesRegex(ToolError, "would share a job"):
            sync.write(self.root)

    def declare_suite(self, app):
        (self.root / app / ".sloproof").mkdir(parents=True)
        (self.root / app / ".sloproof/config.toml").write_text(
            'stack = "node"\n[[tests]]\nname = "unit"\ncommand = ["npx", "vitest"]\n'
            'paths = ["tests/**"]\n',
            encoding="utf-8",
        )

    def test_no_app_name_takes_another_workflow(self):
        for app in ("platform", "app"):
            (self.root / app / ".sloproof").mkdir(parents=True)
            (self.root / app / ".sloproof/config.toml").write_text(
                'stack = "odoo"\n', encoding="utf-8"
            )
        (self.root / ".sloproof").mkdir()
        (self.root / ".sloproof/config.toml").write_text('stack = "react"\n', encoding="utf-8")
        sync.write(self.root)
        workflows_dir = self.root / ".github/workflows"
        self.assertIn(
            "check . --stack platform",
            (workflows_dir / "sloproof.yml").read_text(encoding="utf-8"),
        )
        self.assertIn(
            "check . --stack react",
            (workflows_dir / "sloproof-app.yml").read_text(encoding="utf-8"),
        )
        self.assertIn(
            "check platform",
            (workflows_dir / "sloproof-app-platform.yml").read_text(encoding="utf-8"),
        )
        self.assertIn(
            "check app", (workflows_dir / "sloproof-app-app.yml").read_text(encoding="utf-8")
        )


if __name__ == "__main__":
    unittest.main()
