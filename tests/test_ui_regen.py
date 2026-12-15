# -*- coding: utf-8 -*-
"""UI: кнопка «Перегенерировать» в addMsg и вызов /v1/regenerate."""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


class TestRegenUi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "web" / "index.html").read_text("utf-8")

    def test_button_present_in_addmsg(self):
        start = self.html.find("function addMsg(role, text)")
        self.assertNotEqual(start, -1)
        self.assertIn('onclick="regen(this)"', self.html[start:start + 1500])

    def test_regen_calls_endpoint(self):
        start = self.html.find("async function regen(")
        self.assertNotEqual(start, -1)
        self.assertIn("/v1/regenerate", self.html[start:start + 900])


if __name__ == "__main__":
    unittest.main()
