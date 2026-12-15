# -*- coding: utf-8 -*-
"""Диалоговый зонд Mirro: гоняет набор вопросов и диалогов через
/v1/chat/completions, проверяет ответы по ожиданиям и пишет отчёт о багах.

Запуск: python tools/dialog_probe.py [--json tools/dialog_report.json]
Коды выхода: 0 — отчёт записан (даже при багах), 1 — аварийная ошибка.
"""
import argparse
import datetime
import json
import pathlib
import time
import urllib.request

BASE = "http://127.0.0.1:3443"

# history — предыдущие реплики диалога (role/content) перед новым вопросом
CASES = [
    # --- самоидентификация ---
    {"id": "who", "cat": "self", "q": "кто ты", "expect": ["mirro"]},
    {"id": "what_you", "cat": "self", "q": "что такое ты?", "expect": ["mirro"]},
    {"id": "name", "cat": "self", "q": "как тебя зовут", "expect": ["mirro"]},
    {"id": "about", "cat": "self", "q": "расскажи о себе", "expect": ["mirro"]},
    # --- вежливость / болтовня ---
    {"id": "hello", "cat": "smalltalk", "q": "привет", "expect": ["привет", "здравств", "рад"]},
    {"id": "thanks", "cat": "smalltalk", "q": "спасибо", "expect": ["пожалуйст", "рад", "обращайт"]},
    {"id": "bye", "cat": "smalltalk", "q": "пока", "expect": ["до свидания", "до встречи", "пока"]},
    # --- факты / определения ---
    {"id": "water", "cat": "fact", "q": "что такое вода", "expect": ["вода", "жидкост"]},
    {"id": "earth", "cat": "fact", "q": "что такое земля", "expect": ["земл"]},
    {"id": "gravity", "cat": "fact", "q": "что такое гравитация", "expect": ["гравитац", "притяж", "тягот"]},
    {"id": "nds", "cat": "fact", "q": "что такое НДС", "expect": ["ндс", "добавленную стоимость"]},
    {"id": "capital", "cat": "fact", "q": "столица России", "expect": ["москв"]},
    {"id": "capital_jp", "cat": "fact", "q": "какая столица у Японии", "expect": ["токио"]},
    {"id": "tolstoy", "cat": "fact", "q": "кто написал войну и мир?", "expect": ["толст"]},
    {"id": "photo", "cat": "fact", "q": "что такое фотосинтез", "expect": ["фотосинтез", "хлорофилл", "растен"]},
    {"id": "python", "cat": "fact", "q": "что такое Python", "expect": ["python", "питон", "язык"]},
    # --- арифметика ---
    {"id": "arith", "cat": "math", "q": "сколько будет 2 + 2?", "expect": ["4", "четыр"]},
    {"id": "mult", "cat": "math", "q": "сколько будет 17 * 23", "expect": ["391"]},
    {"id": "pct", "cat": "math", "q": "15% от 200", "expect": ["30"]},
    {"id": "div", "cat": "math", "q": "100 / 4", "expect": ["25"]},
    # --- составные и сравнения ---
    {"id": "multi", "cat": "multi", "q": "что такое вода и что такое огонь", "expect_all": ["вода", "огон"]},
    {"id": "compare", "cat": "compare", "q": "чем отличается кошка от собаки",
     "expect_all": ["кошк", "собак"]},
    # --- диалог с контекстом ---
    {"id": "followup_topic", "cat": "dialog",
     "history": [{"role": "user", "content": "что такое вода"},
                 {"role": "assistant", "content": "Вода — прозрачная жидкость без вкуса и запаха."}],
     "q": "а что такое огонь?", "expect": ["огон"]},
    {"id": "followup_pronoun", "cat": "dialog",
     "history": [{"role": "user", "content": "что такое вода"},
                 {"role": "assistant", "content": "Вода — прозрачная жидкость без вкуса и запаха."}],
     "q": "а из чего она состоит?", "expect_all": ["вод", "водород", "кислород"],
     "not_contains": ["кварк"]},
    # --- опечатки / мусор ---
    {"id": "tykva", "cat": "edge", "q": "что такое тыква", "expect": ["тыкв"], "not_contains": ["mirro"]},
    {"id": "nonsense", "cat": "edge", "q": "фывфыв ываыва", "min_len": 5},
]

# многоходовые диалоги: каждая следующая реплика отправляется с историей
TURN_SCENARIOS = [
    {"id": "ctx_water_fire", "turns": [
        {"q": "что такое вода", "expect": ["вод"]},
        {"q": "а из чего она состоит?", "expect_all": ["водород", "кислород"],
         "not_contains": ["кварк"]},
        {"q": "а что такое огонь?", "expect": ["огон"]},
    ]},
    {"id": "ctx_capitals", "turns": [
        {"q": "столица России", "expect": ["москв"]},
        {"q": "а какая столица у Японии?", "expect": ["токио"]},
    ]},
    {"id": "ctx_topic_switch", "turns": [
        {"q": "что такое гравитация", "expect": ["гравитац", "притяж"]},
        {"q": "что такое фотосинтез", "expect": ["фотосинтез", "растен"]},
    ]},
]


