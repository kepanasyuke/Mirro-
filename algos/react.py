# -*- coding: utf-8 -*-
"""ReAct-цикл Mirro: мысль → действие (инструмент) → наблюдение.

run(prompt, tools=None, max_steps=5) прогоняет короткий цикл рассуждения
над инструментами search_base, graph_lookup, compare, calculator и
возвращает {"steps": [...], "answer": str, "sources": [...]}.
"""
import re

_THOUGHTS = {
    "calculator": "посчитаю выражение",
    "compare": "сравню понятия по связям графа",
    "graph_lookup": "посмотрю связи в графе знаний",
    "search_base": "поищу ответ в базе знаний",
}

_ARITH_RE = re.compile(
    r"\d+\s*[+\-*/×÷^]\s*\d+|сколько\s+будет|посчитай|вычисли")
_COMPARE_WORDS = ("отлича", "что общего", "сравн", "разниц", "похож")
_STOP = {
    "что", "такое", "какой", "какая", "какие", "кто", "такой", "такая",
    "как", "работает", "расскажи", "объясни", "сравни", "отличается",
    "чем", "это", "есть", "или", "для", "про", "всё", "ещё", "еще",
    "сколько", "будет", "посчитай", "вычисли", "почему", "зачем",
    "можешь", "можете", "можно", "пожалуйста", "давай", "нужно", "надо",
    "хочу", "хочется", "плиз",
}


def _topic_words(query):
    """Значимые слова вопроса для поиска по графу. Один return: list[str]."""
    words = re.findall(r"[а-яёa-z0-9]{3,}", str(query or "").lower())
    return [w for w in words if w not in _STOP]


def _calc_tool(query):
    """Калькулятор: результат выражения или None. Один return: str|None."""
    ans = None
    try:
        from algos.skills.calculator import try_calc
        ans = try_calc(query)
    except Exception:
        ans = None
    return ans


def _graph_lookup_tool(query):
    """Связи понятия в графе знаний: «X —p→ Y; …» или None.
    Один return: str|None."""
    answer = None
    try:
        from algos.knowledge_graph import kg as _kg
        for w in _topic_words(query):
            rows = _kg.neighbors(w) or []
            parts = []
            for row in rows[:5]:
                if isinstance(row, (tuple, list)) and len(row) >= 2:
                    parts.append(f"{w} —{row[0]}→ {row[1]}")
            if parts:
                answer = "; ".join(parts)
                break
    except Exception:
        answer = None
    return answer


def _compare_tool(query):
    """Сравнение двух понятий по общим связям графа. Один return: str|None."""
    answer = None
    try:
        from algos.knowledge_graph import kg as _kg
        cand = [w for w in _topic_words(query)
                if not any(w.startswith(x) for x in ("отлича", "сравн", "общ", "похож", "разниц"))]
        for i in range(len(cand) - 1):
            a, b = cand[i], cand[i + 1]
            na = {row[1] for row in (_kg.neighbors(a) or [])
                  if isinstance(row, (tuple, list)) and len(row) >= 2}
            nb = {row[1] for row in (_kg.neighbors(b) or [])
                  if isinstance(row, (tuple, list)) and len(row) >= 2}
            common = sorted(na & nb)
            if common:
                answer = f"{a} и {b} связаны через: " + ", ".join(common[:5])
                break
    except Exception:
        answer = None
    return answer


def _relevant_to_query(query, answer):
    """Ответ хотя бы про одно значимое (длинное) слово вопроса. Один return: bool."""
    words = _topic_words(query)
    low = str(answer or "").lower()
    ok = False
    if words and low:
        long_words = [w for w in words if len(w) >= 6] or words
        ok = any(w[:max(4, len(w) - 2)] in low for w in long_words)
    return ok


def _search_base_tool(query):
    """Поиск по базе знаний (TF-IDF): лучший найденный ответ или None.

    Кандидат принимается, только если он реально про тему вопроса: иначе
    корпусный шум («а можешь перКформулировать?» → книги про Vue.js) не
    становится ответом. Один return: str|None."""
    answer = None
    if _topic_words(query):
        try:
            from core import mirro_core as _mc
            results = _mc.try_tfidf(query, "")
            for item, _score in (results or [])[:3]:
                ans = item[1] if isinstance(item, (tuple, list)) and len(item) >= 2 else None
                if (isinstance(ans, str) and ans.strip()
                        and _relevant_to_query(query, ans)
                        and not _mc.answer_looks_bad(query, ans)):
                    answer = ans.strip()[:800]
                    break
        except Exception:
            answer = None
    return answer


def _default_tools():
    """Набор инструментов ReAct по умолчанию. Один return: dict."""
    return {
        "search_base": _search_base_tool,
        "graph_lookup": _graph_lookup_tool,
        "compare": _compare_tool,
        "calculator": _calc_tool,
    }


def _plan_actions(query, tools):
    """Порядок инструментов под вопрос. Один return: list[str]."""
    q = str(query or "").lower()
    order = []
    if _ARITH_RE.search(q):
        order.append("calculator")
    if any(w in q for w in _COMPARE_WORDS):
        order.append("compare")
    if any(w in q for w in ("связ", "отнош", "что такое", "кто так", "кто это",
                            "расскажи", "что значит", "объясни")):
        order.extend(["graph_lookup", "search_base"])
    order.extend(["search_base", "graph_lookup"])
    uniq = []
    for name in order:
        if name in tools and name not in uniq:
            uniq.append(name)
    return uniq


def run(prompt, tools=None, max_steps=5):
    """ReAct-цикл: мысль → действие → наблюдение.

    tools — необязательный dict {имя: функция(query) -> str|None},
    дополняет набор по умолчанию. Один return: dict {steps, answer, sources}."""
    query = str(prompt or "").strip()
    steps = []
    sources = []
    answer = ""
    merged = _default_tools()
    if isinstance(tools, dict):
        merged.update(tools)
    try:
        limit = int(max_steps)
    except Exception:
        limit = 5
    if limit < 1:
        limit = 1
    if query:
        for name in _plan_actions(query, merged)[:limit]:
            handler = merged.get(name)
            if callable(handler):
                thought = _THOUGHTS.get(name, "использую инструмент " + name)
                try:
                    observation = handler(query)
                except Exception:
                    observation = None
                obs = observation.strip() if isinstance(observation, str) else ""
                steps.append({"thought": thought, "action": name,
                              "observation": obs[:1000]})
                if obs:
                    sources.append(name)
                    answer = obs
                    break
    return {"steps": steps, "answer": answer, "sources": sources}
