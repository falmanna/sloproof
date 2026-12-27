"""`debt`: the debt file's shape and paths, and its entries in `hotspots`."""

import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path

from sloproof import hotspots
from sloproof.checks import debt
from sloproof.context import App

LAST = debt.upgrades()[-1]["id"]
SURVEYED = 'surveyed = 2026-01-31\ncommit = "abc123"\n'
HEADER = f"{SURVEYED}rules = {LAST}\n"
TEST = '[[debt]]\nkind = "test"\npath = "api/tests/test_totals.py"\nverdict = "replace"\nwhat = "mocks it"\n'


class DebtTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "api/tests").mkdir(parents=True)
        (self.root / "api/tests/test_totals.py").write_text("x = 1\n", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def found(self, text: str) -> list[tuple[str, str]]:
        (self.root / ".sloproof").mkdir(exist_ok=True)
        (self.root / debt.FILE).write_text(text, encoding="utf-8")
        return [(d.rule, d.message) for d in debt.check(App(self.root, "platform"))]

    def test_no_file_is_no_debt(self):
        self.assertEqual(debt.check(App(self.root, "platform")), [])

    def test_a_well_formed_file_passes(self):
        gap = '[[debt]]\nkind = "review"\nwhat = "main takes direct pushes"\n'
        self.assertEqual(self.found(HEADER + TEST + gap), [])

    def test_the_survey_day_and_commit_are_required(self):
        rules = [rule for rule, _ in self.found(f"rules = {LAST}\n{TEST}")]
        self.assertEqual(rules, ["debt-invalid", "debt-invalid"])

    def test_an_entry_missing_its_fields_is_invalid(self):
        entry = '[[debt]]\nkind = "test"\nverdict = "keep"\n'
        messages = [message for _, message in self.found(HEADER + entry)]
        self.assertEqual(len(messages), 3)
        self.assertIn("`what`", messages[0])
        self.assertIn("`verdict`", messages[1])
        self.assertIn("no `path`", messages[2])

    def test_a_field_of_the_wrong_type_is_invalid(self):
        entry = '[[debt]]\nkind = ["test"]\nwhat = "x"\n'
        messages = [message for _, message in self.found(HEADER + entry)]
        self.assertEqual(len(messages), 1)
        self.assertIn("`kind` is not one of", messages[0])

    def test_an_entry_naming_a_gone_path_is_reported(self):
        (self.root / "api/tests/test_totals.py").unlink()
        self.assertEqual([rule for rule, _ in self.found(HEADER + TEST)], ["debt-gone"])

    def test_each_upgrade_since_the_survey_is_reported(self):
        found = self.found(SURVEYED)
        self.assertEqual([rule for rule, _ in found], ["debt-outdated"] * LAST)
        for upgrade, (_, message) in zip(debt.upgrades(), found, strict=True):
            self.assertIn(upgrade["judge"], message)
        self.assertEqual(len(self.found(f"{SURVEYED}rules = {LAST - 1}\n")), 1)

    def test_rules_that_name_no_upgrade_are_invalid(self):
        for value in ('"1"', "true", "-1", str(LAST + 1)):
            with self.subTest(value):
                found = self.found(f"{SURVEYED}rules = {value}\n")
                self.assertEqual([rule for rule, _ in found], ["debt-invalid"])

    def test_the_upgrades_are_numbered_in_order(self):
        """The debt file records only the last number, so a gap or a repeat would skip one."""
        self.assertEqual([u["id"] for u in debt.upgrades()], list(range(1, LAST + 1)))

    def test_unreadable_toml_is_invalid(self):
        self.assertEqual([rule for rule, _ in self.found("surveyed = \n")], ["debt-invalid"])


class DebtHotspotsTest(unittest.TestCase):
    def test_an_apps_debt_entries_count_as_findings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            git = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
            subprocess.run([*git, "init", "-q", "-b", "main"], cwd=root, check=True)
            (root / "api/tests").mkdir(parents=True)
            (root / ".sloproof").mkdir()
            (root / debt.FILE).write_text(HEADER + TEST, encoding="utf-8")
            for n in range(2):
                (root / "api/tests/test_totals.py").write_text(f"x = {n}\n", encoding="utf-8")
                subprocess.run([*git, "add", "-A"], cwd=root, check=True)
                subprocess.run([*git, "commit", "-qm", str(n)], cwd=root, check=True)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                hotspots.run(App(root / "api", "odoo"), [], "10 years ago", 5)
            self.assertIn("tests/test_totals.py  debt 1", out.getvalue())


if __name__ == "__main__":
    unittest.main()
