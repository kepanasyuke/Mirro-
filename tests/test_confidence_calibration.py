# -*- coding: utf-8 -*-
"""Регрессия калибровки уверенности confidence_from_score.

Найденный факт калибровки: наборы эталонных вопросов (golden_questions.json,
tests.ru_eval_set.CASES) НЕ проходят через базу знаний (стратегия "base") —
все 64+155 вопросов отвечают детерминированные ветки (definition/router/
concept*/skill), которые никогда не вызывают confidence_from_score
(core/mirro_core._append_confidence_note). Поэтому пар «скор → верно/неверно»
из эталонов собрать нельзя, и менять формулу по ним не на чем.

Тест фиксирует контракт функции как есть: выход строго в 0..1, монотонный рост
по score, граница отсутствия результата (0.0), устойчивость к None и
переполнению диапазона. Если у confidence_from_score появится реальный
(скор-точность) источник калибровки — пороги/значения здесь обновляются
вместе с ним.
"""
import sys, os, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.reasoning_engine import confidence_from_score


class TestConfidenceBounds(unittest.TestCase):
    def test_within_zero_one(self):
        for s in [-100.0, -1.0, 0.0, 4.0, 5.0, 10.0, 100.0, 1e9]:
            c = confidence_from_score(s)
            self.assertGreaterEqual(c, 0.0, "score=%r" % s)
            self.assertLessEqual(c, 1.0, "score=%r" % s)

    def test_no_result_zero(self):
        self.assertEqual(confidence_from_score(5.0, has_result=False), 0.0)
        self.assertEqual(confidence_from_score(None, has_result=False), 0.0)
        self.assertEqual(confidence_from_score(None, has_result=True), 0.0)

    def test_floor_and_ceiling(self):
        # порог выдачи choose_best = 4.0 -> уверенность 0.0
        self.assertEqual(confidence_from_score(4.0), 0.0)
        # anything >= 12.0 насыщается в 1.0
        self.assertEqual(confidence_from_score(12.0), 1.0)
        self.assertEqual(confidence_from_score(100.0), 1.0)


class TestConfidenceMonotonic(unittest.TestCase):
    def test_monotonic_rise(self):
        scores = [4.0, 5.0, 6.0, 7.2, 8.0, 10.0, 12.0]
        confs = [confidence_from_score(s) for s in scores]
        for i in range(1, len(confs)):
            self.assertGreaterEqual(
                confs[i], confs[i - 1],
                "уверенность должна расти со скором: %r" % confs)

    def test_anchor_values(self):
        # опорные значения текущей калибровки (score-4)/8, round(...,2)
        expected = {4.0: 0.0, 4.8: 0.1, 5.6: 0.2, 6.4: 0.3, 7.2: 0.4,
                    8.0: 0.5, 10.0: 0.75, 12.0: 1.0}
        for s, want in expected.items():
            self.assertEqual(confidence_from_score(s), want, "score=%r" % s)


if __name__ == "__main__":
    unittest.main()