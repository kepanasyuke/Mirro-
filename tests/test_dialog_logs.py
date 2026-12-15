# -*- coding: utf-8 -*-
"""Лог диалогов data/dialogue_log.jsonl: запись полей и ротация при >20 МБ."""
import json
import pathlib
import tempfile
import unittest

from core import mirro_core as mc


class _FakeWriter:
    def write(self, data):
        return len(data)

    def flush(self):
        pass


class TestDialogueLog(unittest.TestCase):
    def setUp(self):
        self._old = (mc.DATA, mc._DIALOGUE_LOG, mc._DIALOGUE_LOG_MAX, mc.LOGS)
        self.tmp = tempfile.TemporaryDirectory()
        mc.DATA = pathlib.Path(self.tmp.name)
        mc.LOGS = mc.DATA
        mc._DIALOGUE_LOG = mc.DATA / "dialogue_log.jsonl"
        mc._DIALOGUE_LOG_MAX = 20 * 1024 * 1024

    def tearDown(self):
        mc.DATA, mc._DIALOGUE_LOG, mc._DIALOGUE_LOG_MAX, mc.LOGS = self._old
        self.tmp.cleanup()

    def test_entry_has_required_fields(self):
        mc._append_dialogue_log(
            "вопрос",
            {"content": "ответ", "strategy": "definition", "confidence": 0.8},
            "контекст")
        lines = mc._DIALOGUE_LOG.read_text("utf-8").strip().split("\n")
        self.assertEqual(len(lines), 1)
        entry = json.loads(lines[0])
        for key in ("ts", "query", "response", "strategy", "confidence",
                    "context_len"):
            self.assertIn(key, entry)
        self.assertEqual(entry["query"], "вопрос")
        self.assertEqual(entry["response"], "ответ")
        self.assertEqual(entry["strategy"], "definition")
        self.assertEqual(entry["confidence"], 0.8)
        self.assertEqual(entry["context_len"], len("контекст"))

    def test_rotation_at_limit(self):
        mc._DIALOGUE_LOG.write_text("старая запись\n", "utf-8")
        mc._DIALOGUE_LOG_MAX = 5
        mc._append_dialogue_log(
            "новый вопрос",
            {"content": "новый ответ", "strategy": "base"}, "")
        old = mc._DIALOGUE_LOG.with_name("dialogue_log.jsonl.1")
        self.assertTrue(old.exists())
        self.assertEqual(old.read_text("utf-8"), "старая запись\n")
        entry = json.loads(mc._DIALOGUE_LOG.read_text("utf-8").strip())
        self.assertEqual(entry["query"], "новый вопрос")

    def test_chat_writes_dialogue_log(self):
        h = mc.MirroAPI.__new__(mc.MirroAPI)
        sent = []
        h.wfile = _FakeWriter()
        h._json = lambda data, status=200: sent.append(("json", status, data))
        h.send_response = lambda status: None
        h.send_header = lambda *a, **k: None
        h.end_headers = lambda: None
        old_build = mc.build_response
        mc.build_response = lambda prompt, cluster, context="": {
            "content": "ответ бота", "strategy": "base", "confidence": 0.9}
        try:
            h._handle_chat({"messages": [{"role": "user", "content": "привет"}]})
        finally:
            mc.build_response = old_build
        lines = mc._DIALOGUE_LOG.read_text("utf-8").strip().split("\n")
        self.assertEqual(len(lines), 1)
        entry = json.loads(lines[0])
        self.assertEqual(entry["query"], "привет")
        self.assertEqual(entry["response"], "ответ бота")
        self.assertEqual(entry["strategy"], "base")
        self.assertEqual(entry["context_len"], len("Пользователь: привет"))


if __name__ == "__main__":
    unittest.main()
