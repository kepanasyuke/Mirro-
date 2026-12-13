#!/usr/bin/env python3
"""Замер локальной модели Ollama: скорость и умение писать код/диффы.

Запуск: python tools/model_bench.py [--model qwen2.5-coder:3b]
"""
import json
import sys
import time
import urllib.request

URL = "http://127.0.0.1:11434/v1/chat/completions"
PROBES = (
    ("короткий ответ", "Столица России? Ответь одним словом.", 32, 60),
    ("функция", "Напиши на Python функцию is_even(n). Только код.", 120, 120),
    ("мини-дифф",
     "Дан файл:\n"
     "def add(a, b):\n    return a - b\n\n"
     "Верни unified diff (--- a/x.py, +++ b/x.py), который исправляет "
     "вычитание на сложение. Только diff.", 200, 180),
)


def call(model, prompt, max_tokens, timeout):
    body = {"model": model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens, "temperature": 0.2}
    req = urllib.request.Request(
        URL, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    started = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = (data.get("choices") or [{}])[0].get("message", {}).get("content", "")
        result = text or "", time.time() - started, ""
    except Exception as exc:
        result = None, time.time() - started, str(exc)[:80]
    return result


def main():
    model = "qwen2.5-coder:3b"
    if "--model" in sys.argv:
        try:
            model = sys.argv[sys.argv.index("--model") + 1]
        except IndexError:
            pass
    print("модель:", model)
    for name, prompt, tokens, timeout in PROBES:
        text, seconds, error = call(model, prompt, tokens, timeout)
        if not error:
            words = len(text.split())
            print("  %-14s %.1f c, слов: %d, символов: %d"
                  % (name, seconds, words, len(text)))
            print("    " + text[:160].replace("\n", " | "))
        else:
            print("  %-14s ОШИБКА: %s" % (name, error))
    return 0


if __name__ == "__main__":
    sys.exit(main())
