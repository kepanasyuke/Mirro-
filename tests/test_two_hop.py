# -*- coding: utf-8 -*-
"""Двухшаговый вывод по графу: infer_two_hop (topic → Y → Z)."""
import unittest

from algos.graph_infer import infer_two_hop
from algos.knowledge_graph import KnowledgeGraph


class TestTwoHop(unittest.TestCase):
    def _graph(self):
        g = KnowledgeGraph()
        g.add_edge("вода", "нужна", "жизнь", weight=0.9)
        g.add_edge("жизнь", "связана", "биосфера", weight=0.7)
        g.add_edge("вода", "есть", "река", weight=0.5)
        g.add_edge("река", "впадает", "море", weight=0.4)
        return g

    def test_chain_found(self):
        out = infer_two_hop("вода", self._graph())
        self.assertIn("вода связано с биосфера через жизнь", out)

    def test_output_format(self):
        out = infer_two_hop("вода", self._graph())
        self.assertTrue(out)
        self.assertRegex(out[0], r"^вода связано с .+ через .+$")

    def test_direct_edge_not_substituted_as_two_hop(self):
        g = self._graph()
        # вода—биосфера есть напрямую: двухшаговый вывод не должен её предлагать
        g.add_edge("вода", "связана", "биосфера", weight=0.9)
        out = infer_two_hop("вода", g)
        self.assertFalse(any("биосфера" in s for s in out), out)

    def test_limit_and_weight_order(self):
        g = KnowledgeGraph()
        g.add_edge("тема", "a", "слабый", weight=0.1)
        g.add_edge("слабый", "b", "итог1", weight=0.1)
        g.add_edge("тема", "c", "сильный", weight=1.0)
        g.add_edge("сильный", "d", "итог2", weight=1.0)
        out = infer_two_hop("тема", g, limit=1)
        self.assertEqual(len(out), 1)
        self.assertIn("итог2", out[0])

    def test_unknown_topic_returns_empty(self):
        self.assertEqual(infer_two_hop("нет-такого-слова", self._graph()), [])

    def test_graph_not_modified(self):
        g = self._graph()
        before = dict(g.edges)
        infer_two_hop("вода", g)
        self.assertEqual(dict(g.edges), before)


if __name__ == "__main__":
    unittest.main()
