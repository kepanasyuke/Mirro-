# -*- coding: utf-8 -*-
"""Трасса размышления Mirro и разговор о своих рассуждениях."""
import unittest

from core import mirro_core as mc


class TestThoughtTrace(unittest.TestCase):
    def test_question_kind(self):
        self.assertEqual(mc._question_kind("что такое вода"),
                         "вопрос на определение")
        self.assertEqual(mc._question_kind("сколько будет 2 + 2?"), "вычисление")
        self.assertEqual(mc._question_kind("чем отличается кошка от собаки"),
                         "вопрос на сравнение")
        self.assertEqual(mc._question_kind("почему небо синее?"),
                         "вопрос о причине")

    def test_trace_mentions_kind_topic_strategy(self):
        steps = mc._thought_trace("что такое вода", {"strategy": "definition"})
        text = " ".join(steps).lower()
        self.assertIn("разобрала вопрос", text)
        self.assertIn("вода", text)
        self.assertIn("определение", text)

    def test_trace_for_react_includes_react_steps(self):
        old = list(mc._REACT_STEPS)
        mc._REACT_STEPS.clear()
        mc._REACT_STEPS.append({"thought": "посчитаю", "action": "calculator",
                                "observation": "2 + 2 = 4"})
        try:
            steps = mc._thought_trace("сколько будет 2 + 2?", {"strategy": "react"})
        finally:
            mc._REACT_STEPS[:] = old
        self.assertTrue(any("calculator" in s and "2 + 2 = 4" in s for s in steps),
                        steps)


class TestReasoningTalk(unittest.TestCase):
    def setUp(self):
        self._old = dict(mc._LAST_THOUGHT)
        mc._LAST_THOUGHT.clear()
        mc._LAST_THOUGHT.update({
            "prompt": "что такое вода",
            "steps": ["Разобрала вопрос: это вопрос на определение про «вода».",
                      "Решила, откуда отвечать: толкование слова нашлось в моих понятиях."],
            "answer": "Вода — прозрачная жидкость.",
        })

    def tearDown(self):
        mc._LAST_THOUGHT.clear()
        mc._LAST_THOUGHT.update(self._old)

    def test_detector(self):
        for q in ("как ты пришла к ответу?", "почему ты так решила?",
                  "объясни свой ответ", "расскажи, как ты рассуждала"):
            self.assertTrue(mc._is_asking_reasoning(q), q)
        for q in ("что такое вода", "как ты думаешь?", "почему небо синее?"):
            self.assertFalse(mc._is_asking_reasoning(q), q)

    def test_recap_contains_last_trace(self):
        text = mc._reasoning_recap()
        self.assertIn("что такое вода", text)
        self.assertIn("Разобрала вопрос", text)
        self.assertIn("Вода — прозрачная жидкость.", text)

    def test_handler_returns_recap(self):
        res = mc._try_direct_handlers("как ты пришла к ответу?")
        self.assertIsNotNone(res)
        self.assertEqual(res.get("strategy"), "reasoning_talk")
        self.assertIn("я рассуждала так", res.get("content", ""))

    def test_recap_without_history(self):
        mc._LAST_THOUGHT.clear()
        self.assertIn("ещё не отвечала", mc._reasoning_recap())


if __name__ == "__main__":
    unittest.main()
