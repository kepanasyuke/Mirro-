# -*- coding: utf-8 -*-
"""ru_eval.py — проверка маршрута «русский вопрос -> понятие -> ответ».

Меряет не красоту формулировки, а три вещи:
  * находит ли система нужное понятие;
  * даёт ли непустой ответ там, где он должен быть;
  * молчит ли там, где понятия нет (иначе это выдумка).

Запуск:
    python tools/ru_eval.py                   # сводка маршрута (legacy)
    python tools/ru_eval.py --verbose         # ещё и каждый вопрос
    python tools/ru_eval.py --golden          # accuracy/coverage эталона
    python tools/ru_eval.py --golden --verbose
    python tools/ru_eval.py --json report.json  # машинный отчёт
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from algos import concepts
from algos.neuro_answer import answer
from algos.ru_bridge import bridge
from tests.ru_eval_set import CASES

GOLDEN_PATH = os.path.join(ROOT, "tools", "golden_questions.json")

# Ответы-заглушки: система не нашла знания. Один список, чтобы coverage и
# accuracy считали пустоту одинаково.
_STUB_MARKERS = (
    "не нашла нормального ответа",
    "не нашла это ни в базе",
    "не нашла сравнения",
    "по-русски описания нет",
    "внутренняя ошибка",
)


def resolve(query):
    """Тема по вопросу: сначала мост, затем реестр. Один return: str/None."""
    found = bridge(query)
    topic = (found or {}).get("topic")
    if (found or {}).get("strategy") == "ru_core":
        from algos.ru_bridge import find_topic
        canonical = find_topic(query)
        if canonical:
            topic = canonical
    if topic is None:
        hit = concepts.find(query)
        topic = (hit or {}).get("concept", {}).get("name")
    return topic


def reply(query):
    """Непустой ответ по вопросу или None. Один return: str/None."""
    found = bridge(query)
    text = (found or {}).get("content") or answer(query)
    return text if text and text.strip() else None


def _is_russian(text):
    """Ответ по-русски (есть кириллица). Один return: bool."""
    return any("\u0400" <= char <= "\u04ff" for char in text or "")


def check(case):
    """Результат по одному вопросу. Один return: dict."""
    query, expected, must_answer = case
    topic = resolve(query)
    text = reply(query)
    right_topic = topic == expected if expected else topic is None
    has_text = bool(text) and _is_russian(text)
    ok = right_topic and (has_text if must_answer else not text or right_topic)
    return {"query": query, "expected": expected, "topic": topic,
            "answered": bool(text), "russian": _is_russian(text or ""), "ok": ok}


def _category(query):
    """Категория вопроса для разреза оценки. Один return: str."""
    low = (query or "").lower()
    if "отличается" in low or "сравни" in low:
        result = "сравнение"
    elif "почему" in low or "зачем" in low:
        result = "причина"
    elif "сколько" in low or "посчитай" in low:
        result = "расчёт"
    elif low.startswith("как ") or " работает" in low:
        result = "как"
    else:
        result = "определение"
    return result


def save_json(path, rows):
    """Машинный отчёт --json: question/ok/expected/got. Один return: None."""
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(rows, handle, ensure_ascii=False, indent=2)


def load_golden(path=GOLDEN_PATH):
    """Эталонные вопросы из JSON. Один return: list[dict]."""
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def is_stub(text):
    """Ответ пустой или заглушка «не знаю». Один return: bool."""
    low = (text or "").strip().lower()
    result = not low or any(marker in low for marker in _STUB_MARKERS)
    return result


def answer_question(question):
    """Ответ build_response на вопрос в кластере ru. Один return: dict."""
    from core.mirro_core import build_response

    result = build_response(question, "ru")
    return result if isinstance(result, dict) else {"content": "", "strategy": "error"}


def eval_golden(cases=None):
    """Прогон эталонных вопросов: accuracy и coverage. Один return: dict."""
    cases = load_golden() if cases is None else cases
    rows = []
    for case in cases:
        text = (answer_question(case["q"]).get("content") or "").strip()
        stub = is_stub(text)
        low = text.lower()
        keys = [key.lower() for key in case.get("expect_any", [])]
        hit = any(key in low for key in keys) if keys else not stub
        rows.append({"q": case["q"], "cluster": case.get("cluster", ""),
                     "hit": hit, "stub": stub, "answered": bool(text),
                     "expected": case.get("expect_any", []), "got": text})
    total = len(rows) or 1
    accuracy = 100.0 * sum(1 for row in rows if row["hit"]) / total
    coverage = 100.0 * sum(1 for row in rows if row["answered"] and not row["stub"]) / total
    return {"rows": rows, "total": total,
            "accuracy": accuracy, "coverage": coverage,
            "hits": sum(1 for row in rows if row["hit"])}


def golden_main(argv):
    """Прогон golden-набора и отчёт. Один return: int."""
    parser = argparse.ArgumentParser(description="Эталонное качество ответов")
    parser.add_argument("--threshold", type=float, default=80.0,
                        help="минимальная accuracy для кода 0")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--json", metavar="PATH", help="куда сохранить отчёт JSON")
    args = parser.parse_args(argv)

    report = eval_golden()
    if args.json:
        save_json(args.json, [{"question": row["q"], "ok": row["hit"],
                               "expected": row["expected"], "got": row["got"]}
                              for row in report["rows"]])
    print("вопросов:   %d" % report["total"])
    print("попаданий:  %d" % report["hits"])
    print("accuracy:   %.1f%%" % report["accuracy"])
    print("coverage:   %.1f%%" % report["coverage"])
    print("порог:      %.1f%%" % args.threshold)

    misses = [row for row in report["rows"] if not row["hit"]]
    if misses:
        print("\nпромахи:")
        for row in misses:
            print("  [%s] %s" % (row["cluster"], row["q"]))
    if args.verbose:
        print("\nвсе вопросы:")
        for row in report["rows"]:
            print("  %-45s %-14s %s" % (row["q"], row["cluster"],
                                        "OK" if row["hit"] else "промах"))
    return 0 if report["accuracy"] >= args.threshold else 1


def main(argv):
    """Точка входа. Один return: int."""
    if "--golden" in argv:
        result = golden_main([arg for arg in argv if arg != "--golden"])
    else:
        parser = argparse.ArgumentParser(description="Оценка русских вопросов")
        parser.add_argument("--verbose", action="store_true")
        parser.add_argument("--json", metavar="PATH", help="куда сохранить отчёт JSON")
        args = parser.parse_args(argv)

        results = [check(case) for case in CASES]
        if args.json:
            save_json(args.json, [{"question": item["query"], "ok": item["ok"],
                                   "expected": item["expected"], "got": item["topic"]}
                                  for item in results])
        passed = sum(1 for item in results if item["ok"])
        asked = [item for item in results if item["expected"]]
        answered = [item for item in asked if item["answered"]]
        negative = [item for item in results if not item["expected"]]
        silent = [item for item in negative if not item["answered"]]

        cats = {}
        for item in results:
            cat = _category(item["query"])
            pair = cats.setdefault(cat, [0, 0])
            pair[0] += 1
            if item["ok"]:
                pair[1] += 1
        print("\nпо категориям:")
        for cat in sorted(cats):
            total_cat, ok_cat = cats[cat]
            print("  %-14s %d/%d" % (cat, ok_cat, total_cat))

        print("вопросов:            %d" % len(results))
        print("прошли:              %d (%.0f%%)" % (passed, 100.0 * passed / len(results)))
        print("с ожидаемой темой:   %d, из них с ответом %d" % (len(asked), len(answered)))
        print("без ожидаемой темы:  %d, из них молчат %d" % (len(negative), len(silent)))

        wrong = [item for item in results if not item["ok"]]
        if wrong:
            print("\nпровалы:")
            for item in wrong:
                print("  %-45s ожидалось %-14s найдено %-14s ответ=%s"
                      % (item["query"], item["expected"], item["topic"],
                         "да" if item["answered"] else "нет"))
        if args.verbose:
            print("\nвсе вопросы:")
            for item in results:
                print("  %-45s %-14s %s" % (item["query"], item["topic"],
                                            "OK" if item["ok"] else "провал"))
        result = 0 if passed == len(results) else 1
    return result


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
