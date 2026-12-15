# -*- coding: utf-8 -*-
"""Набор диалоговых сценариев (tools/dialog_eval.py)."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import dialog_eval as de


class TestDialogEval(unittest.TestCase):
    def test_ten_scenarios_of_five_turns(self):
        self.assertEqual(len(de.SCENARIOS), 10)
        for sc in de.SCENARIOS:
            self.assertEqual(len(sc["turns"]), 5, sc["id"])

    def test_scenario_features(self):
        for sc in de.SCENARIOS:
            qs = [t["q"].lower() for t in sc["turns"]]
            self.assertEqual(qs[0], qs[1], sc["id"])
            self.assertTrue(any("что ещё" in q for q in qs), sc["id"])
            self.assertTrue(any("переформулир" in q for q in qs), sc["id"])
            self.assertTrue(any(t.get("unknown") for t in sc["turns"]), sc["id"])

    def test_honest_unknown(self):
        self.assertTrue(de.is_honest_unknown(
            "Не нашла это ни в базе, ни в интернете."))
        self.assertTrue(de.is_honest_unknown("Не знаю такого понятия."))
        self.assertFalse(de.is_honest_unknown(
            "Фывапролдж — это древний музыкальный инструмент."))

    def test_clean_scenario_passes(self):
        turns = [
            {"q": "что такое вода?", "answer": "Вода — прозрачная жидкость."},
            {"q": "что такое вода?", "answer": "Вода — прозрачная жидкость."},
            {"q": "а что ещё?",
             "answer": "Вода состоит из водорода и кислорода."},
            {"q": "переформулируй",
             "answer": "Иными словами, вода — жидкость без цвета."},
            {"q": "что такое фывапролдж?",
             "answer": "Не нашла это ни в базе, ни в интернете.",
             "unknown": True},
        ]
        self.assertEqual(de.check_scenario(turns), [])

    def test_verbatim_repeat_detected(self):
        turns = [
            {"q": "что такое вода?", "answer": "Вода — прозрачная жидкость."},
            {"q": "что такое вода?", "answer": "Вода — прозрачная жидкость."},
            {"q": "а что ещё?",
             "answer": "Вода — прозрачная жидкость."},
        ]
        errors = de.check_scenario(turns)
        self.assertTrue(any("дословный повтор" in e for e in errors), errors)

    def test_invented_unknown_detected(self):
        turns = [{"q": "что такое фывапролдж?",
                  "answer": "Фывапролдж — это металл.", "unknown": True}]
        errors = de.check_scenario(turns)
        self.assertTrue(any("выдумка" in e for e in errors), errors)

    def test_summary_format(self):
        self.assertEqual(de.summary([{"ok": True}, {"ok": False}]),
                         "Диалоговые сценарии: 1/2 passed")


if __name__ == "__main__":
    unittest.main()
