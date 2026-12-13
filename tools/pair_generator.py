#!/usr/bin/env python3
"""Генератор кандидатов для tools/pairs_pool.json.

Берёт граф уже существующих сравнений (A–B, B–C) и предлагает недостающее
ребро A–C: понятия из одного смыслового окружения. Текст сравнения собирается
из полей what словаря понятий, поэтому не выдумывает факты.

Запуск: python tools/pair_generator.py [--limit 40]
"""
import collections
import json
import os
import re
import sys

REPO = r"D:\Mirro"
KG = os.path.join(REPO, "algos", "knowledge_graph.py")
POOL = os.path.join(REPO, "tools", "pairs_pool.json")
REJECTED = os.path.join(REPO, "tools", "pairs_rejected.json")
ANCHOR = "return table.get(key) or table.get(raw_key)"
LIMIT = 40


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:
        data = default
    return data


def table_pairs():
    with open(KG, encoding="utf-8-sig") as fh:
        src = fh.read()
    seg = src[src.find("table = {"):src.find(ANCHOR, src.find("table = {"))]
    return set(re.findall(r'frozenset\(\("([^"]+)", "([^"]+)"\)\)', seg))


def concepts():
    sys.path.insert(0, REPO)
    from algos.module_knowledge import _KNOWLEDGE, _stem_ru
    out = {}
    for key, val in _KNOWLEDGE.items():
        what = (val.get("what") or "").strip()
        if key.startswith("_") and len(what) >= 15:
            out[_stem_ru(key[1:])] = (key[1:], what)
    return out


def clean(what):
    text = what.strip().rstrip(".")
    return text[0].lower() + text[1:] if text else text


def main():
    limit = LIMIT
    if "--limit" in sys.argv:
        try:
            limit = int(sys.argv[sys.argv.index("--limit") + 1])
        except Exception:
            limit = LIMIT
    pairs = table_pairs()
    by_stem = concepts()
    adj = collections.defaultdict(set)
    for a, b in pairs:
        if a in by_stem and b in by_stem:
            adj[a].add(b)
            adj[b].add(a)
    have = {frozenset(x) for x in pairs}
    pool = load_json(POOL, [])
    pooled = {(p.get("a"), p.get("b")) for p in pool}
    rejected = {tuple(x) for x in load_json(REJECTED, [])}

    seen = set()
    candidates = []
    for b, neighbours in adj.items():
        for a in neighbours:
            for c in adj[b]:
                key = frozenset((a, c))
                is_new = a != c and key not in have and key not in seen
                if is_new:
                    seen.add(key)
                    name_a, what_a = by_stem[a]
                    name_c, what_c = by_stem[c]
                    is_known = ((name_a, name_c) in pooled or (name_c, name_a) in pooled
                                or (name_a, name_c) in rejected
                                or (name_c, name_a) in rejected)
                    if not is_known:
                        score = len(adj[a] & adj[c])
                        candidates.append((score, name_a, what_a, name_c, what_c))
    candidates.sort(key=lambda x: (-x[0], x[1], x[3]))

    added = 0
    for score, a, wa, c, wc in candidates:
        if added >= limit:
            break
        text = ("%s и %s — оба похожих понятия, но %s — %s, а %s — %s."
                % (a.capitalize(), c.capitalize(), a, clean(wa), c, clean(wc)))
        pool.append({"a": a, "b": c, "text": text, "source": "neighbour"})
        pooled.add((a, c))
        added += 1

    with open(POOL, "w", encoding="utf-8") as fh:
        json.dump(pool, fh, ensure_ascii=False, indent=1)
    print("пар в графе: %d, кандидатов: %d, добавлено в пул: %d, пул: %d"
          % (len(pairs), len(candidates), added, len(pool)))
    for score, a, wa, c, wc in candidates[:5]:
        print("  %s | %s (общих соседей: %d)" % (a, c, score))
    return 0


if __name__ == "__main__":
    sys.exit(main())
