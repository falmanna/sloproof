import unittest

from sloproof.globs import matches


class MatchesTest(unittest.TestCase):
    def test_a_star_crosses_directories_and_a_leading_one_reaches_the_top(self):
        for path, pattern, expected in (
            ("src/legacy/deep/a.ts", "src/legacy/**", True),
            ("src/legacy/a.ts", "**/legacy/**", True),
            ("legacy/a.ts", "**/legacy/**", True),
            ("legacy/a.ts", "*/legacy/**", False),
            ("src/legacy.ts", "src/legacy/**", False),
            ("src/app/[id]/page.ts", "src/app/[id]/page.ts", True),
        ):
            with self.subTest(path=path, pattern=pattern):
                self.assertEqual(matches(path, pattern), expected)


if __name__ == "__main__":
    unittest.main()
