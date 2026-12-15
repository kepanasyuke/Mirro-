# -*- coding: utf-8 -*-
"""try_generate: локальная генерация как шаг фолбэка перед try_provider."""
import unittest

from core import mirro_core as mc
import scripts.providers as providers


class TestTryGenerate(unittest.TestCase):
    def test_uses_providers_generate(self):
        old = providers.generate
        providers.generate = lambda query, system=None: "локальный ответ"
        try:
            self.assertEqual(mc.try_generate("вопрос"), "локальный ответ")
        finally:
            providers.generate = old

    def test_none_when_unavailable(self):
        old = providers.generate
        providers.generate = lambda query, system=None: None
        try:
            self.assertIsNone(mc.try_generate("вопрос"))
        finally:
            providers.generate = old

    def test_generate_is_before_provider_in_fallback(self):
        old = (mc._web_answer, mc._graph_infer_unknown, mc.try_generate,
               mc.try_provider, mc.try_react)
        calls = []
        mc._web_answer = lambda prompt: None
        mc._graph_infer_unknown = lambda prompt: None
        mc.try_react = lambda prompt: None
        mc.try_generate = lambda prompt, context="": (calls.append("gen"), "сгенерировано")[1]
        mc.try_provider = lambda prompt, context="": (calls.append("prov"), "провайдер")[1]
        try:
            res = mc._fallback_chain("вопрос-без-ответа")
        finally:
            (mc._web_answer, mc._graph_infer_unknown, mc.try_generate,
             mc.try_provider, mc.try_react) = old
        self.assertEqual(res.get("strategy"), "provider")
        self.assertEqual(res.get("content"), "сгенерировано")
        self.assertEqual(calls, ["gen"])

    def test_provider_used_when_generate_none(self):
        old = (mc._web_answer, mc._graph_infer_unknown, mc.try_generate,
               mc.try_provider, mc.try_react)
        calls = []
        mc._web_answer = lambda prompt: None
        mc._graph_infer_unknown = lambda prompt: None
        mc.try_react = lambda prompt: None
        mc.try_generate = lambda prompt, context="": (calls.append("gen"), None)[1]
        mc.try_provider = lambda prompt, context="": (calls.append("prov"), "провайдер")[1]
        try:
            res = mc._fallback_chain("вопрос-без-ответа")
        finally:
            (mc._web_answer, mc._graph_infer_unknown, mc.try_generate,
             mc.try_provider, mc.try_react) = old
        self.assertEqual(res.get("content"), "провайдер")
        self.assertEqual(calls, ["gen", "prov"])

    def test_hint_unchanged_without_local_model(self):
        old = (mc._web_answer, mc._graph_infer_unknown, mc.try_generate,
               mc.try_provider, mc.try_react)
        mc._web_answer = lambda prompt: None
        mc._graph_infer_unknown = lambda prompt: None
        mc.try_react = lambda prompt: None
        mc.try_generate = lambda prompt, context="": None
        mc.try_provider = lambda prompt, context="": None
        try:
            res = mc._fallback_chain("вопрос-без-ответа")
        finally:
            (mc._web_answer, mc._graph_infer_unknown, mc.try_generate,
             mc.try_provider, mc.try_react) = old
        self.assertEqual(res.get("strategy"), "unknown")
        self.assertIn("Не нашла", res.get("content", ""))


if __name__ == "__main__":
    unittest.main()
