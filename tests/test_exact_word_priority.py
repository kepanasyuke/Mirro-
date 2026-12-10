# -*- coding: utf-8 -*-
"""Точная словоформа важнее стема в проверке ответа (exact-word-priority).

Регрессия: гейт answer_looks_bad засчитывал ответ, если основа первых 3 букв
слова вопроса совпадала с основой слова ответа. Из-за этого «что такое кабан»
принимало ответ про кабачок, «что такое стол» — про столицу и т.д.
Тест падает на старом коде (3-буквенный префикс) и проходит на новом
(точное слово или стем целиком).
"""
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "core"))


def _core():
    spec = importlib.util.spec_from_file_location(
        "mirro_core_exact_word", ROOT / "core" / "mirro_core.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def core():
    return _core()


# (вопрос, ответ_о_другом_понятии) — стем/первые буквы совпадают, слово другое
STOLEN = [
    ("что такое кабан", "Кабачок — это продолговатый зелёный овощ, который растёт на грядке."),
    ("что такое комар", "Команда — это группа людей, объединённых общей целью."),
    ("что такое плов", "Пловец — это спортсмен, который занимается плаванием."),
    ("что такое берет", "Берег — это край суши у воды, полоса между водой и землёй."),
    ("что такое стол", "Столица — это главный город государства, центр управления."),
    ("что такое молоток", "Молоко — это белая питательная жидкость, которую дают коровы."),
]


@pytest.mark.parametrize("query,answer", STOLEN)
def test_exact_word_not_stem(core, query, answer):
    """Чужое понятие, совпадающее по префиксу/стему, должно браковаться."""
    assert core.answer_looks_bad(query, answer) is True


def test_correct_answer_passes(core):
    """Ответ, называющий точное слово, не должен браковаться."""
    assert core.answer_looks_bad(
        "что такое кабан",
        "Кабан — это дикое животное семейства свиней с клыками.") is False


def test_lemma_form_passes(core):
    """Другая словоформа того же слова («дружбы»/«дружба») — тот же ответ."""
    assert core.answer_looks_bad(
        "что такое дружбы",
        "Дружба — это отношения между людьми на основе доверия.") is False


def test_same_root_helper(core):
    """_same_root различает слова с общим префиксом и склеивает словоформы."""
    assert core._same_root("кабан", "кабан") is True
    assert core._same_root("дружбы", "дружба") is True
    for a, b in [("кабан", "кабачок"), ("комар", "команда"), ("плов", "пловец"),
                 ("берет", "берег"), ("молоток", "молоко"), ("стол", "столица")]:
        assert core._same_root(a, b) is False, (a, b)
