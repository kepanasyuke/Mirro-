"""Реестр навыков Mirro: подключаемые умения, которые отвечают раньше
поиска по базе. Новый навык — функция (query) -> str|None; достаточно
добавить её в SKILLS.

Один return у try_skill: str-ответ или None.
"""
from .calculator import try_calc
from .code_writer import try_code
from .datetime_skill import try_date
from .units import try_units

SKILLS = (
    ("calc", try_calc),
    ("date", try_date),
    ("units", try_units),
    ("code", try_code),
)


def try_skill(query):
    """Первый подошедший навык. Один return: str|None."""
    text = (query or "").strip()
    answer = None
    if text:
        for _name, handler in SKILLS:
            try:
                answer = handler(text)
            except Exception:
                answer = None
            if answer:
                break
    return answer
