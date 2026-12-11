# -*- coding: utf-8 -*-
"""Регрессия качества ответов на эталонных вопросах.

Гоняет tools/golden_questions.json через core.mirro_core.build_response и
считает долю попаданий по ключевым словам (accuracy) и долю непустых
осмысленных ответов (coverage). Порог зафиксирован чуть ниже фактического
значения, чтобы тест ловил регрессию, но не падал от мелкого шума.

Порог не проверяет «красоту» формулировок — только что знание по-прежнему
достаётся. Без сети: все вопросы отвечаются из локальных баз.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools.ru_eval import eval_golden, load_golden

# Фактическая accuracy набора — 100% (64 вопроса, детерминированные ветки).
# Порог ниже фактической с запасом: ловит заметную деградацию, терпит мелкие
# колебания. Понижать молча нельзя — это регрессия, а не «нестабильность».
ACCURACY_FLOOR = 90.0
COVERAGE_FLOOR = 90.0


class TestGoldenQuality(unittest.TestCase):
    """Эталонный набор остаётся точным и покрытым."""

    @classmethod
    def setUpClass(cls):
        cls.report = eval_golden()

    def test_accuracy_above_floor(self):
        misses = [row["q"] for row in self.report["rows"] if not row["hit"]]
        self.assertGreaterEqual(
            self.report["accuracy"], ACCURACY_FLOOR,
            "accuracy %.1f%% < %.1f%%, промахи: %s"
            % (self.report["accuracy"], ACCURACY_FLOOR, misses[:10]))

    def test_coverage_above_floor(self):
        stubs = [row["q"] for row in self.report["rows"] if row["stub"]]
        self.assertGreaterEqual(
            self.report["coverage"], COVERAGE_FLOOR,
            "coverage %.1f%% < %.1f%%, заглушки: %s"
            % (self.report["coverage"], COVERAGE_FLOOR, stubs[:10]))

    def test_golden_set_well_formed(self):
        cases = load_golden()
        self.assertGreaterEqual(len(cases), 25, "эталонных вопросов мало")
        for case in cases:
            self.assertIn("q", case)
            self.assertIsInstance(case.get("expect_any"), list)
            self.assertTrue(case["expect_any"], "у вопроса нет ключевых слов: %s" % case.get("q"))


if __name__ == "__main__":
    unittest.main()
