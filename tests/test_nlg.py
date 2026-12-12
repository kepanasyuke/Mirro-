# -*- coding: utf-8 -*-
"""Тесты NLG из триплетов графа (algos/nlg.py)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from algos import nlg
from algos.knowledge_graph import KnowledgeGraph


def _graph(extra=()):
    g = KnowledgeGraph()
    g.from_triples([
        ("вода", "необходима для", "жизнь"),
        ("вода", "связано_с", "река"),
        ("вода", "кипит при", "100 градусов"),
        ("вода", "про_понятие", "а как вода"),
    ] + list(extra))
    return g


class TestFacts(unittest.TestCase):
    def test_filters_plumbing_and_noise(self):
        rows = nlg.facts("вода", _graph())
        preds = [f["pred"] for f in rows]
        self.assertIn("необходима для", preds)
        self.assertIn("кипит при", preds)
        self.assertNotIn("связано_с", preds)
        self.assertNotIn("про_понятие", preds)

    def test_sorted_by_weight(self):
        g = KnowledgeGraph()
        g.add_edge("вода", "кипит при", "100 градусов", weight=0.2)
        g.add_edge("вода", "необходима для", "жизнь", weight=1.0)
        rows = nlg.facts("вода", g)
        self.assertEqual(rows[0]["obj"], "жизнь")

    def test_dedupes_same_fact(self):
        g = KnowledgeGraph()
        g.add_edge("вода", "необходима для", "жизнь", weight=1.0)
        g.add_edge("вода", "необходима для", "жизнь", weight=0.99)
        rows = nlg.facts("вода", g)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["weight"], 1.0)


class TestCompose(unittest.TestCase):
    def test_what_is_sentence_not_chunks(self):
        text = nlg.compose("вода", "", _graph())
        self.assertIsNotNone(text)
        self.assertIn("необходима для жизнь", text.lower())
        self.assertNotIn("→", text)
        self.assertNotIn("вес", text)

    def test_why_uses_reason_fact(self):
        text = nlg.compose("вода", "почему вода нужна", _graph())
        self.assertIsNotNone(text)
        self.assertTrue(text.startswith("Потому что"), text)
        self.assertIn("необходима для", text)

    def test_why_none_without_reason(self):
        g = KnowledgeGraph()
        g.from_triples([("вода", "кипит при", "100 градусов")])
        self.assertIsNone(nlg.compose("вода", "почему", g))

    def test_how_lists_steps(self):
        text = nlg.compose("вода", "как работает вода", _graph())
        self.assertIsNotNone(text)
        self.assertTrue(text.startswith("Как:"), text)

    def test_unknown_topic_none(self):
        self.assertIsNone(nlg.compose("луна", "", _graph()))

    def test_empty_topic_none(self):
        self.assertIsNone(nlg.compose("", "почему", _graph()))


class TestMore(unittest.TestCase):
    def test_followup_uses_graph_fact(self):
        text = nlg.try_more("а что ещё ты знаешь про воду?", _graph())
        self.assertIsNotNone(text)
        self.assertIn("Ещё про", text)
        self.assertIn("кипит при", text)

    def test_followup_uninflected_form(self):
        # «воду» → узел «вода» с фактами
        text = nlg.try_more("что ещё про воду", _graph())
        self.assertIsNotNone(text)
        self.assertIn("вода", text)

    def test_not_a_followup(self):
        self.assertIsNone(nlg.try_more("что такое вода?", _graph()))

    def test_followup_unknown_topic_none(self):
        self.assertIsNone(nlg.try_more("а что ещё про луну?", _graph()))


if __name__ == "__main__":
    unittest.main()
