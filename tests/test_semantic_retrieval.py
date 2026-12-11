# -*- coding: utf-8 -*-
"""Семантический реранк поиска на CBOW-эмбеддингах.

Проверяют, что _semantic_rerank_results не меняет поведение без эмбеддингов
и переупорядочивает кандидатов по смыслу, когда эмбеддинги доступны.
Сети не требуются: algo подменяется заглушкой с нужными методами.
"""
import unittest
from unittest import mock

from core.mirro_core import _semantic_rerank_results


class _FakeAlgo:
    """Заглушка algo: токены — слова, сходство — заранее заданная таблица."""

    def __init__(self, sim_map):
        self.sim_map = sim_map

    def tokenize(self, text):
        return [w.strip(".,!?;:").lower() for w in text.split() if w.strip(".,!?;:")]

    def sentence_similarity(self, a, b):
        return self.sim_map.get((a.strip(), b.strip()), 0.0)


def _patched(algo_obj):
    """Подменить algo и обойти _algo_available внутри реранка."""
    return (
        mock.patch("scripts.algorithms.algo", algo_obj),
        mock.patch("core.mirro_core._algo_available", return_value=True),
    )


class TestSemanticRerank(unittest.TestCase):
    def _rerank(self, algo_obj, query, results):
        p1, p2 = _patched(algo_obj)
        with p1, p2:
            return _semantic_rerank_results(query, results)

    def test_no_embeddings_keeps_order(self):
        """Без эмбеддингов (sim=0) порядок и состав не меняются."""
        query = "кто поёт в лесу ночью"
        results = [
            (("i", "соловей поёт в лесу ночью", "birds"), 5.0),
            (("i", "поезд идёт по расписанию", "transport"), 1.0),
        ]
        out = self._rerank(_FakeAlgo({}), query, results)
        self.assertEqual([r[0][1] for r in out], [r[0][1] for r in results])
        self.assertEqual([r[1] for r in out], [r[1] for r in results])

    def test_embeddings_reorder_by_sense(self):
        """При эмбеддингах смысловой кандидат обгоняет лексического.

        Оба ответа делят с запросом ровно одно слово («птица»), поэтому
        лексический скор у них одинаковый и выбирает смысл: косинус
        эмбеддингов высок у ответа про соловья и низок у проезжего ответа.
        """
        query = "птица красиво поёт"
        lexical_trap = (("i", "птица сидит на проводе", "birds"), 3.0)
        semantic_right = (("i", "соловей заливается трелью", "birds"), 3.0)
        sim_map = {
            (query.strip(), "птица сидит на проводе"): 0.1,
            (query.strip(), "соловей заливается трелью"): 0.9,
        }
        out = self._rerank(_FakeAlgo(sim_map), query, [lexical_trap, semantic_right])
        self.assertEqual(out[0][0][1], "соловей заливается трелью")

    def test_empty_results(self):
        """Пустой ввод — пустой вывод."""
        self.assertEqual(self._rerank(_FakeAlgo({}), "q", []), [])


if __name__ == "__main__":
    unittest.main()
