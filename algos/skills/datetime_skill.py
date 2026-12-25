"""Навык: сегодняшняя дата и день недели. Ответ из datetime, по-русски.

Понимает «какой сегодня день», «какая сегодня дата», «какой день недели».
Один return у try_date: str|None.
"""
import re
from datetime import date, timedelta

_MONTHS = ("января", "февраля", "марта", "апреля", "мая", "июня", "июля",
           "августа", "сентября", "октября", "ноября", "декабря")
_MONTHS_NOM = ("январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь")
_WEEKDAYS = ("понедельник", "вторник", "среда", "четверг",
             "пятница", "суббота", "воскресенье")
_ALLOWED = {
    "какой", "какая", "какое", "какие", "который", "сегодня", "сейчас",
    "число", "дата", "день", "дня", "недели", "месяц", "месяца",
    "год", "года", "на", "дворе", "и", "а",
}
_SHIFTS = {"завтра": 1, "послезавтра": 2, "вчера": -1, "позавчера": -2}


def _today():
    return date.today()


def _full(day):
    return "%d %s %d года" % (day.day, _MONTHS[day.month - 1], day.year)


def try_date(query):
    """Ответ про сегодняшнюю дату или None."""
    words = re.findall(r"[a-zа-яё]+", (query or "").lower().replace("ё", "е"))
    shift_word = next((w for w in words if w in _SHIFTS), None)
    if shift_word:
        if any(w not in _ALLOWED and w not in _SHIFTS for w in words):
            answer = None
        else:
            day = _today() + timedelta(days=_SHIFTS[shift_word])
            answer = "%s %s, %s." % (shift_word.capitalize(), _WEEKDAYS[day.weekday()], _full(day))
    else:
        # «какой день недели» без «сегодня» тоже про сейчас
        present = any(w in ("сегодня", "сейчас") or w.startswith(("текущ", "сегодня")) for w in words) or (
            "недели" in words and "какой" in words)
        if not present or any(w not in _ALLOWED and not w.startswith(("текущ", "сегодня")) for w in words):
            answer = None
        else:
            day = _today()
            weekday = _WEEKDAYS[day.weekday()]
            asks_weekday = "недели" in words or ("день" in words and not {"дата", "число"} & set(words))
            if asks_weekday:
                answer = "Сегодня %s, %s." % (weekday, _full(day))
            elif {"месяц", "месяца"} & set(words):
                answer = "Сейчас %s." % _MONTHS[day.month - 1]
            elif {"год", "года"} & set(words):
                answer = "Сейчас %d год." % day.year
            else:
                answer = "Сегодня %s, %s." % (_full(day), weekday)
    return answer
