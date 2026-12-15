# -*- coding: utf-8 -*-
"""Регрессия: переставленные вопросы о себе не должны уходить в TF-IDF."""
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


if __name__ == "__main__":
    unittest.main()
