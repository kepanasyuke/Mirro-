# -*- coding: utf-8 -*-
"""Тесты разбора блоков правок dev_executor (SEARCH/REPLACE)."""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import tools.dev_executor as ex


SAMPLE = """### FILE: tools/self_quiz.py
<<<<<<< SEARCH
def q():
    pass
=======
def q():
    return 1
>>>>>>> REPLACE
"""


class TestParseEdits(unittest.TestCase):
    def test_parses_block(self):
        edits = ex.parse_edits(SAMPLE)
        self.assertEqual(len(edits), 1)
        self.assertEqual(edits[0]["path"], "tools/self_quiz.py")
        self.assertIn("pass", edits[0]["old"])
        self.assertIn("return 1", edits[0]["new"])

    def test_no_blocks(self):
        self.assertEqual(ex.parse_edits("просто текст"), [])
        self.assertEqual(ex.parse_edits(None), [])


class TestVerifyEdits(unittest.TestCase):
    def setUp(self):
        self.rel = "tests/_tmp_edit_target.py"
        self.fp = os.path.join(ex.REPO, self.rel)
        with open(self.fp, "w", encoding="utf-8") as fh:
            fh.write("alpha = 1\nbeta = 2\nalpha = 1\n")

    def tearDown(self):
        try:
            os.remove(self.fp)
        except OSError:
            pass

    def test_rejects_denied_path(self):
        ok, why = ex.verify_edits([{"path": "algos/knowledge_graph.py",
                                    "old": "a", "new": "b"}])
        self.assertFalse(ok)
        self.assertIn("запрещённый", why)

    def test_rejects_noop(self):
        ok, why = ex.verify_edits([{"path": "tools/dev_executor.py",
                                    "old": "PATCH_LIMIT", "new": "PATCH_LIMIT"}])
        self.assertFalse(ok)
        self.assertIn("без изменений", why)

    def test_rejects_missing_file(self):
        ok, why = ex.verify_edits([{"path": "tools/nope.py",
                                    "old": "a", "new": "b"}])
        self.assertFalse(ok)
        self.assertIn("файла нет", why)

    def test_rejects_non_unique_search(self):
        ok, why = ex.verify_edits([{"path": self.rel,
                                    "old": "alpha = 1", "new": "alpha = 3"}])
        self.assertFalse(ok)
        self.assertIn("не уникален", why)

    def test_accepts_unique_edit(self):
        ok, why = ex.verify_edits([{"path": self.rel,
                                    "old": "beta = 2", "new": "beta = 3"}])
        self.assertTrue(ok, why)


if __name__ == "__main__":
    unittest.main()
