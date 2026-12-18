# -*- coding: utf-8 -*-
"""Тесты чистки дублей-вариантов узлов графа (ё/е, дефис/пробел)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from algos.knowledge_cleanup import _canonical_name, _norm_variant, dedupe_node_variants  # noqa: E402
from algos.knowledge_graph import KnowledgeGraph  # noqa: E402


class TestKnowledgeCleanup(unittest.TestCase):
    def test_norm_variant(self):
        self.assertEqual(_norm_variant("Неопределенность"), "неопределенность")
        self.assertEqual(_norm_variant("неопределённость"), _norm_variant("неопределенность"))
        self.assertEqual(_norm_variant("b-дерево"), _norm_variant("b дерево"))

    def test_canonical_prefers_yo_and_hyphen(self):
        self.assertEqual(_canonical_name(["неопределенность", "неопределённость"]),
                         "неопределённость")
        self.assertEqual(_canonical_name(["b дерево", "b-дерево"]), "b-дерево")

    def test_dedupe_merges_edges_and_removes_alias(self):
        graph = KnowledgeGraph()
        graph.add_node("неопределенность")
        graph.add_node("неопределённость")
        graph.add_edge("неопределенность", "связано_с", "хаос")
        graph.add_edge("неопределённость", "связано_с", "риск")
        graph.add_edge("b дерево", "относится к", "структуры данных")
        graph.add_edge("b-дерево", "относится к", "индексы")
        merged = dedupe_node_variants(graph)
        self.assertEqual(merged, 2)
        self.assertIn("неопределённость", graph.nodes)
        self.assertNotIn("неопределенность", graph.nodes)
        self.assertIn("b-дерево", graph.nodes)
        self.assertNotIn("b дерево", graph.nodes)
        self.assertTrue(graph.has_edge("неопределённость", "связано_с", "хаос"))
        self.assertTrue(graph.has_edge("неопределённость", "связано_с", "риск"))
        self.assertTrue(graph.has_edge("b-дерево", "относится к", "индексы"))
        self.assertTrue(graph.has_edge("b-дерево", "относится к", "структуры данных"))
        neighbors = graph.neighbors("неопределённость")
        self.assertTrue(neighbors)

    def test_dedupe_is_idempotent(self):
        graph = KnowledgeGraph()
        graph.add_node("ёж")
        graph.add_node("еж")
        first = dedupe_node_variants(graph)
        second = dedupe_node_variants(graph)
        self.assertEqual(first, 1)
        self.assertEqual(second, 0)

    def test_dedupe_drops_self_loop_after_merge(self):
        graph = KnowledgeGraph()
        graph.add_edge("еж", "связано_с", "ёж")
        dedupe_node_variants(graph)
        self.assertNotIn(("ёж", "связано_с", "ёж"), graph.edges)
        self.assertEqual(graph.count_edges(), 0)

    def test_max_groups_limits_merges(self):
        graph = KnowledgeGraph()
        graph.add_node("еж")
        graph.add_node("ёж")
        graph.add_node("b дерево")
        graph.add_node("b-дерево")
        merged = dedupe_node_variants(graph, max_groups=1)
        self.assertEqual(merged, 1)

    def test_none_graph_is_safe(self):
        self.assertEqual(dedupe_node_variants(None), 0)


if __name__ == "__main__":
    unittest.main()
