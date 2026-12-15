# -*- coding: utf-8 -*-
"""UI: регенерация циклически показывает альтернативы через data-alt."""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


class TestRegenAlternatives(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "web" / "index.html").read_text("utf-8")

    def _regen_body(self):
        start = self.html.find("async function regen(")
        self.assertNotEqual(start, -1)
        end = self.html.find("\n}", start)
        return self.html[start:end]

    def test_uses_data_alt(self):
        body = self._regen_body()
        self.assertIn("dataset.alt", body)
        self.assertIn("JSON.parse", body)

    def test_cycles_over_variants(self):
        body = self._regen_body()
        self.assertIn("% alts.length", body)

    def test_new_question_resets_alternatives(self):
        start = self.html.find("async function sendChat()")
        self.assertNotEqual(start, -1)
        chunk = self.html[start:start + 900]
        self.assertIn("data-alt", chunk)

    def test_error_shows_toast(self):
        body = self._regen_body()
        self.assertIn("Не удалось перегенерировать", body)


if __name__ == "__main__":
    unittest.main()
