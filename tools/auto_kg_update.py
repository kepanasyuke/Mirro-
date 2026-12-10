#!/usr/bin/env python3
"""Один безопасный цикл авто-обновления knowledge_graph.

Берёт пары из tools/pairs_pool.json, вставляет только отвечающие try_relation,
прогоняет компиляцию и регресс, коммитит и пушит ТОЛЬКО algos/knowledge_graph.py.
Запускается Java-демоном; ручной запуск тоже безопасен.
"""
import ctypes
import json
import os
import re
import subprocess
import sys
import time

REPO = r"D:\Mirro"
KG = os.path.join(REPO, "algos", "knowledge_graph.py")
POOL = os.path.join(REPO, "tools", "pairs_pool.json")
REJECTED = os.path.join(REPO, "tools", "pairs_rejected.json")
LOG = os.path.join(REPO, "logs", "auto_kg.log")
PY = sys.executable
ANCHOR = 'return table.get(key) or table.get(raw_key)'
MAX_PER_CYCLE = int(os.environ.get("MIRRO_KG_BATCH", "6"))
RAM_MIN_MB = int(os.environ.get("MIRRO_KG_RAM_MIN_MB", "2500"))
TESTS = ["tests/test_concepts.py", "tests/test_graph_learning.py"]


def log(msg):
    line = time.strftime("[%Y-%m-%d %H:%M:%S] ") + str(msg)
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")
    print(line)


def run(cmd, timeout=900, cwd=REPO):
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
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


def git(*args, timeout=120):
    return run(["git"] + list(args), timeout=timeout)


def sync_remote():
    code, out = git("rev-parse", "--short", "HEAD")
    local = out.strip()
    code, out = git("ls-remote", "origin", "-h", "refs/heads/main")
    remote = out.split()[0][:7] if out.strip() else ""
    if local and remote and local != remote:
        code, out = git("-c", "rebase.autoStash=true", "pull", "--rebase", "origin", "main")
        if code != 0:
            git("rebase", "--abort")
            return False, "pull failed: " + out[-300:]
    return True, ""


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def table_keys():
    with open(KG, encoding="utf-8-sig") as fh:
        src = fh.read()
    seg = src[src.find("table = {"):src.find(ANCHOR, src.find("table = {"))]
    keys = re.findall(r'frozenset\(\(\"([^\"]+)\", \"([^\"]+)\"\)\)', seg)
    sys.path.insert(0, REPO)
    from algos.module_knowledge import _stem_ru
    return {frozenset((_stem_ru(a), _stem_ru(b))) for a, b in keys}


def wrap(text, indent="            ", width=60):
    words = text.split()
    lines, cur = [], ""
    for w in words:
        if not cur:
            cur = w
        elif len(cur) + 1 + len(w) <= width:
            cur += " " + w
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if not lines:
        return '""'
    if len(lines) == 1:
        return '"%s"' % lines[0]
    out = ['"%s "' % lines[0]]
    for ln in lines[1:-1]:
        out.append('"%s "' % ln)
    out.append('"%s"' % lines[-1])
    return ("\n" + indent).join(out)


def insert_pairs(pairs):
    from algos.module_knowledge import _stem_ru
    with open(KG, encoding="utf-8-sig") as fh:
        src = fh.read()
    i = src.find(ANCHOR)
    end = src.rfind("}", 0, i)
    head = src[:end].rstrip()
    tail = src[end:]
    added = []
    for a, b, text in pairs:
        added.append('        frozenset(("%s", "%s")): %s' % (_stem_ru(a), _stem_ru(b), wrap(text)))
    if not added:
        return 0
    if not head.endswith(","):
        head += ","
    with open(KG, "w", encoding="utf-8") as fh:
        fh.write(head + "\n" + ",\n".join(added) + "\n    " + tail)
    return len(added)


def verify(pairs):
    """Возвращает пары, на которые try_relation отвечает своим сравнением."""
    tmp = os.path.join(os.environ.get("TEMP", "."), "mirro_kg_verify.json")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump([[a, b] for a, b, _t in pairs], fh, ensure_ascii=False)
    code, out = run([PY, os.path.abspath(__file__), "--check", tmp], timeout=300)
    try:
        return {tuple(x) for x in json.loads(out.strip().splitlines()[-1])}, out
    except Exception:
        return set(), out


