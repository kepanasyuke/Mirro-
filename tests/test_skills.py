import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from algos.skills import try_skill
from algos.skills.units import try_units


def test_miles_to_km():
    answer = try_units("сколько километров в 5 милях")
    assert answer is not None
    assert "8.04" in answer or "8.05" in answer


def test_kg_to_pounds():
    answer = try_units("3 кг в фунтах")
    assert answer is not None
    assert "6.6" in answer


def test_incompatible_units_skipped():
    assert try_units("5 км в килограммах") is None


def test_without_units_skipped():
    assert try_units("сколько будет 2 плюс 2") is None


def test_units_picks_number_next_to_unit():
    assert try_units("в 2024 году 5 км в метрах") == "5 км — это 5000 м."


def test_units_small_value_not_zero():
    assert try_units("1 мг в кг") == "1 мг — это 0.000001 кг."


def test_units_decimal_comma_and_dot():
    assert try_units("2,5 км в метрах") == "2,5 км — это 2500 м."
    assert try_units("2.5 км в метрах") == "2.5 км — это 2500 м."


def test_units_number_without_space():
    assert try_units("5км в метрах") == "5 км — это 5000 м."
    assert try_units("2,5км в метрах") == "2,5 км — это 2500 м."


def test_units_accusative_plural_forms():
    assert try_units("5 км в метры") == "5 км — это 5000 м."
    assert try_units("3 кг в фунты") == "3 кг — это 6.6138678655 фунта."


def test_units_implied_one():
    assert try_units("сколько метров в километре") == "1 км — это 1000 м."


def test_registry_returns_answer():
    assert try_skill("сколько километров в 5 милях")
    assert try_skill("привет") is None


def test_units_locative_forms():
    assert try_units("сколько сантиметров в метре") == "1 м — это 100 см."
    assert try_units("сколько метров в миле") == "1 миля — это 1609.344 м."
    assert try_units("сколько сантиметров в футе") == "1 фут — это 30.48 см."
    assert try_units("сколько сантиметров в ярде") == "1 ярд — это 91.44 см."
    assert try_units("сколько граммов в фунте") == "1 фунт — это 453.59237 г."
    assert try_units("сколько килограммов в тонне") == "1 т — это 1000 кг."
    assert try_units("сколько килограммов в центнере") == "1 центнер — это 100 кг."


def test_units_volume_forms():
    assert try_units("сколько литров в кубометре") == "1 кубометр — это 1000 л."
    assert try_units("сколько миллилитров в литре") == "1 литр — это 1000 мл."
    assert try_units("2 литра в миллилитрах") == "2 литра — это 2000 мл."
    assert try_units("500 миллилитров в литрах") == "500 миллилитров — это 0.5 л."


def test_calc_word_ops():
    from algos.skills.calculator import try_calc
    assert try_calc("сколько будет 10 вычесть 3") == "10-3 = 7"
    assert try_calc("сколько будет 10 прибавить 5") == "10+5 = 15"


def test_date_forms_and_relative():
    from algos.skills.datetime_skill import try_date
    assert try_date("какая сегодняшняя дата")
    assert try_date("какой день недели позавчера").startswith("Позавчера")
