# -*- coding: utf-8 -*-
"""Тесты навыка «напиши код» (algos/skills/code_writer.py).

Без сети/Ollama: генерация подменяется фейковой функцией providers.local.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from algos.skills import SKILLS, try_skill
from algos.skills import code_writer as cw


def test_code_skill_registered():
    assert ("code", cw.try_code) in SKILLS
    assert [name for name, _ in SKILLS][:2] == ["calc", "date"]


def test_detects_python_code_request():
    assert cw.looks_like_code_request("Напиши функцию на Python, которая проверяет простоту числа")
    assert cw.looks_like_code_request("сгенерируй код на питоне для сортировки списка")
    assert cw.looks_like_code_request("нужен скрипт на python для перебора фамилий")


def test_ignores_definition_and_other_asks():
    assert not cw.looks_like_code_request("что такое Python")
    assert not cw.looks_like_code_request("что такое код")
    assert not cw.looks_like_code_request("расскажи про алгоритмы")
    assert not cw.looks_like_code_request("напиши стихотворение про осень")


def test_detects_english_code_request():
    assert cw.looks_like_code_request("Write a Python function to check if a number is prime")
    assert cw.looks_like_code_request("Create a script in Python that sorts a list")
    assert cw.looks_like_code_request("implement a Python function for fibonacci")
    assert not cw.looks_like_code_request("what is Python?")
    assert not cw.looks_like_code_request("explain the Python language")


def test_guard_blocks_extra_unsafe_modules_and_paths():
    for code in ("import ctypes\nprint(1)", "import shelve\nx = shelve.open('a')",
                 "import importlib\nprint(1)", "print(open('C:/Windows/win.ini').read())",
                 "import signal\nprint(1)"):
        status, _ = cw._safe_run(code)
        assert status == "unsafe", code
    # безопасный код по-прежнему запускается
    status, out = cw._safe_run("print(3 * 3)")
    assert status == "ok" and "9" in out


def test_try_code_answers_in_english(monkeypatch):
    from scripts import providers
    monkeypatch.setattr(providers, "local",
                        lambda prompt, **kw: "```python\ndef square(n):\n    return n * n\n\nassert square(3) == 9\n```")
    ans = try_skill("Write a Python function that squares a number")
    assert ans and "Here is the Python code" in ans
    assert "def square" in ans
    assert "Checked: syntax is valid" in ans


def test_other_language_not_captured():
    assert not cw.looks_like_code_request("напиши код на JavaScript для приветствия")
    # если указан и Python, и другой язык — берёт Python
    assert cw.looks_like_code_request("напиши код на Python, а не на JavaScript")


def test_extract_code_from_fence():
    raw = "Вот решение:\n```python\ndef f(x):\n    return x*2\n```\nУдачи!"
    assert cw._extract_code(raw) == "def f(x):\n    return x*2"


def test_syntax_check_reports_error():
    ok, err = cw.check_syntax("def f(:\n    pass")
    assert not ok and err
    ok2, err2 = cw.check_syntax("def f(x):\n    return x + 1")
    assert ok2 and err2 == ""


def test_safe_run_executes_and_blocks_unsafe():
    status, out = cw._safe_run("print('привет', 2 + 2)")
    assert status == "ok"
    assert "привет 4" in out
    status2, _ = cw._safe_run("import os\nprint(os.getcwd())")
    assert status2 == "unsafe"


def test_try_code_answer_with_fake_provider(monkeypatch):
    from scripts import providers
    monkeypatch.setattr(providers, "local",
                        lambda prompt, **kw: "```python\ndef is_prime(n):\n    if n < 2:\n        return False\n    d = 2\n    while d * d <= n:\n        if n % d == 0:\n            return False\n        d += 1\n    return True\n\nassert is_prime(7) and not is_prime(8)\nprint('ok')\n```")
    ans = try_skill("Напиши функцию на Python, которая проверяет, является ли число простым")
    assert ans and "def is_prime" in ans
    assert "синтаксис в порядке" in ans
    assert "ok" in ans  # код выполнился и напечатал вывод


def test_try_code_returns_none_for_plain_query():
    assert cw.try_code("что такое Python") is None
    assert try_skill("привет") is None
