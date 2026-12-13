# -*- coding: utf-8 -*-
"""nlg.py — связный ответ из триплетов графа (субъект-предикат-объект).

Граф знаний хранит связи рёбрами, а `kg.explain` печатает их «сырыми кусками»
(«предикат → «объект» (вес 0.9)»). Здесь те же рёбра превращаются в фразы по
типу вопроса: что это, зачем нужно, как устроено. Если фактов нет — None:
заглушки не пишем.
"""
from algos.knowledge_graph import (kg as default_kg, _is_meaningful_other,
                                   _is_noisy_predicate)

# Служебная разметка графа — не знания о понятии
_PLUMBING = ("про_понятие", "использует_понятие", "в_контексте")

# Предикаты, годные в ответ на «зачем/почему»
_REASON = ("необходим", "нужен", "нужна", "помогает", "укрепляет", "дает",
           "даёт", "пополняет", "защищает", "обеспечивает", "лечит",
           "снижает", "повышает", "предотвращает", "поддерживает")


def facts(topic, graph=None, limit=5):
    """Рёбра понятия: [{"pred", "obj", "weight"}], без мусора, по весу."""
    g = graph or default_kg
    name = (topic or "").strip().lower()
    seen = {}
    try:
        rows = g.neighbors(name)
    except Exception:
        rows = []
    for row in rows:
        is_ok = isinstance(row, (tuple, list)) and len(row) >= 3
        weight = 0.0
        if is_ok:
            pred, obj, weight = row[0], row[1], row[2]
            is_ok = (isinstance(pred, str) and pred.lower() not in _PLUMBING
                     and not _is_noisy_predicate(pred)
                     and _is_meaningful_other(obj, name))
            try:
                weight = float(weight)
            except (TypeError, ValueError):
                is_ok = False
        if is_ok:
            # один и тот же факт встречается в графе дважды с разными весами
            key = (pred.lower(), str(obj).strip().lower())
            if key not in seen or weight > seen[key]["weight"]:
                seen[key] = {"pred": pred, "obj": obj, "weight": weight}
    out = sorted(seen.values(), key=lambda f: f["weight"], reverse=True)
    return out[:limit]


def _sentence(topic, fact):
    return "%s %s %s" % (topic, fact["pred"], fact["obj"])


def _capitalize(text):
    return text[:1].upper() + text[1:] if text else text


def compose(topic, question="", graph=None):
    """Ответ из триплетов или None, если фактов нет. Один return: str|None."""
    topic = (topic or "").strip().lower()
    g = graph or default_kg
    node = g.nodes.get(topic)
    rows = facts(topic, g)
    if not topic or not rows:
        ans = None
    else:
        q = (question or "").lower()
        if "почему" in q or "зачем" in q:
            reasons = [f for f in rows
                       if any(m in f["pred"].lower() for m in _REASON)]
            if reasons:
                ans = _capitalize("потому что " + _sentence(topic, reasons[0])) + "."
            else:
                ans = None
        elif "как" in q and "как " in q:
            steps = "; ".join(_sentence(topic, f) for f in rows[:3])
            ans = _capitalize("как: " + steps) + "."
        else:
            tag = getattr(node, "tag", "понятие") or "понятие"
            body = "; ".join(_sentence(topic, f) for f in rows[:3])
            ans = "«%s» — %s. %s." % (topic, tag, _capitalize(body))
    return ans


_FOLLOWUP = ("что ещё", "что еще", "ещё что", "еще что", "а ещё", "а еще",
             "что-нибудь ещё", "что-нибудь еще", "больше")


def try_more(query, graph=None):
    """«А что ещё про X?» — другие факты, не повторяя определение.

    Глосса модулей отвечает на такие вопросы одним и тем же «X — это главное»,
    из-за чего диалог зацикливается. Здесь отдаём связи из графа (≥2 штуки),
    по одной на ответ, кроме самых общих. Один return: str|None."""
    q = (query or "").lower()
    ans = None
    if any(m in q for m in _FOLLOWUP):
        g = graph or default_kg
        words = [w for w in __import__("re").findall(r"[а-яёa-z]{3,}", q)
                 if w not in _FOLLOWUP_WORDS]
        for word in words[:4]:
            stem = word[:-1] if len(word) > 3 else word
            # «воду»→«вода», «воду»→«вод», «сна»→«сон»: консервативно, только
            # кандидаты, реально существующие в графе
            tail = word[-1]
            fix = {"у": ("а",), "ой": ("а",), "ы": ("а",), "и": ("а", "ь"),
                   "а": ("",), "е": ("",), "ом": (""), "ем": ("ь",)}.get(
                tail, ("", "а", "ь"))
            candidates = [word, stem]
            candidates += [stem + f for f in fix]
            candidates += [word[:-1] + f for f in ("а", "ь")]
            # узел «воду» может существовать без фактов — берём первый вариант,
            # у которого связи реально есть
            topic = None
            for cand in candidates:
                if cand in g.nodes and facts(cand, g, limit=6):
                    topic = cand
                    break
            rows = facts(topic, g, limit=6) if topic else []
            if rows:
                # сначала менее «учебные» связи, но если других нет — отдаём что есть
                extra = [f for f in rows
                         if not any(m in f["pred"].lower() for m in _REASON)]
                chosen = (extra or rows)[0]
                ans = "Ещё про «%s»: %s." % (topic, _sentence(topic, chosen))
                break
    return ans


_FOLLOWUP_WORDS = {"что", "чего", "ещё", "еще", "про", "знаешь", "знаете",
                   "расскажи", "больше", "есть", "можешь"}
