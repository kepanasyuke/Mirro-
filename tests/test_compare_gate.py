import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.mirro_core import _same_root, answer_looks_bad


def test_case_forms_of_short_words():
    assert _same_root("липы", "липа")
    assert _same_root("дуба", "дуб")
    assert _same_root("стола", "стол")


def test_different_words_stay_different():
    assert not _same_root("кабан", "кабачок")
    assert not _same_root("комар", "команда")
    assert not _same_root("плов", "пловец")
    assert not _same_root("стол", "столица")


def test_compare_answer_with_case_forms_is_fine():
    query = "чем отличается дуб от липы"
    answer = ("Дуб и Липа — оба деревья, но дуб крупнее и с желудями, "
              "а липа с сердцевидными листьями и ароматными цветами.")
    assert answer_looks_bad(query, answer) is False


def test_compare_answer_about_other_word_is_bad():
    query = "чем отличается дуб от липы"
    answer = ("Кабачок — это продолговатый зелёный овощ с нежной мякотью, "
              "близкий родственник тыквы.")
    assert answer_looks_bad(query, answer) is True
