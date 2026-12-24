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
