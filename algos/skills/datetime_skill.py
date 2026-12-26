"""Навык: сегодняшняя дата и день недели. Ответ из datetime, по-русски.

Понимает «какой сегодня день», «какая сегодня дата», «какой день недели».
Один return у try_date: str|None.
"""
import re
from datetime import date, datetime, timedelta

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
_TIME_WORDS = {"который", "час", "часа", "часов", "сейчас", "время", "времени", "сколько", "теперь", "на", "часах"}


def _today():
    return date.today()


def _full(day):
    return "%d %s %d года" % (day.day, _MONTHS[day.month - 1], day.year)


def _days_between(query):
    """Сколько дней до Нового года. Один return: str|None."""
    text = (query or "").lower().replace("ё", "е")
    result = None
    if "сколько" in text and "дн" in text and ("новый год" in text or "нового года" in text):
        today = _today()
        days = (date(today.year + 1, 1, 1) - today).days
        result = "До Нового года осталось %d дн." % days
    return result


def try_date(query):
    """Ответ про сегодняшнюю дату или None."""
    words = re.findall(r"[a-zа-яё]+", (query or "").lower().replace("ё", "е"))
    _days_answer = _days_between(query)
    shift_word = next((w for w in words if w in _SHIFTS), None)
    asks_time = "час" in words or "время" in words or "времени" in words
    if asks_time:
        now = datetime.now()
        answer = None
        if all(w in _TIME_WORDS for w in words):
            answer = "Сейчас %02d:%02d." % (now.hour, now.minute)
    elif shift_word:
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
                answer = "Сейчас %s." % _MONTHS_NOM[day.month - 1]
            elif {"год", "года"} & set(words):
                answer = "Сейчас %d год." % day.year
            else:
                answer = "Сегодня %s, %s." % (_full(day), weekday)
    if _days_answer is not None:
        answer = _days_answer
    return answer
