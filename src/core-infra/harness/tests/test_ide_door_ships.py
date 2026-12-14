"""The IDE mode rules file ships with the product.

`ide on` copies it into the agent's workspace; without it the mode cannot be
turned on. Until 3.15.3 the publishing script left out every file named
AGENTS.md, so an install from the public repository never had it.
"""
import os
import re
import unittest

CORE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.dirname(CORE)
DOOR = os.path.join(SRC, "coa-env", "AGENTS.md")
SYNC = os.path.join(os.path.dirname(SRC), "sync_public.sh")


class TestDoorShips(unittest.TestCase):
    def test_the_rules_file_is_in_this_copy(self):
        self.assertTrue(os.path.isfile(DOOR), "src/coa-env/AGENTS.md is missing: IDE mode cannot be turned on")
        self.assertGreater(os.path.getsize(DOOR), 80)

    def test_setup_says_when_it_is_missing(self):
        with open(os.path.join(SRC, "setup.sh"), encoding="utf-8") as handle:
            self.assertIn("IDE mode rules file missing from this copy", handle.read())

    @unittest.skipUnless(os.path.isfile(SYNC), "the publishing script is not part of a published copy")
    def test_publishing_leaves_out_only_the_top_file(self):
        with open(SYNC, encoding="utf-8") as handle:
            excludes = re.findall(r'--exclude="([^"]+)"', handle.read())
        self.assertIn("/AGENTS.md", excludes)
        self.assertNotIn("AGENTS.md", excludes)


if __name__ == "__main__":
    unittest.main()
