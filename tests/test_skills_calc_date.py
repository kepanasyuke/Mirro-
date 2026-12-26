import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from algos.skills import SKILLS, try_skill
from algos.skills.calculator import MAX_LEN, try_calc
from algos.skills.datetime_skill import try_date

WEEKDAYS = ("понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье")
MONTHS = ("января", "февраля", "марта", "апреля", "мая", "июня", "июля",
          "августа", "сентября", "октября", "ноября", "декабря")
MONTHS_NOM = ("январь", "февраль", "март", "апрель", "май", "июнь", "июль",
              "август", "сентябрь", "октябрь", "ноябрь", "декабрь")


def test_calc_star():
    assert try_calc("сколько будет 17*23") == "17*23 = 391"


def test_calc_words_plus():
    assert try_calc("12 плюс 30") == "12+30 = 42"


def test_calc_brackets_and_minus():
    assert try_calc("(5+7)*3") == "(5+7)*3 = 36"


def test_calc_division_and_floordiv():
    assert try_calc("100 делить на 4") == "100/4 = 25"
    assert try_calc("7//2") == "7//2 = 3"


def test_calc_power_and_mod():
    assert try_calc("2 в степени 10") == "2^10 = 1024"
    assert try_calc("10%3") == "10%3 = 1"


def test_calc_unary_minus():
    assert try_calc("-5+8") == "-5+8 = 3"


def test_calc_zero_division():
    assert try_calc("сколько будет 10/0") == "Делить на ноль нельзя."
    assert try_calc("5%0") == "Делить на ноль нельзя."
    assert try_calc("5//0") == "Делить на ноль нельзя."


def test_calc_rejects_code():
    assert try_calc("__import__('os').system('dir')") is None
    assert try_calc("open('/etc/passwd')") is None
    assert try_calc("[1, 2, 3]") is None


def test_calc_length_limit():
    assert try_calc("1" * (MAX_LEN + 1)) is None


def test_calc_not_arithmetic():
    assert try_calc("привет") is None
    assert try_calc("") is None


def test_date_today_full():
    today = date.today()
    answer = try_date("какая сегодня дата")
    assert str(today.day) in answer
    assert MONTHS[today.month - 1] in answer
    assert str(today.year) in answer


def test_date_weekday_phrase():
    today = date.today()
    answer = try_date("какой сегодня день")
    assert WEEKDAYS[today.weekday()] in answer


def test_date_weekday_only():
    today = date.today()
    assert WEEKDAYS[today.weekday()] in try_date("какой день недели")


def test_date_month_and_year():
    today = date.today()
    assert MONTHS_NOM[today.month - 1] in try_date("какой сейчас месяц")
    assert str(today.year) in try_date("какой сейчас год")


def test_date_tomorrow():
    tomorrow = date.today() + timedelta(days=1)
    answer = try_date("завтра какое число")
    assert WEEKDAYS[tomorrow.weekday()] in answer


def test_date_skips_other_questions():
    assert try_date("расскажи про понедельник") is None
    assert try_date("привет") is None


def test_skills_registered_first():
    assert [name for name, _ in SKILLS][:2] == ["calc", "date"]


def test_registry_returns_strings():
    assert try_skill("сколько будет 17*23") == "17*23 = 391"
    assert "Сегодня" in try_skill("какой сегодня день")
    assert try_skill("сколько километров в 5 милях")


def test_registry_ignores_code():
    assert try_skill("__import__('os')") is None
