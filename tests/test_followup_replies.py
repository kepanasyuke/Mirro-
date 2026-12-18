# -*- coding: utf-8 -*-
"""Follow-up-реплики API: «а что ещё?» и «переформулируй» без повторов и чужих тем."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from algos import nlg  # noqa: E402
from algos.dialogue_state import DialogueState, resolve_followup  # noqa: E402
from core import mirro_core as mc  # noqa: E402


class TestFollowupStateShortTopic(unittest.TestCase):
    def test_short_topic_nds_is_kept(self):
        state = DialogueState().update("что такое НДС?")
        self.assertEqual(state.topic, "ндс")
        self.assertEqual(resolve_followup("а что ещё?", state), ("more", "ндс"))
        self.assertEqual(resolve_followup("переформулируй", state), ("rephrase", "ндс"))


class TestFollowupHelpers(unittest.TestCase):
    def test_last_assistant_message(self):
        messages = [
            {"role": "user", "content": "вопрос"},
            {"role": "assistant", "content": "первый ответ"},
            {"role": "user", "content": "ещё"},
            {"role": "assistant", "content": "второй ответ"},
        ]
        self.assertEqual(mc._last_assistant_message(messages), "второй ответ")
        self.assertEqual(mc._last_assistant_message([{"role": "user", "content": "x"}]), "")

    def test_rephrase_single_sentence(self):
        prev = "Огонь — пламя от горения, которое даёт свет и тепло."
        text = mc._rephrase_prev(prev, "огонь")
        self.assertTrue(text.startswith("Проще говоря:"))
        self.assertIn("Огонь — пламя", text)
        self.assertNotEqual(text.lower(), prev.lower())
        self.assertNotIn("друг", text.lower())

    def test_rephrase_multi_sentence_shorter(self):
        prev = ("НДС — это налог на добавленную стоимость. Его добавляют к цене товара. "
                "Продавец перечисляет налог государству.")
        text = mc._rephrase_prev(prev, "ндс")
        self.assertTrue(text.startswith("Если коротко:"))
        self.assertLess(len(text), len(prev) + 30)
        self.assertIn("налог на добавленную стоимость", text)

    def test_rephrase_does_not_double_prefix(self):
        prev = "Если коротко: Огонь — пламя от горения."
        text = mc._rephrase_prev(prev, "огонь")
        self.assertEqual(text.count("Если коротко"), 0)
        self.assertFalse(text.lower().startswith("если коротко: если коротко"))

    def test_rephrase_empty_prev(self):
        self.assertEqual(mc._rephrase_prev("", "огонь"), "")

    def test_followup_more_uses_graph_more(self):
        old = nlg.try_more
        nlg.try_more = lambda q, graph=None: "Ещё про «вода»: вода кипит при 100 градусов."
        try:
            res = mc._followup_response("more", "вода", "Вода — жидкость.")
        finally:
            nlg.try_more = old
        self.assertEqual(res["strategy"], "graph_more")
        self.assertIn("вода кипит", res["content"])

    def test_followup_more_honest_fallback(self):
        old = nlg.try_more
        nlg.try_more = lambda q, graph=None: None
        try:
            res = mc._followup_response("more", "огонь", "Огонь — пламя.")
        finally:
            nlg.try_more = old
        self.assertIn("Других проверенных фактов", res["content"])
        self.assertNotEqual(res["content"], "Огонь — пламя.")

    def test_followup_rephrase_response(self):
        res = mc._followup_response("rephrase", "огонь",
                                    "Огонь — пламя от горения.")
        self.assertEqual(res["strategy"], "rephrase")
        self.assertIn("Огонь", res["content"])


class TestChatHandlerFollowup(unittest.TestCase):
    def _mk_follow_handler(self):
        h = mc.MirroAPI.__new__(mc.MirroAPI)
        h.sent = []
        h.wfile = None
        h._json = lambda data, status=200: h.sent.append(("json", status, data))
        h.send_response = lambda status: None
        h.send_header = lambda *a, **k: None
        h.end_headers = lambda: None
        return h

    def setUp(self):
        self._orig = (mc.build_response, mc._append_dialogue_log)
        self.calls = []
        mc.build_response = lambda *a, **k: (self.calls.append(a),
                                              {"content": "обычный ответ",
                                               "strategy": "base"})[1]
        mc._append_dialogue_log = lambda *a, **k: None

    def tearDown(self):
        mc.build_response, mc._append_dialogue_log = self._orig

    def _fu_payload(self, messages):
        h = self._mk_follow_handler()
        h._handle_chat({"messages": messages})
        return h.sent[-1][2]["choices"][0]["message"]

    def test_rephrase_keeps_topic_and_skips_chain(self):
        message = self._fu_payload([
            {"role": "user", "content": "что такое огонь?"},
            {"role": "assistant", "content": "Огонь — пламя от горения, которое даёт свет и тепло."},
            {"role": "user", "content": "переформулируй"},
        ])
        self.assertEqual(self.calls, [])
        self.assertTrue(message["content"].startswith("Проще говоря:"))
        self.assertIn("Огонь", message["content"])
        self.assertNotIn("Друг", message["content"])

    def test_more_for_nds_does_not_repeat_definition(self):
        prev = "НДС — это налог на добавленную стоимость."
        message = self._fu_payload([
            {"role": "user", "content": "что такое НДС?"},
            {"role": "assistant", "content": prev},
            {"role": "user", "content": "а что ещё?"},
        ])
        self.assertEqual(self.calls, [])
        self.assertNotEqual(message["content"], prev)
        self.assertTrue(message["content"])

    def test_ordinary_question_still_uses_chain(self):
        message = self._fu_payload([
            {"role": "user", "content": "что такое вода?"},
            {"role": "assistant", "content": "Вода — жидкость."},
            {"role": "user", "content": "что такое огонь?"},
        ])
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(message["content"], "обычный ответ")


if __name__ == "__main__":
    unittest.main()