def check_mode(path):
    sys.path.insert(0, REPO)
    import algos.knowledge_graph as kg
    from algos.module_knowledge import _stem_ru
    pairs = load_json(path, [])
    alive = []
    for a, b in pairs:
        r = kg.try_relation("чем отличается %s от %s" % (a, b)) or ""
        low = r.lower()
        if _stem_ru(a) in low and _stem_ru(b) in low and ("оба" in low or "обе" in low) and len(r) > 25:
            alive.append([a, b])
    print(json.dumps(alive, ensure_ascii=False))
    return 0


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--check":
        return check_mode(sys.argv[2])

    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    if free_mb() < RAM_MIN_MB:
        log("пропуск: мало RAM (%d MB < %d)" % (free_mb(), RAM_MIN_MB))
        return 0

    code, out = git("status", "--porcelain", "algos/knowledge_graph.py")
    if out.strip():
        log("пропуск: knowledge_graph.py изменён другим процессом")
        return 0

    ok, err = sync_remote()
    if not ok:
        log("пропуск: " + err)
        return 0

    pool = load_json(POOL, [])
    rejected = {tuple(x) for x in load_json(REJECTED, [])}
    have = table_keys()
    sys.path.insert(0, REPO)
    from algos.module_knowledge import _stem_ru

    def pick(items):
        return [p for p in items
                if (p.get("a"), p.get("b")) not in rejected
                and frozenset((_stem_ru(p["a"]), _stem_ru(p["b"]))) not in have]

    todo = pick(pool)
    if not todo:
        log("пул пуст — генерирую кандидатов")
        run([PY, os.path.join(REPO, "tools", "pair_generator.py"), "--limit", "20"], timeout=300)
        pool = load_json(POOL, [])
        todo = pick(pool)
    if not todo:
        log("пул пуст — нечего добавлять")
        return 0
    live_pairs = []
    attempts = 0
    while todo and attempts < 4 and len(live_pairs) < MAX_PER_CYCLE:
        batch = todo[:MAX_PER_CYCLE]
        todo = todo[len(batch):]
        log("проба %d: %d пар (осталось в пуле %d)" % (attempts + 1, len(batch), len(todo)))
        pairs = [(p["a"], p["b"], p["text"]) for p in batch]
        insert_pairs(pairs)
        code, out = run([PY, "-m", "py_compile", KG])
        if code != 0:
            git("checkout", "--", "algos/knowledge_graph.py")
            log("компиляция упала — откат: " + out[-300:])
            return 1
        alive, vout = verify(pairs)
        dead = [[a, b] for a, b, _t in pairs if (a, b) not in alive]
        if dead:
            rejected |= {tuple(d) for d in dead}
            with open(REJECTED, "w", encoding="utf-8") as fh:
                json.dump(sorted([list(x) for x in rejected]), fh, ensure_ascii=False)
            log("перехвачено %d: %s" % (len(dead), dead))
        git("checkout", "--", "algos/knowledge_graph.py")
        live_pairs.extend([(a, b, t) for a, b, t in pairs if (a, b) in alive])
        attempts += 1

    if not live_pairs:
        log("живых нет — цикл без изменений")
        return 0
    insert_pairs(live_pairs)
    code, out = run([PY, "-m", "py_compile", KG])
    if code != 0:
        git("checkout", "--", "algos/knowledge_graph.py")
        log("компиляция после чистки упала — откат")
        return 1
    pairs = live_pairs

    if free_mb() < RAM_MIN_MB:
        git("checkout", "--", "algos/knowledge_graph.py")
        log("RAM просела перед тестами — откат")
        return 0
    code, out = run([PY, "-m", "pytest"] + TESTS + ["-q"], timeout=900)
    if code != 0:
        git("checkout", "--", "algos/knowledge_graph.py")
        log("регресс упал — откат: " + out[-400:])
        return 1

    msg = "kg: авто-обновление сравнений (%d пар)" % len(pairs)
    git("add", "algos/knowledge_graph.py")
    code, out = git("commit", "-m", msg)
    if code != 0:
        log("коммит не удался: " + out[-300:])
        return 1
    for _ in range(3):
        code, out = git("push", "origin", "main", timeout=180)
        if code == 0:
            log("ok: %s, запушено" % msg)
            return 0
        git("-c", "rebase.autoStash=true", "pull", "--rebase", "origin", "main")
    log("push не удался: " + out[-300:])
    return 1


if __name__ == "__main__":
    sys.exit(main())
