# -*- coding: utf-8 -*-
"""Пробелы из gap_queue: русские описания, алиасы и факт о памяти."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (str(ROOT), str(ROOT / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from algos import concepts, ru_bridge  # noqa: E402
from algos.ru_descriptions import RU_TEXT  # noqa: E402
from algos.ru_bridge import RU_KEYS  # noqa: E402


class TestGapDescriptions(unittest.TestCase):
    def test_russian_texts_present(self):
        for key in ("angler", "flesh", "peck", "snare", "fissure"):
            text = RU_TEXT.get(key, "")
            self.assertGreater(len(text), 40, key)
            self.assertTrue(text[0].isupper(), key)

    def test_registry_has_russian_text(self):
        registry = concepts.build()
        for key in ("angler", "flesh", "peck", "snare", "fissure"):
            self.assertTrue((registry.get(key) or {}).get("ru"), key)

    def test_fissure_bad_alias_removed(self):
        registry = concepts.build()
        aliases = (registry.get("fissure") or {}).get("aliases") or ()
        self.assertNotIn("фиссурелла", aliases)
        self.assertIn(("fissure", "фиссурелла"), concepts._BAD_WIKI_PAIRS)

    def test_russian_questions_find_gap_concepts(self):
        pairs = (("что такое расщелина", "fissure"),
                 ("что такое рыболов", "angler"),
                 ("что такое плоть", "flesh"),
                 ("что такое силок", "snare"))
        for query, expected in pairs:
            found = concepts.find(query)
            self.assertIsNotNone(found, query)
            self.assertEqual(found["concept"]["id"], expected, query)

    def test_bridge_answers_in_russian(self):
        res = ru_bridge.bridge("что такое расщелина")
        self.assertIsNotNone(res)
        self.assertEqual(res["topic"], "fissure")
        self.assertIn("щель", res["content"])
        self.assertNotIn("Фиссурелла", res["content"])

    def test_bridge_keys_point_to_existing_topics(self):
        self.assertEqual(RU_KEYS.get("fissure"), ("расщелина",))
        self.assertIn("удильщик", RU_KEYS.get("angler", ()))


class TestRussianBatchDescriptions(unittest.TestCase):
    SAMPLE = ("thoroughness", "bluntness", "self reliance", "deduction", "oratory",
              "polish", "temerity", "metaphor", "fraction", "barometer", "theodolite",
              "benchmark", "narrative art", "horizon line", "sextant",
              "neighborliness", "finesse", "altruism", "openness", "tilling",
              "sagacity", "quest", "abyss", "triumph", "painstaking")

    def test_sample_entries_in_registry(self):
        registry = concepts.build()
        for key in self.SAMPLE:
            text = (registry.get(key) or {}).get("ru") or ""
            self.assertGreater(len(text), 25, key)
            self.assertTrue(text[0].isupper(), key)

    def test_bridge_answers_known_terms(self):
        pairs = (("что такое метафора", "metaphor"),
                 ("что такое дробь", "fraction"),
                 ("что такое барометр", "barometer"),
                 ("что такое добрососедство", "neighborliness"),
                 ("что такое альтруизм", "altruism"),
                 ("что такое вспашка", "tilling"),
                 ("что такое поиск", "quest"),
                 ("что такое бездна", "abyss"),
                 ("что такое памятка", "memento"),
                 ("что такое кропотливость", "painstaking"))
        for query, topic in pairs:
            res = ru_bridge.bridge(query)
            self.assertIsNotNone(res, query)
            self.assertEqual(res["topic"], topic, query)
            self.assertIn("—", res["content"])

    def test_russian_text_coverage_milestone(self):
        stats = concepts.stats()
        self.assertGreaterEqual(stats["with_ru"], 3390)
        self.assertGreaterEqual(len(RU_TEXT), 1800)


class TestFinalGapDescriptions(unittest.TestCase):
    """Последние 30 понятий без русского текста: описания и чистка алиасов."""
    KEYS = ("jack", "teasel", "doll", "incorruptibility", "lading", "shoddy",
            "barb", "cowrie", "hoop", "octavo", "pica", "rag", "burgess",
            "cockle", "culet", "curry", "gaff", "goodman", "hump", "pyx",
            "sizing", "must", "paten", "tan", "vintner", "assumption",
            "cam", "morn", "cog", "tine")

    def test_all_entries_in_registry(self):
        registry = concepts.build()
        for key in self.KEYS:
            text = (registry.get(key) or {}).get("ru") or ""
            self.assertGreater(len(text), 25, key)
            self.assertTrue(text[0].isupper(), key)

    def test_no_concepts_without_russian_text(self):
        from algos import self_metrics
        self.assertEqual(self_metrics.missing_russian(0), [])

    def test_bridge_answers_new_terms(self):
        pairs = (("что такое ворсянка", "teasel"),
                 ("что такое обруч", "hoop"),
                 ("что такое октаво", "octavo"),
                 ("что такое ветошь", "rag"),
                 ("что такое бюргер", "burgess"),
                 ("что такое багор", "gaff"),
                 ("что такое пиксида", "pyx"),
                 ("что такое дубление", "tan"),
                 ("что такое кулачок", "cam"),
                 ("что такое пика", "pica"),
                 ("что такое горб", "hump"))
        for query, topic in pairs:
            res = ru_bridge.bridge(query)
            self.assertIsNotNone(res, query)
            self.assertEqual(res["topic"], topic, query)
            self.assertIn("—", res["content"])

    def test_bad_wikidata_aliases_removed(self):
        registry = concepts.build()
        labels = (("pyx", "компас"), ("tan", "дания"), ("cam", "камерун"),
                  ("rag", "королевская галисийская академия"),
                  ("pica", "сороки"), ("octavo", "октава"))
        for topic, label in labels:
            self.assertIn((topic, label), concepts._BAD_WIKI_PAIRS)
        for topic, alias in (("pyx", "компас"), ("tan", "дания"),
                             ("cam", "камерун")):
            aliases = (registry.get(topic) or {}).get("aliases") or ()
            self.assertNotIn(alias, aliases, topic)


class TestMemoryLearningFact(unittest.TestCase):
    def test_why_memory_answers_from_curated_reasons(self):
        from core import mirro_core as mc
        res = mc._try_direct_handlers("почему память важна для обучения")
        self.assertIsNotNone(res)
        content = res.get("content", "")
        self.assertIn("потому что", content)
        self.assertIn("сохранения", content)
        self.assertNotIn("держать то, чем пользуешься", content)

    def test_curated_fact_added(self):
        import corpus_facts
        questions = {q: a for q, a in corpus_facts.FACTS}
        answer = questions.get("почему память важна для обучения", "")
        self.assertIn("Память важна для обучения", answer)
        self.assertIn("опыт", answer)
        keys = [corpus_facts._norm_question(q) for q, _a in corpus_facts.FACTS]
        self.assertEqual(len(keys), len(set(keys)))


if __name__ == "__main__":
    unittest.main()
