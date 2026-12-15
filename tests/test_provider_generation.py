# -*- coding: utf-8 -*-
"""provider-generation: генерация провайдером поверх найденного контекста."""
import unittest

from core import mirro_core as mc
import scripts.providers as providers


class TestProviderGeneration(unittest.TestCase):
    def test_none_without_keys(self):
        old = providers.provider_available
        providers.provider_available = lambda: False
        try:
            self.assertIsNone(mc.try_provider_over_context("вопрос"))
        finally:
            providers.provider_available = old

    def test_generates_with_found_context_when_key_available(self):
        old_avail = providers.provider_available
        old_fallback = providers.fallback
        old_snippets = mc._found_context_snippets
        seen = {}

        def fake_fallback(prompt, system=None):
            seen["prompt"] = prompt
            seen["system"] = system
            return "сгенерированный ответ по фактам"

        providers.provider_available = lambda: True
        providers.fallback = fake_fallback
        mc._found_context_snippets = lambda prompt, limit=3: "факт про воду"
        try:
            ans = mc.try_provider_over_context("вопрос про воду", "Пользователь: вода")
        finally:
            providers.provider_available = old_avail
            providers.fallback = old_fallback
            mc._found_context_snippets = old_snippets
        self.assertEqual(ans, "сгенерированный ответ по фактам")
        self.assertIn("факт про воду", seen["system"])
        self.assertIn("Пользователь: вода", seen["system"])

    def test_none_when_no_found_context(self):
        old_avail = providers.provider_available
        old_snippets = mc._found_context_snippets
        providers.provider_available = lambda: True
        mc._found_context_snippets = lambda prompt, limit=3: ""
        try:
            self.assertIsNone(mc.try_provider_over_context("вопрос"))
        finally:
            providers.provider_available = old_avail
            mc._found_context_snippets = old_snippets

    def test_fallback_chain_uses_context_generation_with_honest_confidence(self):
        saved = (mc._web_answer, mc._graph_infer_unknown, mc.try_react,
                 mc.try_generate, mc.try_provider_over_context, mc.try_provider)
        mc._web_answer = lambda prompt: None
        mc._graph_infer_unknown = lambda prompt: None
        mc.try_react = lambda prompt: None
        mc.try_generate = lambda prompt, context="": None
        mc.try_provider_over_context = lambda prompt, context="": "по контексту"
        mc.try_provider = lambda prompt, context="": "провайдер"
        try:
            res = mc._fallback_chain("вопрос", "история")
        finally:
            (mc._web_answer, mc._graph_infer_unknown, mc.try_react,
             mc.try_generate, mc.try_provider_over_context, mc.try_provider) = saved
        self.assertEqual(res["content"], "по контексту")
        self.assertEqual(res["strategy"], "provider")
        self.assertEqual(res["confidence"], 0.4)


if __name__ == "__main__":
    unittest.main()
