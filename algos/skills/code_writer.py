# -*- coding: utf-8 -*-
"""Навык «напиши код»: локальная coder-модель + проверка синтаксиса и запуск.

Срабатывает только на явную просьбу написать/сгенерировать код на Python
(не на вопрос «что такое Python» — его перехватывает try_definition).
Генерация — через scripts.providers.local (по умолчанию qwen2.5-coder:3b).
Сгенерированный код проверяется на синтаксис через compile(); запуск — в
отдельном процессе с таймаутом в temp-каталоге и только если в коде нет
потенциально опасных вызовов (файлы, сеть, ОС, подпроцессы).

Один return у try_code: str|None.
"""
import os
import re
import subprocess
import sys
import tempfile

_PY_LANG_RE = re.compile(r"python|python3|питон|пайтон|\bpy\b", re.I)
_OTHER_LANG_RE = re.compile(
    r"javascript|\bjs\b|\bjava\b(?!script)|c\+\+|c#|php|\bgo\b|rust|kotlin|swift|"
    r"html|css|ruby|perl|sql", re.I)
_CODE_ASK_RE = re.compile(
    r"(?:напиш|напис|созда|сгенер|состав|сдела|покаж|привед|реализ|накид)\w*"
    r".{0,40}?(?:код|функци|программ|скрипт|класс|алгоритм|метод|решение)", re.I)
_CODE_NEED_RE = re.compile(
    r"(?:нужен|нужна|нужно|дай|хочу|пример)\s+(?:код|функци|программ|скрипт)", re.I)

_FENCE_RE = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.S | re.I)
_UNSAFE_CODE_RE = re.compile(
    r"__import__|\beval\s*\(|\bexec\s*\(|\bcompile\s*\(|\bopen\s*\(|\binput\s*\("
    r"|\bimport\s+(os|sys|subprocess|shutil|socket|pathlib|requests|urllib|pickle|ctypes)\b"
    r"|\bfrom\s+(os|sys|subprocess|shutil|socket|pathlib|requests|urllib|pickle|ctypes)\b"
    r"|\bos\.|\bsys\.|\bsubprocess\.|\bshutil\.|\bsocket\.", re.I)

_CODE_SYSTEM = (
    "Ты — Mirro, помощник-программист. Пиши короткий рабочий код на Python 3 "
    "без внешних зависимостей. Ответь только одним блоком ```python ... ``` "
    "и ничем больше. Если в задаче есть данные — добавь в конец блока короткий "
    "пример вызова (print или assert), чтобы код можно было проверить запуском."
)


def looks_like_code_request(query):
    """Явная просьба написать/сгенерировать код на Python? Один return: bool."""
    text = str(query or "").lower()
    has_py = bool(_PY_LANG_RE.search(text))
    other_lang = bool(_OTHER_LANG_RE.search(text))
    asks = bool(_CODE_ASK_RE.search(text) or _CODE_NEED_RE.search(text))
    is_request = bool(text) and asks and not (other_lang and not has_py)
    return is_request


def _extract_code(text):
    """Код из ответа модели: блок ```python … ``` или голый код. Один return: str."""
    body = str(text or "")
    match = _FENCE_RE.search(body)
    if match:
        code = match.group(1).strip()
    elif "def " in body or "import " in body or "print(" in body:
        code = body.strip()
    else:
        code = ""
    return code


def check_syntax(code):
    """Синтаксис Python-кода: (ok, error_text). Один return: tuple."""
    ok = True
    err = ""
    try:
        compile(code, "<mirro_code>", "exec")
    except (SyntaxError, ValueError) as exc:
        ok = False
        err = str(exc)
    return ok, err


def _safe_run(code, timeout=8):
    """Запуск кода в temp-каталоге с таймаутом, если нет опасных вызовов.
    Один return: tuple (status: ok|error|timeout|unsafe, output: str)."""
    status = "skipped"
    output = ""
    if _UNSAFE_CODE_RE.search(code or ""):
        status = "unsafe"
    else:
        tmp = None
        try:
            tmp = tempfile.mkdtemp(prefix="mirro_code_")
            fd, fname = tempfile.mkstemp(suffix=".py", dir=tmp)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(code)
            env = dict(os.environ, PYTHONIOENCODING="utf-8")
            proc = subprocess.run(
                [sys.executable, "-I", "-X", "utf8", fname], cwd=tmp,
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=timeout, env=env)
            status = "ok" if proc.returncode == 0 else "error"
            output = ((proc.stdout or "") + (proc.stderr or "")).strip()[:600]
        except subprocess.TimeoutExpired:
            status = "timeout"
            output = "превышен лимит времени"
        except Exception as exc:
            status = "error"
            output = str(exc)[:300]
    return status, output


def try_code(query):
    """Ответ на просьбу написать код: генерация + проверка. Один return: str|None."""
    answer = None
    text = str(query or "").strip()
    if looks_like_code_request(text):
        try:
            from scripts import providers
            raw = providers.local(text, system=_CODE_SYSTEM, timeout=120, max_tokens=700)
        except Exception:
            raw = None
        if isinstance(raw, str) and raw.strip():
            code = _extract_code(raw)
            if code:
                ok, err = check_syntax(code)
                parts = ["Вот код на Python:", "", "```python", code, "```", ""]
                if not ok:
                    parts.append("Проверила синтаксис: ошибка — %s" % err)
                else:
                    status, out = _safe_run(code)
                    if status == "ok":
                        msg = "Проверила: синтаксис в порядке, код выполнился без ошибок."
                        parts.append(msg + ((" Вывод: " + out) if out else ""))
                    elif status == "timeout":
                        parts.append("Проверила: синтаксис в порядке; запуск остановлен по таймауту.")
                    elif status == "unsafe":
                        parts.append("Проверила: синтаксис в порядке; запуск пропущен — в коде есть "
                                     "обращения к файлам, сети или системе, их я не запускаю без твоего согласия.")
                    else:
                        parts.append("Проверила: синтаксис в порядке, но при запуске была ошибка: %s" % out)
                answer = "\n".join(parts)
    return answer
