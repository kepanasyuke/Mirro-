# -*- coding: utf-8 -*-
"""Многочастные вопросы: разбиение и ответ по частям."""
import unittest
from unittest import mock

from core import mirro_core as mc


class TestMultipartSplit(unittest.TestCase):
    """Разбиение составного вопроса на отдельные."""

    def test_splits_comparison_and_what_is(self):
        parts = mc._split_multipart("чем отличается кошка от собаки и что такое воздух")
        self.assertEqual(parts, ["чем отличается кошка от собаки", "что такое воздух"])

    def test_simple_question_not_split(self):
        self.assertEqual(mc._split_multipart("что такое воздух"), ["что такое воздух"])


class TestMultipartAnswer(unittest.TestCase):
    """Ответ по частям использует прямые обработчики, а не только базу."""

    def test_answers_parts_directly(self):
        def fake_direct(q):
            return {"content": "ответ: " + q, "strategy": "definition"}
        with mock.patch.object(mc, "_try_web_first", return_value=None), \
                mock.patch.object(mc, "_try_direct_handlers", side_effect=fake_direct):
            res = mc._multipart_answer(["что такое вода", "что такое воздух"], "ru")
        self.assertIsNotNone(res)
        self.assertEqual(res["strategy"], "multi")
        self.assertEqual(res["parts_covered"], 2)
        self.assertIn("что такое вода", res["content"])
        self.assertIn("что такое воздух", res["content"])


if __name__ == "__main__":
    unittest.main()
