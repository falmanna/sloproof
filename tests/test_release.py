import re
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class ReleaseTest(unittest.TestCase):
    def test_every_skill_carries_the_released_version(self):
        """The release tags `pyproject.toml`'s version: each skill must say the same, or an
        installed copy reports a version that was never released."""
        with (ROOT / "pyproject.toml").open("rb") as handle:
            version = tomllib.load(handle)["project"]["version"]
        for skill in sorted((ROOT / "skills").glob("*/SKILL.md")):
            found = re.search(r'^  version: "(.+)"$', skill.read_text(encoding="utf-8"), re.M)
            self.assertEqual(found and found.group(1), version, skill.parent.name)


if __name__ == "__main__":
    unittest.main()
