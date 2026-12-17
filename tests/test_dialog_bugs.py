# -*- coding: utf-8 -*-
"""Регрессии диалога: самоидентификация, столицы, калькулятор с «?», НДС."""
import unittest

from core import mirro_core as mc


class TestSelfIdentityReorder(unittest.TestCase):
    def test_what_is_you(self):
        self.assertEqual(mc.try_dialog("что такое ты?"), mc._DIALOG_REPLIES["who"])

    def test_what_is_mirro(self):
        self.assertEqual(mc.try_dialog("что такое mirro"), mc._DIALOG_REPLIES["who"])

    def test_kto_ty(self):
        self.assertEqual(mc.try_dialog("кто ты"), mc._DIALOG_REPLIES["who"])

    def test_tykva_not_who(self):
        self.assertNotEqual(mc.try_dialog("что такое тыква?"), mc._DIALOG_REPLIES["who"])


class TestDialogueBugs(unittest.TestCase):
    def test_capital_of_russia(self):
        r = mc._try_direct_handlers("столица России")
        self.assertIsNotNone(r)
        self.assertIn("Москва", r["content"])

    def test_capital_not_definition(self):
        r = mc._try_direct_handlers("столица России")
        self.assertEqual(r.get("strategy"), "capital")

    def test_definition_of_stolica_still_works(self):
        r = mc._try_direct_handlers("что такое столица")
        self.assertIn("главный город", r["content"])

    def test_calc_with_question_mark(self):
        r = mc._try_direct_handlers("сколько будет 2 + 2?")
        self.assertIsNotNone(r)
        self.assertIn("4", r["content"])

    def test_nds_definition(self):
        r = mc._try_direct_handlers("что такое НДС")
        self.assertIsNotNone(r)
        self.assertIn("НДС", r["content"])
        self.assertIn("добавленную стоимость", r["content"])

    def test_work_author(self):
        r = mc._try_direct_handlers("кто написал войну и мир?")
        self.assertIsNotNone(r)
        self.assertEqual(r.get("strategy"), "work_author")
        self.assertIn("Толстой", r["content"])

    def test_followup_pronoun_resolved(self):
        ctx = "Пользователь: что такое вода\nMirro: Вода — прозрачная жидкость."
        enriched = mc._enrich_followup("а из чего она состоит?", ctx)
        self.assertIn("вода", enriched)
        self.assertNotIn("она", enriched)

    def test_water_composition(self):
        r = mc._try_direct_handlers("а из чего вода состоит")
        self.assertIsNotNone(r)
        self.assertIn("водород", r["content"].lower())
        self.assertIn("кислород", r["content"].lower())

    def test_chem_uchishsya_is_dialog(self):
        self.assertEqual(mc.try_dialog("неплохо чем учишься?"),
                         mc._DIALOG_REPLIES["learn"])

    def test_enrich_does_not_double_topic(self):
        ctx = "Пользователь: что такое вода?\nMirro: Вода — прозрачная жидкость."
        self.assertEqual(mc._enrich_followup("что ещё известно про вода", ctx),
                         "что ещё известно про вода")


class TestAskPermission(unittest.TestCase):
    def test_pure_permission_phrases(self):
        for q in ("можно тебя спросить", "можно спросить?", "а можно вопрос",
                  "могу спросить?", "можно задать вопрос?",
                  "можно тебя кое о чём спросить"):
            self.assertEqual(mc.try_dialog(q), mc._DIALOG_REPLIES["ask"], q)

    def test_question_after_permission_is_not_swallowed(self):
        for q in ("можно спросить, как работает интернет?",
                  "можно тебя спросить про воду?",
                  "могу спросить почему небо синее"):
            self.assertIsNone(mc.try_dialog(q), q)


if __name__ == "__main__":
    unittest.main()
