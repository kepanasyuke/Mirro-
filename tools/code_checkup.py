#!/usr/bin/env python3
"""Чекап кода Mirro: компиляция, линтеры проекта, отчёт и задачи на исправление.

Запуск:
  python tools/code_checkup.py            # отчёт CODE-CHECKUP.md
  python tools/code_checkup.py --fix      # сначала безопасные авто-правки
  python tools/code_checkup.py --tasks    # ещё и задачи в dev_backlog.json
"""
import hashlib
import json
import os
import subprocess
import sys
import time

REPO = r"D:\Mirro"
REPORT = os.path.join(REPO, "CODE-CHECKUP.md")
BACKLOG = os.path.join(REPO, "tools", "dev_backlog.json")
PY = sys.executable
DIRS = ("core", "algos", "scripts", "tools", "tests")
CHECKS = (
    ("shadowed", ["tools/check_shadowed_routes.py"], "P1",
     "Темы перекрываются чужими триггерами в english_kb"),
    ("single-return", ["tools/check_single_return.py", "--quiet"], "P2",
     "Нарушения правила «один return» из LINTER.md"),
    ("duplicates", ["tools/check_duplicates.py"], "P3",
     "Одноимённые функции в разных файлах — кандидаты на вынос"),
)


def run(cmd, timeout=300):
    try:
        p = subprocess.run([PY] + cmd, cwd=REPO, capture_output=True, text=True,
                           timeout=timeout, encoding="utf-8", errors="replace")
        result = p.returncode, ((p.stdout or "") + (p.stderr or "")).strip()
    except subprocess.TimeoutExpired:
        result = 124, "timeout"
    return result


def compile_all():
    """Один процесс compileall вместо сотен py_compile — в разы быстрее."""
    checked = 0
    for top in DIRS:
        for _dirpath, dirnames, filenames in os.walk(os.path.join(REPO, top)):
            dirnames[:] = [d for d in dirnames if d != "__pycache__"]
            checked += sum(1 for name in filenames if name.endswith(".py"))
    code, out = run(["-m", "compileall", "-q"] + list(DIRS), timeout=600)
    errors = []
    if code != 0:
        for line in out.splitlines():
            low = line.lower()
            if "error" in low or "traceback" in low:
                errors.append((line.strip()[:200], ""))
    return checked, errors


def tail(text, limit=25):
    lines = [ln for ln in text.splitlines() if ln.strip()]
    return "\n".join(lines[:limit]) if lines else ""


def main():
    fix = "--fix" in sys.argv
    add_tasks = "--tasks" in sys.argv
    stamp = os.path.join(REPO, "tools", ".checkup_last")
    is_due = True
    if "--if-due" in sys.argv:
        try:
            hours = float(sys.argv[sys.argv.index("--if-due") + 1])
        except Exception:
            hours = 20.0
        try:
            fresh = time.time() - os.path.getmtime(stamp) < hours * 3600
        except OSError:
            fresh = False
        if fresh:
            print("чекап недавно был — пропуск")
            is_due = False
    if is_due:
        started = time.time()
        checked, compile_errors = compile_all()
        results = []
        if fix:
            code, out = run(["tools/fix_shadowed_routes.py", "--apply"], timeout=120)
            if code == 0:
                results.append(("fix", 0, "авто-правка триггеров применена"))
        for name, cmd, priority, title in CHECKS:
            if name == "duplicates":
                # только папки кода: reports/ — архивные копии, их шум не нужен
                codes, outs = [], []
                for folder in DIRS:
                    fcode, fout = run(cmd + [folder], timeout=300)
                    codes.append(fcode)
                    outs.append(fout)
                code, out = (0 if all(c == 0 for c in codes) else 1), "\n".join(outs)
            else:
                code, out = run(cmd, timeout=600)
            results.append((name, code, out))

        ok = not compile_errors and all(code == 0 for _n, code, _o in results
                                        if _n != "fix")
        lines = ["# Чекап кода Mirro", "",
                 "Дата: " + time.strftime("%d.%m.%Y %H:%M"),
                 "Файлов проверено: %d" % checked,
                 "Итог: **%s**" % ("чисто" if ok else "есть замечания"), ""]
        lines.append("## Компиляция")
        if compile_errors:
            for rel, err in compile_errors[:20]:
                lines.append("- FAIL `%s`: %s" % (rel, err.splitlines()[-1] if err else ""))
        else:
            lines.append("Все файлы компилируются.")
        for name, code, out in results:
            if name != "fix":
                lines += ["", "## " + name, "Код выхода: %d" % code]
                if out:
                    lines += ["```", tail(out), "```"]
        with open(REPORT, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")

        if add_tasks:
            tasks = []
            try:
                with open(BACKLOG, encoding="utf-8") as fh:
                    tasks = json.load(fh)
            except Exception:
                tasks = []
            ids = {t.get("id") for t in tasks}
            added = 0
            for name, cmd, priority, title in CHECKS:
                code = next((c for n, c, _o in results if n == name), 0)
                tid = "checkup-" + name
                if code != 0 and tid not in ids:
                    out = next((o for n, _c, o in results if n == name), "")
                    tasks.append({"id": tid, "title": title, "priority": priority,
                                  "area": "quality", "status": "todo", "source": "checkup",
                                  "spec": "tools/code_checkup.py находит нарушения. "
                                          "Первые строки:\n" + tail(out, 30)[:1200],
                                  "accept": ["python tools/%s завершается кодом 0"
                                             % cmd[0].split("/")[-1],
                                             "pytest tests -q зелёный"]})
                    ids.add(tid)
                    added += 1
            if compile_errors:
                tid = "checkup-compile"
                if tid not in ids:
                    tasks.append({"id": tid, "title": "Починить файлы, не проходящие py_compile",
                                  "priority": "P0", "area": "quality", "status": "todo",
                                  "source": "checkup",
                                  "spec": "Не компилируются: " + ", ".join(
                                      rel for rel, _e in compile_errors[:10]),
                                  "accept": ["py_compile всех файлов проходит"]})
                    added += 1
            order = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
            tasks.sort(key=lambda t: (order.get(t.get("priority"), 9), t.get("id", "")))
            with open(BACKLOG, "w", encoding="utf-8") as fh:
                json.dump(tasks, fh, ensure_ascii=False, indent=1)
            print("задач добавлено:", added)

        with open(stamp, "w", encoding="utf-8") as fh:
            fh.write(str(int(time.time())))
        print("файлов:", checked, "| компиляция:", "ok" if not compile_errors else "ошибки",
              "| за %.1f c" % (time.time() - started))
        for name, code, _out in results:
            print("  %-14s %s" % (name, "ok" if code == 0 else "замечания"))
        print("отчёт:", REPORT)
        result = 0 if ok else 1
    else:
        result = 0

    return result


if __name__ == "__main__":
    sys.exit(main())
