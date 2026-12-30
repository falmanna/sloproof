import tempfile
import unittest
from pathlib import Path

from sloproof import agents, prose
from sloproof.context import App


class AgentsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "apps/api/.sloproof").mkdir(parents=True)
        (self.root / "apps/api/.sloproof/config.toml").write_text(
            'stack = "odoo"\n', encoding="utf-8"
        )
        (self.root / "AGENTS.md").write_text("# repo\n\nOur own rules.\n", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def found(self):
        return sorted((d.path, d.rule) for d in agents.check(App(self.root, "platform")))

    def test_write_adds_the_parts_keeps_the_rest_and_is_idempotent(self):
        self.assertEqual(
            sorted(agents.write(self.root)),
            ["AGENTS.md", "CLAUDE.md", "apps/api/AGENTS.md", "apps/api/CLAUDE.md"],
        )
        self.assertEqual(
            (self.root / "apps/api/CLAUDE.md").read_text(encoding="utf-8"), "@AGENTS.md\n"
        )
        root = (self.root / "AGENTS.md").read_text(encoding="utf-8")
        self.assertTrue(
            root.startswith("# repo\n\nOur own rules.\n\n<!-- sloproof:begin rules -->")
        )
        app = (self.root / "apps/api/AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("<!-- sloproof:begin odoo-rules -->", app)
        self.assertTrue(app.startswith("# api\n"))
        self.assertEqual(agents.write(self.root), [])
        self.assertEqual(self.found(), [])

    def test_an_edited_part_is_stale_and_write_restores_it(self):
        agents.write(self.root)
        path = self.root / "AGENTS.md"
        path.write_text(path.read_text(encoding="utf-8").replace("YAGNI:", "More code:"))
        self.assertEqual(self.found(), [("AGENTS.md", "stale-part")])
        agents.write(self.root)
        self.assertNotIn("More code:", path.read_text(encoding="utf-8"))
        self.assertIn("Our own rules.", path.read_text(encoding="utf-8"))

    def test_missing_files_links_and_claude_md(self):
        (self.root / ".sloproof").mkdir()
        (self.root / ".sloproof/config.toml").write_text("", encoding="utf-8")
        (self.root / "CLAUDE.md").write_text("@AGENTS.md\nAlso do this.\n", encoding="utf-8")
        (self.root / "AGENTS.md").write_text(
            "# repo\n[ok](apps/api/.sloproof/config.toml) [web](https://x.y) [gone](docs/x.md#a)\n"
            "a\nb\nc\n",
            encoding="utf-8",
        )
        self.assertEqual(
            self.found(),
            [
                ("AGENTS.md", "broken-link"),
                ("AGENTS.md", "stale-part"),
                ("CLAUDE.md", "claude-md-content"),
                ("apps/api/AGENTS.md", "missing"),
            ],
        )

    def test_move_claude_md_puts_its_instructions_before_the_shared_parts(self):
        agents.write(self.root)
        (self.root / "CLAUDE.md").write_text(
            "# Notes\n\nRun the seeders first.\n@docs/extra.md\n", encoding="utf-8"
        )
        (self.root / "apps/api/CLAUDE.md").write_text("Use the ORM.\n", encoding="utf-8")
        (self.root / "apps/api/AGENTS.md").unlink()
        self.assertEqual(
            sorted(agents.move_claude_md(self.root)),
            ["AGENTS.md", "CLAUDE.md", "apps/api/AGENTS.md", "apps/api/CLAUDE.md"],
        )
        root = (self.root / "AGENTS.md").read_text(encoding="utf-8")
        self.assertTrue(
            root.startswith(
                "# repo\n\nOur own rules.\n\n# Notes\n\nRun the seeders first.\n\n"
                "<!-- sloproof:begin rules -->"
            )
        )
        self.assertEqual(
            (self.root / "CLAUDE.md").read_text(encoding="utf-8"), "@AGENTS.md\n@docs/extra.md\n"
        )
        self.assertEqual(
            (self.root / "apps/api/AGENTS.md").read_text(encoding="utf-8"), "Use the ORM.\n"
        )
        self.assertEqual(agents.move_claude_md(self.root), [])
        agents.write(self.root)
        self.assertNotIn("claude-md-content", [rule for _, rule in self.found()])

    def test_imports_and_links_inside_code_are_code(self):
        agents.write(self.root)
        fence = "```python\n@dataclass\nclass A:\n    handlers[kind](event)\n```\n"
        (self.root / "CLAUDE.md").write_text(f"{fence}@docs/extra.md\n", encoding="utf-8")
        agents.move_claude_md(self.root)
        self.assertIn(fence, (self.root / "AGENTS.md").read_text(encoding="utf-8"))
        self.assertEqual(
            (self.root / "CLAUDE.md").read_text(encoding="utf-8"), "@AGENTS.md\n@docs/extra.md\n"
        )
        with (self.root / "AGENTS.md").open("a", encoding="utf-8") as handle:
            handle.write("Call `fns[0](arg)` first.\n")
        self.assertNotIn("broken-link", [rule for _, rule in self.found()])

    def test_move_claude_md_leaves_a_linked_pair_alone(self):
        (self.root / "AGENTS.md").unlink()
        (self.root / "CLAUDE.md").write_text("Our rules.\n", encoding="utf-8")
        (self.root / "AGENTS.md").hardlink_to(self.root / "CLAUDE.md")
        self.assertEqual(agents.move_claude_md(self.root), [])
        self.assertEqual((self.root / "CLAUDE.md").read_text(encoding="utf-8"), "Our rules.\n")

    def test_a_claude_md_linked_to_agents_md_is_the_same_file(self):
        agents.write(self.root)
        (self.root / "CLAUDE.md").unlink()
        try:
            (self.root / "CLAUDE.md").symlink_to("AGENTS.md")
        except OSError:
            self.skipTest("no symlinks here")
        self.assertEqual(self.found(), [])

    def test_repeated_text(self):
        agents.write(self.root)
        fact = "The worker drains the queues and retries each failed job three times."
        wrapped = "The worker drains the queues\nand retries each *failed* job three times."
        with (self.root / "AGENTS.md").open("a", encoding="utf-8") as handle:
            handle.write(
                f"\n{fact}\n\n**Owners:**\n\n| Name | Owns |\n|---|---|\n| a | b |\n\n"
                "**Owners:**\n\n| Name | Owns |\n|---|---|\n| c | d |\n"
            )
        app = self.root / "apps/api/AGENTS.md"
        app.write_text(
            f"# api\n\n{wrapped}\n\n```\n{fact}\n```\n\n"
            "- **Leave nothing behind:** stop what you started; delete scratch files and build output.\n"
            + app.read_text(encoding="utf-8").split("\n", 1)[1],
            encoding="utf-8",
        )
        (self.root / "README.md").write_text(f"# repo\n\n{fact}\n", encoding="utf-8")
        found = [
            (d.path, d.line, d.message.split(":")[0])
            for d in agents.check(App(self.root, "platform"))
        ]
        root_line = (self.root / "AGENTS.md").read_text(encoding="utf-8").splitlines().index(
            fact
        ) + 1
        self.assertEqual(
            sorted(found),
            [
                ("AGENTS.md", root_line, "also written in README.md"),
                ("README.md", 3, "also written in AGENTS.md"),
                ("apps/api/AGENTS.md", 3, "also written in AGENTS.md"),
                (
                    "apps/api/AGENTS.md",
                    10,
                    "restates the shared rules, which this repository already carries",
                ),
            ],
        )

    def test_no_stack_repeats_the_shared_rules(self):
        shared = ("rules.md", (agents.stacks_dir() / "rules.md").read_text(encoding="utf-8"))
        for path in sorted(agents.stacks_dir().glob("*/rules.md")):
            stack = (path.parent.name, path.read_text(encoding="utf-8"))
            self.assertEqual(prose.repeated([shared, stack], set()), [], path.parent.name)


if __name__ == "__main__":
    unittest.main()
