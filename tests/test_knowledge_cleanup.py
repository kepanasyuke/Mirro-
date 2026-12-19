# -*- coding: utf-8 -*-
"""Тесты чистки дублей-вариантов узлов графа (ё/е, дефис/пробел)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from algos.knowledge_cleanup import (  # noqa: E402
    _canonical_name, _norm_variant, clean_graph_junk, dedupe_node_variants,
    junk_node_names,
)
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


class TestGraphJunkCleanup(unittest.TestCase):
    def _junk_graph(self):
        graph = KnowledgeGraph()
        graph.add_node("память")
        graph.add_node("хаос")
        graph.add_node("а")
        graph.add_node("42")
        graph.add_edge("память", "связано_с", "хаос", weight=0.2)
        graph.add_edge("память", "связано_с", "понятие", weight=0.8)
        graph.edges[("память", "связано_с", "память")] = 1.0
        graph.add_edge("а", "связано_с", "хаос", weight=0.2)
        graph.add_edge("42", "равен", "ответ", weight=1.0)
        graph.add_edge("память", "влияет на", "хаос", weight=0.1)
        return graph

    def test_junk_node_names(self):
        graph = self._junk_graph()
        names = set(junk_node_names(graph))
        self.assertEqual(names, {"а", "42"})

    def test_clean_removes_loops_weak_noise_and_junk(self):
        graph = self._junk_graph()
        result = clean_graph_junk(graph)
        self.assertEqual(result, {"self_loops": 1, "junk_nodes": 2, "weak_edges": 2})
        self.assertFalse(graph.has_edge("память", "связано_с", "память"))
        self.assertFalse(graph.has_edge("память", "связано_с", "хаос"))
        self.assertTrue(graph.has_edge("память", "связано_с", "понятие"))
        # слабое ребро с другим предикатом не трогаем
        self.assertTrue(graph.has_edge("память", "влияет на", "хаос"))
        self.assertNotIn("а", graph.nodes)
        self.assertNotIn("42", graph.nodes)
        self.assertNotIn(("42", "равен", "ответ"), graph.edges)

    def test_clean_rebuilds_neighbours_and_is_idempotent(self):
        graph = self._junk_graph()
        clean_graph_junk(graph)
        pairs = {(pred, dst) for pred, dst, _w in graph.neighbors("память")}
        self.assertIn(("связано_с", "понятие"), pairs)
        self.assertNotIn(("связано_с", "хаос"), pairs)
        self.assertIn(("влияет на", "хаос"), pairs)
        again = clean_graph_junk(graph)
        self.assertEqual(again, {"self_loops": 0, "junk_nodes": 0, "weak_edges": 0})

    def test_clean_none_is_safe(self):
        self.assertEqual(clean_graph_junk(None),
                         {"self_loops": 0, "junk_nodes": 0, "weak_edges": 0})


if __name__ == "__main__":
    unittest.main()
