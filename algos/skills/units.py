"""Навык: перевод единиц измерения.

Понимает «5 миль в километрах», «сколько километров в 5 милях»,
«3 кг в фунтах». Один return у try_units: str|None.
"""
import re

_UNITS = {
    "мм": (0.001, ("мм", "миллиметр", "миллиметра", "миллиметров", "миллиметрах", "миллиметре")),
    "см": (0.01, ("см", "сантиметр", "сантиметра", "сантиметров", "сантиметрах", "сантиметре")),
    "м": (1.0, ("м", "метр", "метра", "метров", "метрах", "метре")),
    "км": (1000.0, ("км", "километр", "километра", "километров", "километрах", "километре")),
    "дюйм": (0.0254, ("дюйм", "дюйма", "дюймов", "дюймах", "дюйме")),
    "фут": (0.3048, ("фут", "фута", "футов", "футах", "футе")),
    "миля": (1609.344, ("миля", "мили", "миль", "милях", "милю", "миле")),
    "ярд": (0.9144, ("ярд", "ярда", "ярдов", "ярдах", "ярде")),
    "кг": (1.0, ("кг", "килограмм", "килограмма", "килограммов", "килограммах", "килограмме")),
    "г": (0.001, ("г", "грамм", "грамма", "граммов", "граммах", "грамме")),
    "мг": (1e-6, ("мг", "миллиграмм", "миллиграмма", "миллиграммов", "миллиграмме")),
    "т": (1000.0, ("т", "тонна", "тонны", "тонн", "тоннах", "тонне", "тонну")),
    "центнер": (100.0, ("центнер", "центнера", "центнеров", "центнерах", "центнере")),
    "фунт": (0.45359237, ("фунт", "фунта", "фунтов", "фунтах", "фунте")),
    "унция": (0.028349523, ("унция", "унции", "унций", "унциях")),
    "л": (1.0, ("л", "литр", "литра", "литров", "литрах", "литре")),
    "мл": (0.001, ("мл", "миллилитр", "миллилитра", "миллилитров", "миллилитрах", "миллилитре")),
    "м3": (1000.0, ("м3", "кубометр", "кубометра", "кубометров", "кубометрах", "кубометре")),
}

_GROUPS = ("length", "mass", "volume")
_LENGTH = {"мм", "см", "м", "км", "дюйм", "фут", "миля", "ярд"}
_VOLUME = {"л", "мл", "м3"}
_FORM_TO_UNIT = {}
for _name, (_factor, _forms) in _UNITS.items():
    for _form in _forms:
        _FORM_TO_UNIT[_form] = _name
        _FORM_TO_UNIT.update({"метры": "м", "километры": "км", "сантиметры": "см", "миллиметры": "мм", "килограммы": "кг", "граммы": "г", "фунты": "фунт", "футы": "фут", "дюймы": "дюйм", "ярды": "ярд", "литры": "л", "миллилитры": "мл", "кубометры": "м3"})

_DISPLAY = {
    "мм": "мм", "см": "см", "м": "м", "км": "км", "дюйм": "дюйма",
    "фут": "фута", "миля": "мили", "ярд": "ярда",
    "кг": "кг", "г": "г", "мг": "мг", "т": "т", "центнер": "центнера", "фунт": "фунта",
    "унция": "унции", "л": "л", "мл": "мл", "м3": "м3",
}
_GEN_PL = {
    "мм": "мм", "см": "см", "м": "м", "км": "км", "дюйм": "дюймов",
    "фут": "футов", "миля": "миль", "ярд": "ярдов",
    "кг": "кг", "г": "г", "мг": "мг", "т": "т", "центнер": "центнеров", "фунт": "фунтов",
    "унция": "унций", "л": "литров", "мл": "миллилитров", "м3": "кубометров",
}
_SING = {"дюйм": "дюйм", "фут": "фут", "миля": "миля", "ярд": "ярд",
         "центнер": "центнер", "фунт": "фунт", "унция": "унция",
         "л": "литр", "мл": "миллилитр", "м3": "кубометр"}
