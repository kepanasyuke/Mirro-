# -*- coding: utf-8 -*-
"""Ночной конвейер: пока есть задачи todo, гоняет локального исполнителя.

Запускается в фоне; прекращает брать новые задачи после 07:10 и по файлу
tools/night_worker.stop. Неудачи увеличивают attempts; после 4 попыток
задача переводится в needs_review, чтобы не застрять на ней до утра.
Один return у вспомогательных функций.
"""
import datetime
import io
import json
import os
import subprocess
import sys
import time

REPO = r"D:\Mirro"
PY = sys.executable or "python"
BACKLOG = os.path.join(REPO, "tools", "dev_backlog.json")
LOG = os.path.join(REPO, "logs", "night_worker.log")
STOP = os.path.join(REPO, "tools", "night_worker.stop")
ORDER = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
MAX_ATTEMPTS = 4
CUTOFF = (7, 10)


def night_log(text):
    """Строка в лог ночного конвейера. Один return: None."""
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with io.open(LOG, "a", encoding="utf-8") as handle:
            stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            handle.write("[%s] %s\n" % (stamp, text))
    except Exception:
        pass
    return None


def load_tasks():
    """Задачи из dev_backlog.json. Один return: list."""
    try:
        with io.open(BACKLOG, encoding="utf-8") as handle:
            tasks = json.load(handle)
        if not isinstance(tasks, list):
            tasks = []
    except Exception:
        tasks = []
    return tasks


def save_tasks(tasks):
    """Сохранить бэклог через временный файл. Один return: None."""
    tmp = BACKLOG + ".night_tmp"
    with io.open(tmp, "w", encoding="utf-8") as handle:
        json.dump(tasks, handle, ensure_ascii=False, indent=1)
    os.replace(tmp, BACKLOG)
    return None


def pick_ready(tasks):
    """Следующая todo-задача: приоритет, меньше попыток, id. Один return: dict/None."""
    ready = [t for t in tasks if t.get("status") == "todo"
             and int(t.get("attempts", 0) or 0) < MAX_ATTEMPTS]
    ready.sort(key=lambda t: (ORDER.get(t.get("priority"), 9),
                              int(t.get("attempts", 0) or 0), t.get("id", "")))
    return ready[0] if ready else None


def bump_attempt(task_id):
    """Увеличить attempts задачи; после MAX_ATTEMPTS -> needs_review. Один return: int."""
    tasks = load_tasks()
    attempts = 0
    for task in tasks:
        if task.get("id") == task_id and task.get("status") == "todo":
            attempts = int(task.get("attempts", 0) or 0) + 1
            task["attempts"] = attempts
            if attempts >= MAX_ATTEMPTS:
                task["status"] = "needs_review"
            save_tasks(tasks)
            break
    return attempts


def deadline():
    """Ближайший момент 07:10: сегодня, если ещё не прошёл, иначе завтра. Один return: datetime."""
    now = datetime.datetime.now()
    target = now.replace(hour=CUTOFF[0], minute=CUTOFF[1], second=0, microsecond=0)
    if target <= now:
        target += datetime.timedelta(days=1)
    return target


def run_one(task):
    """Запустить dev_executor для одной задачи и вернуть (код, вывод). Один return: tuple."""
    env = os.environ.copy()
    env["MIRRO_LOCAL_CODING"] = "1"
    env["MIRRO_EXEC_COOLDOWN_MIN"] = "0"
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        done = subprocess.run(
            [PY, "-X", "utf8", "tools/dev_executor.py", "--small", "--task", task["id"]],
            cwd=REPO, env=env, capture_output=True, timeout=2400)
        out = ((done.stdout or b"") + (done.stderr or b"")).decode("utf-8", "replace")
        result = done.returncode, out
    except Exception as exc:
        result = -1, "ошибка запуска: %s" % exc
    return result


def main():
    """Цикл ночного конвейера. Один return: int."""
    target = deadline()
    night_log("старт: беру todo-задачи до %s" % target.strftime("%d.%m %H:%M"))
    while datetime.datetime.now() < target and not os.path.exists(STOP):
        tasks = load_tasks()
        task = pick_ready(tasks)
        if not task:
            time.sleep(60)
        else:
            started = time.time()
            night_log("задача %s: старт" % task["id"])
            code, out = run_one(task)
            tail = out.strip()[-800:].replace("\n", " | ")
            fresh = load_tasks()
            status = next((t.get("status") for t in fresh if t.get("id") == task["id"]), "?")
            if status == "done":
                night_log("задача %s: ok (%.0f c) %s" % (task["id"], time.time() - started, tail[-200:]))
                time.sleep(15)
            elif "исполнитель уже работает" in out:
                night_log("задача %s: занято другим исполнителем, пауза" % task["id"])
                time.sleep(20)
            else:
                attempts = bump_attempt(task["id"])
                night_log("задача %s: не выполнена (код %s, попытка %s) %s"
                    % (task["id"], code, attempts, tail[-300:]))
                time.sleep(20)
    night_log("стоп: время %s" % datetime.datetime.now().strftime("%d.%m %H:%M"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
