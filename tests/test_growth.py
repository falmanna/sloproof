"""`test-growth`: the tests and mocks a change adds."""

import unittest

from sloproof import suites
from sloproof.checks import growth

# Built from parts, so this file holds no mock for the check to count.
MOCK, VI, JEST, PATCH = "Mock", "vi", "jest", "patch"
SUITE = suites.Suite("unit", ".", ("x",), ("tests/**", "src/**"), (".",))


def tests(*names: str) -> str:
    return "".join(f"def {name}():\n    assert True\n\n\n" for name in names)


class GrowthTest(unittest.TestCase):
    def test_a_file_that_holds_more_tests_names_its_suite(self):
        read = [("tests/test_a.py", tests("test_a"), tests("test_a", "test_b", "test_c"))]
        (found,) = growth.tests_grew(read, [SUITE])
        self.assertIn("from 1 to 3 tests, in `unit`", found.message)
        (found,) = growth.tests_grew(read, [])
        self.assertIn("in no suite", found.message)

    def test_a_moved_test_is_no_growth(self):
        read = [("tests/test_a.py", tests("test_a"), ""), ("tests/test_b.py", "", tests("test_a"))]
        self.assertEqual(growth.tests_grew(read, [SUITE]), [])

    def test_the_mocks_each_language_writes(self):
        mocks = [
            ("src/a.test.ts", f"{VI}.mock('./tax');"),
            ("src/a.test.ts", f"{JEST}.doMock('./tax');"),
            ("tests/test_a.py", f"@{PATCH}('app.tax')"),
            ("tests/test_a.py", f"with unittest.mock.{PATCH}('app.tax'):"),
            ("tests/test_a.py", f"mocker.{PATCH}('app.tax')"),
            ("tests/test_a.py", f"tax = Magic{MOCK}()"),
            ("tests/ATest.php", f"$tax = {MOCK}ery::mock(Tax::class);"),
            ("tests/ATest.php", f"$tax = $this->create{MOCK}(Tax::class);"),
            ("test/a_test.dart", f"class Tax extends {MOCK} implements TaxApi {{}}"),
        ]
        for path, text in mocks:
            with self.subTest(text):
                (found,) = growth.mocks_added([(path, "", text)])
                self.assertIn("from 0 to 1 mocks", found.message)
                self.assertEqual(growth.mocks_added([(path, text, text)]), [])

    def test_a_replaced_clock_or_environment_is_no_mock(self):
        for target in ("time.time", "app.clock.now", "os.environ"):
            with self.subTest(target):
                text = f"with {PATCH}('{target}'):"
                self.assertEqual(growth.mocks_added([("tests/test_a.py", "", text)]), [])


if __name__ == "__main__":
    unittest.main()
