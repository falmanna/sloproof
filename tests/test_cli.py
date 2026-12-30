import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sloproof.cli import main


class CliTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.app = Path(self._tmp.name)
        (self.app / "src").mkdir()
        (self.app / "src" / "big.ts").write_text("x\n" * 2001, encoding="utf-8")
        self.summary = self.app / "summary.md"

    def tearDown(self):
        self._tmp.cleanup()

    def run_cli(self, *args):
        out = io.StringIO()
        env = {"GITHUB_ACTIONS": "true", "GITHUB_STEP_SUMMARY": str(self.summary)}
        with contextlib.redirect_stdout(out), mock.patch.dict(os.environ, env):
            code = main(["check", str(self.app), "--stack", "react", "--only", "layout", *args])
        return code, out.getvalue()

    def test_new_finding_fails_with_an_annotation_then_passes_once_baselined(self):
        code, out = self.run_cli()
        self.assertEqual(code, 1)
        self.assertIn("::error file=src/big.ts,title=layout/long-file::2001 lines", out)
        self.assertIn("| layout | ✘ 1 new | 1 | 0 | 0 |", self.summary.read_text(encoding="utf-8"))

        self.assertEqual(self.run_cli("--update")[0], 0)
        self.assertTrue((self.app / ".sloproof" / "layout.baseline.json").exists())
        self.assertEqual(self.run_cli()[0], 0)

    def test_a_fix_is_noticed_and_prune_removes_it_from_the_baseline(self):
        self.run_cli("--update")
        recorded = self.app / ".sloproof" / "layout.baseline.json"
        (self.app / "src" / "big.ts").write_text("x\n", encoding="utf-8")
        code, out = self.run_cli()
        self.assertEqual(code, 0)
        self.assertIn("::notice title=layout::1 baselined findings are fixed", out)
        self.assertTrue(recorded.exists(), "CI never writes the baseline")
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.dict(os.environ, {"GITHUB_ACTIONS": ""}):
            code = main(["check", str(self.app), "--stack", "react", "--only", "layout"])
        self.assertEqual(code, 0)
        self.assertIn("lowered .sloproof/layout.baseline.json", out.getvalue())
        self.assertFalse(recorded.exists())

    def test_update_with_a_path_accepts_only_that_file(self):
        self.run_cli("--update")
        (self.app / "src" / "other.ts").write_text("x\n" * 2001, encoding="utf-8")
        (self.app / "src" / "third.ts").write_text("x\n" * 2001, encoding="utf-8")
        self.assertEqual(self.run_cli("--update", "--path", "src/other.ts")[0], 0)
        code, out = self.run_cli()
        self.assertEqual(code, 1)
        self.assertIn("src/third.ts", out)
        self.assertNotIn("src/other.ts", out)
        self.assertNotIn("src/big.ts", out)

    def test_update_with_a_path_that_holds_no_finding_fails(self):
        code, out = self.run_cli("--update", "--path", "app/src/big.ts")
        self.assertEqual(code, 1)
        self.assertIn("--path app/src/big.ts holds no finding", out)

    def test_update_with_a_path_takes_a_moved_file_counts_with_it(self):
        git = self.git
        git("init", "-q", "-b", "main")
        self.run_cli("--update")
        git("add", "-A")
        git("commit", "-qm", "base")
        git("mv", "src/big.ts", "src/moved.ts")
        self.assertEqual(self.run_cli("--update", "--path", "src/moved.ts")[0], 0)
        recorded = (self.app / ".sloproof" / "layout.baseline.json").read_text(encoding="utf-8")
        self.assertNotIn("src/big.ts", recorded)
        self.assertIn("src/moved.ts", recorded)

    def test_a_file_renamed_twice_keeps_its_counts_through_a_lowered_baseline(self):
        git = self.git
        git("init", "-q", "-b", "main")
        self.run_cli("--update")
        git("add", "-A")
        git("commit", "-qm", "base")
        for old, new in [("big", "second"), ("second", "third")]:
            git("mv", f"src/{old}.ts", f"src/{new}.ts")
            git("commit", "-qm", new)
            out = io.StringIO()
            with (
                contextlib.redirect_stdout(out),
                mock.patch.dict(os.environ, {"GITHUB_ACTIONS": ""}),
            ):
                code = main(["check", str(self.app), "--stack", "react", "--only", "layout"])
            self.assertEqual(code, 0, out.getvalue())
        recorded = (self.app / ".sloproof" / "layout.baseline.json").read_text(encoding="utf-8")
        self.assertIn("src/third.ts", recorded)

    def git(self, *args):
        return subprocess.run(
            ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
            cwd=self.app,
            capture_output=True,
            text=True,
        )

    def test_resolve_merges_and_stages_a_conflicted_baseline(self):
        git = self.git
        recorded = self.app / ".sloproof" / "x.baseline.json"
        recorded.parent.mkdir()
        recorded.write_text('{"a.ts": {"r": 5}, "b.ts": {"r": 1}}\n', encoding="utf-8")
        git("init", "-q", "-b", "main")
        git("add", "-A")
        git("commit", "-qm", "base")
        git("checkout", "-qb", "change")
        recorded.write_text('{"a.ts": {"r": 6}, "b.ts": {"r": 1}}\n', encoding="utf-8")
        git("commit", "-qam", "accept one")
        git("checkout", "-q", "main")
        recorded.write_text('{"a.ts": {"r": 3}}\n', encoding="utf-8")
        git("commit", "-qam", "fix three")
        git("checkout", "-q", "change")
        self.assertNotEqual(git("merge", "-q", "main").returncode, 0)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(["resolve", str(self.app)]), 0)
        self.assertIn("merged .sloproof/x.baseline.json", out.getvalue())
        self.assertEqual(
            recorded.read_text(encoding="utf-8"), '{\n  "a.ts": {\n    "r": 4\n  }\n}\n'
        )
        self.assertEqual(git("diff", "--name-only", "--diff-filter=U").stdout, "")

    def test_a_check_that_cannot_run_fails(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.dict(os.environ, {"PATH": ""}):
            code = main(["check", str(self.app), "--stack", "react", "--only", "eslint"])
        self.assertEqual(code, 1)
        self.assertIn("eslint could not run: the app has no `eslint`", out.getvalue())

    def test_a_config_that_cannot_be_read_is_named_and_runs_nothing(self):
        config = self.app / ".sloproof" / "config.toml"
        config.parent.mkdir()
        for text, message in (
            ("[layout\n", "config.toml cannot be read: "),
            ('[layout]\nexclude = "src/**"\n', '`layout.exclude` is a list: write ["src/**"]'),
            ('[react.seams]\naxios = "src/lib/"\n', "`react.seams.axios` is a list"),
            ("layout = 5\n", "`layout` is a section of settings"),
        ):
            config.write_text(text, encoding="utf-8")
            for command in ("check", "sync", "test"):
                with self.subTest(text=text, command=command):
                    err = io.StringIO()
                    with contextlib.redirect_stderr(err):
                        code = main([command, str(self.app)])
                    self.assertEqual(code, 2)
                    self.assertIn(message, err.getvalue())

    def test_a_directory_git_cannot_list_fails_and_keeps_its_baseline(self):
        recorded = self.app / ".sloproof" / "docs.baseline.json"
        recorded.parent.mkdir()
        recorded.write_text('{"PLAN.md": {"stray-doc": 1}}\n', encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.dict(os.environ, {"GITHUB_ACTIONS": ""}):
            code = main(["check", str(self.app), "--stack", "platform", "--only", "docs"])
        self.assertEqual(code, 1)
        self.assertIn("docs could not run: `git ls-files", out.getvalue())
        self.assertTrue(recorded.exists())


class RootAppTest(unittest.TestCase):
    """At a repository root that is also an app, `check .` runs the app's checks and the
    repository's; `--stack` picks one of them."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        (self.root / ".sloproof").mkdir()
        (self.root / ".sloproof" / "config.toml").write_text('stack = "react"\n', encoding="utf-8")
        (self.root / "src").mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["check", str(self.root), *args])
        return code, out.getvalue() + err.getvalue()

    def test_a_check_that_cannot_run_hides_none_after_it_and_keeps_its_baseline(self):
        recorded = self.root / ".sloproof" / "eslint.baseline.json"
        recorded.write_text('{"src/a.ts": {"eqeqeq": 2}}\n', encoding="utf-8")
        (self.root / "PLAN.md").write_text("# Plan\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {"GITHUB_ACTIONS": ""}):
            code, out = self.run_cli("--only", "eslint,docs")
        self.assertEqual(code, 1)
        self.assertLess(out.index("eslint could not run"), out.index("✘ docs: 1 file"))
        self.assertEqual(recorded.read_text(encoding="utf-8"), '{"src/a.ts": {"eqeqeq": 2}}\n')

    def test_check_dot_runs_both_and_stack_picks_one(self):
        code, out = self.run_cli("--only", "layout,docs")
        self.assertIn("react and platform checks", out)
        self.assertIn("✔ layout", out)
        self.assertIn("✔ docs", out)
        code, out = self.run_cli("--stack", "react", "--only", "layout")
        self.assertIn("react checks", out)
        self.assertNotIn("platform", out)

    def test_a_check_the_stack_does_not_have_is_an_error(self):
        code, out = self.run_cli("--stack", "react", "--only", "tamper")
        self.assertEqual(code, 2)
        self.assertIn("no check tamper here", out)


class AnyLayoutTest(unittest.TestCase):
    """No config, two stacks in one app, a setting for one run, and `init`: the tool assumes
    nothing about the repository it runs in."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.app = self.root / "services" / "billing"
        (self.app / "src").mkdir(parents=True)
        (self.app / "src" / "big.ts").write_text("x\n" * 2001, encoding="utf-8")
        (self.app / "package.json").write_text(
            '{"dependencies": {"react": "19.0.0"}}', encoding="utf-8"
        )

    def tearDown(self):
        self._tmp.cleanup()

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(list(args))
        return code, out.getvalue() + err.getvalue()

    def test_an_app_without_config_is_checked_as_its_files_show(self):
        code, out = self.run_cli("check", str(self.app), "--only", "layout")
        self.assertIn("react checks", out)
        self.assertIn("✘ layout", out)

    def test_a_setting_for_one_run(self):
        code, _ = self.run_cli(
            "check", str(self.app), "--only", "layout", "--set", "layout.max-lines=3000"
        )
        self.assertEqual(code, 0)

    def test_a_stack_for_one_run_and_a_directory_that_is_not_there(self):
        code, out = self.run_cli("check", str(self.app), "--only", "layout", "--set", 'stack="vue"')
        self.assertIn("vue checks", out)
        for command in ("check", "changed", "test"):
            with self.subTest(command):
                code, out = self.run_cli(command, str(self.app / "missing"))
                self.assertEqual(code, 2)
                self.assertIn("missing is not a directory", out)

    def test_two_stacks_in_one_app_keep_their_baselines_apart(self):
        (self.app / ".sloproof").mkdir()
        (self.app / ".sloproof" / "config.toml").write_text(
            'stack = ["react", "vue"]\n[vue.layout]\nroots = ["web"]\n', encoding="utf-8"
        )
        (self.app / "web").mkdir()
        code, out = self.run_cli(
            "check", str(self.app), "--only", "react.layout,vue.layout", "--update"
        )
        self.assertEqual(code, 0, out)
        self.assertTrue((self.app / ".sloproof" / "react.layout.baseline.json").exists())
        self.assertFalse((self.app / ".sloproof" / "vue.layout.baseline.json").exists())

    def test_a_repository_root_is_an_app_only_by_its_config(self):
        (self.root / "package.json").write_text(
            '{"devDependencies": {"react": "19.0.0"}}', encoding="utf-8"
        )
        _, out = self.run_cli("check", str(self.root), "--only", "docs")
        self.assertIn("platform checks", out)
        self.assertNotIn("react", out)

    def test_a_stack_skips_checks_of_its_own(self):
        (self.app / ".sloproof").mkdir()
        (self.app / ".sloproof" / "config.toml").write_text(
            'stack = ["react", "vue"]\n[vue.checks]\nskip = ["layout"]\n', encoding="utf-8"
        )
        code, out = self.run_cli("check", str(self.app), "--only", "layout")
        self.assertIn("react.layout", out)
        self.assertNotIn("vue.layout", out)

    def test_init_writes_what_the_files_show(self):
        nextapp = self.root / "site"
        (nextapp / "app").mkdir(parents=True)
        (nextapp / "package.json").write_text(
            '{"dependencies": {"next": "16.0.0"}}', encoding="utf-8"
        )
        code, _ = self.run_cli("init", str(nextapp))
        self.assertEqual(code, 0)
        config = (nextapp / ".sloproof" / "config.toml").read_text(encoding="utf-8")
        self.assertIn('stack = "nextjs"', config)
        self.assertIn('[nextjs]\nsrc = "."', config)
        self.assertEqual(self.run_cli("init", str(nextapp))[0], 1)

    def test_init_for_a_laravel_app_with_vue_inside(self):
        api = self.root / "api"
        (api / "resources" / "js").mkdir(parents=True)
        (api / "app").mkdir()  # Laravel's, not a Next.js app directory
        (api / "composer.json").write_text(
            '{"require": {"laravel/framework": "^11"}}', encoding="utf-8"
        )
        (api / "package.json").write_text('{"devDependencies": {"vue": "3.5.0"}}', encoding="utf-8")
        self.assertEqual(self.run_cli("init", str(api))[0], 0)
        config = (api / ".sloproof" / "config.toml").read_text(encoding="utf-8")
        self.assertIn('stack = ["laravel", "vue"]', config)
        self.assertIn('[vue]\nsrc = "resources/js"', config)
        self.assertIn('[vue.layout]\nroots = ["resources/js"]', config)
        self.assertEqual(config.count("src = "), 1)

    def test_init_declares_the_test_suites_the_manifests_show(self):
        web = self.root / "web"
        (web / "src").mkdir(parents=True)
        (web / "package.json").write_text(
            '{"dependencies": {"react": "19.0.0"}, '
            '"devDependencies": {"vitest": "4.0.0", "@playwright/test": "1.57.0"}}',
            encoding="utf-8",
        )
        (web / "playwright.config.ts").write_text(
            "export default defineConfig({ testDir: './e2e' })\n", encoding="utf-8"
        )
        self.assertEqual(self.run_cli("init", str(web))[0], 0)
        config = (web / ".sloproof" / "config.toml").read_text(encoding="utf-8")
        self.assertIn(
            '[[tests]]\nname = "vitest"\ncommand = ["npx", "vitest", "run"]\n'
            'paths = ["src/**/*.test.*", "src/**/*.spec.*"]\nfiles = ["{file}"]\n'
            'related = ["npx", "vitest", "related", "--run", "{source}"]\n',
            config,
        )
        self.assertIn('name = "playwright"\ncommand = ["npx", "playwright", "test"]\n', config)
        self.assertIn('paths = ["e2e/**"]', config)

        api = self.root / "api"
        api.mkdir()
        (api / "composer.json").write_text(
            '{"require": {"laravel/framework": "^11"}, "require-dev": {"pestphp/pest": "^3"}}',
            encoding="utf-8",
        )
        self.assertEqual(self.run_cli("init", str(api))[0], 0)
        config = (api / ".sloproof" / "config.toml").read_text(encoding="utf-8")
        self.assertIn('name = "pest"\ncommand = ["vendor/bin/pest"]\npaths = ["tests/**"]', config)

    def test_a_package_json_alone_is_a_node_app_and_beside_another_stack_is_not(self):
        server = self.root / "server"
        (server / "src").mkdir(parents=True)
        (server / "package.json").write_text(
            '{"dependencies": {"fastify": "5.0.0"}}', encoding="utf-8"
        )
        self.assertEqual(self.run_cli("init", str(server))[0], 0)
        config = (server / ".sloproof" / "config.toml").read_text(encoding="utf-8")
        self.assertEqual(config, 'stack = "node"\n')

        api = self.root / "api"
        api.mkdir()
        (api / "composer.json").write_text(
            '{"require": {"laravel/framework": "^11"}}', encoding="utf-8"
        )
        (api / "package.json").write_text(
            '{"devDependencies": {"vite": "7.0.0"}}', encoding="utf-8"
        )
        self.assertEqual(self.run_cli("init", str(api))[0], 0)
        config = (api / ".sloproof" / "config.toml").read_text(encoding="utf-8")
        self.assertIn('stack = "laravel"', config)


class TypecheckProjectTest(unittest.TestCase):
    def test_a_solution_tsconfig_checks_its_app_project(self):
        from sloproof.context import App, checked_project
        from sloproof.diagnostics import ToolError

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tsconfig.json").write_text(
                '{\n  // solution\n  "files": [],\n  "references": [{"path": "./tsconfig.node.json"}, '
                '{"path": "./tsconfig.app.json"},]\n}',
                encoding="utf-8",
            )
            self.assertEqual(checked_project(App(root, "vue")), "./tsconfig.app.json")
            (root / "tsconfig.json").write_text(
                '\ufeff{"files": [], /* "files": ["x"] */ "references": [\n'
                '  {"path": "./tsconfig.app.json"}, // the app\n'
                '  {"path": "./tsconfig.node.json"}\n], "description": "a // b, /* c */"}',
                encoding="utf-8",
            )
            self.assertEqual(checked_project(App(root, "vue")), "./tsconfig.app.json")
            (root / "tsconfig.json").write_text('{"include": ["src"]}', encoding="utf-8")
            self.assertIsNone(checked_project(App(root, "vue")))
            (root / "tsconfig.json").write_text('{"files": [] "references": []}', encoding="utf-8")
            with self.assertRaisesRegex(ToolError, "tsconfig.json cannot be read"):
                checked_project(App(root, "vue"))


class ChangedTest(unittest.TestCase):
    """`changed` as the scope job runs it: the repository's own copy of the skill, in a fresh
    checkout."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        scripts = Path(__file__).resolve().parents[1] / "skills/sloproof/scripts"
        self.run_file = self.root / ".claude/skills/sloproof/scripts/run"
        shutil.copytree(scripts, self.run_file.parent, ignore=shutil.ignore_patterns("__pycache__"))
        for app in ("apps/api", "apps/web"):
            (self.root / app).mkdir(parents=True)
            (self.root / app / "main.py").write_text("x = 1\n", encoding="utf-8")
        self.git("init", "-q", "-b", "main")
        self.git("add", "-A")
        self.git("commit", "-qm", "init")
        self.git("checkout", "-qb", "change")
        (self.root / "apps/api/main.py").write_text("x = 2\n", encoding="utf-8")
        self.git("commit", "-qam", "change")

    def tearDown(self):
        self._tmp.cleanup()

    def git(self, *args):
        identity = ["-c", "user.name=test", "-c", "user.email=test@example.com"]
        subprocess.run(["git", *identity, *args], cwd=self.root, check=True)

    def changed(self, *args):
        hidden = {"PYTHONDONTWRITEBYTECODE", "SLOPROOF_BASE", "GITHUB_BASE_REF", "GITHUB_OUTPUT"}
        env = {k: v for k, v in os.environ.items() if k not in hidden}
        return subprocess.run(
            [sys.executable, str(self.run_file), "changed", *args],
            cwd=self.root, env=env, capture_output=True, text=True, check=True,
        ).stdout  # fmt: skip

    def test_an_app_the_change_misses_is_not_checked(self):
        self.assertIn("the change reaches it", self.changed("apps/api"))
        self.assertIn("untouched, not checked", self.changed("apps/web"))

    def test_files_lists_every_file_the_change_touches_under_the_directory(self):
        (self.root / "apps/web/main.py").unlink()
        (self.root / "apps/web/new.py").write_text("y = 1\n", encoding="utf-8")
        base = subprocess.run(
            ["git", "rev-parse", "main"], cwd=self.root, capture_output=True, text=True, check=True
        ).stdout.strip()
        self.assertEqual(
            self.changed(".", "--files").splitlines(),
            [f"base {base}", "apps/api/main.py", "apps/web/main.py (deleted)", "apps/web/new.py"],
        )
        self.assertEqual(
            self.changed("apps/web", "--files").splitlines()[1:], ["main.py (deleted)", "new.py"]
        )


if __name__ == "__main__":
    unittest.main()
