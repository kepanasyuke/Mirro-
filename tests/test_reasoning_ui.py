# -*- coding: utf-8 -*-
"""reasoning-ui: reasoning модели в поле reasoning API и блок «ДУМАЛА» в UI."""
import pathlib
import unittest

from core import mirro_core as mc

ROOT = pathlib.Path(__file__).resolve().parent.parent


class TestReasoningPayload(unittest.TestCase):
    def _payload(self, response):
        h = mc.MirroAPI.__new__(mc.MirroAPI)
        return h._chat_payload([], "mirro/default", response, "вопрос")

    def test_reasoning_field_present(self):
        payload = self._payload({"content": "ответ", "thinking": ["шаг"]})
        msg = payload["choices"][0]["message"]
        self.assertIn("reasoning", msg)
        self.assertTrue(msg["reasoning"])
        self.assertEqual(msg["reasoning"], msg["reasoning_content"])

    def test_model_reasoning_takes_priority(self):
        payload = self._payload({"content": "ответ",
                                 "reasoning": "модельное рассуждение"})
        msg = payload["choices"][0]["message"]
        self.assertEqual(msg["reasoning"], "модельное рассуждение")

    def test_empty_model_reasoning_keeps_old_behavior(self):
        payload = self._payload({"content": "ответ", "reasoning": ""})
        msg = payload["choices"][0]["message"]
        self.assertEqual(msg["reasoning"], msg["reasoning_content"])


class TestReasoningUi(unittest.TestCase):
    def test_index_reads_reasoning_first(self):
        html = (ROOT / "web" / "index.html").read_text("utf-8")
        self.assertIn("message?.reasoning ||", html)
        self.assertIn("reasoning_content", html)


if __name__ == "__main__":
    unittest.main()
