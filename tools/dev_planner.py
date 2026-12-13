#!/usr/bin/env python3
"""Планировщик задач по доработке Mirro.

Читает tools/dev_backlog.json, добавляет недостающие задачи из встроенного
списка и из маркеров TODO/FIXME в коде, сортирует по приоритету и печатает
следующую задачу. Идемпотентен: повторный запуск не плодит дубликаты.

Режимы:
  python tools/dev_planner.py          # обновить и показать сводку
  python tools/dev_planner.py --next   # только следующая задача (для демона)
"""
import hashlib
import json
import os
import re
import sys

REPO = r"D:\Mirro"
BACKLOG = os.path.join(REPO, "tools", "dev_backlog.json")
SCAN_DIRS = ("algos", "scripts", "core", "tools")
SCAN_EXT = (".py",)
SKIP_DIRS = {".git", "__pycache__", "node_modules", "models", "data", "backups"}

SEED = [
    {
        "id": "semantic-retrieval",
        "title": "Гибридный поиск: BM25 + cosine по CBOW-эмбеддингам",
        "priority": "P0",
        "area": "retrieval",
        "spec": "В _search_best/search_tfidf добавить семантический скор из готовых "
                "CBOW-эмбеддингов (scripts/algorithms.py) и смешать его с лексическим "
                "(например 0.7 лексика + 0.3 cosine). Без новых зависимостей.",
        "accept": ["pytest tests -q проходит", "на 10 эталонных вопросах ответ не хуже текущего"],
    },
    {
        "id": "exact-word-priority",
        "title": "Точная словоформа важнее стема в поиске",
        "priority": "P0",
        "area": "retrieval",
        "spec": "При ранжировании кандидатов отдавать приоритет точному совпадению слова, "
                "затем лемме, затем стему. Убирает коллизии кабан/кабачок, комар/команда, "
                "плов/пловец, берет/берег, стол/столица.",
        "accept": ["запросы по этим словам не отвечают чужим понятием", "регресс зелёный"],
    },
    {
        "id": "index-limits",
        "title": "Расширить покрытие индекса (100k/1.5M при базе 2.79M)",
        "priority": "P1",
        "area": "retrieval",
        "spec": "Разобраться, включён ли MIRRO_LITE; поднять MAX_INMEMORY_EXAMPLES / "
                "перейти на сегментный поиск вне памяти, чтобы искались все примеры базы.",
        "accept": ["индекс отдаёт >1.5M примеров или честно логирует cap", "RAM в пределах"],
    },
    {
        "id": "nlg-from-triples",
        "title": "Шаблонная генерация ответа из фактов графа",
        "priority": "P1",
        "area": "generation",
        "spec": "Собирать ответ из триплетов (объект-признак-значение) вместо сырых кусков, "
                "с шаблонами по типу вопроса.",
        "accept": ["ответы на why/как собраны из фактов", "нет заглушек при наличии фактов"],
    },
    {
        "id": "provider-generation",
        "title": "Генерация через провайдера поверх найденного контекста",
        "priority": "P1",
        "area": "generation",
        "spec": "Если в базе нет прямого ответа — отдать найденный контекст провайдеру "
                "(scripts/providers) и вернуть сгенерированный ответ с честной уверенностью.",
        "accept": ["без ключей поведение не меняется", "с ключом ответ лучше заглушки"],
    },
    {
        "id": "quality-eval",
        "title": "Набор эталонных вопросов и метрика качества",
        "priority": "P2",
        "area": "quality",
        "spec": "tools/ru_eval.py расширить до набора вопрос-эталон и считать точность/"
                "покрытие; добавить в регресс порог.",
        "accept": ["метрика печатается", "падение метрики ломает тест"],
    },
    {
        "id": "confidence-calibration",
        "title": "Калибровка уверенности",
        "priority": "P2",
        "area": "quality",
        "spec": "Сопоставить confidence_from_score с фактической точностью на эталонах, "
                "поправить пороги.",
        "accept": ["уверенность ниже 40% реально реже верна", "нет ложных 90%+"],
    },
    {
        "id": "db-dedup",
        "title": "Чистка и дедупликация базы примеров",
        "priority": "P2",
        "area": "quality",
        "spec": "Найти дубликаты и шаблонный шум в processed/*.jsonl, подготовить отчёт "
                "без удаления данных.",
        "accept": ["отчёт с числом дублей", "ничего не удалено без подтверждения"],
    },
]


def load():
    try:
        with open(BACKLOG, encoding="utf-8") as fh:
            tasks = json.load(fh)
    except Exception:
        tasks = []
    return tasks


def save(tasks):
    """Пишет бэклог только если он реально изменился: иначе плановая
    перезапись пачкает рабочее дерево и мешает git pull у параллельных задач.
    Один return: None."""
    text = json.dumps(tasks, ensure_ascii=False, indent=1)
    try:
        with open(BACKLOG, encoding="utf-8") as fh:
            if fh.read().strip() == text.strip():
                return
    except OSError:
        pass
    with open(BACKLOG, "w", encoding="utf-8") as fh:
        fh.write(text)


def todo_markers():
    found = []
    for d in SCAN_DIRS:
        root = os.path.join(REPO, d)
        if os.path.isdir(root):
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [x for x in dirnames if x not in SKIP_DIRS]
                for name in filenames:
                    if name.endswith(SCAN_EXT):
                        path = os.path.join(dirpath, name)
                        try:
                            with open(path, encoding="utf-8", errors="replace") as fh:
                                for i, line in enumerate(fh, 1):
                                    m = re.search(r"#\s*(TODO|FIXME)[:\s]+(.+)", line)
                                    if m:
                                        found.append((os.path.relpath(path, REPO), i, m.group(2).strip()))
                        except OSError:
                            pass
    return found


def main():
    tasks = load()
    ids = {t["id"] for t in tasks}
    added = 0
    for t in SEED:
        if t["id"] not in ids:
            tasks.append({**t, "status": "todo", "source": "analysis"})
            ids.add(t["id"])
            added += 1
    for path, line, text in todo_markers():
        tid = "todo-" + hashlib.md5((path + text).encode("utf-8")).hexdigest()[:8]
        if tid not in ids:
            tasks.append({"id": tid, "title": text[:120], "priority": "P3",
                          "area": "code", "status": "todo", "source": "%s:%d" % (path, line),
                          "spec": text, "accept": []})
            ids.add(tid)
            added += 1
    order = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
    tasks.sort(key=lambda t: (order.get(t.get("priority"), 9), t["id"]))
    save(tasks)
    ready = [t for t in tasks if t.get("status") == "todo"]
    print("задач: %d, готово к работе: %d, добавлено: %d" % (len(tasks), len(ready), added))
    if "--next" in sys.argv and ready:
        print(json.dumps(ready[0], ensure_ascii=False))
    elif ready:
        for t in ready[:3]:
            print("  %s [%s] %s" % (t["id"], t["priority"], t["title"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