def ask(base, q, timeout=120, history=None):
    messages = list(history or [])
    messages.append({"role": "user", "content": q})
    body = {"messages": messages}
    req = urllib.request.Request(
        base + "/v1/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8"))
    answer = ""
    try:
        answer = (data["choices"][0]["message"].get("content") or "").strip()
    except Exception:
        pass
    return answer, round((time.time() - t0) * 1000)


def check(case, answer, seen_answers):
    low = answer.lower()
    reasons = []
    if not answer:
        reasons.append("пустой ответ")
    if "min_len" in case and len(answer) < case["min_len"]:
        reasons.append("слишком короткий ответ")
    if "expect" in case and not any(w in low for w in case["expect"]):
        reasons.append("нет ожидаемого: " + "/".join(case["expect"]))
    if "expect_all" in case and not all(w in low for w in case["expect_all"]):
        reasons.append("нет части ожидаемого: " + "/".join(case["expect_all"]))
    if any(w in low for w in case.get("not_contains", [])):
        reasons.append("лишнее: " + low[:60])
    norm = " ".join(low.split())
    # дословный повтор ответа на другой вопрос — баг, но у нескольких
    # формулировок одного и того же вопроса ответ может совпадать законно
    alias_ok = {"who", "what_you"}
    if (norm and norm in seen_answers and seen_answers[norm] != case["q"]
            and not (case["id"] in alias_ok and
                     {case["id"], seen_answers.get("_id_" + norm)} <= alias_ok)):
        reasons.append("дословный повтор ответа на вопрос «" + seen_answers[norm][:50] + "»")
    if norm:
        seen_answers.setdefault(norm, case["q"])
        seen_answers.setdefault("_id_" + norm, case["id"])
    return reasons


def run_scenario(base, sc, timeout):
    """Гоняет многоходовый сценарий: каждый ход с накопленной историей.
    Возвращает (ok, failed_turns, history_used)."""
    history = []
    failed = []
    for ti, turn in enumerate(sc["turns"]):
        try:
            answer, ms = ask(base, turn["q"], timeout=timeout, history=history)
        except Exception as e:
            answer, ms = "", -1
            reasons = ["ошибка запроса: " + str(e)[:120]]
        else:
            reasons = check({"id": sc["id"] + "_t%d" % ti, "q": turn["q"],
                             "cat": "dialog", **turn}, answer, {})
        if reasons:
            failed.append({"turn": ti + 1, "q": turn["q"], "answer": answer[:200],
                           "reasons": reasons})
        history.append({"role": "user", "content": turn["q"]})
        history.append({"role": "assistant", "content": answer or ""})
    return not failed, failed, history


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="tools/dialog_report.json")
    ap.add_argument("--base", default=BASE)
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("--only", default="", help="через запятую id категорий/кейсов")
    args = ap.parse_args()

    only = {s.strip() for s in args.only.split(",") if s.strip()}
    cases = [c for c in CASES if not only or c["id"] in only or c.get("cat") in only]

    results = []
    ok_count = 0
    seen_answers = {}
    for case in cases:
        try:
            answer, ms = ask(args.base, case["q"], timeout=args.timeout,
                             history=case.get("history"))
        except Exception as e:
            answer, ms = "", -1
            reasons = ["ошибка запроса: " + str(e)[:120]]
        else:
            reasons = check(case, answer, seen_answers)
        ok = not reasons
        ok_count += int(ok)
        results.append({"id": case["id"], "cat": case.get("cat", ""), "q": case["q"],
                        "ok": ok, "reasons": reasons, "answer": answer[:300], "ms": ms})
        print(("OK   " if ok else "FAIL ") + case["id"] + ": " + case["q"] +
              " -> " + (answer[:110].replace("\n", " ") if answer else "<пусто>"))
        if not ok:
            print("     причина: " + "; ".join(reasons))

    report = {
        "time": datetime.datetime.now().isoformat(timespec="seconds"),
        "total": len(cases), "ok": ok_count, "failed": len(cases) - ok_count,
        "failures": [r for r in results if not r["ok"]],
        "results": results,
    }
    # многоходовые сценарии
    in_scope = lambda sc: not only or sc["id"] in only or "dialog" in only
    scenarios = [sc for sc in TURN_SCENARIOS if in_scope(sc)]
    sc_ok = 0
    sc_results = []
    for sc in scenarios:
        try:
            ok, failed, _hist = run_scenario(args.base, sc, args.timeout)
        except Exception as e:
            ok, failed = False, [{"turn": 0, "q": "", "answer": "",
                                  "reasons": ["ошибка сценария: " + str(e)[:120]]}]
        sc_ok += int(ok)
        sc_results.append({"id": sc["id"], "ok": ok, "failed": failed,
                           "turns": len(sc["turns"])})
        print(("OK   " if ok else "FAIL ") + "scenario " + sc["id"] +
              " (" + str(len(sc["turns"])) + " ходов)" +
              ("" if ok else " -> ходы: " + ", ".join(str(f["turn"]) for f in failed)))
        for f in failed:
            print("     ход %d «%s»: %s" % (f["turn"], f["q"], "; ".join(f["reasons"])))
    report["scenarios"] = sc_results
    report["scenarios_ok"] = sc_ok
    path = pathlib.Path(args.json)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", "utf-8")
    print("ИТОГО: вопросов %d/%d OK, сценариев %d/%d OK; отчёт: %s" %
          (ok_count, len(cases), sc_ok, len(scenarios), args.json))


if __name__ == "__main__":
    main()
