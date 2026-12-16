# -*- coding: utf-8 -*-
"""Состояние диалога и разрешение follow-up-реплик (algos/dialogue_state.py)."""
import unittest

from algos.dialogue_state import DialogueState, resolve_followup


class TestDialogueState(unittest.TestCase):
    def test_update_sets_topic_and_entities(self):
        st = DialogueState()
        st.update("Что такое вода?")
        self.assertEqual(st.topic, "вода")
        self.assertEqual(st.entities, ["вода"])

    def test_followup_does_not_wipe_topic(self):
        st = DialogueState()
        st.update("Что такое вода?")
        st.update("а что ещё?")
        self.assertEqual(st.topic, "вода")
        self.assertEqual(st.entities, ["вода"])

    def test_update_returns_self(self):
        st = DialogueState()
        self.assertIs(st.update("что такое огонь"), st)


class TestResolveFollowup(unittest.TestCase):
    def _state(self):
        return DialogueState().update("что такое вода")

    def test_more(self):
        self.assertEqual(resolve_followup("а что ещё?", self._state()),
                         ("more", "вода"))

    def test_rephrase(self):
        self.assertEqual(resolve_followup("переформулируй ответ", self._state()),
                         ("rephrase", "вода"))

    def test_explain(self):
        self.assertEqual(resolve_followup("объясни подробнее", self._state()),
                         ("explain", "вода"))

    def test_regular_question_is_not_followup(self):
        self.assertEqual(resolve_followup("что такое огонь?", self._state()),
                         (None, None))

    def test_without_state_topic_empty(self):
        self.assertEqual(resolve_followup("а что ещё?"), ("more", ""))


class TestFollowupTypo(unittest.TestCase):
    def _state(self):
        return DialogueState().update("что такое вода")

    def test_rephrase_with_typo(self):
        self.assertEqual(
            resolve_followup("а можешь перКформулировать?", self._state()),
            ("rephrase", "вода"))

    def test_typo_followup_keeps_topic(self):
        st = DialogueState().update("что такое вода")
        st.update("а можешь перКформулировать?")
        self.assertEqual(st.topic, "вода")

    def test_normal_question_still_updates_topic(self):
        st = DialogueState().update("что такое вода")
        st.update("что такое огонь?")
        self.assertEqual(st.topic, "огонь")


if __name__ == "__main__":
    unittest.main()
