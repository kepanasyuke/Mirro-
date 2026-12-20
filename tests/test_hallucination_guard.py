# -*- coding: utf-8 -*-
"""Guard от галлюцинаций локальной генерации: неподтверждённые числа."""
import unittest

from core import mirro_core as mc


class TestNumbersGrounded(unittest.TestCase):
    def test_invented_numbers_rejected(self):
        ans = ("Вода — жидкость, имеет температуру от -180 до +373 градусов "
               "по Цельсию.")
        self.assertFalse(mc._numbers_grounded(
            "а можешь перКформулировать?", ans, "Пользователь: что такое вода?"))

    def test_numbers_from_context_accepted(self):
        self.assertTrue(mc._numbers_grounded(
            "что такое вода?", "Вода кипит при 100 градусах.",
            "Mirro: вода кипит при 100 градусах."))

    def test_answer_without_numbers_accepted(self):
        self.assertTrue(mc._numbers_grounded(
            "а можешь перКформулировать?",
            "Вода — прозрачная жидкость без вкуса и запаха.", ""))


class TestFallbackHallucinationGuard(unittest.TestCase):
    def _patch(self, **kw):
        saved = {}
        for name, value in kw.items():
            saved[name] = getattr(mc, name)
            setattr(mc, name, value)
        return saved

    def _restore(self, saved):
        for name, value in saved.items():
            setattr(mc, name, value)

    def test_local_hallucination_is_rejected(self):
        ans = "Вода имеет температуру от -180 до +373 градусов по Цельсию."
        saved = self._patch(
            _web_answer=lambda prompt: None,
            _graph_infer_unknown=lambda prompt: None,
            try_react=lambda prompt: None,
            try_generate=lambda prompt, context="": ans,
            try_provider_over_context=lambda prompt, context="": None,
            try_provider=lambda prompt, context="": None,
            _provider_keyed=lambda: False)
        try:
            res = mc._fallback_chain("а можешь перКформулировать?", "вода")
        finally:
            self._restore(saved)
        self.assertEqual(res["strategy"], "unknown")
        self.assertIn("Не нашла", res["content"])

    def test_keyed_provider_answer_is_trusted(self):
        saved = self._patch(
            _web_answer=lambda prompt: None,
            _graph_infer_unknown=lambda prompt: None,
            try_react=lambda prompt: None,
            try_generate=lambda prompt, context="": None,
            try_provider_over_context=lambda prompt, context="": None,
            try_provider=lambda prompt, context="": "8 планет",
            _provider_keyed=lambda: True)
        try:
            res = mc._fallback_chain("сколько планет в Солнечной системе?")
        finally:
            self._restore(saved)
        self.assertEqual(res["strategy"], "provider")
        self.assertEqual(res["content"], "8 планет")

    def test_definition_term_extraction(self):
        self.assertEqual(mc._definition_term("Что такое фывапролдж?"), "фывапролдж")
        self.assertEqual(mc._definition_term("сколько планет?"), "")
        self.assertTrue(mc._unknown_definition_term("что такое фывапролдж?"))
        self.assertFalse(mc._unknown_definition_term("что такое вода?"))

    def test_unknown_definition_term_skips_local_generation(self):
        calls = []
        saved = self._patch(
            _web_answer=lambda prompt: None,
            _graph_infer_unknown=lambda prompt: None,
            try_react=lambda prompt: None,
            try_generate=lambda prompt, context="": (
                calls.append("gen"), "Фывапролдж — это металл.")[1],
            try_provider_over_context=lambda prompt, context="": None,
            try_provider=lambda prompt, context="": None,
            _provider_keyed=lambda: False)
        try:
            res = mc._fallback_chain("что такое фывапролдж?")
        finally:
            self._restore(saved)
        self.assertEqual(res["strategy"], "unknown")
        self.assertEqual(calls, [])
        self.assertIn("Не нашла", res["content"])

    def test_unknown_definition_term_skips_web(self):
        calls = []

        def fake_web(prompt):
            calls.append("web")
            return None

        saved = self._patch(
            _web_answer=fake_web,
            _graph_infer_unknown=lambda prompt: (calls.append("graph"), None)[1],
            try_react=lambda prompt: (calls.append("react"), None)[1],
            try_generate=lambda prompt, context="": (calls.append("gen"), "выдумка")[1],
            try_provider_over_context=lambda prompt, context="": None,
            try_provider=lambda prompt, context="": None,
            _provider_keyed=lambda: False)
        try:
            res = mc._fallback_chain("что такое ксфдшфыва?")
        finally:
            self._restore(saved)
        self.assertEqual(res["strategy"], "unknown")
        self.assertEqual(calls, [])
        self.assertIn("Не нашла", res["content"])

    def test_web_skips_unknown_definition_term(self):
        calls = []
        saved = self._patch(
            try_web=lambda query: (calls.append(query), "Неизвестное слово — металл.")[1])
        try:
            res = mc._web_answer("что такое ксфдшфыва?")
        finally:
            self._restore(saved)
        self.assertIsNone(res)
        self.assertEqual(calls, [])

    def test_grounded_local_generation_is_accepted(self):
        saved = self._patch(
            _web_answer=lambda prompt: None,
            _graph_infer_unknown=lambda prompt: None,
            try_react=lambda prompt: None,
            try_generate=lambda prompt, context="": "Вода кипит при 100 градусах.",
            try_provider_over_context=lambda prompt, context="": None,
            try_provider=lambda prompt, context="": None,
            _provider_keyed=lambda: False)
        try:
            res = mc._fallback_chain("что такое вода?", "вода кипит при 100 градусах")
        finally:
            self._restore(saved)
        self.assertEqual(res["strategy"], "provider")


if __name__ == "__main__":
    unittest.main()
