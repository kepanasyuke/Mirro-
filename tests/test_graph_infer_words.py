# -*- coding: utf-8 -*-
"""Быстрая проверка целого слова в запросе (graph_infer._is_word_in_q)."""
import unittest

from algos.graph_infer import _is_word_in_q


class TestWordInQuery(unittest.TestCase):
    def test_whole_word_matches(self):
        self.assertTrue(_is_word_in_q("стол", "что такое стол?"))
        self.assertTrue(_is_word_in_q("фотон", "расскажи про ФОТОН"))

    def test_substring_is_not_a_word(self):
        self.assertFalse(_is_word_in_q("стол", "столица и столовая"))
        self.assertFalse(_is_word_in_q("дар", "удар и подарок"))

    def test_absent_prefix_returns_false(self):
        self.assertFalse(_is_word_in_q("ксфдшфыва", "что такое фывапролдж?"))

    def test_pattern_cache_reuses_compiled_regex(self):
        import algos.graph_infer as gi
        gi._WQ_PATTERNS.pop("квант", None)
        self.assertFalse(_is_word_in_q("квант", "квантовая механика"))
        self.assertIn("квант", gi._WQ_PATTERNS)
        self.assertTrue(_is_word_in_q("квант", "про квант вопрос"))


if __name__ == "__main__":
    unittest.main()
