# -*- coding: utf-8 -*-
"""Чистка графа знаний: слияние узлов-вариантов (ё/е, дефис/пробел, регистр).

Отчёт `tools/knowledge_quality.py` показывает группы дублей вроде
«неопределенность / неопределённость» и «b дерево / b-дерево». Этот модуль
сливает такие варианты в один канонический узел, перенося рёбра и
пересобирая индекс соседей один раз на всю пачку (а не после каждого узла).
"""
import re


def _norm_variant(name):
    """Ключ варианта узла: нижний регистр, ё→е, дефисы к пробелу. Один return: str."""
    return re.sub(r"[\s\-_]+", " ", str(name or "").lower().strip()).replace("ё", "е")


def _canonical_name(variants):
    """Канонический вариант группы: с «ё», с дефисом, короче. Один return: str."""
    ordered = sorted(
        variants,
        key=lambda n: (-int("ё" in str(n)), -int("-" in str(n)), len(str(n)), str(n)))
    return ordered[0]


def dedupe_node_variants(kg, max_groups=500):
    """Сливает узлы, различающиеся только ё/е, дефисом/пробелом, пробелами и
    регистром. Возвращает число слитых узлов. Один return: int."""
    merged = 0
    nodes = getattr(kg, "nodes", None)
    edges = getattr(kg, "edges", None)
    if isinstance(nodes, dict) and isinstance(edges, dict):
        groups = {}
        for name in nodes:
            groups.setdefault(_norm_variant(name), []).append(name)
        alias_map = {}
        done = 0
        for key in sorted(groups):
            variants = groups[key]
            if len(variants) > 1 and done < max_groups:
                target = _canonical_name(variants)
                for name in variants:
                    if name != target:
                        alias_map[name] = target
                        merged += 1
                done += 1
        if alias_map:
            for edge_key in list(edges.keys()):
                if (isinstance(edge_key, (tuple, list)) and len(edge_key) >= 3):
                    src, pred, dst = edge_key[0], edge_key[1], edge_key[2]
                    new_src = alias_map.get(src, src)
                    new_dst = alias_map.get(dst, dst)
                    if (new_src, pred, new_dst) != edge_key:
                        weight = edges[edge_key]
                        del edges[edge_key]
                        if new_src != new_dst:
                            new_key = (new_src, pred, new_dst)
                            old = edges.get(new_key)
                            if old is None:
                                edges[new_key] = weight
                            else:
                                edges[new_key] = max(old, weight, key=abs)
            for alias in alias_map:
                if alias in nodes:
                    del nodes[alias]
            try:
                kg._rebuild_adj()
            except Exception:
                pass
    return merged
