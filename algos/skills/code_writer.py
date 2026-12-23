# -*- coding: utf-8 -*-
"""Навык «напиши код»: локальная coder-модель + проверка синтаксиса и запуск.

Срабатывает только на явную просьбу написать/сгенерировать код на Python
(не на вопрос «что такое Python» — его перехватывает try_definition).
Генерация — через scripts.providers.local (по умолчанию qwen2.5-coder:3b).
Сгенерированный код проверяется на синтаксис через compile(); запуск — в
отдельном процессе с таймаутом в temp-каталоге и только если в коде нет
потенциально опасных вызовов (файлы, сеть, ОС, подпроцессы).

Понимает и русские, и английские просьбы (write a Python function …).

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
_EN_ASK_RE = re.compile(
    r"\b(?:write|create|implement|make|generate|show|give|build|develop|code|produce)"
    r"\b.{0,50}?\b(?:function|code|script|class|algorithm|program|method|solution|snippet)\b",
    re.I)
_EN_NEED_RE = re.compile(
    r"\b(?:need|want)\s+(?:a\s+|an\s+|the\s+)?(?:python\s+)?"
    r"(?:code|function|script|program|class|algorithm|method)\b", re.I)

_FENCE_RE = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.S | re.I)
_UNSAFE_MODULES = (
    "os", "sys", "subprocess", "shutil", "socket", "pathlib", "requests", "urllib",
    "pickle", "ctypes", "shelve", "marshal", "importlib", "pty", "signal",
    "ftplib", "smtplib", "http", "telnetlib", "paramiko", "multiprocessing",
)
_UNSAFE_CODE_RE = re.compile(
    r"__import__|\beval\s*\(|\bexec\s*\(|\bcompile\s*\(|\bopen\s*\(|\binput\s*\("
    r"|\bimport\s+(" + "|".join(_UNSAFE_MODULES) + r")\b"
    r"|\bfrom\s+(" + "|".join(_UNSAFE_MODULES) + r")\b"
    r"|\bos\.|\bsys\.|\bsubprocess\.|\bshutil\.|\bsocket\.|\bctypes\.|\bshelve\.|\bimportlib\."
    r"|\bsetrecursionlimit\b|\bpty\.|\bsignal\."
    r"|[A-Za-z]:\\\\|/etc/|/proc/|C:/", re.I)

_CODE_SYSTEM = (
    "Ты — Mirro, помощник-программист. Пиши короткий рабочий код на Python 3 "
    "без внешних зависимостей. Ответь только одним блоком ```python ... ``` "
    "и ничем больше. Если в задаче есть данные — добавь в конец блока короткий "
    "пример вызова (print или assert), чтобы код можно было проверить запуском."
)
_CODE_SYSTEM_EN = (
    "You are Mirro, a programming assistant. Write short working Python 3 code "
    "with no third-party dependencies. Reply with exactly one ```python ... ``` "
    "code block and nothing else. If the task has data, add a short example call "
    "(print or assert) at the end of the block so the code can be verified by running it."
)
_CYRILLIC_RE = re.compile(r"[а-яёА-ЯЁ]")


def _is_english_request(text):
    """Запрос на английском (нет кириллицы, есть латиница). Один return: bool."""
    has_cyr = bool(_CYRILLIC_RE.search(text))
    has_lat = bool(re.search(r"[a-zA-Z]", text))
    return has_lat and not has_cyr


def looks_like_code_request(query):
    """Явная просьба написать/сгенерировать код на Python (ru/en)? Один return: bool."""
    text = str(query or "").strip()
    low = text.lower()
    has_py = bool(_PY_LANG_RE.search(low))
    other_lang = bool(_OTHER_LANG_RE.search(low))
    asks_ru = bool(_CODE_ASK_RE.search(low) or _CODE_NEED_RE.search(low))
    asks_en = bool(_EN_ASK_RE.search(low) or _EN_NEED_RE.search(low))
    english = _is_english_request(text)
    is_request = bool(text) and ((english and asks_en) or asks_ru) and not (other_lang and not has_py)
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


def _format_answer(code, ok, err, status, out, english):
    """Текст ответа с кодом и результатом проверки (ru/en). Один return: str."""
    if english:
        parts = ["Here is the Python code:", "", "```python", code, "```", ""]
        if not ok:
            parts.append("Syntax check failed: %s" % err)
        elif status == "ok":
            msg = "Checked: syntax is valid and the code ran without errors."
            parts.append(msg + ((" Output: " + out) if out else ""))
        elif status == "timeout":
            parts.append("Checked: syntax is valid; the run was stopped by timeout.")
        elif status == "unsafe":
            parts.append("Checked: syntax is valid; the run was skipped because the code "
                         "touches files, network or the system.")
        else:
            parts.append("Checked: syntax is valid, but the run failed: %s" % out)
    else:
        parts = ["Вот код на Python:", "", "```python", code, "```", ""]
        if not ok:
            parts.append("Проверила синтаксис: ошибка — %s" % err)
        elif status == "ok":
            msg = "Проверила: синтаксис в порядке, код выполнился без ошибок."
            parts.append(msg + ((" Вывод: " + out) if out else ""))
        elif status == "timeout":
            parts.append("Проверила: синтаксис в порядке; запуск остановлен по таймауту.")
        elif status == "unsafe":
            parts.append("Проверила: синтаксис в порядке; запуск пропущен — в коде есть "
                         "обращения к файлам, сети или системе, их я не запускаю без твоего согласия.")
        else:
            parts.append("Проверила: синтаксис в порядке, но при запуске была ошибка: %s" % out)
    return "\n".join(parts)


def try_code(query):
    """Ответ на просьбу написать код: генерация + проверка. Один return: str|None."""
    answer = None
    text = str(query or "").strip()
    if looks_like_code_request(text):
        english = _is_english_request(text)
        try:
            from scripts import providers
            system = _CODE_SYSTEM_EN if english else _CODE_SYSTEM
            raw = providers.local(text, system=system, timeout=120, max_tokens=700)
        except Exception:
            raw = None
        if isinstance(raw, str) and raw.strip():
            code = _extract_code(raw)
            if code:
                ok, err = check_syntax(code)
                if ok:
                    status, out = _safe_run(code)
                else:
                    status, out = "skipped", ""
                answer = _format_answer(code, ok, err, status, out, english)
    return answer
