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
COOLDOWN_MIN = int(os.environ.get("MIRRO_EXEC_COOLDOWN_MIN", "45"))
RAM_MIN_MB = 2500
PATCH_LIMIT = 40000
ALLOWED = ("core/", "scripts/", "algos/", "tools/", "tests/", "web/")
DENIED = ("algos/knowledge_graph.py", "tools/pairs_pool.json",
          "tools/dev_backlog.json", "tools/pairs_rejected.json",
          "core/providers_secret.json")
CONTEXT = {
    "retrieval": ["core/mirro_core.py", "scripts/algorithms.py",
                  "scripts/reasoning_engine.py"],
    "generation": ["core/mirro_core.py", "scripts/providers.py",
                   "scripts/voice.py"],
    "reasoning": ["core/mirro_core.py", "scripts/providers.py", "algos/nlg.py"],
    "dialogue": ["core/mirro_core.py", "algos/dialogue_memory.py",
                 "algos/nlg.py"],
    "ui": ["web/index.html", "core/mirro_core.py"],
    "quality": ["tools/ru_eval.py", "scripts/reasoning_engine.py"],
    "features": ["algos/skills/__init__.py", "algos/skills/units.py",
                 "core/mirro_core.py"],
    "data": ["tools/auto_kg_update.py"],
    "code": ["core/mirro_core.py"],
    "units": ["algos/skills/units.py"],
    "calculator": ["algos/skills/calculator.py"],
    "datetime": ["algos/skills/datetime_skill.py"],
    "ru_bridge": ["algos/ru_bridge.py"],
    "ru_core": ["algos/ru_core_words.py"],
    "tests_skills": ["tests/test_skills.py"],
    "ru_descriptions": ["algos/ru_descriptions.py"],
    "knowledge_quality": ["tools/knowledge_quality.py"],
    "causality": ["algos/causality.py"],
    "ru_eval_set": ["tests/ru_eval_set.py"],
    "ru_eval": ["tools/ru_eval.py"],
    "module_knowledge": ["algos/module_knowledge.py"],
    "dialogue_memory": ["algos/dialogue_memory.py"],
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
        result = p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired:
        result = 124, "timeout"
    return result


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
            tasks = json.load(fh)
    except Exception:
        tasks = []
    return tasks


def save_backlog(tasks):
    with open(BACKLOG, "w", encoding="utf-8") as fh:
        json.dump(tasks, fh, ensure_ascii=False, indent=1)


def pick_task(tasks, wanted=None):
    ready = [t for t in tasks if t.get("status") == "todo"]
    if wanted:
        ready = [t for t in ready if t.get("id") == wanted]
    ready.sort(key=lambda t: (ORDER.get(t.get("priority"), 9),
                              int(t.get("attempts", 0) or 0), t.get("id", "")))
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
            text = None
        if text is not None:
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
    body = ""
    if text:
        block = re.search(r"```(?:diff)?\s*(.*?)```", text, re.S)
        body = block.group(1) if block else text
    start = body.find("diff --git")
    if start < 0:
        start = body.find("--- a/")
    patch = body[start:].strip() + "\n" if start >= 0 else None
    return patch


def patch_paths(patch):
    return re.findall(r"^\+\+\+ b/(.+)$", patch, re.M)


def validate(patch):
    paths = patch_paths(patch) if len(patch) <= PATCH_LIMIT else []
    bad = [p.strip() for p in paths
           if p.strip() in DENIED or not p.strip().startswith(ALLOWED)]
    if len(patch) > PATCH_LIMIT:
        result = False, "патч слишком большой"
    elif "\nGIT binary patch" in patch or "Binary files" in patch:
        result = False, "бинарные изменения запрещены"
    elif "deleted file mode" in patch:
        result = False, "удаление файлов запрещено"
    elif not paths:
        result = False, "нет путей в патче"
    elif bad:
        result = False, "запрещённый путь: " + bad[0]
    else:
        result = True, ""
    return result


EDIT_RE = re.compile(
    r"###\s*FILE:\s*(\S+)\s*\n<<<<<<< SEARCH\n(.*?)\n=======\n(.*?)\n>>>>>>> REPLACE",
    re.S)


def parse_edits(text):
    """Блоки SEARCH/REPLACE: локальной 3B так надёжнее, чем unified diff."""
    edits = []
    if text:
        edits = [{"path": m.group(1).strip(), "old": m.group(2), "new": m.group(3)}
                 for m in EDIT_RE.finditer(text)]
    return edits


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
        result = True, ""
    else:
        declared = _declared_args(text)
        used = {m.group(1) for m in
                re.finditer(r"\bargs\.([A-Za-z_][A-Za-z0-9_]*)", text)}
        # служебные атрибуты стандартных парсеров
        allowed = {"help", "func", "command", "subcommand", "parser", "name"}
        unknown = sorted(used - declared - allowed)
        if unknown:
            result = False, ("аргументы argparse без объявления в %s: %s"
                             % (path, ", ".join(unknown)))
        else:
            result = True, ""
    return result


def verify_edits(edits):
    total = sum(len(e["old"]) + len(e["new"]) for e in edits)
    result = (False, "правки слишком большие") if total > PATCH_LIMIT else (True, "")
    for e in edits:
        if not result[0]:
            break
        path = e["path"]
        if path in DENIED or not path.startswith(ALLOWED):
            result = False, "запрещённый путь: " + path
        elif not e["old"].strip():
            result = False, "пустой SEARCH в " + path
        elif e["old"] == e["new"]:
            result = False, "правка без изменений в " + path
        elif not os.path.isfile(os.path.join(REPO, path)):
            result = False, "файла нет: " + path
        else:
            with open(os.path.join(REPO, path), encoding="utf-8", errors="replace") as fh:
                text = fh.read()
            hits = text.count(e["old"])
            if hits != 1:
                result = False, "SEARCH не уникален в %s (совпадений: %d)" % (path, hits)
            elif path.endswith(".py"):
                # проверяем файл после правки, а не до: ошибка обычно в новой строке
                guarded = text.replace(e["old"], e["new"], 1)
                ok_args, why = _arg_guard(path, guarded)
                if not ok_args:
                    result = False, why
                else:
                    result = True, ""
            else:
                result = True, ""
    return result


def apply_edits(edits):
    for e in edits:
        full = os.path.join(REPO, e["path"])
        with open(full, encoding="utf-8") as fh:
            text = fh.read()
        with open(full, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text.replace(e["old"], e["new"], 1))


def acquire_lock():
    created = True
    try:
        fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
    except FileExistsError:
        created = False
        try:
            if time.time() - os.path.getmtime(LOCK) > 7200:
                os.remove(LOCK)
                created = acquire_lock()
        except OSError:
            pass
    return created


def release_lock():
    try:
        os.remove(LOCK)
    except OSError:
        pass


def cool_down():
    is_cool = os.path.exists(STAMP) and \
        time.time() - os.path.getmtime(STAMP) < COOLDOWN_MIN * 60
    return is_cool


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
        code = 0
    else:
        sys.path.insert(0, REPO)
        try:
            from scripts.providers import status as provider_status
            providers = provider_status()
        except Exception:
            providers = {}
        if not any(providers.values()):
            log("провайдер не настроен (deepseek/openai) — задача %s ждёт ключа"
                % task["id"])
            code = 0
        elif cool_down():
            log("пауза между задачами (cooldown %d мин)" % COOLDOWN_MIN)
            code = 0
        elif not acquire_lock():
            log("исполнитель уже работает")
            code = 0
        else:
            try:
                code = _execute(task, tasks, dry)
            finally:
                release_lock()
    return code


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
            log("правки на файлы: " + ", ".join(paths))
            ok, why = verify_edits(edits)
            if not ok:
                log("правки отклонены: " + why)
                code = 1
            elif small and len(set(paths)) > 1:
                log("малая задача: правки трогают больше одного файла — отклонены")
                code = 1
            elif dry:
                log("dry-run: правки применимы, применение пропущено")
                code = 0
            else:
                apply_edits(edits)
                code = finish(task, tasks, paths)
        else:
            log("модель не вернула блоков правок — пробую unified diff")
    else:
        answer = fallback(prompt, system=system, timeout=120, max_tokens=4096)
    if not use_local or not edits:
        code = _execute_patch(task, tasks, answer, small, dry)
    return code


def _execute_patch(task, tasks, answer, small, dry):
    """Путь unified diff: проверка, применение, finish. Один return: int."""
    patch = extract_patch(answer)
    if not patch:
        log("провайдер не вернул патч — пропуск")
        code = 0
    else:
        ok, why = validate(patch)
        paths = patch_paths(patch) if ok else []
        if not ok:
            log("патч отклонён: " + why)
            code = 1
        elif small and len(set(paths)) > 1:
            log("малая задача: патч трогает больше одного файла — отклонён")
            code = 1
        else:
            log("патч на файлы: " + ", ".join(paths))
            patch_file = os.path.join(os.environ.get("TEMP", "."), "mirro_dev.patch")
            with open(patch_file, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(patch)
            check_code, out = run(["git", "apply", "--check", patch_file], timeout=60)
            if check_code != 0:
                log("git apply --check не прошёл: " + out[-300:])
                code = 1
            elif dry:
                log("dry-run: патч применяется, применение пропущено")
                code = 0
            else:
                apply_code, out = run(["git", "apply", patch_file], timeout=60)
                if apply_code != 0:
                    log("git apply упал: " + out[-300:])
                    code = 1
                else:
                    code = finish(task, tasks, paths)
    return code


def finish(task, tasks, paths):
    """Компиляция, тесты, коммит или откат — общее для патчей и правок."""
    changed_py = [p for p in paths if p.endswith(".py")]
    compile_fail = []
    for path in changed_py:
        code, out = run([PY, "-m", "py_compile", path], timeout=120)
        if code != 0:
            compile_fail.append((path, out))
    if compile_fail:
        path, out = compile_fail[0]
        log("компиляция %s упала — откат: %s" % (path, out[-300:]))
        rollback(paths)
        result = 1
    elif free_mb() < RAM_MIN_MB:
        log("мало RAM перед тестами — откат")
        rollback(paths)
        result = 0
    else:
        code, out = run([PY, "-m", "pytest", "tests", "-q"], timeout=1200)
        if code != 0:
            log("тесты упали — откат: " + out[-400:])
            rollback(paths)
            task["attempts"] = int(task.get("attempts", 0)) + 1
            task["last_error"] = out[-400:]
            save_backlog(tasks)
            result = 1
        else:
            msg = task.get("done_message") or ("dev: " + task.get("title", task["id"]))
            run(["git", "add"] + paths, timeout=60)
            code, out = run(["git", "commit", "-m", msg], timeout=120)
            if code != 0:
                log("коммит не удался: " + out[-300:])
                rollback(paths)
                result = 1
            else:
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
                result = 0
    return result


if __name__ == "__main__":
    sys.exit(main())
