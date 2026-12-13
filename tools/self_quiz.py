#!/usr/bin/env python3
"""Самопроверка: Mirro спрашивает у Mirro через свой HTTP API.

Берёт факты из своей же базы (определения словаря и готовые сравнения),
задаёт вопросы запущенному серверу и сверяет ответ с ожидаемым.
Ничего не меняет: только читает и пишет отчёт в logs/.

Запуск: python tools/self_quiz.py [--limit 20]
"""
import json
import os
import re
import sys
import time
import urllib.request

REPO = r"D:\Mirro"
KG = os.path.join(REPO, "algos", "knowledge_graph.py")
API = "http://127.0.0.1:3443/v1/chat/completions"
LIMIT = 20


def ask(question, timeout=60):
    body = json.dumps({"model": "mirro/default",
                       "messages": [{"role": "user", "content": question}]},
                      ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        API, data=body, method="POST",
        headers={"Content-Type": "application/json; charset=utf-8"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return (data.get("choices") or [{}])[0].get("message", {}).get("content", "")


def definition_questions(limit):
    sys.path.insert(0, REPO)
    from algos.module_knowledge import _KNOWLEDGE
    out = []
    for key, val in _KNOWLEDGE.items():
        word = key[1:]
        what = (val.get("what") or "").strip()
        is_word = (key.startswith("_") and len(word) >= 4 and len(what) >= 20
                   and " " not in word and "_" not in word)
        if is_word:
            out.append({"q": "что такое " + word, "expect": [word]})
        if len(out) >= limit:
            break
    return out


def pair_questions(limit):
    with open(KG, encoding="utf-8-sig") as fh:
        src = fh.read()
    out = []
    for m in re.finditer(r'frozenset\("([^"]+)", "([^"]+)"\): "([^"]+)"', src):
        text = m.group(3)
        names = re.match(r"([А-Яа-яЁё\-]+)\s+и\s+([А-Яа-яЁё\-]+)", text)
        is_pair = bool(names) and len(names.group(1).lower()) >= 4 \
            and len(names.group(2).lower()) >= 4
        if is_pair:
            a, b = names.group(1).lower(), names.group(2).lower()
            out.append({"q": "чем отличается %s от %s" % (a, b), "expect": [a, b]})
        if len(out) >= limit:
            break
    return out


def _stems(text):
    """Стемы слов текста; латиница дублируется кириллицей, чтобы «Python»
    и «питон» считались одним понятием."""
    sys.path.insert(0, REPO)
    from algos.module_knowledge import _stem_ru
    words = re.findall(r"[а-яёa-z]+", (text or "").lower())
    out = {_stem_ru(w) for w in words}
    latin = [w for w in words if re.fullmatch(r"[a-z]+", w)]
    if latin:
        try:
            from algos.bilingual import transliterate
            out |= {_stem_ru(transliterate(w)) for w in latin}
        except Exception:
            pass
    return out


def check(item, answer):
    got = _stems(answer)
    return all(_stems(word) & got for word in item["expect"])


def wait_for_server(minutes):
    """Ждёт, пока сервер Mirro поднимется (после рестарта демоном)."""
    import socket
    deadline = time.time() + minutes * 60
    ok = False
    while time.time() < deadline and not ok:
        try:
            with socket.create_connection(("127.0.0.1", 3443), timeout=2):
                ok = True
        except OSError:
            time.sleep(15)
    return ok


def main():
    limit = LIMIT
    wait_ok = True
    if "--wait" in sys.argv:
        try:
            minutes = int(sys.argv[sys.argv.index("--wait") + 1])
        except Exception:
            minutes = 60
        if not wait_for_server(minutes):
            print("сервер не поднялся за %d мин" % minutes)
            wait_ok = False
    if wait_ok:
        if "--limit" in sys.argv:
            try:
                limit = int(sys.argv[sys.argv.index("--limit") + 1])
            except Exception:
                limit = LIMIT
        items = pair_questions(limit) + definition_questions(limit)
        ok, results = 0, []
        started = time.time()
        for item in items:
            try:
                answer = ask(item["q"])
                passed = check(item, answer)
            except Exception as exc:
                answer, passed = "ОШИБКА: %s" % exc, False
            ok += 1 if passed else 0
            results.append({"q": item["q"], "ok": passed,
                            "expect": item["expect"], "answer": (answer or "")[:200]})
        report = {"total": len(items), "ok": ok,
                  "accuracy": round(ok / max(len(items), 1), 3),
                  "seconds": round(time.time() - started, 1),
                  "failed": [r for r in results if not r["ok"]]}
        os.makedirs(os.path.join(REPO, "logs"), exist_ok=True)
        path = os.path.join(REPO, "logs", "self_quiz_%s.json"
                            % time.strftime("%Y%m%d_%H%M%S"))
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=1)
        print("вопросов: %d, верно: %d, точность: %.0f%%, %.1f c"
              % (report["total"], ok, report["accuracy"] * 100, report["seconds"]))
        for r in report["failed"][:8]:
            print("  ПРОВАЛ:", r["q"], "->", r["answer"][:80].replace("\n", " "))
        print("отчёт:", path)
        code = 0 if ok else 1
    else:
        code = 2
    return code


if __name__ == "__main__":
    sys.exit(main())
