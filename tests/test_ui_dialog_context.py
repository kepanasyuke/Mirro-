# -*- coding: utf-8 -*-
"""UI: веб-чат передаёт историю диалога в /v1/chat/completions."""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


class TestWebDialogContext(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "web" / "index.html").read_text("utf-8")

    def _send_body(self):
        start = self.html.find("async function sendChat(")
        self.assertNotEqual(start, -1)
        end = self.html.find("\n}", start)
        return self.html[start:end]

    def test_history_is_sent_as_messages(self):
        body = self._send_body()
        self.assertIn("history.slice(-6)", body)
        self.assertIn("ctxMessages", body)
        self.assertIn("messages: ctxMessages", body)

    def test_history_mapping_has_roles(self):
        body = self._send_body()
        self.assertIn("role: 'user'", body)
        self.assertIn("role: 'assistant'", body)

    def test_current_question_is_last(self):
        body = self._send_body()
        self.assertIn("ctxMessages.push({role: 'user', content: text});", body)


if __name__ == "__main__":
    unittest.main()
