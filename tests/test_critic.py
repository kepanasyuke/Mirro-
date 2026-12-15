# -*- coding: utf-8 -*-
"""Критик ответа перед выдачей: _verify_answer и гейт в build_response."""
import unittest

from core import mirro_core as mc


class TestVerifyAnswer(unittest.TestCase):
    def test_empty_answer_is_rejected(self):
        self.assertFalse(mc._verify_answer("что такое вода", ""))
        self.assertFalse(mc._verify_answer("что такое вода", "   "))
        self.assertFalse(mc._verify_answer("что такое вода", None))

    def test_verbatim_repeat_of_prev_is_rejected(self):
        ans = "Вода — прозрачная жидкость без вкуса и запаха."
        self.assertFalse(mc._verify_answer("что такое вода", ans, prev=ans))

    def test_bad_answer_is_rejected(self):
        self.assertFalse(mc._verify_answer("что такое вода", "коротко"))

    def test_good_answer_passes(self):
        ans = "Вода — прозрачная жидкость без вкуса и запаха."
        self.assertTrue(mc._verify_answer("что такое вода", ans))

    def test_skip_strategies_cover_short_direct_answers(self):
        self.assertIn("skill", mc._CRITIC_SKIP_STRATEGIES)
        self.assertIn("capital", mc._CRITIC_SKIP_STRATEGIES)


if __name__ == "__main__":
    unittest.main()
