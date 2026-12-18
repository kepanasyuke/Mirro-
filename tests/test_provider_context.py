# -*- coding: utf-8 -*-
"""Проброс context (истории диалога) до try_provider в фолбэк-цепочке."""
import unittest

from core import mirro_core as mc


class TestProviderContext(unittest.TestCase):
    def _pc_patch(self, **kw):
        saved = {}
        for name, value in kw.items():
            saved[name] = getattr(mc, name)
            setattr(mc, name, value)
        return saved

    def _pc_restore(self, saved):
        for name, value in saved.items():
            setattr(mc, name, value)

    def test_fallback_chain_passes_context_to_provider(self):
        seen = {}

        def fake_provider(prompt, context=""):
            seen["prompt"] = prompt
            seen["context"] = context
            return "ответ провайдера"

        saved = self._pc_patch(
            _web_answer=lambda prompt: None,
            _graph_infer_unknown=lambda prompt: None,
            try_react=lambda prompt: None,
            try_generate=lambda prompt, context="": None,
            try_provider_over_context=lambda prompt, context="": None,
            try_provider=fake_provider)
        try:
            res = mc._fallback_chain("вопрос", "Пользователь: а\nMirro: б")
        finally:
            self._pc_restore(saved)
        self.assertEqual(seen["context"], "Пользователь: а\nMirro: б")
        self.assertEqual(res["content"], "ответ провайдера")
        self.assertEqual(res["strategy"], "provider")

    def test_fallback_chain_without_context_keeps_empty(self):
        seen = {}
        saved = self._pc_patch(
            _web_answer=lambda prompt: None,
            _graph_infer_unknown=lambda prompt: None,
            try_react=lambda prompt: None,
            try_generate=lambda prompt, context="": None,
            try_provider_over_context=lambda prompt, context="": None,
            try_provider=lambda prompt, context="": (seen.update(context=context) or None))
        try:
            res = mc._fallback_chain("вопрос")
        finally:
            self._pc_restore(saved)
        self.assertEqual(seen["context"], "")
        self.assertEqual(res["strategy"], "unknown")

    def test_search_answer_by_database_passes_context_to_fallback(self):
        seen = {}

        def fake_graph_or_web(prompt, context=""):
            seen["context"] = context
            return {"content": "ok", "strategy": "graph_infer"}

        saved = self._pc_patch(
            _definition_first=lambda prompt: None,
            _search_best=lambda prompt, cluster: (None, 0.0, False),
            _answer_from_graph_or_web=fake_graph_or_web)
        try:
            res = mc._search_answer_by_database("вопрос", "ru", "история")
        finally:
            self._pc_restore(saved)
        self.assertEqual(seen["context"], "история")
        self.assertEqual(res["content"], "ok")

    def test_answer_from_graph_or_web_passes_context_to_fallback(self):
        seen = {}

        def fake_fallback(prompt, context=""):
            seen["context"] = context
            return {"content": "ok", "strategy": "provider"}

        saved = self._pc_patch(
            _graph_infer_unknown=lambda prompt: None,
            _web_answer=lambda prompt: None,
            _fallback_chain=fake_fallback)
        try:
            mc._answer_from_graph_or_web("вопрос", "контекст")
        finally:
            self._pc_restore(saved)
        self.assertEqual(seen["context"], "контекст")

    def test_answer_by_search_stages_passes_context_to_search_answer(self):
        seen = {}

        def fake_search(prompt, cluster, context=""):
            seen["context"] = context
            return {"content": "ответ поиска", "strategy": "base"}

        saved = self._pc_patch(
            _enrich_followup=lambda prompt, context: prompt,
            _multipart_from_parts=lambda prompt, cluster, context: None,
            _search_answer=fake_search)
        try:
            _prompt, res = mc._answer_by_search_stages("вопрос", "ru", "история")
        finally:
            self._pc_restore(saved)
        self.assertEqual(seen["context"], "история")
        self.assertEqual(res["content"], "ответ поиска")


if __name__ == "__main__":
    unittest.main()
