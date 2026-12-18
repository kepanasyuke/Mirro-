# -*- coding: utf-8 -*-
"""Режим размышления Mirro: qwen3 с thinking по флагу/кнопке, reasoning в «думала»."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import mirro_core as mc  # noqa: E402


class TestThinkModeCore(unittest.TestCase):
    def test_requested_by_flag_or_model(self):
        self.assertTrue(mc._think_mode_requested({"think_mode": True}))
        self.assertTrue(mc._think_mode_requested({"thinking_mode": True}))
        self.assertTrue(mc._think_mode_requested({"model": "mirro/think"}))
        self.assertFalse(mc._think_mode_requested({"model": "mirro/default"}))
        self.assertFalse(mc._think_mode_requested({}))
        self.assertFalse(mc._think_mode_requested(None))

    def test_try_think_mode_returns_reasoning(self):
        from scripts import providers
        old = providers.chat
        seen = {}

        def fake_chat(prompt, system=None, **kwargs):
            seen["prompt"] = prompt
            seen["system"] = system
            seen["think"] = kwargs.get("think")
            seen["max_tokens"] = kwargs.get("max_tokens")
            seen["model"] = kwargs.get("model")
            seen["timeout"] = kwargs.get("timeout")
            return {"content": "Небо синее из-за рассеяния света.",
                    "reasoning": "Свет рассеивается в атмосфере сильнее всего."}

        providers.chat = fake_chat
        try:
            res = mc.try_think_mode("почему небо синее?", "Пользователь: привет")
        finally:
            providers.chat = old
        self.assertEqual(res["strategy"], "think_mode")
        self.assertEqual(res["content"], "Небо синее из-за рассеяния света.")
        self.assertIn("рассеивается", res["reasoning"])
        self.assertTrue(any("qwen3" in s for s in res["thinking"]))
        self.assertEqual(seen["prompt"], "почему небо синее?")
        self.assertTrue(seen["think"])
        self.assertEqual(seen["max_tokens"], 900)
        self.assertEqual(seen["model"], "qwen3:1.7b")
        self.assertEqual(seen["timeout"], 240)
        self.assertIn("История диалога", seen["system"])

    def test_try_think_mode_drops_current_prompt_from_history(self):
        from scripts import providers
        old = providers.chat
        seen = {}

        def fake_chat(prompt, system=None, **kwargs):
            seen["system"] = system
            return {"content": "Ответ", "reasoning": "Ход мысли"}

        providers.chat = fake_chat
        try:
            mc.try_think_mode("вопрос", "Пользователь: вопрос")
        finally:
            providers.chat = old
        self.assertNotIn("История диалога", seen["system"])

    def test_providers_chat_reads_thinking_field(self):
        import json
        import urllib.request
        payload = json.dumps({"message": {"content": "Ответ модели",
                                          "thinking": "Рассуждение модели"}}).encode("utf-8")
        response = type("R", (), {"__enter__": lambda self: self,
                                  "__exit__": lambda self, *a: False,
                                  "read": lambda self: payload})()
        old = urllib.request.urlopen
        captured = {}

        def _tm_fake_urlopen(req, timeout=None):
            captured["body"] = json.loads(req.data.decode("utf-8"))
            return response

        urllib.request.urlopen = _tm_fake_urlopen
        try:
            from scripts import providers
            out = providers.chat("вопрос", think=True, model="qwen3:1.7b")
        finally:
            urllib.request.urlopen = old
        self.assertEqual(out["content"], "Ответ модели")
        self.assertEqual(out["reasoning"], "Рассуждение модели")
        self.assertEqual(captured["body"]["model"], "qwen3:1.7b")
        self.assertTrue(captured["body"]["think"])

    def test_try_think_mode_without_reasoning_gets_honest_note(self):
        from scripts import providers
        old = providers.chat
        providers.chat = lambda prompt, system=None, **kw: {"content": "Короткий ответ.", "reasoning": ""}
        try:
            res = mc.try_think_mode("вопрос")
        finally:
            providers.chat = old
        self.assertIn("без текста рассуждения", res["reasoning"])

    def test_try_think_mode_unavailable_returns_none(self):
        from scripts import providers
        old = providers.chat
        providers.chat = lambda prompt, system=None, **kw: None
        try:
            res = mc.try_think_mode("вопрос")
        finally:
            providers.chat = old
        self.assertIsNone(res)

    def test_try_think_mode_exception_returns_none(self):
        from scripts import providers
        old = providers.chat

        def _tm_chat_boom(prompt, system=None, **kw):
            raise RuntimeError("ollama недоступна")

        providers.chat = _tm_chat_boom
        try:
            res = mc.try_think_mode("вопрос")
        finally:
            providers.chat = old
        self.assertIsNone(res)


class TestChatHandlerThinkMode(unittest.TestCase):
    def _make_handler(self):
        h = mc.MirroAPI.__new__(mc.MirroAPI)
        h.sent = []
        h.wfile = None
        h._json = lambda data, status=200: h.sent.append(("json", status, data))
        h.send_response = lambda status: None
        h.send_header = lambda *a, **k: None
        h.end_headers = lambda: None
        return h

    def setUp(self):
        self._orig = (mc.try_think_mode, mc.build_response, mc._append_dialogue_log)
        mc._append_dialogue_log = lambda *a, **k: None

    def tearDown(self):
        mc.try_think_mode, mc.build_response, mc._append_dialogue_log = self._orig

    def test_think_mode_answer_carries_model_reasoning(self):
        mc.try_think_mode = lambda prompt, context="": {
            "content": "Ответ модели", "strategy": "think_mode",
            "reasoning": "Рассуждение модели: шаг 1, шаг 2", "thinking": ["шаг"]}
        mc.build_response = lambda *a, **k: {"content": "обычный", "strategy": "base"}
        h = self._make_handler()
        h._handle_chat({"messages": [{"role": "user", "content": "почему небо синее?"}],
                        "think_mode": True})
        _kind, _status, payload = h.sent[-1]
        message = payload["choices"][0]["message"]
        self.assertEqual(message["content"], "Ответ модели")
        self.assertEqual(message["reasoning"], "Рассуждение модели: шаг 1, шаг 2")

    def test_think_mode_model_alias_triggers(self):
        mc.try_think_mode = lambda prompt, context="": {
            "content": "Ответ по модели", "strategy": "think_mode",
            "reasoning": "ход мысли", "thinking": []}
        mc.build_response = lambda *a, **k: {"content": "обычный", "strategy": "base"}
        h = self._make_handler()
        h._handle_chat({"messages": [{"role": "user", "content": "вопрос"}],
                        "model": "mirro/think"})
        _kind, _status, payload = h.sent[-1]
        self.assertEqual(payload["choices"][0]["message"]["content"], "Ответ по модели")

    def test_think_mode_unavailable_falls_back_honestly(self):
        mc.try_think_mode = lambda prompt, context="": None
        mc.build_response = lambda *a, **k: {
            "content": "Обычный ответ из базы.", "strategy": "base", "thinking": ["шаг"]}
        h = self._make_handler()
        h._handle_chat({"messages": [{"role": "user", "content": "что такое вода?"}],
                        "think_mode": True})
        _kind, _status, payload = h.sent[-1]
        message = payload["choices"][0]["message"]
        self.assertEqual(message["content"], "Обычный ответ из базы.")
        self.assertIn("честный откат", message["reasoning"])
        self.assertIn("честный откат", message["reasoning_content"])

    def test_ordinary_chat_does_not_call_think_mode(self):
        called = []
        mc.try_think_mode = lambda prompt, context="": (called.append(1), None)[1]
        mc.build_response = lambda *a, **k: {
            "content": "Быстрый обычный ответ.", "strategy": "definition", "thinking": ["шаг"]}
        h = self._make_handler()
        h._handle_chat({"messages": [{"role": "user", "content": "что такое вода?"}]})
        _kind, _status, payload = h.sent[-1]
        message = payload["choices"][0]["message"]
        self.assertEqual(called, [])
        self.assertEqual(message["content"], "Быстрый обычный ответ.")
        self.assertNotIn("честный откат", message["reasoning"])


class TestThinkModeUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "web" / "index.html").read_text("utf-8")

    def test_button_and_toggle_present(self):
        self.assertIn('id="thinkBtn"', self.html)
        self.assertIn("toggleThinkMode()", self.html)
        self.assertIn("mirro_think_mode", self.html)
        self.assertIn(".think-btn", self.html)

    def test_send_chat_passes_think_mode(self):
        start = self.html.find("async function sendChat(")
        body = self.html[start:self.html.find("\n}", start)]
        self.assertIn("reqBody.think_mode = true", body)
        self.assertIn("if (thinkMode)", body)

    def test_reasoning_is_rendered_in_dumala(self):
        self.assertIn("message?.reasoning", self.html)
        self.assertIn("<summary>думала</summary>", self.html)


if __name__ == "__main__":
    unittest.main()
