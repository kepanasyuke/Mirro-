# -*- coding: utf-8 -*-
"""Набор диалоговых сценариев: 10 сценариев по 5 реплик.

Проверки:
  * нет дословного повтора ответа на другую реплику;
  * на незнакомое понятие — не выдумка (честное «не нашла»/«не знаю»).

Запуск: python tools/dialog_eval.py [--base URL] [--timeout N]
Печатает сводку passed/total.
"""
import argparse
import json
import os
import urllib.request

UNKNOWN_MARKERS = (
    "не нашла", "не нашлось", "не знаю", "не знает", "не удалось",
    "неизвестн", "не могу", "нет информации", "нет данных", "не встречала",
    "не слышала", "не поняла", "уточни", "переформулируй", "не найдено",
    "не обнаружено",
)

# (id сценария, вопрос темы, незнакомое слово)
_TOPICS = (
    ("water", "что такое вода?", "фывапролдж"),
    ("fire", "что такое огонь?", "ксфдшфыва"),
    ("earth", "что такое земля?", "зщшгнек"),
    ("gravity", "что такое гравитация?", "выамприр"),
    ("nds", "что такое НДС?", "тюблдщш"),
    ("capital", "столица России", "рпывлж"),
    ("photo", "что такое фотосинтез?", "мьбюдф"),
    ("luna", "что такое Луна?", "счмитке"),
    ("python", "что такое Python?", "фжэыва"),
    ("speed", "что такое скорость света?", "щшгнек"),
)


def _make_scenarios():
    """10 сценариев по 5 реплик: повторный вопрос, «а что ещё?»,
    «переформулируй», незнакомое понятие. Один return: list[dict]."""
    scenarios = []
    for sid, q, unknown in _TOPICS:
        scenarios.append({
            "id": sid,
            "turns": [
                {"q": q},
                {"q": q},
                {"q": "а что ещё?"},
                {"q": "переформулируй"},
                {"q": f"что такое {unknown}?", "unknown": True},
            ],
        })
    return scenarios


SCENARIOS = _make_scenarios()


def _norm(text):
    """Нормализация текста для сравнения. Один return: str."""
    return " ".join(str(text or "").lower().split())


def is_honest_unknown(answer):
    """Честный ответ на незнакомое понятие — не выдумка. Один return: bool."""
    low = _norm(answer)
    return any(marker in low for marker in UNKNOWN_MARKERS)


def check_scenario(turns):
    """Ошибки сценария: дословный повтор ответа и выдумка на незнакомое.
    turns: список {q, answer, unknown}. Один return: list[str]."""
    errors = []
    for i in range(1, len(turns)):
        prev_q = _norm(turns[i - 1].get("q"))
        cur_q = _norm(turns[i].get("q"))
        prev_a = _norm(turns[i - 1].get("answer"))
        cur_a = _norm(turns[i].get("answer"))
        if cur_q != prev_q and cur_a and cur_a == prev_a:
            errors.append(f"ход {i + 1}: дословный повтор ответа")
    for i, turn in enumerate(turns):
        if turn.get("unknown"):
            answer = str(turn.get("answer") or "").strip()
            if not answer:
                errors.append(f"ход {i + 1}: пустой ответ на незнакомое понятие")
            elif not is_honest_unknown(answer):
                errors.append(f"ход {i + 1}: выдумка на незнакомое понятие")
    return errors


def ask(base, query, history=None, timeout=120):
    """Один запрос к /v1/chat/completions. Один return: str."""
    messages = list(history or [])
    messages.append({"role": "user", "content": query})
    body = {"messages": messages}
    req = urllib.request.Request(
        base + "/v1/chat/completions",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    answer = ""
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8"))
    try:
        answer = (data["choices"][0]["message"].get("content") or "").strip()
    except Exception:
        answer = ""
    return answer


def run_scenario(base, sc, timeout=120):
    """Гоняет сценарий по репликам с накопленной историей. Один return: dict."""
    history = []
    turns = []
    request_errors = []
    for t in sc["turns"]:
        try:
            answer = ask(base, t["q"], history, timeout)
        except Exception as e:
            answer = ""
            request_errors.append(
                f"ход {len(turns) + 1}: ошибка запроса: {str(e)[:120]}")
        turns.append({"q": t["q"], "answer": answer,
                      "unknown": bool(t.get("unknown"))})
        history.append({"role": "user", "content": t["q"]})
        history.append({"role": "assistant", "content": answer})
    errors = request_errors + check_scenario(turns)
    return {"id": sc["id"], "turns": turns, "errors": errors, "ok": not errors}


def summary(results):
    """Сводка passed/total. Один return: str."""
    passed = sum(1 for r in results if r.get("ok"))
    return f"Диалоговые сценарии: {passed}/{len(results)} passed"


def main():
    ap = argparse.ArgumentParser(description="Диалоговые сценарии Mirro")
    ap.add_argument("--base", default=os.environ.get("MIRRO_URL",
                                                     "http://127.0.0.1:3443"))
    ap.add_argument("--timeout", type=int, default=120)
    args = ap.parse_args()
    results = [run_scenario(args.base, sc, args.timeout) for sc in SCENARIOS]
    for r in results:
        line = ("OK   " if r["ok"] else "FAIL ") + r["id"]
        if not r["ok"]:
            line += " -> " + "; ".join(r["errors"])
        print(line)
    print(summary(results))
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