_PAUCAL = {"дюйм": "дюйма", "фут": "фута", "миля": "мили", "ярд": "ярда",
           "центнер": "центнера", "фунт": "фунта", "унция": "унции",
           "л": "литра", "мл": "миллилитра", "м3": "кубометра"}


def _source_form(unit, value):
    """Форма единицы после числа: 1 дюйм, 2 дюйма, 5 дюймов."""
    if value != int(value):
        form = _GEN_PL[unit]
    else:
        number = abs(int(value))
        if 11 <= number % 100 <= 14:
            form = _GEN_PL[unit]
        else:
            tail = number % 10
            if tail == 1:
                form = _SING.get(unit, _GEN_PL[unit])
            elif 2 <= tail <= 4:
                form = _PAUCAL.get(unit, _GEN_PL[unit])
            else:
                form = _GEN_PL[unit]
    return form


def _group(unit):
    if unit in _LENGTH:
        group = "length"
    elif unit in _VOLUME:
        group = "volume"
    else:
        group = "mass"
    return group


def _tokens(text):
    return re.findall(r"[0-9]+(?:[.,][0-9]+)?|[a-zа-яё]+", text.lower())


def _parse_pair(query):
    """Число и две совместимые единицы из запроса: (num_text, value, source, target) или None."""
    tokens = _tokens(query)
    numbers = [(i, t) for i, t in enumerate(tokens) if re.fullmatch(r"\d+(?:[.,]\d+)?", t)]
    found = [(i, _FORM_TO_UNIT[t], t) for i, t in enumerate(tokens)
             if t in _FORM_TO_UNIT]
    pair = None
    if len(found) >= 2:
        near_numbers = [item for item in numbers
                        if any(abs(item[0] - f[0]) == 1 for f in found)]
        num_idx, num_text = (near_numbers or numbers or [(found[-1][0] - 1, "1")])[0]
        value = float(num_text.replace(",", "."))
        near = [item for item in found if abs(item[0] - num_idx) == 1]
        after = [item for item in found if item[0] == num_idx + 1]
        chosen = (after or near or [None])[0]
        if chosen is not None:
            _idx, source, _source_text = chosen
            target = next((u for _i, u, _t in found if u != source), None)
            if target is not None and _group(source) == _group(target):
                pair = (num_text, value, source, target)
    return pair


def _temp_conv(query):
    """Перевод температур Цельсий <-> Фаренгейт. Один return: str|None."""
    text = (query or "").lower().replace("°", " ").replace("ё", "е")
    result = None
    m = re.search(r"(-?\d+(?:[.,]\d+)?)\s*(?:градус\w*\s+)?(?:c|цельси\w*|celsius)\b.*?(?:в|это)\s*(?:градус\w*\s+)?(?:f|фаренгейт\w*|fahrenheit)", text)
    if m:
        value = float(m.group(1).replace(",", "."))
        pretty = ("%.2f" % (value * 9 / 5 + 32)).rstrip("0").rstrip(".")
        result = "%s °C — это %s °F." % (m.group(1), pretty)
    else:
        m = re.search(r"(-?\d+(?:[.,]\d+)?)\s*(?:градус\w*\s+)?(?:f|фаренгейт\w*|fahrenheit)\b.*?(?:в|это)\s*(?:градус\w*\s+)?(?:c|цельси\w*|celsius)", text)
        if m:
            value = float(m.group(1).replace(",", "."))
            pretty = ("%.2f" % ((value - 32) * 5 / 9)).rstrip("0").rstrip(".")
            result = "%s °F — это %s °C." % (m.group(1), pretty)
    return result


def try_units(query):
    """Перевод, если в вопросе есть число и две совместимые единицы."""
    result = _temp_conv(query)
    pair = _parse_pair(query) if result is None else None
    if pair is not None:
        num_text, value, source, target = pair
        converted = value * _UNITS[source][0] / _UNITS[target][0]
        pretty = ("%.10f" % converted).rstrip("0").rstrip(".")
        result = "%s %s — это %s %s." % (num_text, _source_form(source, value),
                                         pretty, _DISPLAY[target])
    return result
