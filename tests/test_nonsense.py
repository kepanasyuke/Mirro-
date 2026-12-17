# -*- coding: utf-8 -*-
"""Мусорный ввод с клавиатуры не уходит провайдеру: детектор и обработчик."""
import unittest

from core import mirro_core as mc


class TestNonsenseDetector(unittest.TestCase):
    def test_keyboard_mash_is_nonsense(self):
        self.assertTrue(mc._looks_like_nonsense("фывфыв ываыва"))
        self.assertTrue(mc._looks_like_nonsense("фывфыв"))
        self.assertTrue(mc._looks_like_nonsense("asdfgh"))
        self.assertTrue(mc._looks_like_nonsense("фывапролдж"))
        self.assertTrue(mc._looks_like_nonsense("аааааа"))

    def test_normal_queries_are_not_nonsense(self):
        for q in ("что такое вода?", "столица России", "привет", "кто ты",
                  "сколько будет 2 + 2?", "а можешь перКформулировать?",
                  "что такое ты?", "фотосинтез", "кто написал войну и мир?",
                  "Python"):
            self.assertFalse(mc._looks_like_nonsense(q), q)

    def test_nonsense_handler_answers_honestly(self):
        res = mc._try_direct_handlers("фывфыв ываыва")
        self.assertIsNotNone(res)
        self.assertEqual(res.get("strategy"), "nonsense")
        self.assertIn("набор букв", res.get("content", ""))


if __name__ == "__main__":
    unittest.main()
