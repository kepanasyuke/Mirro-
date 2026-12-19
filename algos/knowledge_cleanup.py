# -*- coding: utf-8 -*-
"""Чистка графа знаний: слияние узлов-вариантов (ё/е, дефис/пробел, регистр).

Отчёт `tools/knowledge_quality.py` показывает группы дублей вроде
«неопределенность / неопределённость» и «b дерево / b-дерево». Этот модуль
сливает такие варианты в один канонический узел, перенося рёбра и
пересобирая индекс соседей один раз на всю пачку (а не после каждого узла).

Заодно `clean_graph_junk` убирает самопетли, узлы-мусор (короче трёх букв
и чисто числовые) и слабые шумовые рёбра «связано_с» ниже порога 0.3.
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


_NUMERIC_NODE = re.compile(r"[\d.,]+")


def _abs_weight(value):
    """Абсолютный вес ребра числом; нечисловой вес считаем единицей. Один return: float."""
    try:
        number = abs(float(value))
    except Exception:
        number = 1.0
    return number


def junk_node_names(kg, min_len=3):
    """Имена узлов-мусора: короче min_len букв или только из цифр. Один return: list."""
    names = []
    nodes = getattr(kg, "nodes", None)
    if isinstance(nodes, dict):
        for name in nodes:
            text = str(name).strip()
            if len(text) < min_len or _NUMERIC_NODE.fullmatch(text):
                names.append(name)
    return names


def clean_graph_junk(kg, min_len=3, weak_min=0.3, noise_pred="связано_с"):
    """Убирает самопетли, узлы-мусор (короткие и числовые) и слабые рёбра
    «связано_с» ниже weak_min. Рёбра других предикатов не трогает.
    Один return: dict — сколько самопетель, узлов и рёбер удалено."""
    result = {"self_loops": 0, "junk_nodes": 0, "weak_edges": 0}
    nodes = getattr(kg, "nodes", None)
    edges = getattr(kg, "edges", None)
    if isinstance(nodes, dict) and isinstance(edges, dict):
        loops = [k for k in edges
                 if isinstance(k, (tuple, list)) and len(k) >= 3 and k[0] == k[2]]
        for k in loops:
            del edges[k]
        result["self_loops"] = len(loops)
        weak = []
        for k, w in edges.items():
            if (isinstance(k, (tuple, list)) and len(k) >= 3
                    and k[1] == noise_pred and _abs_weight(w) < weak_min):
                weak.append(k)
        for k in weak:
            del edges[k]
        result["weak_edges"] = len(weak)
        junk = junk_node_names(kg, min_len)
        junk_set = set(junk)
        for k in [k for k in edges
                  if isinstance(k, (tuple, list)) and len(k) >= 3
                  and (k[0] in junk_set or k[2] in junk_set)]:
            del edges[k]
        for name in junk:
            nodes.pop(name, None)
        result["junk_nodes"] = len(junk)
        if loops or weak or junk:
            try:
                kg._rebuild_adj()
            except Exception:
                pass
    return result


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
