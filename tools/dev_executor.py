#!/usr/bin/env python3
"""Исполнитель задач из dev_backlog: просит провайдера написать патч,
применяет его только если он безопасен и тесты зелёные.

Без ключа провайдера ничего не делает (пишет в лог и выходит).
Запускается Java-демоном; вручную тоже безопасен:
  python tools/dev_executor.py [--task ID] [--dry-run]
"""
import ctypes
import json
import os
import re
import subprocess
import sys
import time

REPO = r"D:\Mirro"
BACKLOG = os.path.join(REPO, "tools", "dev_backlog.json")
LOG = os.path.join(REPO, "logs", "dev_executor.log")
LOCK = os.path.join(REPO, "tools", ".executor.lock")
STAMP = os.path.join(REPO, "tools", ".executor_last")
PY = sys.executable
COOLDOWN_MIN = int(os.environ.get("MIRRO_EXEC_COOLDOWN_MIN", "180"))
RAM_MIN_MB = 2500
PATCH_LIMIT = 40000
ALLOWED = ("core/", "scripts/", "algos/", "tools/", "tests/")
DENIED = ("algos/knowledge_graph.py", "tools/pairs_pool.json",
          "tools/dev_backlog.json", "tools/pairs_rejected.json",
          "core/providers_secret.json")
CONTEXT = {
    "retrieval": ["core/mirro_core.py", "scripts/algorithms.py",
                  "scripts/reasoning_engine.py"],
    "generation": ["core/mirro_core.py", "scripts/voice.py"],
    "quality": ["tools/ru_eval.py", "scripts/reasoning_engine.py"],
    "features": ["algos/skills/__init__.py", "algos/skills/units.py",
                 "core/mirro_core.py"],
    "data": ["tools/auto_kg_update.py"],
    "code": ["core/mirro_core.py"],
}
ORDER = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}


def log(msg):
    line = time.strftime("[%Y-%m-%d %H:%M:%S] ") + str(msg)
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")
    print(line)


def run(cmd, timeout=900):
    try:
        p = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True,
                           timeout=timeout, encoding="utf-8", errors="replace")
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired:
        return 124, "timeout"


def free_mb():
    class MS(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    ms = MS()
    ms.dwLength = ctypes.sizeof(MS)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms))
    return int(ms.ullAvailPhys / (1024 * 1024))


