"""`test-code`: how the tests of every stack are written, on small test files."""

import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path

from sloproof.checks import testing
from sloproof.context import App

SAMPLES = tomllib.loads(
    (Path(__file__).parent / "test_code_samples.toml").read_text(encoding="utf-8")
)


def broken(path: str, text: str) -> list[str]:
    return [d.rule for d in testing.broken_rules(path, text)]


class RulesTest(unittest.TestCase):
    def test_what_each_rule_finds_in_every_language(self):
        for rule in SAMPLES["found"]:
            for path, text in rule["samples"]:
                with self.subTest(rule=rule["rule"], text=text):
                    self.assertEqual(broken(path, text), [rule["rule"]])

    def test_what_no_rule_finds(self):
        for path, text in SAMPLES["left-alone"]["samples"]:
            with self.subTest(text):
                self.assertEqual(broken(path, text), [])

    def test_tests_that_assert_nothing_themselves_or_through_a_helper(self):
        python = (
            "def _check(value):\n    assert value == 3\n\n\n"
            "def test_through_a_helper():\n    _check(3)\n\n\n"
            "def test_nothing():\n    run()\n\n\n"
            "def test_a_failure():\n    fail('no error')\n"
        )
        (found,) = testing.broken_rules("tests/test_a.py", python)
        self.assertEqual((found.rule, found.line), ("test-without-assertion", 9))
        self.assertIn("`test_nothing`", found.message)
        samples = [
            ("tests/ATest.php", "    public function test_a(): void\n    {\n        run();\n    }"),
            ("src/a.test.ts", "it('adds', () => {\n  add(1, 2);\n});"),
            ("test/a_test.dart", "testWidgets('adds', (tester) async {\n  await add();\n});"),
        ]
        for path, text in samples:
            with self.subTest(path):
                self.assertEqual(broken(path, text), ["test-without-assertion"])

    def test_helpers_that_assert_in_every_language(self):
        samples = [
            (
                "src/a.test.ts",
                "const checkTotal = async (page: Page): Promise<void> => {\n"
                "  expect(total).toBe(3);\n};\n"
                "test('adds', async () => {\n  await checkTotal(page);\n});\n",
            ),
            (
                "test/a_test.dart",
                "Future<void> checkTotal(WidgetTester tester) async {\n  expect(total, 3);\n}\n\n"
                "void main() {\n  testWidgets('adds', (tester) async {\n"
                "    await checkTotal(tester);\n  });\n}\n",
            ),
            (
                "tests/ATest.php",
                "function checkTotal(int $n) {\n    expect($n)->toBe(3);\n}\n\n"
                "it('adds', function () {\n    checkTotal(3);\n});\n",
            ),
        ]
        for path, text in samples:
            with self.subTest(path):
                self.assertEqual(broken(path, text), [])

    def test_a_commented_out_test_is_gone(self):
        text = "test('adds', () => {\n  expect(3).toBe(3);\n});\n// test('subtracts', () => {\n// });\n"
        self.assertEqual([c.name for c in testing.cases("src/a.test.ts", text)], ["adds"])
        self.assertEqual(broken("src/a.test.ts", text + "// test.slow();\n"), [])

    def test_a_warning_or_a_type_is_asserted(self):
        python = "def test_warns():\n    with pytest.warns(UserWarning):\n        run()\n"
        self.assertEqual(broken("tests/test_a.py", python), [])
        types = "test('infers', () => {\n  expectTypeOf<Total>().toEqualTypeOf<number>();\n});\n"
        self.assertEqual(broken("src/a.test.ts", types), [])

    def test_a_pattern_tried_on_a_text_is_no_test(self):
        self.assertEqual(testing.cases("src/a.test.ts", "const ok = /a+/.test('aa');\n"), [])

    def test_every_form_of_a_php_test_is_read(self):
        marked = (
            "<?php\nclass RefundTest extends TestCase\n{\n    #[Test]\n"
            "    public function it_refunds(): void\n    {\n        $this->assertTrue(true);\n    }\n\n"
            "    /** @test */\n    public function it_voids(): void\n    {\n    }\n}\n"
        )
        names = [case.name for case in testing.cases("tests/RefundTest.php", marked)]
        self.assertEqual(names, ["it_refunds", "it_voids"])
        pest = "it('rejects', function () {\n    Money::of(-1);\n})->throws(Invalid::class);\n"
        self.assertEqual(broken("tests/MoneyTest.php", pest), [])


class RepositoryTest(unittest.TestCase):
    def test_every_test_file_is_read_wherever_it_sits_and_nothing_else(self):
        files = {
            "e2e/a.spec.ts": "test.slow();\n",
            "apps/api/tests/helpers.ts": "\n\ntest.slow();\n",
            "apps/web/src/total.test.ts": "test.slow();\n",
            "qa/flow.ts": "test.slow();\n",
            "apps/api/src/poll.ts": "test.slow();\n",
            "node_modules/x/a.spec.ts": "test.slow();\n",
            ".sloproof/config.toml": '[tamper]\ntests = ["qa/**"]\n',
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            for path, text in files.items():
                (root / path).parent.mkdir(parents=True, exist_ok=True)
                (root / path).write_text(text, encoding="utf-8")
            found = {(d.path, d.line) for d in testing.check(App(root, "platform"))}
        self.assertEqual(
            found,
            {
                ("e2e/a.spec.ts", 1),
                ("apps/api/tests/helpers.ts", 3),
                ("apps/web/src/total.test.ts", 1),
                ("qa/flow.ts", 1),
            },
        )


if __name__ == "__main__":
    unittest.main()
