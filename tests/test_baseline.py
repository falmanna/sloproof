import tempfile
import unittest
from pathlib import Path

from sloproof import baseline
from sloproof.diagnostics import Diagnostic, ToolError


def d(path, rule, line=1):
    return Diagnostic(path, rule, "message", line)


class RatchetTest(unittest.TestCase):
    def test_findings_within_the_baseline_pass(self):
        found = [d("a.py", "F401"), d("a.py", "F401", 2)]
        outcome = baseline.compare(found, {"a.py": {"F401": 2}})
        self.assertEqual(outcome.new, [])
        self.assertEqual(outcome.prunable, 0)

    def test_a_pair_over_its_count_reports_every_finding_of_the_pair(self):
        found = [d("a.py", "F401"), d("a.py", "F401", 2), d("b.py", "F401")]
        outcome = baseline.compare(found, {"a.py": {"F401": 1}, "b.py": {"F401": 1}})
        self.assertEqual(outcome.over, {("a.py", "F401"): (2, 1)})
        self.assertEqual([x.line for x in outcome.new], [1, 2])

    def test_fixing_a_finding_never_fails_and_is_prunable(self):
        outcome = baseline.compare([], {"a.py": {"F401": 3}})
        self.assertEqual(outcome.new, [])
        self.assertEqual(outcome.prunable, 3)

    def test_prune_lowers_and_never_raises(self):
        found = [d("a.py", "F401"), d("b.py", "E1")]
        lowered = baseline.pruned(found, {"a.py": {"F401": 3}, "c.py": {"X": 1}})
        self.assertEqual(lowered, {"a.py": {"F401": 1}})

    def test_a_conflicted_baseline_fails_the_check_saying_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ruff.baseline.json"
            path.write_text('<<<<<<< HEAD\n{"a": {"r": 1}}\n', encoding="utf-8")
            with self.assertRaisesRegex(ToolError, "merge conflict"):
                baseline.load(path)

    def test_accepting_a_directory_keeps_the_rest_as_recorded(self):
        found = [d("src/a/x.ts", "r"), d("src/b.ts", "r")]
        recorded = {"src/a/old.ts": {"r": 1}, "src/b.ts": {"r": 3}, "src/ab.ts": {"r": 1}}
        self.assertEqual(
            baseline.accepted(found, recorded, ["src\\a\\"]),
            {"src/a/x.ts": {"r": 1}, "src/b.ts": {"r": 3}, "src/ab.ts": {"r": 1}},
        )

    def test_a_merge_keeps_what_either_side_needs(self):
        base = {"a.php": {"x": 5}, "b.php": {"x": 1}, "gone.php": {"x": 1}}
        ours = {"a.php": {"x": 3}, "b.php": {"x": 2}, "gone.php": {"x": 1}, "new.php": {"y": 2}}
        theirs = {"a.php": {"x": 6}, "b.php": {"x": 3}, "new.php": {"y": 1}}
        self.assertEqual(
            baseline.merged(base, ours, theirs),
            {"a.php": {"x": 4}, "b.php": {"x": 4}, "new.php": {"y": 3}},
            "a.php: ours fixed 2, theirs accepted 1; b.php and new.php: each side accepted its "
            "own; gone.php: theirs fixed it",
        )

    def test_a_merge_of_two_new_baselines_keeps_the_higher_count(self):
        ours = {"a.ts": {"r": 2}}
        theirs = {"a.ts": {"r": 2}, "b.ts": {"r": 1}}
        self.assertEqual(baseline.merged(None, ours, theirs), {"a.ts": {"r": 2}, "b.ts": {"r": 1}})

    def test_a_trait_kept_per_class_loads_under_its_own_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "phpstan.baseline.json"
            path.write_text(
                '{"app/T.php (in context of class A)": {"new.static": 1},'
                ' "app/T.php (in context of class B)": {"new.static": 1},'
                ' "app/U.php": {"argument.type": 2}}',
                encoding="utf-8",
            )
            self.assertEqual(
                baseline.load(path),
                {"app/T.php": {"new.static": 2}, "app/U.php": {"argument.type": 2}},
            )

    def test_save_and_load_round_trip_and_empty_removes_the_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".sloproof" / "x.baseline.json"
            baseline.save(path, {"b": {"z": 1, "a": 2}, "a": {"r": 1}})
            self.assertEqual(baseline.load(path), {"a": {"r": 1}, "b": {"a": 2, "z": 1}})
            self.assertTrue(path.read_text(encoding="utf-8").startswith('{\n  "a"'))
            baseline.save(path, {})
            self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
