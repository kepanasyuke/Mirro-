# -*- coding: utf-8 -*-
"""Mirro Algorithms — 32 · Адаптивный характер и темперамент ответов

Слой, который связывает нейрохимию графа (дофамин, серотонин, норадреналин) с
ЛИНГВИСТИЧЕСКИМИ фильтрами: он определяет, как именно оформляется сгенерированный
ответ — длину предложений, строгость формулировок, эмоциональную окраску.

Это «голос» поверх голоса: scripts/voice.py задаёт тон/характер реплики, а этот
модуль подбирает психотип по химии и фильтрует токены под него.

Чистый Python, атомарные функции (один return), по LINTER.md.
"""
import re as _re


def determine_voice_temperament(neuromodulators):
    """Определяет психотип системы на основе уровней нейромедиаторов
    (дофамин/серотонин, клампятся в [0,2]).
    Пустой/не-дикт/некорректные уровни → «сбалансированный».
    Психотипы: воодушевлённый_лидер, хаотичный_холерик, флегматичный_философ,
    уставший_меланхолик, спокойный_реалист. Один return: str."""
    temperament = "сбалансированный"
    is_ok = isinstance(neuromodulators, dict) and bool(neuromodulators)
    if is_ok:
        try:
            dopamine = float(neuromodulators.get("dopamine", 0.0) or 0.0)
            serotonin = float(neuromodulators.get("serotonin", 1.0) or 1.0)
        except Exception:
            is_ok = False
    if is_ok:
        dopamine = max(0.0, min(2.0, dopamine)) if dopamine == dopamine else 0.0
        serotonin = max(0.0, min(2.0, serotonin)) if serotonin == serotonin else 1.0
        if dopamine > 0.7 and serotonin > 0.8:
            temperament = "воодушевлённый_лидер"
        elif dopamine > 0.4 and serotonin < 0.6:
            temperament = "хаотичный_холерик"
        elif serotonin > 1.2:
            temperament = "флегматичный_философ"
        elif dopamine < 0.2:
            temperament = "уставший_меланхолик" if serotonin < 0.7 else "спокойный_реалист"
    return temperament


def try_apply_temperament_filters(text_tokens, temperament, min_len=4, max_len=8):
    """Корректирует длину и структуру токенов ответа под выбранный темперамент.
    Пустые/неизвестный темперамент → исходный список без изменений.
    Токены приводятся к str; min_len∈[0,50], max_len∈[1,50]. Один return: list."""
    processed = []
    is_tokens_ok = isinstance(text_tokens, (list, tuple, set)) and bool(text_tokens)
    if is_tokens_ok and not isinstance(temperament, str):
        processed = [str(t) for t in text_tokens]
    elif is_tokens_ok:
        try:
            min_len = max(2, min(50, int(min_len or 0)))
        except Exception:
            min_len = 4
        try:
            max_len = max(1, min(50, int(max_len or 8)))
        except Exception:
            max_len = 8
        tokens = [str(t) for t in text_tokens]
        lens = [len(_re.sub(r"\W", "", t)) for t in tokens]
        processed = tokens
        if temperament == "хаотичный_холерик":
            # Укорачиваем: оставляем только короткие, ёмкие токены (без вводных длинных)
            processed = [t for t, tl in zip(tokens, lens) if tl < max_len]
        elif temperament == "флегматичный_философ":
            # Оставляем только весомые, длинные концептуальные токены
            processed = [t for t, tl in zip(tokens, lens) if tl > min_len]
        elif temperament == "уставший_меланхолик":
            # Усталый: оставляем только короткие и средние токены
            processed = [t for t, tl in zip(tokens, lens) if tl <= max_len + 2]
        else:
            # прочие/неизвестные темпераменты не нарушают структуру
            processed = tokens
    return processed[:200]


def apply_temperament_to_text(text, temperament, min_len=4, max_len=8):
    """Применяет темперамент-фильтр к целому тексту: разбивает на слова,
    фильтрует по длине и возвращает текст. Пустой/None → «»; non-str → текст.
    Один return: str."""
    if not text:
        result = ""
    else:
        if not isinstance(text, str):
            text = str(text)
        if not isinstance(temperament, str):
            temperament = ""
        words = _re.findall(r"[а-яёa-z0-9]+", text.lower())
        kept = try_apply_temperament_filters(words, temperament, min_len, max_len)
        out_words = [w for w in kept if isinstance(w, str)]
        joined = " ".join(out_words)
        result = joined[:4000] if len(joined) <= 4000 else joined[:4000].rsplit(" ", 1)[0]
    return result


if __name__ == "__main__":
    chem = {"dopamine": 0.8, "serotonin": 0.3}
    tmp = determine_voice_temperament(chem)
    print("темперамент:", tmp)
    print("фильтр:", try_apply_temperament_filters(["математика", "код", "ии"], "флегматичный_философ"))
    print("текст-фильтр:", apply_temperament_to_text("математика и код это приятно", "флегматичный_философ"))