def load_backlog():
    try:
        with open(BACKLOG, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return []


def save_backlog(tasks):
    with open(BACKLOG, "w", encoding="utf-8") as fh:
        json.dump(tasks, fh, ensure_ascii=False, indent=1)


def pick_task(tasks, wanted=None):
    ready = [t for t in tasks if t.get("status") == "todo"]
    if wanted:
        ready = [t for t in ready if t.get("id") == wanted]
    ready.sort(key=lambda t: (ORDER.get(t.get("priority"), 9), t.get("id", "")))
    return ready[0] if ready else None


def context_for(task, total=14000):
    files = CONTEXT.get(task.get("area"), CONTEXT["code"])
    budget = max(1500, total // max(len(files), 1))
    parts = []
    for rel in files:
        path = os.path.join(REPO, rel)
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError:
            continue
        if len(text) <= budget:
            shown = text
        else:
            # при малом бюджете хвост важнее: main()/argparse обычно внизу,
            # а одним началом файла правку не построить
            head = budget // 3
            tail = budget - head
            shown = (text[:head] + "\n... (середина опущена) ...\n" + text[-tail:])
        parts.append("=== %s ===\n%s" % (rel, shown))
    return "\n\n".join(parts)


DIFF_RULES = (
    "ответь ТОЛЬКО unified diff в формате git (строки --- a/путь и +++ b/путь), "
    "без пояснений и без markdown-текста вне diff.")
EDIT_RULES = (
    "ответь блоками правок строго в формате:\n"
    "### FILE: путь\n<<<<<<< SEARCH\nстарые строки (ровно как в файле)\n"
    "=======\nновые строки\n>>>>>>> REPLACE\n"
    "SEARCH — уникальный кусок файла, который заменяется; пояснений вне блоков нет.")


def make_prompt(task, total=14000, local=False):
    accept = "; ".join(task.get("accept") or []) or "тесты проходят"
    rules = EDIT_RULES if local else DIFF_RULES
    return (
        "Ты — разработчик Python-проекта Mirro (Windows, без новых зависимостей).\n"
        "Задача: %s\nСпецификация: %s\nКритерии приёмки: %s\n\n"
        "Правила: меняй код минимально; не трогай секреты, данные, модели и "
        "algos/knowledge_graph.py; %s "
        "Если задача требует невозможного — верни пустую строку.\n\n"
        "Файлы (фрагменты, ориентируйся по именам функций):\n%s"
        % (task.get("title", ""), task.get("spec", ""), accept, rules,
           context_for(task, total))
    )


def extract_patch(text):
    if not text:
        return None
    block = re.search(r"```(?:diff)?\s*(.*?)```", text, re.S)
    body = block.group(1) if block else text
    start = body.find("diff --git")
    if start < 0:
        start = body.find("--- a/")
    if start < 0:
        return None
    return body[start:].strip() + "\n"


def patch_paths(patch):
    return re.findall(r"^\+\+\+ b/(.+)$", patch, re.M)


def validate(patch):
    if len(patch) > PATCH_LIMIT:
        return False, "патч слишком большой"
    if "\nGIT binary patch" in patch or "Binary files" in patch:
        return False, "бинарные изменения запрещены"
    if "deleted file mode" in patch:
        return False, "удаление файлов запрещено"
    paths = patch_paths(patch)
    if not paths:
        return False, "нет путей в патче"
    for path in paths:
        path = path.strip()
        if path in DENIED or not path.startswith(ALLOWED):
            return False, "запрещённый путь: " + path
    return True, ""


EDIT_RE = re.compile(
    r"###\s*FILE:\s*(\S+)\s*\n<<<<<<< SEARCH\n(.*?)\n=======\n(.*?)\n>>>>>>> REPLACE",
    re.S)


def parse_edits(text):
    """Блоки SEARCH/REPLACE: локальной 3B так надёжнее, чем unified diff."""
    if not text:
        return []
    return [{"path": m.group(1).strip(), "old": m.group(2), "new": m.group(3)}
            for m in EDIT_RE.finditer(text)]


def _declared_args(text):
    """Объявленные argparse-атрибуты файла: set имён."""
    names = set()
    for m in re.finditer(r"add_argument\(([^)]*)\)", text, re.S):
        call = m.group(1)
        for lit in re.findall(r"[--][A-Za-z0-9_-]+|[\"']-[A-Za-z0-9_-]+[\"']",
                              call):
            names.add(lit.strip("\"'").lstrip("-").replace("-", "_"))
        for lit in re.findall(r"[\"']([A-Za-z0-9_]+)[\"']", call):
            names.add(lit)
    return names


def _arg_guard(path, text):
    """Правка не должна обращаться к args.X без add_argument.

    3B добавила «args.json» без «--json» в argparse: тесты проходят, а
    инструмент падает при любом запуске. Один return: (bool, причина)."""
    if "add_argument" not in text:
        return True, ""
    declared = _declared_args(text)
    used = {m.group(1) for m in
            re.finditer(r"\bargs\.([A-Za-z_][A-Za-z0-9_]*)", text)}
    # служебные атрибуты стандартных парсеров
    allowed = {"help", "func", "command", "subcommand", "parser", "name"}
    unknown = sorted(used - declared - allowed)
    if unknown:
        return False, ("аргументы argparse без объявления в %s: %s"
                       % (path, ", ".join(unknown)))
    return True, ""


def verify_edits(edits):
    total = sum(len(e["old"]) + len(e["new"]) for e in edits)
    if total > PATCH_LIMIT:
        return False, "правки слишком большие"
    for e in edits:
        path = e["path"]
        if path in DENIED or not path.startswith(ALLOWED):
            return False, "запрещённый путь: " + path
        if not e["old"].strip():
            return False, "пустой SEARCH в " + path
        if e["old"] == e["new"]:
            return False, "правка без изменений в " + path
        full = os.path.join(REPO, path)
        if not os.path.isfile(full):
            return False, "файла нет: " + path
        with open(full, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        hits = text.count(e["old"])
        if hits != 1:
            return False, "SEARCH не уникален в %s (совпадений: %d)" % (path, hits)
        # проверяем файл после правки, а не до: ошибка обычно в новой строке
        guarded = text.replace(e["old"], e["new"], 1)
        if path.endswith(".py"):
            ok_args, why = _arg_guard(path, guarded)
            if not ok_args:
                return False, why
    return True, ""


def apply_edits(edits):
    for e in edits:
        full = os.path.join(REPO, e["path"])
        with open(full, encoding="utf-8") as fh:
            text = fh.read()
        with open(full, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text.replace(e["old"], e["new"], 1))


def acquire_lock():
    try:
        fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        return True
    except FileExistsError:
        try:
            if time.time() - os.path.getmtime(LOCK) > 7200:
                os.remove(LOCK)
                return acquire_lock()
        except OSError:
            pass
        return False


def release_lock():
    try:
        os.remove(LOCK)
    except OSError:
        pass


def cool_down():
    if not os.path.exists(STAMP):
        return False
    return time.time() - os.path.getmtime(STAMP) < COOLDOWN_MIN * 60


def rollback(paths):
    tracked = [p for p in paths if os.path.exists(os.path.join(REPO, p))]
    if tracked:
        run(["git", "checkout", "--"] + tracked, timeout=60)
    for p in paths:
        full = os.path.join(REPO, p)
        if os.path.exists(full):
            code, _ = run(["git", "ls-files", "--error-unmatch", p], timeout=30)
            if code != 0:
                try:
                    os.remove(full)
                except OSError:
                    pass


def main():
    wanted = None
    dry = "--dry-run" in sys.argv
    if "--task" in sys.argv:
        try:
            wanted = sys.argv[sys.argv.index("--task") + 1]
        except IndexError:
            wanted = None
    tasks = load_backlog()
    task = pick_task(tasks, wanted)
    if not task:
        log("нет готовых задач")
        return 0
    sys.path.insert(0, REPO)
    try:
        from scripts.providers import status as provider_status
        providers = provider_status()
    except Exception:
        providers = {}
    if not any(providers.values()):
        log("провайдер не настроен (deepseek/openai) — задача %s ждёт ключа"
            % task["id"])
        return 0
    if cool_down():
        log("пауза между задачами (cooldown %d мин)" % COOLDOWN_MIN)
        return 0
    if not acquire_lock():
        log("исполнитель уже работает")
        return 0
    try:
        return _execute(task, tasks, dry)
    finally:
        release_lock()


def _execute(task, tasks, dry):
    small = "--small" in sys.argv
    from scripts.providers import fallback, local, local_available
    use_local = (os.environ.get("MIRRO_LOCAL_CODING", "").strip() in
                 ("1", "true", "yes", "on")) and local_available()
    prompt = make_prompt(task, total=3000 if small else 14000, local=use_local)
    log("задача %s: запрос к провайдеру (%d симв. контекста%s)"
        % (task["id"], len(prompt), ", режим малой задачи" if small else ""))
    system = ("Ты пишешь правки для Python-проекта. "
              "Отвечай строго в заданном формате.")
    if use_local:
        # 3B на CPU: короткий ответ ~40 с; блокам правок нужно ~1600 токенов
        answer = local(prompt, system=system, timeout=600,
                       max_tokens=1600 if small else 4096)
        edits = parse_edits(answer or "")
        if edits:
            paths = [e["path"] for e in edits]
            ok, why = verify_edits(edits)
            if not ok:
                log("правки отклонены: " + why)
                return 1
            if small and len(set(paths)) > 1:
                log("малая задача: правки трогают больше одного файла — отклонены")
                return 1
            log("правки на файлы: " + ", ".join(paths))
            if dry:
                log("dry-run: правки применимы, применение пропущено")
                return 0
            apply_edits(edits)
            return finish(task, tasks, paths)
        log("модель не вернула блоков правок — пробую unified diff")
    else:
        answer = fallback(prompt, system=system, timeout=120, max_tokens=4096)
    patch = extract_patch(answer)
    if not patch:
        log("провайдер не вернул патч — пропуск")
        return 0
    ok, why = validate(patch)
    if not ok:
        log("патч отклонён: " + why)
        return 1
    paths = patch_paths(patch)
    if small and len(set(paths)) > 1:
        log("малая задача: патч трогает больше одного файла — отклонён")
        return 1
    log("патч на файлы: " + ", ".join(paths))
    patch_file = os.path.join(os.environ.get("TEMP", "."), "mirro_dev.patch")
    with open(patch_file, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(patch)
    code, out = run(["git", "apply", "--check", patch_file], timeout=60)
    if code != 0:
        log("git apply --check не прошёл: " + out[-300:])
        return 1
    if dry:
        log("dry-run: патч применяется, применение пропущено")
        return 0
    code, out = run(["git", "apply", patch_file], timeout=60)
    if code != 0:
        log("git apply упал: " + out[-300:])
        return 1
    return finish(task, tasks, paths)


def finish(task, tasks, paths):
    """Компиляция, тесты, коммит или откат — общее для патчей и правок."""
    changed_py = [p for p in paths if p.endswith(".py")]
    for path in changed_py:
        code, out = run([PY, "-m", "py_compile", path], timeout=120)
        if code != 0:
            log("компиляция %s упала — откат: %s" % (path, out[-300:]))
            rollback(paths)
            return 1
    if free_mb() < RAM_MIN_MB:
        log("мало RAM перед тестами — откат")
        rollback(paths)
        return 0
    code, out = run([PY, "-m", "pytest", "tests", "-q"], timeout=1200)
    if code != 0:
        log("тесты упали — откат: " + out[-400:])
        rollback(paths)
        task["attempts"] = int(task.get("attempts", 0)) + 1
        task["last_error"] = out[-400:]
        save_backlog(tasks)
        return 1
    msg = task.get("done_message") or ("dev: " + task.get("title", task["id"]))
    run(["git", "add"] + paths, timeout=60)
    code, out = run(["git", "commit", "-m", msg], timeout=120)
    if code != 0:
        log("коммит не удался: " + out[-300:])
        rollback(paths)
        return 1
    code, head = run(["git", "rev-parse", "--short", "HEAD"], timeout=30)
    commit = head.strip()
    for _ in range(3):
        code, out = run(["git", "push", "origin", "main"], timeout=180)
        if code == 0:
            break
        run(["git", "-c", "rebase.autoStash=true", "pull", "--rebase",
             "origin", "main"], timeout=120)
    task["status"] = "done"
    task["done_commit"] = commit
    save_backlog(tasks)
    run(["git", "add", BACKLOG], timeout=60)
    run(["git", "commit", "-m", "chore(backlog): %s done" % task["id"]],
        timeout=120)
    run(["git", "push", "origin", "main"], timeout=180)
    with open(STAMP, "w", encoding="utf-8") as fh:
        fh.write(str(int(time.time())))
    log("ok: %s -> %s" % (task["id"], commit))
    return 0


if __name__ == "__main__":
    sys.exit(main())
