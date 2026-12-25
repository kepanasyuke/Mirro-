# -*- coding: utf-8 -*-
"""Mirro Algorithms — 21 · Знаниевый граф (Knowledge Graph)

Инновация: понимать РАСШИРЕННО через связи понятий, а не текст.
Хранит онтологию: понятие -> Node(материал/факты), relation "X --p--> Y".
Может отвечать: «что связывает X и Y?», «что вытекает из X?», «объясни X».

Лёгкий, без внешних библиотек: чистый dict/граф + вывод через связи.
Заполняется вручную и/или извлечением из текста (см. 24_ttl_extract.py).
"""
import re as _re


class Node:
    __slots__ = ("name", "tag", "facts", "weight")
    def __init__(self, name, tag="понятие", facts=None, weight=1.0):
        self.name = name
        self.tag = tag
        self.facts = facts or []
        self.weight = weight

    def __repr__(self):
        return f"<Node:{self.name}:{self.tag}>"


class KnowledgeGraph:
    def __init__(self):
        self.nodes = {}      # name -> Node
        self.edges = {}      # (src, p, dst) -> weight  (p = предикат/связь)
        self._adj = {}       # name -> [(pred, other, weight)]  (индекс соседей)
        self._cache = {}     # кэш дорогих вычислений (connectivity/closest_concepts)

    # ---------- построение ----------
    def add_node(self, name, tag="понятие", facts=None, weight=1.0):
        name = self._norm(name)
        if not name:
            return
        try:
            weight = float(weight)
        except Exception:
            weight = 1.0
        if weight != weight:
            weight = 1.0
        if weight > 1e6 or weight < -1e6:
            weight = max(-1e6, min(1e6, weight)) if weight == weight else 1.0
        if name not in self.nodes:
            self.nodes[name] = Node(name, tag, facts, weight)
            self._adj[name] = []
        elif facts:
            self.nodes[name].facts = list(dict.fromkeys(self.nodes[name].facts + facts))
        return self.nodes.get(name) if name in self.nodes else None

    def get_node(self, name):
        """Безопасный доступ к узлу по имени (могут быть None/неверное имя).
        Один return: Node|None."""
        if not isinstance(name, str):
            return None
        return self.nodes.get(self._norm(name))

    # ---------- пополнение графа из провалов (замыкание цикла рефлексии) ----------
    def admit_candidate(self, first, second="", weight=0.3, tag="пополнение"):
        """Принимает в граф понятие, на которое сослалась рефлексия («тема вне
        графа»). Отсутствующий узел создаётся с меткой tag (а не безликой
        «понятие»), затем понятия связываются ребром «связано_с». Пустые/
        не-строковые понятия и петли пропускаются. Один return: dict —
        что реально изменилось: {nodes_added, edge_added, a, b}."""
        a = self._norm(first) if isinstance(first, str) else ""
        b = self._norm(second) if isinstance(second, str) else ""
        added = 0
        if a and a not in self.nodes:
            self.add_node(a, tag=tag)
            added += 1
        if b and b not in self.nodes:
            self.add_node(b, tag=tag)
            added += 1
        edge_added = 0
        if a and b and a != b and not self.has_edge(a, "связано_с", b):
            self.add_edge(a, "связано_с", b, weight=weight)
            edge_added = 1
        return {"nodes_added": added, "edge_added": edge_added, "a": a, "b": b}

    def still_outside(self, first, second=""):
        """Понятия, которых в графе НЕТ (перепроверка перед записью «кандидат»).
        Пустые/не-строковые отбрасываются. Один return: list[str]."""
        names = [n for n in (first, second) if isinstance(n, str) and self._norm(n)]
        return [self._norm(n) for n in names if self._norm(n) not in self.nodes]

    def has_edge(self, src, pred, dst):
        """Есть ли прямая связь между src и dst по предикату pred.
        Некорректные аргументы → False. Один return: bool."""
        if not src or not pred or not dst:
            return False
        s, p, d = self._norm(src), self._norm(pred), self._norm(dst)
        return (s, p, d) in self.edges

    def degree_of(self, name):
        """Степень узла (число рёбер). Неизвестный/некорректный узел → 0.
        Один return: int."""
        name = self._norm(name)
        if not name:
            return 0
        return len(self._adj.get(name, []))

    def all_tags(self):
        """Множество всех тегов узлов. Один return: set."""
        return {n.tag for n in self.nodes.values()
                if hasattr(n, "tag") and isinstance(n.tag, str) and n.tag}

    def linked_nodes(self, name):
        """Имена всех узлов, напрямую связанных с данным (по индексу).
        Неизвестный/некорректный узел → []. Один return: list."""
        name = self._norm(name)
        if not name:
            return []
        return [row[1] for row in self._adj.get(name, [])
                if isinstance(row, (tuple, list)) and len(row) >= 2
                and isinstance(row[1], str)]

    def edge_sources(self, pred):
        """Все узлы-источники для заданного предиката. Не-строковый/пустой
        предикат → []. Один return: list."""
        p = self._norm(pred) if isinstance(pred, str) else ""
        if not p:
            return []
        return sorted({k[0] for k in self.edges
                       if isinstance(k, (tuple, list)) and len(k) >= 2
                       and k[1] == p and isinstance(k[0], str)})

    def prune_self_loops(self):
        """Удаляет петли (рёбра, где источник и цель совпадают) и возвращает их число.
        Часто появляются из-за ошибок парсинга. Один return: int."""
        self_loops = [k for k in self.edges
                      if isinstance(k, (tuple, list)) and len(k) >= 2
                      and k[0] == k[2]]
        for k in self_loops:
            del self.edges[k]
        if self_loops:
            self._rebuild_adj()
        return len(self_loops)

    def count_edges_between(self, a, b):
        """Число прямых связей между двумя узлами (в любом направлении).
        Некорректные аргументы → 0. Один return: int."""
        if not a or not b:
            return 0
        a, b = self._norm(a), self._norm(b)
        count = 0
        for k in self.edges:
            if not (isinstance(k, (tuple, list)) and len(k) >= 2):
                continue
            if (k[0] == a and k[2] == b) or (k[0] == b and k[2] == a):
                count += 1
        return count

    def remove_node(self, name):
        """Удаляет узел и все связанные с ним рёбра. Возвращает число удалённых
        рёбер, или 0 если узел не найден. Не-строковое имя → 0. Один return: int."""
        if not isinstance(name, str):
            return 0
        name = self._norm(name)
        if name not in self.nodes:
            return 0
        removed = 0
        for k in list(self.edges):
            if not (isinstance(k, (tuple, list)) and len(k) >= 2):
                continue
            if k[0] == name or k[2] == name:
                del self.edges[k]
                removed += 1
        del self.nodes[name]
        if name in self._adj:
            del self._adj[name]
        if removed:
            self._rebuild_adj()
        return removed

    def count_nodes(self):
        """Число узлов в графе. Один return: int."""
        return len(self.nodes)

    def count_edges(self):
        """Число рёбер в графе. Один return: int."""
        return len(self.edges)

    def get_edge_weight(self, src, pred, dst):
        """Вес конкретного ребра (src, pred, dst) или 0.0, если его нет.
        Некорректные аргументы → 0.0. Один return: float."""
        if not src or not pred or not dst:
            return 0.0
        s, p, d = self._norm(src), self._norm(pred), self._norm(dst)
        return self.edges.get((s, p, d), 0.0)

    def edge_pairs(self):
        """Все уникальные пары (источник, цель) с объединённым максимальным весом.
        Пропускает петли. Один return: list of (src, dst, weight)."""
        pairs = {}
        for k, w in self.edges.items():
            if not (isinstance(k, (tuple, list)) and len(k) >= 3):
                continue
            s, p, d = k[0], k[1], k[2]
            if not (isinstance(s, str) and isinstance(d, str)) or s == d:
                continue
            pair_key = (s, d) if (s, d) in pairs else (d, s)
            pairs[pair_key] = max(pairs.get(pair_key, 0.0), w)
        return [(s, d, w) for (s, d), w in sorted(pairs.items())]

    def subgraph(self, node_names):
        """Подграф, содержащий только указанные узлы (и рёбра между ними).
        Не-строковые элементы списка игнорируются. Один return: list of edges."""
        if not isinstance(node_names, (list, tuple, set)):
            return []
        keep = {self._norm(n) for n in node_names if isinstance(n, str)}
        return [(k, w) for k, w in self.edges.items()
                if isinstance(k, (tuple, list)) and len(k) >= 2
                and k[0] in keep and k[2] in keep]

    def merge_nodes(self, target, alias):
        """Сливает узел alias в узел target: переносит все рёбра alias на target.
        Возвращает число перенесённых связей. Неизвестные узлы → 0. Один return: int."""
        target, alias = self._norm(target), self._norm(alias)
        if target == alias or not target or not alias:
            return 0
        if alias not in self.nodes:
            return 0
        moved = 0
        for k in list(self.edges):
            if not (isinstance(k, (tuple, list)) and len(k) >= 3):
                continue
            s, p, d = k
            if s == alias:
                nk = (target, p, d)
                self.edges[nk] = max(self.edges.get(nk, 0.0), self.edges[k])
                del self.edges[k]
                moved += 1
            elif d == alias:
                nk = (s, p, target)
                self.edges[nk] = max(self.edges.get(nk, 0.0), self.edges[k])
                del self.edges[k]
                moved += 1
        del self.nodes[alias]
        if alias in self._adj:
            del self._adj[alias]
        if moved:
            self._rebuild_adj()
        return moved

    def path_exists(self, a, b, max_depth=3, max_visited=4000):
        """Есть ли путь между двумя узлами (по рёбрам, без учёта направления)?
        Использует BFS с ограничением глубины и числа посещённых вершин.
        Некорректные аргументы → False. Один return: bool."""
        if not isinstance(a, str) or not isinstance(b, str) or a == b:
            return False
        a, b = self._norm(a), self._norm(b)
        if a not in self.nodes or b not in self.nodes:
            return False
        visited = {a}
        frontier = [a]
        for _ in range(max_depth):
            if len(visited) >= max_visited:
                break
            nxt = []
            for cur in frontier:
                for row in self._adj.get(cur, []):
                    if not (isinstance(row, (tuple, list)) and len(row) >= 2):
                        continue
                    other = row[1]
                    if other == b:
                        return True
                    if other not in visited:
                        visited.add(other)
                        nxt.append(other)
            frontier = nxt
            if not frontier:
                break
        return False

    def get_all_neighbors(self, name):
        """Все различные соседи узла как список (сосед, предикат, вес).
        То же, что neighbors(), но возвращает копию кортежей, безопасную для
        использования вне класса. Неизвестный узел → []. Один return: list."""
        name = self._norm(name)
        if not name:
            return []
        rows = self._adj.get(name, [])
        return [row for row in rows
                if isinstance(row, (tuple, list)) and len(row) >= 2
                and isinstance(row[0], str) and isinstance(row[1], str)]

    def node_weights(self):
        """Словарь весов всех узлов (name -> weight). Один return: dict."""
        return {n: getattr(node, "weight", 1.0) for n, node in self.nodes.items()}

    def popular_relations(self, top_n=10):
        """Самые частые предикаты и их число вхождений, убывающе отсортированные.
        Нечисловой top_n → 10. Один return: list of (predicate, count)."""
        try:
            top_n = max(1, int(top_n))
        except Exception:
            top_n = 10
        counts = {}
        for k in self.edges:
            if not (isinstance(k, (tuple, list)) and len(k) >= 2):
                continue
            if isinstance(k[1], str):
                counts[k[1]] = counts.get(k[1], 0) + 1
        ranked = sorted(counts.items(), key=lambda x: -x[1])[:top_n]
        return [(p, c) for p, c in ranked]

    def mutual_neighbors(self, a, b):
        """Общие соседи двух узлов. Неизвестные узлы → []. Один return: list."""
        if not isinstance(a, str) or not isinstance(b, str) or a == b:
            return []
        a, b = self._norm(a), self._norm(b)
        na = {row[0] for row in self._adj.get(a, [])
              if isinstance(row, (tuple, list)) and len(row) >= 2 and isinstance(row[0], str)}
        nb = {row[0] for row in self._adj.get(b, [])
              if isinstance(row, (tuple, list)) and len(row) >= 2 and isinstance(row[0], str)}
        return sorted(na & nb)

    def get_node_facts(self, name):
        """Список фактов, связанных с узлом. Неизвестный узел → [].
        Один return: list."""
        node = self.get_node(name)
        if node is None:
            return []
        return list(node.facts or [])

    def tag_counts(self):
        """Количество узлов по тэгам. Один return: dict (tag -> count)."""
        counts = {}
        for node in self.nodes.values():
            tag = getattr(node, "tag", None)
            if isinstance(tag, str) and tag:
                counts[tag] = counts.get(tag, 0) + 1
        return counts

    def connected_components(self):
        """Список компонент связности графа (каждая — список узлов).
        Один return: list of lists."""
        nbrs = {}
        for k in self.edges:
            if not (isinstance(k, (tuple, list)) and len(k) >= 2):
                continue
            s, d = k[0], k[2]
            if isinstance(s, str) and isinstance(d, str):
                nbrs.setdefault(s, set()).add(d)
                nbrs.setdefault(d, set()).add(s)
        seen = set()
        comps = []
        for node in self.nodes:
            if node in seen:
                continue
            stack = [node]
            seen.add(node)
            comp = []
            while stack:
                cur = stack.pop()
                comp.append(cur)
                for nxt in nbrs.get(cur, ()):
                    if nxt not in seen:
                        seen.add(nxt)
                        stack.append(nxt)
            comps.append(comp)
        return comps

    def top_edges(self, top_n=10):
        """Самые «сильные» рёбра по весу (сначала самые большие). Нечисловой
        top_n → 10. Один return: list of (src, pred, dst, weight)."""
        try:
            top_n = max(1, int(top_n))
        except Exception:
            top_n = 10
        def key(e):
            try:
                return -float(e[1]) if len(e) > 1 and e[1] is not None else 0.0
            except (TypeError, ValueError):
                return 0.0
        edges = [(k[0], k[1], k[2], w) for k, w in self.edges.items()
                 if isinstance(k, (tuple, list)) and len(k) >= 3
                 and isinstance(k[0], str) and isinstance(k[2], str)]
        edges.sort(key=lambda e: -e[3] if isinstance(e[3], (int, float)) and not (e[3] != e[3]) else 0.0)
        return edges[:top_n]

    def add_edge(self, src, pred, dst, weight=1.0):
        s, d = self._norm(src), self._norm(dst)
        p = self._norm(pred)
        if not s or not d or s == d or not p or len(p) > 120:
            return
        try:
            weight = float(weight)
        except Exception:
            weight = 1.0
        if weight != weight or weight in (float("inf"), float("-inf")):
            weight = 1.0
        if weight > 1e6 or weight < -1e6:
            weight = max(-1e6, min(1e6, weight)) if weight == weight else 1.0
        self.add_node(s)
        self.add_node(d)
        key = (s, p, d)
        old = self.edges.get(key)
        # нет ребра — берём переданный вес как есть (иначе отрицательная связь
        # молча становилась бы нулевой через max с 0.0), есть — «сильнее по модулю»
        self.edges[key] = weight if old is None else max(old, weight, key=abs)
        # синхронизируем вес в индексе соседей (двусторонне)
        self._set_adj_weight(s, p, d, self.edges[key])
        self._set_adj_weight(d, p, s, self.edges[key])

    def _set_adj_weight(self, from_node, pred, to_node, weight):
        """Обновляет вес связи в _adj для направления from_node->to_node.
        Пустые узлы игнорируются. Один return: None."""
        if not from_node or not to_node:
            return None
        try:
            weight = float(weight)
        except (TypeError, ValueError):
            return None
        if weight != weight or weight in (float("inf"), float("-inf")):
            return None
        rows = self._adj.setdefault(from_node, [])
        # предикат в индексе нормализован (add_edge передаёт норму), поэтому
        # сравниваем с нормой: иначе зеркальный вес не находился при «P»/«p»
        pred_key = self._norm(pred) if isinstance(pred, str) else pred
        kept = [row for row in rows
                if not (isinstance(row, (tuple, list)) and len(row) >= 2
                        and row[0] == pred_key and row[1] == to_node)]
        # индекс показывает силу самой связи: максимум по модулю из веса самой
        # связи и из ОБРАТНОГО ребра (a->b 1.0 при b->a 0.6 даёт 1.0 обоим).
        # Устаревшее значение этой же строки не учитываем — иначе ослабление
        # (punish) не доходило бы до edge_weight()
        candidates = [weight]
        mirrored = self.edges.get((to_node, pred_key, from_node))
        own = self.edges.get((from_node, pred_key, to_node))
        if self._is_num(mirrored):
            candidates.append(float(mirrored))
        if self._is_num(own):
            candidates.append(float(own))
        kept.append((pred_key, to_node, max(candidates, key=abs)))
        self._adj[from_node] = kept
        return None

    def hebbian_learn(self, node_a, node_b, amount=0.2, depth=0):
        """Синаптическая пластичность: если два узла активировались вместе —
        связь между ними усиливается (Хебб). Если depth>0, попутно усиливаются
        соседи первого хопа (рост размерности/связности активированного блока).
        amount<=0 или пустые узлы игнорируются. Один return: int — число
        укреплённых рёбер."""
        try:
            amount = float(amount)
        except Exception:
            amount = 0.0
        if amount != amount or amount <= 0 or not node_a or not node_b:
            return 0
        a, b = self._norm(node_a), self._norm(node_b)
        strengthened = 0
        try:
            depth = int(depth)
        except Exception:
            depth = 0
        targets = [b]
        # если явного ребра a↔b ещё нет, но оба узла уже есть в графе — создаём
        # его (Хебб «fire together, wire together»). Иначе цель награды (b)
        # пропускалась бы, а при depth>0 укреплялись бы только соседи a.
        if a in self.nodes and b in self.nodes and a != b and not self.edge_weight(a, b):
            self.add_edge(a, "связано_с", b, weight=amount)
            strengthened += 1
        if depth > 0:
            for p, other, _w in self._adj.get(a, [])[:depth]:
                if other != b and other not in targets:
                    targets.append((other, _w))
        # цель усиливается полной amount; соседи-кандидаты depth — пропорционально
        # силе их связи с a, чтобы шумный слабый сосед не получал ту же награду,
        # что и сама цель
        for tgt_spec in targets:
            if isinstance(tgt_spec, tuple):
                tgt, tgt_w = tgt_spec
                try:
                    tgt_w = float(tgt_w)
                except (TypeError, ValueError):
                    tgt_w = 1.0
                if tgt_w != tgt_w or tgt_w < 0:
                    tgt_w = 1.0
            else:
                tgt, tgt_w = tgt_spec, 1.0
            use_amount = amount if tgt == b else amount * min(1.0, tgt_w)
            if use_amount <= 0:
                continue
            for key, w in list(self.edges.items()):
                if not (isinstance(key, (tuple, list)) and len(key) == 3):
                    continue
                s, p, d = key
                if (s == a and d == tgt) or (s == tgt and d == a):
                    nw = min(2.0, w + use_amount)
                    if nw == w:
                        # вес уже на потолке/границе — реального изменения нет,
                        # не сообщаем «усилил» (иначе no-op выглядел бы как факт)
                        continue
                    self.edges[key] = nw
                    self._set_adj_weight(s, p, d, nw)
                    self._set_adj_weight(d, p, s, nw)
                    strengthened += 1
        return strengthened

    def synapse_decay(self, amount=0.01, floor=0.2):
        """Все связи медленно слабеют (редко используемые «атрофируются»),
        как забывание. amount<0/floor<0 игнорируются, веса коерсируются в float.
        Один return: int — число изменённых связей."""
        try:
            amount = float(amount)
            floor = float(floor)
        except Exception:
            amount, floor = 0.01, 0.2
        if amount != amount or floor != floor:
            amount, floor = 0.01, 0.2
        if amount < 0 or floor < 0:
            return 0
        changed = 0
        for key, w in list(self.edges.items()):
            if not (isinstance(key, (tuple, list)) and len(key) == 3):
                continue
            try:
                w = float(w)
            except Exception:
                continue
            nw = max(floor, w - amount)
            if nw != nw or nw in (float("inf"), float("-inf")):
                continue
            if nw != w:
                self.edges[key] = nw
                s, p, d = key
                self._set_adj_weight(s, p, d, nw)
                self._set_adj_weight(d, p, s, nw)
                changed += 1
        return changed

    _EDGE_JUNK = " \t.,!?;:—–-«»\"'()[]"

    @staticmethod
    def _norm(name):
        name = name if isinstance(name, str) else str(name or "")
        cleaned = _re.sub(r"\s+", " ", name).strip().lower()
        return cleaned.strip(KnowledgeGraph._EDGE_JUNK)[:200]

    @staticmethod
    def _is_num(x):
        """Конечное число (не NaN/inf/строка). Один return: bool."""
        return isinstance(x, (int, float)) and x == x and x not in (float("inf"), float("-inf"))

    def prune_noise(self, noise_preds=None, max_phrase_words=4):
        """Убирает мусор: рёбра с шумовыми предикатами («это», «есть», «если»)
        и узлы-фразы длиннее max_phrase_words слов (корпусный шум, не понятия).
        Один return: int — число удалённых элементов (узлы+рёбра+предикаты)."""
        removed = 0
        try:
            max_phrase_words = int(max_phrase_words)
        except Exception:
            max_phrase_words = 4
        if max_phrase_words < 1:
            max_phrase_words = 4
        if noise_preds is None:
            noise_preds = {"это", "есть", "если", "является", "и", "или", ",", ".", "-"}
        elif isinstance(noise_preds, str):
            noise_preds = {noise_preds}
        elif not isinstance(noise_preds, (set, list, tuple)):
            noise_preds = set()
        # 1) рёбра с шумовыми предикатами
        dead_edges = [
            k for k in self.edges
            if isinstance(k, (tuple, list)) and len(k) >= 2
            and isinstance(k[1], str) and self._norm(k[1]) in noise_preds
        ]
        for k in dead_edges:
            del self.edges[k]
        removed += len(dead_edges)
        # 2) узлы-фразы (корпусные): слишком длинные, не чистые понятия
        dead_nodes = set()
        for n in self.nodes:
            if " " in n and len(n.split()) > max_phrase_words:
                dead_nodes.add(n)
        for d in dead_nodes:
            del self.nodes[d]
            if d in self._adj:
                del self._adj[d]
        removed += len(dead_nodes)
        if dead_nodes:
            self.edges = {
                k: w for k, w in self.edges.items()
                if not (isinstance(k, (tuple, list)) and len(k) >= 3
                        and (k[0] in dead_nodes or k[2] in dead_nodes))
            }
            self._rebuild_adj()
        return removed

    def prune_stopwords(self, stopwords):
        """Удаляет узлы-связки (мусорные слова типа «однако», «затем») из графа
        и связанные с ними рёбра. Один return: int — число удалённых узлов."""
        removed = 0
        if not isinstance(stopwords, (list, tuple, set, frozenset, dict)):
            return 0
        stopwords = set(stopwords)
        if stopwords:
            dead = {
                n for n in self.nodes
                if isinstance(n, str) and (n in stopwords or n.strip() in stopwords)
            }
            for d in dead:
                del self.nodes[d]
                if d in self._adj:
                    del self._adj[d]
            self.edges = {
                k: w for k, w in self.edges.items()
                if not (isinstance(k, (tuple, list)) and len(k) >= 3
                        and (k[0] in dead or k[2] in dead))
            }
            # пересобрать индекс соседей
            self._rebuild_adj()
            removed = len(dead)
        return removed

    # ---------- вопросы ----------
    def _forward_links(self, name):
        """Исходящие связи узла (p, other, w). Один return: list."""
        name = self._norm(name)
        rows = self._adj.get(name, [])
        if not isinstance(rows, (list, tuple)):
            rows = []
        return [row for row in rows if isinstance(row, (tuple, list)) and len(row) >= 2]

    def neighbors(self, name):
        """Все прямые связи узла по индексу. Один return: list."""
        name = self._norm(name)
        rows = self._adj.get(name, [])
        if not isinstance(rows, (list, tuple)):
            rows = []
        return [row for row in rows if isinstance(row, (tuple, list)) and len(row) >= 2]

    def relation(self, a, b):
        """Прямые отношения между a и b (по индексу, без дублей). Один return: list."""
        a, b = self._norm(a), self._norm(b)
        seen = set()
        rels = []
        for row in self._adj.get(a, []):
            if not (isinstance(row, (list, tuple)) and len(row) >= 3):
                continue
            p, other, w = row
            if other == b and (p, w) not in seen:
                seen.add((p, w))
                rels.append((p, w))
        for row in self._adj.get(b, []):
            if not (isinstance(row, (list, tuple)) and len(row) >= 3):
                continue
            p, other, w = row
            if other == a and (p, w) not in seen:
                seen.add((p, w))
                rels.append((p, w))
        return rels

    def _step(self, frontier, b, visited, max_fanout=40, max_visited=4000):
        """Один шаг BFS: из текущего фронта к b, ограничен размахом и числом
        посещённых вершин (max_visited), чтобы не уйти в долгий обход на
        огромных графах. Один return: (found_path_or_None, next_frontier)."""
        try:
            max_fanout = max(1, int(max_fanout))
            max_visited = max(1, int(max_visited))
        except Exception:
            max_fanout, max_visited = 40, 4000
        nxt = []
        found = None
        if frontier:
            frontier = frontier[:max_fanout]  # не раздувать фронт без конца
        for entry in frontier:
            if not (isinstance(entry, (tuple, list)) and len(entry) >= 2):
                continue
            cur, trail = entry[0], entry[1]
            for nbr in self.neighbors(cur):
                if not (isinstance(nbr, (tuple, list)) and len(nbr) >= 3):
                    continue
                p, other, w = nbr
                if other == b:
                    found = trail + [(cur, p, b, w)]
                    break
                if other not in visited and len(visited) < max_visited:
                    visited.add(other)
                    nxt.append((other, trail + [(cur, p, other, w)]))
            if found is not None or len(visited) >= max_visited:
                break
        next_frontier = nxt
        if found is not None:
            next_frontier = []
        return (found, next_frontier)

    def path(self, a, b, max_depth=3, max_fanout=40, max_visited=4000):
        """Цепочка связей от a к b (если есть) — «рассуждение через граф».
        Ограничено числом посещённых вершин (защита от долгих обходов).
        Один return: list-путь или None."""
        a, b = self._norm(a), self._norm(b)
        result = None
        try:
            max_depth = max(1, min(20, int(max_depth)))
            max_fanout = max(1, int(max_fanout))
            max_visited = max(1, int(max_visited))
        except Exception:
            max_depth = 3
        if a in self.nodes and b in self.nodes:
            frontier = [(a, [(a, None, None, 1.0)])]
            visited = {a}
            for _ in range(max_depth):
                if result is not None or not frontier:
                    break
                result, frontier = self._step(frontier, b, visited, max_fanout, max_visited)
        return result

    def explain(self, name, depth=1):
        """Связное объяснение понятия: сами факты + соседи."""
        name = self._norm(name)
        n = self.nodes.get(name)
        text = None
        try:
            depth = max(1, min(6, int(depth)))
        except Exception:
            depth = 1
        if n:
            lines = [f"«{name}» — {n.tag}"]
            if n.facts:
                lines.append("Факты: " + "; ".join(n.facts[:5]))
            # соседи по силе связи (вес) — сначала самые «проводимые»
            safe_nbrs = []
            for r in self.neighbors(name):
                if not (isinstance(r, (tuple, list)) and len(r) >= 3):
                    continue
                try:
                    fw = float(r[2])
                except (TypeError, ValueError):
                    continue
                if fw != fw:
                    continue
                safe_nbrs.append(r)
            try:
                ranked = sorted(safe_nbrs, key=lambda r: float(r[2]))
                ranked.reverse()
            except Exception:
                ranked = safe_nbrs
            for p, other, w in ranked[:6]:
                if not _is_noisy_predicate(p) and _is_meaningful_other(other, name):
                    lines.append(f"{p} → «{other}» (вес {float(w):.2f})")
            has_details = bool(n.facts) or len(lines) > 1
            text = "\n".join(lines) if has_details else None
        return text

    def from_triples(self, triples):
        """Наполнить из списка (субъект, предикат, объект)."""
        for s, p, o in triples:
            self.add_edge(s, p, o)
        return len(triples)

    def save(self, path):
        """Сохраняет граф на диск (pickle). Один return: bool."""
        ok = False
        try:
            import pickle, os
            # Не затираем большой граф пустым: тесты и скрипты из reports/ сохраняют
            # свежесозданный граф из пары узлов и обнуляли models/knowledge_graph.pkl
            too_small = (len(self.nodes) < 100 and os.path.exists(str(path))
                         and os.path.getsize(str(path)) > 1_000_000)
            if not too_small:
                tmp = str(path) + ".tmp"
                with open(tmp, "wb") as f:
                    pickle.dump({"nodes": self.nodes, "edges": self.edges}, f, protocol=4)
                os.replace(tmp, str(path))
                ok = True
        except Exception:
            ok = False
        return ok

    def load(self, path):
        """Загружает граф с диска; если файла нет или он битый — пустой граф.
        Битый pickle и структурно неверный бэкап (nodes не dict, edges=None,
        ключи не тройки строк) не оставляют граф в полуразобранном состоянии:
        данные валидируются ДО записи в self. Один return: int (рёбер)."""
        data = self._read_pickle(path)
        nodes = _load_valid_nodes(data)
        edges = _load_valid_edges(data)
        # очищаем и пишем только после успешной валидации
        self.nodes = {}
        self.edges = {}
        self._adj = {}
        self.nodes = nodes
        self.edges = edges
        self._rebuild_adj()
        return len(self.edges)

    @staticmethod
    def _read_pickle(path):
        """Читает pickle-дамп; любая ошибка (нет файла, битый байткод,
        неподдерживаемый класс) → None. Один return: dict|None."""
        data = None
        try:
            import pickle
            with open(str(path), "rb") as f:
                loaded = pickle.load(f)
            data = loaded if isinstance(loaded, dict) else None
        except Exception:
            data = None
        return data

    def _rebuild_adj(self):
        """Пересобирает индекс соседей из рёбер. Один return: None."""
        self._adj = {n: [] for n in self.nodes if isinstance(n, str)}
        for key, w in self.edges.items():
            if not (isinstance(key, (tuple, list)) and len(key) == 3):
                continue
            s, p, d = key
            if not (isinstance(s, str) and isinstance(d, str) and isinstance(p, str)):
                continue
            self._adj.setdefault(s, []).append((p, d, w))
            self._adj.setdefault(d, []).append((p, s, w))
        # граф изменился — сбрасываем кэш дорогих вычислений
        self._cache = {}
        return None

    # ---------- обогащение ответа связями ----------
    def enrich(self, name, max_hop=2):
        """Находит родственные понятия и их факты для обогащения ответа.
        Возвращает список строк «related —связь→ other: факты». Один return: list."""
        name = self._norm(name)
        out = []
        try:
            max_hop = max(1, min(5, int(max_hop)))
        except Exception:
            max_hop = 2
        if name in self.nodes:
            # соберём соседей до max_hop только по самым сильным связям
            seen_nodes = {name}
            candidates = {}  # Понятие -> (предикат, вес) от исходного узла
            frontier = [name]
            for _ in range(max_hop):
                nxt = []
                for cur in frontier:
                    rows = self._adj.get(cur, [])
                    if not isinstance(rows, (list, tuple)):
                        rows = []
                    for p, other, w in rows:
                        is_link = (isinstance(other, str) and isinstance(w, (int, float))
                                   and not _is_noisy_predicate(p))
                        if is_link and other not in seen_nodes and other not in candidates:
                            seen_nodes.add(other)
                            candidates[other] = (p, w)
                            nxt.append(other)
                frontier = nxt
            # ранжируем по весу, отдаём самое связанное (без корпусных фраз-шума)
            junk_neighbors = {"откуда", "нашел", "нашла", "найти", "хочешь", "давай",
                              "спросить", "скажи", "посмотрю", "сделаю", "можно", "тебя"}
            filtered = {}
            for o, (p, w) in candidates.items():
                if not isinstance(o, str) or not o.strip() or " " in o.strip():
                    continue
                try:
                    w = float(w)
                except Exception:
                    continue
                oclean = o.split()[0]
                if len(o) <= 24 and oclean not in junk_neighbors:
                    filtered[o] = (p, w)
            ordered = sorted(filtered.items(), key=lambda kv: -kv[1][1])[:10]
            for other, (p, w) in ordered:
                node = self.nodes.get(other)
                if node and node.facts:
                    joined = "; ".join(node.facts[:3])
                    out.append(f"{name} {p} {other}: {joined}")
                elif other:
                    out.append(f"{name} {p} {other}")
        return out

    def dedupe_nodes(self, top_groups=100):
        """Сжатие: сливает узлы-дубли (словоформы одного понятия: «граф/графа/
        графе») в один канонический узел, перенаправляя на него рёбра.
        Один return: int — число удалённых узлов-дублей."""
        import re as _re_d
        removed = 0

        def stem(w):
            w = w.lower().strip()
            for suf in ("ться", "ность", "ного", "ной", "ное", "нии", "тый",
                        "ый", "ая", "ой", "ее", "ие", "их", "ам", "ами", "ой",
                        "е", "а", "и", "ы", "у", "ю", "о"):
                if len(w) > len(suf) + 3 and w.endswith(suf):
                    return w[:-len(suf)]
            return w

        from collections import defaultdict
        groups = defaultdict(list)
        for n in self.nodes:
            if " " not in n and len(n) > 3:
                groups[stem(n)].append(n)

        merged = 0
        for key, variants in groups.items():
            if merged >= top_groups:
                break
            if len(variants) < 2:
                continue
            canon = min(variants, key=len)
            dups = [v for v in variants if v != canon]
            for d in dups:
                # перенаправляем рёбра с узла-дубля на канонический
                for key, w in list(self.edges.items()):
                    if not (isinstance(key, (tuple, list)) and len(key) == 3):
                        continue
                    s, p, t = key
                    if s == d:
                        self.edges[(canon, p, t)] = w if (canon, p, t) not in self.edges else max(w, self.edges[(canon, p, t)])
                        del self.edges[key]
                    elif t == d:
                        self.edges[(s, p, canon)] = w if (s, p, canon) not in self.edges else max(w, self.edges[(s, p, canon)])
                        del self.edges[key]
                if d in self.nodes:
                    del self.nodes[d]
                if d in self._adj:
                    del self._adj[d]
                removed += 1
                merged += 1
        if removed:
            self._rebuild_adj()
        return removed

    def consolidate(self, min_weight=0.15, max_phrase_words=4):
        """Автоочистка и консолидация: удаляет слабые рёбра ниже порога и
        узлы-фразы длиннее порога. Рост плотности за счёт смысла, а не шума.
        Один return: int — число удалённых элементов (рёбра+узлы)."""
        removed = 0
        try:
            min_weight = float(min_weight)
        except Exception:
            min_weight = 0.15
        if min_weight != min_weight or min_weight < 0:
            min_weight = 0.15
        try:
            max_phrase_words = int(max_phrase_words)
        except Exception:
            max_phrase_words = 4
        if max_phrase_words < 1:
            max_phrase_words = 4
        # рёбра ниже порога (шум от частых пар) — убираем
        weak = [k for k, w in self.edges.items() if w < min_weight]
        for k in weak:
            del self.edges[k]
        removed += len(weak)
        # узлы-фразы длиннее порога (корпусный мусор)
        dead = set()
        for n in self.nodes:
            if " " in n and len(n.split()) > max_phrase_words:
                dead.add(n)
        for d in dead:
            del self.nodes[d]
            if d in self._adj:
                del self._adj[d]
        if dead:
            self.edges = {
                k: w for k, w in self.edges.items()
                if not (isinstance(k, (tuple, list)) and len(k) >= 3
                        and (k[0] in dead or k[2] in dead))
            }
            self._rebuild_adj()
        removed += len(dead)
        return removed

    # ---------- умные запросы связей ----------
    def bridge_components(self, max_edges=2000, weight=0.25, sample_conn=None):
        """Семантический мост: связывает изолированные узлы (без рёбер) со
        связными через общее значащее слово. Сращивает компоненты графа в одну
        сеть. Один return: int — число добавленных рёбер."""
        import re as _re_b
        connected = set()
        for key in self.edges:
            if isinstance(key, (tuple, list)) and len(key) >= 3:
                connected.add(key[0])
                connected.add(key[2])
        isolated = [n for n in self.nodes if n not in connected]
        if sample_conn and len(connected) > sample_conn:
            import random as _rnd
            connected = set(_rnd.sample(list(connected), sample_conn))
        stop = {"это", "что", "как", "для", "на", "в", "по", "с", "из", "и", "или"}
        added = 0
        # для быстрого поиска: слово -> связные узлы, содержащие его (по одному на слово)
        word_index = {}
        for c in connected:
            if not isinstance(c, str):
                continue
            for w in set(_re_b.findall(r"[а-яёa-z]{4,}", c.lower())):
                if w not in stop and w not in word_index:
                    word_index[w] = c
        for node in isolated:
            if added >= max_edges:
                break
            if not isinstance(node, str):
                continue
            words = set(_re_b.findall(r"[а-яёa-z]{4,}", node.lower())) - stop
            target = None
            for w in words:
                cand = word_index.get(w)
                if cand and cand != node:
                    target = cand
                    break
            if target:
                try:
                    self.add_edge(node, "связано_с", target, weight=weight)
                    added += 1
                except Exception:
                    pass
        return added

    def normalize_nodes(self, max_phrase_words=4, weight=0.4):
        """Нормализация узлов: из узла-фразы извлекает чистое ядро-понятие
        (первые 1–2 значащих слова, без стоп-слов) и связывает фразу с понятием
        ребром «про_понятие». Мусорные связки («таким образом») пропускаются.
        Один return: int — число добавленных рёбер/понятий."""
        import re as _re_n
        stop = {"это", "что", "как", "для", "на", "в", "по", "с", "из", "и", "или",
                "таким", "образом", "всего", "даже", "уже", "если", "то", "не", "при"}
        added = 0
        for node in list(self.nodes):
            if not isinstance(node, str) or " " not in node \
                    or len(node.split()) > max_phrase_words:
                continue
            tokens = [w for w in _re_n.findall(r"[а-яёa-z]{4,}", node.lower()) if w not in stop]
            if not tokens:
                continue
            core = " ".join(tokens[:2]) if len(tokens) >= 2 else tokens[0]
            if core == node.lower():
                continue
            try:
                self.add_edge(node, "про_понятие", core, weight=weight)
                added += 1
            except Exception:
                pass
        return added

    def what_links(self, name, max_hop=1):
        """Все прямые и ближайшие связи понятия (уже есть neighbors, но с фактами).
        Один return: list строк."""
        name = self._norm(name)
        lines = []
        if not name:
            return lines
        if name in self.nodes:
            node = self.nodes[name]
            if node.facts:
                lines.append(f"«{name}»: " + "; ".join(node.facts[:5]))
            safe = [r for r in self.neighbors(name)
                    if isinstance(r, (tuple, list)) and len(r) >= 3]
            for p, other, w in sorted(safe, key=lambda r: -r[2])[:8]:
                # личное имя/связь с самим собой → шум («смех про_понятие смех -»)
                if not _is_noisy_predicate(p) and _is_meaningful_other(other, name):
                    lines.append(f"{name} {p} {other} (вес {w:.2f})")
        return lines

    def similarity(self, a, b):
        """Насколько понятия связаны: число общих соседей / общий путь,
        с мягким бонусом за прямое ребро. Пустые узлы → 0. Один return: float 0..1."""
        a, b = self._norm(a), self._norm(b)
        if not isinstance(a, str) or not isinstance(b, str) or not a or not b:
            return 0.0
        result = 0.0
        if a in self.nodes and b in self.nodes:
            na = {row[1] for row in self._adj.get(a, [])
                  if isinstance(row, (tuple, list)) and len(row) >= 2}
            nb = {row[1] for row in self._adj.get(b, [])
                  if isinstance(row, (tuple, list)) and len(row) >= 2}
            inter = na & nb
            union = na | nb
            if not union:
                # нет соседей ни у одного — проверяем прямую связь
                result = 1.0 if self.relation(a, b) else 0.0
            else:
                # Jaccard на окрестностях + мягкий бонус за прямое соединение
                direct = 1.0 if self.relation(a, b) else 0.0
                result = 0.85 * (len(inter) / len(union)) + 0.15 * direct
        return result

    def centrality(self, top_n=10, exclude_junk=True):
        """Центральность понятий: степень узла (число рёбер) как мера важности.
        Возвращает топ-список (понятие, степень) и среднюю степень.
        Один return: dict."""
        try:
            top_n = int(top_n)
        except Exception:
            top_n = 10
        if top_n < 1:
            top_n = 10
        degree = {}
        for key in self.edges:
            if isinstance(key, (tuple, list)) and len(key) >= 3:
                s, d = key[0], key[2]
                if isinstance(s, str):
                    degree[s] = degree.get(s, 0) + 1
                if isinstance(d, str):
                    degree[d] = degree.get(d, 0) + 1
        junk = {"-", "понятно", "означает", "можно", "это", "что", "как", "там",
                "надеюсь", "давай", "скажи", "слов", "простым", "о", "если",
                "такой", "такие", "однако", "поэтому", "вот", "тут", "здесь",
                "своем", "свое", "своей", "делает", "который", "которая",
                "чтобы", "также", "тоже", "только", "уже", "даже",
                "говорить", "смысл", "дальше", "простыми", "словами", "решишь",
                "начнем", "начать", "хочется", "нужно", "можно", "далей",
                "будет", "есть", "быть", "стать", "сделать",
                "коротко", "пример", "работает", "переспроси", "сказала",
                "уточню", "надеюсь", "спроси", "отвечу", "понимаешь",
                "функция", "функцию", "сути", "строк", "этого", "стоит",
                "расскажи", "напиши", "каждый", "каждая", "очень", "именно",
                "какая", "обычно", "просто", "значит", "какие", "друг",
                "может", "имеет", "вопрос", "ответ", "ясно", "ладно",
                "потом", "потому", "поэтому", "насколько", "скахем", "вроде",
                "всё", "все", "весь", "свой", "своя", "сам", "сама",
                "кроме", "между", "через", "внутри", "снаружи", "после", "перед"}
        items = []
        for node, deg in degree.items():
            core = node.split()[0] if " " in node else node
            if exclude_junk and core in junk:
                continue
            items.append((node, deg))
        items.sort(key=lambda kv: -kv[1])
        mean_degree = (sum(deg for _, deg in items) / len(items)) if items else 0.0
        return {"top": items[:top_n], "mean_degree": round(mean_degree, 2)}

    def connectivity(self, top_n=5):
        """Метрики связности графа: число компонент, топ узлов по рёбрам,
        число изолированных узлов, размер крупнейшей компоненты.
        Результат кэшируется (дорогой расчёт), инвалидация при add/_rebuild.
        Один return: dict."""
        try:
            top_n = int(top_n)
        except Exception:
            top_n = 5
        if top_n < 1:
            top_n = 5
        cache_key = ("conn", top_n, len(self.edges))
        hit = self._cache.get(cache_key)
        out = None
        if hit is not None:
            out = dict(hit)
            out["top_degree"] = list(hit["top_degree"])
            return out
        neigh = {}
        for key in self.edges:
            if not isinstance(key, (tuple, list)) or len(key) < 3:
                continue
            s, p, d = key[0], key[1], key[2]
            neigh.setdefault(s, set()).add(d)
            neigh.setdefault(d, set()).add(s)
        visited = set()
        components = 0
        biggest = 0
        for node in self.nodes:
            if node in visited:
                continue
            stack = [node]
            visited.add(node)
            size = 0
            while stack:
                cur = stack.pop()
                size += 1
                for nxt in neigh.get(cur, ()):
                    if nxt not in visited:
                        visited.add(nxt)
                        stack.append(nxt)
            components += 1
            if size > biggest:
                biggest = size
        degree = {}
        for (s, p, d) in self.edges:
            degree[s] = degree.get(s, 0) + 1
            degree[d] = degree.get(d, 0) + 1
        top = sorted(degree.items(), key=lambda kv: -kv[1])[:top_n]
        isolated = [n for n in self.nodes if n not in neigh]
        conn = {"components": components, "biggest_component": biggest,
                "isolated": len(isolated), "top_degree": top}
        try:
            # кэшируем только счётчики, top_degree копируем (список изменяемый)
            self._cache[cache_key] = {"components": components,
                                      "biggest_component": biggest,
                                      "isolated": len(isolated),
                                      "top_degree": list(top)}
        except Exception:
            pass
        return conn

    def closest_concepts(self, name, top_n=5, min_sim=0.02, limit_nodes=8000):
        """Семантически ближайшие понятия к name: ранжируются по доле общих
        соседей (Jaccard на окрестностях), а НЕ по сырым весам рёбер.
        Ограничивает перебор узлов (limit_nodes) для скорости; результат кэшируется.
        Мусорные стоп-узлы отбрасываются. Один return: list."""
        try:
            limit_nodes = max(1, min(100000, int(limit_nodes)))
        except Exception:
            limit_nodes = 8000
        try:
            top_n = max(1, int(top_n))
        except Exception:
            top_n = 5
        try:
            min_sim = float(min_sim)
        except Exception:
            min_sim = 0.02
        if min_sim != min_sim or min_sim < 0 or min_sim >= 1:
            min_sim = 0.02
        a = self._norm(name)
        out = []
        cache_key = ("close", a, top_n, min_sim, len(self.edges))
        hit = self._cache.get(cache_key)
        if hit is not None:
            return list(hit)
        if a in self.nodes:
            na = {row[1] for row in self._adj.get(a, [])
                  if isinstance(row, (tuple, list)) and len(row) >= 2}
            junk = {"займет", "работать", "относительно", "хоть", "петабайты",
                    "нашел", "нашла", "сделать", "скажи", "можно", "давай", "это",
                    "что", "как", "чтобы", "также", "который", "там", "туда"}
            scored = []
            scanned = 0
            for n in self.nodes:
                if scanned >= limit_nodes:
                    break
                ncore = n.split()[0] if " " in n else n
                if (n == a or ncore in junk or len(n) > 18
                        or (" " in n and len(n.split()) > 2)):
                    continue
                scanned += 1
                nb = {row[1] for row in self._adj.get(n, [])}
                union = na | nb
                sim = (len(na & nb) / len(union)) if union else 0.0
                if sim >= min_sim and sim < 1.0:
                    scored.append((sim, n))
            scored.sort(key=lambda kv: -kv[0])
            out = [(n, round(s, 3)) for s, n in scored[:top_n]]
            try:
                self._cache[cache_key] = list(out)
            except Exception:
                pass
        return out

    # ---------- обучение из отклика ----------
    def edge_weight(self, a, b):
        """Текущий активный вес связи (проводимость) между a и b. Один return: float.
        Идёт по индексу соседей; берём максимальную связь между узлами."""
        if not isinstance(a, str) or not isinstance(b, str) or not a or not b:
            return 0.0
        a, b = self._norm(a), self._norm(b)
        best = 0.0
        for p, other, w in self._adj.get(a, []):
            if isinstance(other, str) and other == b:
                try:
                    w = float(w)
                except (TypeError, ValueError):
                    continue
                if w != w or w > best:
                    if w == w:
                        best = w
        return best

    def reward(self, a, b, amount=0.3):
        """Положительный отклик: усилить связь между a и b (Хебб).
        amount<=0 игнорируется. Один return: int — сколько связей усилено/создано.

        Хебб «fire together, wire together»: если прямой связи между a и b ещё
        нет, награда СОЗДАЁТ её, а не проходит молча — иначе совместная
        активация двух понятий не фиксировалась бы в графе вовсе."""
        try:
            amount = float(amount)
        except Exception:
            amount = 0.3
        if amount != amount or amount <= 0:
            return 0
        if not self.edge_weight(a, b):
            a_n, b_n = self._norm(a), self._norm(b)
            if a_n and b_n and a_n != b_n and a_n in self.nodes and b_n in self.nodes:
                self.add_edge(a_n, "связано_с", b_n, weight=amount)
                return 1
        return self.hebbian_learn(a, b, amount)

    def reward_sign(self, a, b, feedback_sign=1.0, amount=0.05):
        """Хебб-обновление связи по знаку отклика через reward/punish.
        Малый знак (≈0) или amount<=0 — нейтрально. Один return: int."""
        try:
            feedback_sign = float(feedback_sign)
            amount = float(amount)
        except Exception:
            return 0
        if feedback_sign != feedback_sign or amount != amount:
            return 0
        if abs(feedback_sign) < 1e-9 or amount <= 0:
            return 0
        changed = 0
        if feedback_sign >= 0:
            # идём через reward, а не hebbian_learn напрямую: награда должна не
            # только усиливать существующую связь, но и СОЗДАВАТЬ её, если пары
            # ещё нет (Хебб «fire together, wire together»). Так live-путь
            # /v1/feedback перестаёт молча пропускать награды без прямого ребра.
            changed = self.reward(a, b, amount)
        else:
            changed = self.punish(a, b, amount)
        return changed

    def punish(self, a, b, amount=0.3, floor=0.15):
        """Отрицательный отклик: ослабить связь (анти-Хебб).
        amount <= 0 игнорируется. Один return: int."""
        try:
            amount = float(amount)
            floor = float(floor)
        except Exception:
            return 0
        if amount != amount or floor != floor or amount <= 0 or floor < 0:
            return 0
        a, b = self._norm(a), self._norm(b)
        punished = 0
        for key, w in list(self.edges.items()):
            if not isinstance(key, (tuple, list)) or len(key) < 3:
                continue
            try:
                w = float(w)
            except (TypeError, ValueError):
                continue
            if w != w:
                continue
            s, p, d = key[0], key[1], key[2]
            if (s == a and d == b) or (s == b and d == a):
                nw = max(floor, w - amount)
                self.edges[(s, p, d)] = nw
                self._set_adj_weight(s, p, d, nw)
                self._set_adj_weight(d, p, s, nw)
                punished += 1
        return punished

    # ---------- состояние ----------
    def summary(self):
        note = "" if self.edges else " (граф пуст)"
        preds = len({k[1] for k in self.edges
                     if isinstance(k, (tuple, list)) and len(k) >= 2
                     and isinstance(k[1], str)}) if self.edges else 0
        return f"граф: {len(self.nodes)} узлов, {len(self.edges)} связей, {preds} предикатов{note}"

    def topic_clusters(self, max_clusters=6, max_nodes=60):
        """Выделяет кластеры тем в графе (простая агломеративная кластеризация):
        стартуем с центральных узлов и «притягиваем» их соседей, группируя по
        общности связей. Возвращает список (тема-центр, [узлы]). Плюс мосты —
        узлы, которые соединяют несколько кластеров между собой.

        Один return: dict {'clusters': [...], 'bridges': [...], 'edges': ...}."""
        try:
            max_clusters = max(1, min(50, int(max_clusters)))
            max_nodes = max(1, min(1000, int(max_nodes)))
        except Exception:
            max_clusters, max_nodes = 6, 60
        cache_key = ("clusters", len(self.edges))
        hit = self._cache.get(cache_key)
        if hit is not None:
            return dict(hit)
        # топ-узлы по степени как потенциальные центры тем (без мусорных хабов)
        junk = {"означает", "понятно", "надеюсь", "такой", "пример", "связано",
                "можно", "это", "что", "как", "ещё", "тоже", "вроде", "типа",
                "короче", "собственно", "наверное", "вероятно", "обычно",
                "конечно", "именно", "причём", "вот",
                "кроме того", "может быть", "во-первых", "во вторых", "во" "-первых",
                "делать", "делает", "надо", "нужно", "можно ли", "если",
                "смысл", "простыми", "словами", "просто", "работает", "функция",
                "вывод", "затем", "далее", "рассмотрим", "скажем", "допустим"}
        degree = {}
        for key in self.edges:
            if not (isinstance(key, (tuple, list)) and len(key) >= 3):
                continue
            s, p, d = key[0], key[1], key[2]
            if not (isinstance(s, str) and isinstance(d, str)):
                continue
            degree[s] = degree.get(s, 0) + 1
            degree[d] = degree.get(d, 0) + 1
        # структурный фильтр: исключаем узлы, чьи связи почти все через мусорный
        # предикат «связано_с» — это корпусные хабы-связки, а не «темы знаний»
        good_pred_share = {}
        edge_totals = {}
        noisy_preds = {"связано_с", "связано"}
        for key in self.edges:
            if not (isinstance(key, (tuple, list)) and len(key) >= 3):
                continue
            s, p, d = key[0], key[1], key[2]
            edge_totals[s] = edge_totals.get(s, 0) + 1
            edge_totals[d] = edge_totals.get(d, 0) + 1
            if p not in noisy_preds:
                good_pred_share[s] = good_pred_share.get(s, 0) + 1
                good_pred_share[d] = good_pred_share.get(d, 0) + 1
        capacity = min(len(degree), max_nodes)
        ranked = []
        for n, dd in degree.items():
            if n in junk or len(n) <= 3:
                continue
            total = edge_totals.get(n, dd)
            good = good_pred_share.get(n, 0)
            # узел должен иметь хоть часть осмысленных предикатов (иначе мусор-хаб)
            if total > 0 and good / total < 0.2:
                continue
            ranked.append((dd, n))
        ranked.sort(key=lambda x: -x[0] if isinstance(x[0], (int, float)) else 0)
        centers = [n for _d, n in ranked[:capacity]]
        used = set()
        clusters = []
        for center in centers:
            if center in used:
                continue
            member = {center}
            used.add(center)
            # соседи центра + их соседи (2 хопа) — «тема»
            for p, other, w in self.neighbors(center):
                if other not in used and len(member) < 8:
                    member.add(other)
                    used.add(other)
                if len(member) >= 8:
                    break
            clusters.append((center, list(member)))
            if len(clusters) >= max_clusters:
                break
        # мосты: узлы, чьи соседи принадлежат разным кластерам
        bridge_set = {}
        for name in used:
            member_of = [cl for cl, mem in clusters if name in mem]
            if len(member_of) > 1:
                bridge_set[name] = len(member_of)
        bridges = sorted(bridge_set.items(), key=lambda x: -x[1])[:10]
        result = {"clusters": [(c, m) for c, m in clusters],
                  "bridges": [{"node": n, "topics": k} for n, k in bridges],
                  "edges": len(self.edges)}
        try:
            self._cache[cache_key] = result
        except Exception:
            pass
        return result


# Общий синглтон графа для всего процесса
kg = KnowledgeGraph()


def _load_valid_nodes(data):
    """Узлы из pickle-дампа: только dict вида {имя: Node}; всё прочее → {}.
    Раньше ["a","b"] из битого бэкапа уезжал в self.nodes и граф «оживал»
    со списком вместо словаря. Один return: dict."""
    raw = data.get("nodes") if isinstance(data, dict) else None
    if not isinstance(raw, dict):
        return {}
    nodes = {}
    for name, node in list(raw.items()):
        if isinstance(name, str) and name and isinstance(node, Node):
            nodes[name] = node
    return nodes


def _load_valid_edges(data):
    """Рёбра из pickle-дампа: только {(src, pred, dst): число}; всё прочее
    отбрасывается (None вместо edges ронял summary() трейсбеком).
    Один return: dict."""
    raw = data.get("edges") if isinstance(data, dict) else None
    if not isinstance(raw, dict):
        return {}
    edges = {}
    for key, weight in list(raw.items()):
        is_key = (isinstance(key, (tuple, list)) and len(key) == 3
                  and all(isinstance(part, str) and part for part in key))
        is_weight = isinstance(weight, (int, float)) and not isinstance(weight, bool)
        if is_key and is_weight:
            edges[tuple(key)] = weight
    return edges



def build_function_links():
    """Связывает функции базы знаний (module_knowledge) с графом: для каждой
    функции создаёт узел-пункт знания и рёбра «использует_понятие» к словам из
    её описания и темы. Делает функции частью графа связей.
    Один return: int (число добавленных/подкреплённых рёбер)."""
    added = 0
    try:
        from algos.module_knowledge import fk
        stop = {"и", "или", "для", "на", "в", "по", "с", "из", "это", "что",
                "как", "сумм", "числ", "значен", "котор", "всех", "их", "один"}
        for name, info in fk._by_name.items():
            if name.startswith("_"):
                continue
            fn_node = f"функция {name}"
            kg.add_node(fn_node, tag="функция")
            text = f"{info.get('topic','')} {info.get('what','')} {info.get('ex','')}"
            words = _re.findall(r"[а-яёa-z]{3,}", text.lower())
            seen = set()
            for w in words:
                if w in stop or w in seen or len(w) < 4:
                    seen.add(w)
                    continue
                seen.add(w)
                kg.add_edge(fn_node, "использует_понятие", w, weight=0.4)
                added += 1
    except Exception:
        added = 0
    return added


def build_concept_links(paths=None, max_pairs=2000, co_min=2):
    """Достраивает рёбра «связано_с» между понятиями из QA-корпуса: слова,
    часто встречающиеся вместе в (вопрос→ответ), связываются. Делает граф
    плотнее на основе реального опыта.
    Один return: int (число добавленных рёбер)."""
    added = 0
    stop = {"это", "что", "как", "для", "на", "в", "по", "с", "из", "и", "или",
            "не", "я", "ты", "он", "она", "мы", "вы", "про", "котор", "такое",
            "его", "её", "их", "быть", "есть"}
    co_occur = {}
    try:
        import json as _json
        from pathlib import Path
        if paths is None:
            base = Path(__file__).resolve().parent.parent / "data" / "self_learned"
            paths = list(base.glob("*.jsonl"))
        count = 0
        for p in paths:
            if count >= max_pairs:
                break
            try:
                with open(p, encoding="utf-8", errors="ignore") as fh:
                    for line in fh:
                        if count >= max_pairs:
                            break
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            ex = _json.loads(line)
                        except Exception:
                            continue
                        text = str(ex.get("instruction", "")) + " " + str(ex.get("output", ""))
                        words = _re.findall(r"[а-яёa-z]{4,}", text.lower())
                        uniq = [w for w in dict.fromkeys(words) if w not in stop]
                        for a in uniq:
                            for b in uniq:
                                if a != b:
                                    pair = tuple(sorted((a, b)))
                                    co_occur[pair] = co_occur.get(pair, 0) + 1
                        count += 1
            except Exception:
                continue
        # добавляем рёбра для частых совместных пар
        for (a, b), n in co_occur.items():
            if n >= co_min:
                kg.add_edge(a, "связано_с", b, weight=min(1.0, n * 0.2))
                added += 1
    except Exception:
        added = 0
    return added


def build_concept_bridges():
    """Строит «мосты» между понятиями базы знаний: понятия (ключи с «_»)
    связываются с темами функций-«родственников» и друг с другом через
    общие слова-признаки из what/tags. Делает понятия связными в графе.
    Один return: int (число добавленных рёбер)."""
    added = 0
    try:
        from algos.module_knowledge import fk
        bridge = {"нейросеть": ["обучение", "алгоритм", "данные"],
                  "искусственный интеллект": ["обучение", "алгоритм", "нейросеть"],
                  "память": ["обучение", "данные"],
                  "обучение": ["алгоритм", "данные"],
                  "данные": ["алгоритм"],
                  "алгоритм": ["граф"],
                  "граф": ["данные"],
                  "интерфейс": ["данные"]}
        # понятия -> рёбра к смежным
        for key, info in fk._by_name.items():
            if not key.startswith("_"):
                continue
            topic = info.get("topic", "").split("\n")[0]
            name_core = topic.split()[0] if topic else key
            for other in bridge.get(name_core, []):
                kg.add_edge(name_core, "связано_с", other, weight=0.7)
                added += 1
            # связь с темой функции, если встречается в what
            what = info.get("what", "").lower()
            for fname, finfo in fk._by_name.items():
                if fname.startswith("_"):
                    continue
                ftopic = finfo.get("topic", "")
                if ftopic and any(wd in what and wd in ftopic for wd in name_core.split()):
                    kg.add_edge(name_core, "использует_функцию", fname, weight=0.6)
                    added += 1
    except Exception:
        added = 0
    return added


def predict_links(min_common=3, max_edges=2000, weight=0.3):
    """Эвристика предсказания связей: если два узла делят НЕСКОЛЬКО общих
    соседей, но прямой связи между ними нет — добавляем ребро «связано_с»
    (сигнал, что они скорее всего связаны тематически). Один return: int."""
    added = 0
    try:
        from collections import defaultdict
        pred = defaultdict(set)   # предикат -> направление (тут просто известные)
        # соседи узла по всем рёбрам, где он встречается
        neigh = defaultdict(set)
        for k in kg.edges:
            if isinstance(k, (tuple, list)) and len(k) >= 2:
                a, b = k[0], k[-1]
                neigh[a].add(b)
                neigh[b].add(a)
        nodes_sample = list(kg.nodes)
        created = 0
        for a in nodes_sample:
            if created >= max_edges:
                break
            for b in neigh.get(a, ()):
                if created >= max_edges:
                    break
                if b == a or (a, "связано_с", b) in kg.edges:
                    continue
                common = len(neigh.get(a, set()) & neigh.get(b, set()))
                if common >= min_common:
                    kg.add_edge(a, "связано_с", b, weight=weight)
                    created += 1
        added = created
    except Exception:
        added = 0
    return added


def link_orphans(max_word_len=20, max_edges=3000):
    """Связывает изолированные (без рёбер) узлы-понятия с ближайшим связным
    узлом по общему соседу или первому слову темы. Длинные корпусные фразы
    не трогает. Делает граф связнее. Один return: int (число добавленных рёбер)."""
    added = 0
    try:
        connected = set()
        for k in kg.edges:
            if isinstance(k, (tuple, list)) and len(k) >= 2:
                connected.add(k[0])
                connected.add(k[-1])
        orphans = [n for n in kg.nodes if n not in connected and len(n) <= max_word_len]
        links_created = 0
        for o in orphans:
            if links_created >= max_edges:
                break
            core = o.split()[0]
            # ищем связный узел, у которого общее первое слово или общий сосед
            best = None
            candidates = [c for c in connected if core in c or c in o]
            if candidates:
                best = candidates[0]
            else:
                share = [c for c in connected if c.split()[0] == core]
                if share:
                    best = share[0]
            if best:
                kg.add_edge(o, "связано_с", best, weight=0.2)
                links_created += 1
        added = links_created
    except Exception:
        added = 0
    return added


# ---------- быстрый интерфейс для try_* (все функции — один return) ----------
def _clean_q(query):
    """Нормализует запрос для разбора. Один return: str."""
    q = _re.sub(r"\s+", " ", (query or "").strip().lower())
    q = q.rstrip("!?.;,")
    # схлопываем тире-разделители и снимаем лишнюю пунктуацию внутри
    q = _re.sub(r"[\u2014\u2013-]{1,}", " ", q)
    q = _re.sub(r"[«»\"']+", "", q)
    q = _re.sub(r"\s{2,}", " ", q).strip()
    q = q.replace("что связывает ", "").replace("что общего у ", "").replace("как связан", "связан")
    q = q.replace("связано ли ", "").replace("есть ли связь между", "связь между")
    return q


def _want_relation(query, q):
    """Есть ли в запросе явный запрос на связь. Один return: bool."""
    return bool(kg.edges and (" связывает " in (" " + query.lower()) or " что общего у " in " " + query.lower()))


def _pair_from(q):
    """Вытаскивает пару понятий из запроса: два самых длинных узла графа,
    встречающихся в запросе. Один return: (a, b)."""
    q = _clean_q(q)
    found = [n for n in kg.nodes if n and len(n) > 2 and n in (" " + q + " ")]
    found.sort(key=len, reverse=True)
    pair = (None, None)
    if len(found) >= 2:
        pair = (found[0], found[1])
    elif len(found) == 1:
        pair = (found[0], None)
    return pair


def _answer_relation(a, b):
    """Прямая связь между a и b. Один return: str или None.
    Корпусные связки вроде «связано_с» в ответ не попадают."""
    ans = None
    if a and b:
        rels = [r for r in kg.relation(a, b) if not _is_noisy_predicate(r[0])]
        if rels:
            ans = ", ".join(f"«{a}» {p} «{b}»" for p, _w in rels) + "."
    return ans


def _chain_text(path):
    """Красивая цепочка узлов из пути. Один return: str."""
    nodes = [line[0] for line in path if line[0]]
    last = path[-1][2]
    if last:
        nodes.append(last)
    return " → ".join(dict.fromkeys(nodes))


def _answer_path(a, b):
    """Вывод через цепочку связей. Один return: str или None.
    Цепочка, собранная только из корпусных связок («связано_с»), не озвучивается."""
    path = kg.path(a, b)
    ans = None
    if path:
        preds = [step[1] for step in path if len(step) > 1]
        meaningful = [p for p in preds if p and not _is_noisy_predicate(p)]
        if meaningful:
            ans = f"Прямой связи нет, но выводится: {_chain_text(path)}."
    return ans


def _answer_explain(q):
    """Объяснение понятия из запроса. Один return: str или None.
    Тема берётся через _extract_topic: иначе первым подходящим узлом
    оказывается служебное слово вроде «такое»."""
    ans = None
    if "объясн" in q:
        topic = _extract_topic(q)
        if topic:
            from algos import nlg
            ans = nlg.compose(topic, q) or kg.explain(topic)
    return ans


def try_knowledge_graph(query):
    """Возвращает ответ строкой, если запрос про связи понятий, иначе None."""
    q = _clean_q(query)
    ans = None
    if _want_relation(query, q):
        a, b = _pair_from(q)
        ans = _answer_relation(a, b) or _answer_path(a, b)
    else:
        ans = _answer_explain(q)
        # если понятие просили объяснить — покажем цепочку его связей
        if not ans:
            ans = try_concept_path(q) or _answer_explain(q)
    return ans


def try_concept_path(query):
    """Показывает читаемую цепочку связей (путь в графе) про понятие из запроса,
    НО только если пользователь явно спросил про связи/как относится, а не про
    определение («что такое X»). Берет короткие узлы-понятия и считает
    уверенность. Один return: str|None."""
    ans = None
    q0 = (query or "").lower()
    # просьба дать определение — это не вопрос про связи; иначе само слово
    # «связь» в «что такое связь» включает link_intent и съедает определение
    if any(w in q0 for w in ("что такое", "что значит", "что означает", "объясни",
                             "определение", "определи")):
        return ans
    link_intent = any(w in q0 for w in ("связ", "связан", "относит", "цепочк",
                                        "путь", "родит", "похож", "общего",
                                        "как связано", "что общего у"))
    if not link_intent:
        return ans
    q = _clean_q(query)
    topic = _extract_topic(q)
    if topic and link_intent:
        start = topic.split()[0] if " " in topic else topic
        chain = kg._adj.get(start, [])
        if chain:
            out = [start]
            weights = []
            pred_chain = []
            for p, other, w in chain:
                clean = other if " " not in other or len(other) <= 12 else other.split()[0]
                if clean not in out:
                    pred_chain.append((clean, p))
                    out.append(clean)
                    weights.append(w)
                if len(out) >= 6:
                    break
            conf = (sum(weights) / len(weights)) if weights else 0.0
            # «нейросеть —обучается—> данные»: предикат между узлами
            parts = [start]
            for node, pred in pred_chain:
                parts.append(f"─{pred}→ {node}")
            ans = " ".join(parts) + f" (уверенность {conf:.2f})"
    return ans


# ---------- интерфейс обогащения ответа (для ядра: try_enrich) ----------
_TOPIC_JUNK = {"можно", "смысл", "надеюсь", "понятно", "означает", "просто",
               "короче", "вообще", "типа", "вроде", "конечно", "наверное",
               "такой", "такая", "такие", "пример", "связано", "связан",
               "использ", "надо", "нужно", "можно ли", "собственно"}

# слова-обёртки: «понятие граф» — это про граф, а не про понятие.
# Но «что связано с понятие?» — это про само понятие, поэтому их нельзя
# выбрасывать насовсем, только уступать другому кандидату.
_SOFT_STOP = {"понятие", "термин", "определение"}

_NODE_ORDER_CACHE = {"key": None, "order": {}}


def _node_order():
    """Позиция узла в kg.nodes — для прежнего детерминированного выбора при
    равной длине кандидатов. Кэш сбрасывается при росте/замене графа.
    Один return: dict."""
    key = (id(kg.nodes), len(kg.nodes))
    cached = _NODE_ORDER_CACHE
    if cached["key"] != key:
        cached["order"] = {n: i for i, n in enumerate(kg.nodes)}
        cached["key"] = key
    return cached["order"]


def _extract_topic(query):
    """Пытается вытащить главное понятие из запроса (узел графа, кроме служебных
    и мусорных узлов-хабов). Один return: str или None.

    Кандидаты ищутся по словам запроса (O(слов запроса) вместо обхода 63k узлов:
    на незнакомый вопрос _extract_topic звался 6 раз по ~0.12 с). При равной
    длине побеждает узел, расположенный в kg.nodes раньше, — как и раньше."""
    q = _clean_q(query)
    stop = {"такое", "это", "связанное", "что", "как", "про", "расскажи",
            "объясни", "знаешь"}
    topic = None
    q_words = set(q.split())
    nodes = kg.nodes
    candidates = [w for w in q_words
                  if w and len(w) > 3 and w not in stop
                  and w.split()[0] not in _TOPIC_JUNK
                  and w in nodes]
    if candidates:
        # «понятие граф» → берём «граф»; если других кандидатов нет — само «понятие»
        primary = [n for n in candidates if n.split()[0] not in _SOFT_STOP]
        order = _node_order()
        topic = max(primary or candidates,
                    key=lambda n: (len(n), -order.get(n, 1 << 30)))
    return topic


def _wants_links(q):
    """Явно ли запрос про связи/родственные понятия? Один return: bool."""
    return any(w in q for w in ("что связано", "связ", "родствен", "знаешь про",
                                "расскажи про", "что такое", "объясни", "связан",
                                "соедин", "ассоциац"))


_NOISY_PREDICATES = {"связано_с", "связано", "связан", "связь", "-"}

# ниже этого порога «похожесть» двух понятий не озвучивается — иначе в ответ
# попадает мусор вида «имеют общие понятия, подобие ≈ 0.02»
SIMILAR_THRESHOLD = 0.25


def _is_noisy_predicate(pred):
    """Мусорный ли предикат связи (корпусные связки вроде «связано_с»).
    Один return: bool."""
    name = (pred or "").strip().lower() if isinstance(pred, str) else ""
    return (not name) or (name in _NOISY_PREDICATES)


def _is_meaningful_other(other, node_name):
    """Осмысленный ли объект связи: не пустой, не совпадает с исходным узлом и
    без мусорного хвоста «-» («смех -»). Один return: bool."""
    text = (other or "").strip()
    if not text or text == (node_name or "").strip():
        return False
    lowered = text.lower()
    return not (lowered.endswith(" -") or lowered == "-")


def _clean_link_text(link):
    """Чистит одну связь «topic p other» от мусорных фрагментов.
    Возвращает None, если связь бессмысленна. Один return: str|None."""
    text = (link or "").strip(" |")
    out = None
    if len(text) >= 6:
        # мусорные объекты/хвосты: личные обращения, «насколько обида», «такое это смотри»
        lowered = text.lower()
        bad_markers = ("я хотел", "насколько", "обида", "такое это", "это такое",
                       "смотри намека", "хочешь поиграть", "могу дать тебе")
        if not any(m in lowered for m in bad_markers):
            out = text
    return out


def _we_contains_underscore(q):
    """Есть ли в запросе имя функции с подчёркиванием (bubble_sort, dijkstra)?
    Такие вопросы обрабатывает func_kb, а не граф связей. Один return: bool."""
    return bool(_re.search(r"[a-z]_\w+", (q or "").lower()))


def _we_is_algo_ask(q):
    """Вопрос похож на запрос алгоритма/функции (а не понятия-связи): содержит
    «алгоритм/сортировк/функция» + «расскажи/что делает/как работает/что такое».
    Такие уходят в func_kb, а не в граф связей. Один return: bool."""
    domain = ("сортировк", "алгоритм", "функци", "метод", "стек")
    ask = ("расскажи", "что делает", "как работает", "что такое", "объясни", "что значит")
    hit = False
    for d in domain:
        if d in q:
            for a in ask:
                if a in q:
                    hit = True
                    break
            if hit:
                break
    return hit


def try_full_explanation(query):
    """Связное объяснение понятия: определение (из базы словаря/понятий) +
    ключевые связи (из графа) + цепочка пути. Формирует единый абзац.
    Один return: str|None."""
    ans = None
    q0 = (query or "").lower()
    want_define = any(w in q0 for w in ("что такое", "что значит", "что за",
                                        "объясни", "расскажи про", "поясни"))
    if not want_define:
        return ans
    topic = _extract_topic(query)
    stop_topic = {"объясни", "что", "такое", "расскажи", "значит"}
    if not topic or (topic.split()[0] in stop_topic):
        # надёжный fallback: последнее значащее слово запроса (имя понятия)
        import re as _re_x
        words = [w for w in _re_x.findall(r"[а-яёa-z]{4,}", q0.lower())
                 if w not in ("что", "такое", "объясни", "расскажи", "про",
                              "значит", "поясни", "это", "какое")]
        if words:
            topic = words[-1]
    if not topic:
        return ans
    start = topic.split()[0] if " " in topic else topic
    parts = []
    # 1) определение из базы понятий/функций
    definition = None
    try:
        from algos.module_knowledge import try_definition, try_function_knowledge
        definition = try_definition("что такое " + start) or try_function_knowledge("что такое " + start)
        if definition:
            parts.append(definition.strip())
    except Exception:
        definition = None
    # точное определение уже отвечает на «что такое X»; дописывать к нему
    # слабые рёбра графа («X связан с Y, а это влияет на Z») — только шум
    if definition:
        spoken = str(definition).strip()
        return spoken[0].upper() + spoken[1:] if spoken else ans
    # 2) ключевые связи из графа: ДЕКЛАРАТИВНАЯ речь, а не сырые цепочки.
    # Каждая связь превращается в осмысленную фразу: «X — это то, что p к Y,
    # потому что (через Y) связано с Z» — как люди объясняют через ассоциации.
    if start in kg.nodes:
        try:
            ranked = sorted(kg._adj.get(start, []), key=lambda r: -r[2])
            links = []
            pairs = []
            # предикаты, которые звучат как определение («есть», «является»)
            definitional = {"есть", "является", "представляет", "это", "это такое"}
            # только сильные связи годятся для объяснения: слабые рёбра (< 1.0) —
            # это шум корпусных совпадений («кота связано с смотри») и дают
            # бессвязные фразы вместо ответа.
            for p, other, w in [r for r in ranked
                                if (r[2] is None or r[2] >= 1.0)
                                and not _is_noisy_predicate(r[0])
                                and _is_meaningful_other(r[1], start)][:4]:
                otherc = other.split()[0] if " " in other else other
                if not otherc or otherc == start:
                    continue
                pred_full = p if p else "связан с"
                pred = pred_full.split()[0] if p else "связан с"
                if pred in definitional:
                    links.append(f"{start} — это {otherc}")
                elif pred in ("влияет", "укрепляет", "порождает", "формирует", "усиливает"):
                    links.append(f"{start} {pred_full} {otherc}")
                else:
                    # предикат из корпуса не согласуется по-русски («решает задач»),
                    # поэтому показываем связь списком, а не выдуманной фразой
                    pairs.append(f"{otherc} — {pred_full}")
            if links:
                # склеиваем фразами, не «|» и не через точку-запятую: как речь
                spoken = "; ".join(dict.fromkeys(links[:4]))
                parts.append(spoken[0].upper() + spoken[1:] + ".")
            if pairs:
                parts.append("Связи: " + "; ".join(dict.fromkeys(pairs[:4])) + ".")
        except Exception:
            pass
    if parts:
        ans = " ".join(parts)
    return ans


def try_enrich(query):
    """Возвращает СВЯЗНЫЙ ответ родственными понятиями, либо None.
    Фильтрует мусорные связи и формулирует предложение вместо сырого «a|b|c».
    Отвечает только на явный запрос о связях. Один return: str или None."""
    ans = None
    q = (query or "").lower()
    # имя функции с подчёркиванием или явный вопрос об алгоритме обрабатывает func_kb
    if not (_we_contains_underscore(q) or _we_is_algo_ask(q)) and _wants_links(q):
        topic = _extract_topic(query)
        if topic:
            links = kg.enrich(topic, max_hop=2)
            good = [_clean_link_text(l.replace(topic + " ", "", 1)) for l in links]
            good = [g for g in good if g]
            if good:
                # формулируем связно, без служебной фразы «вот что я нахожу в связях»
                body = "; ".join(dict.fromkeys(good[:5]))
                ans = f"«{topic}» — {body}."
    return ans


def try_what_links(query):
    """Отвечает про связи понятия («что связано с X?»). Один return: str или None."""
    ans = None
    q = (query or "").lower()
    # имя функции с подчёркиванием или алгоритм-вопрос — обрабатывает func_kb
    if not (_re.search(r"[a-z]_\w+", q) or _we_is_algo_ask(q)) and _wants_links(q):
        q = _clean_q(query)
        name = _extract_topic(q)
        if name:
            lines = kg.what_links(name)
            if lines:
                ans = "\n".join(lines[:6])
    return ans


def try_similar(query):
    """Ищет в запросе два понятия и отвечает про их подобие.
    Один return: str или None. Слабые совпадения не озвучиваются."""
    ans = None
    q_raw = (query or "").lower()
    is_compare = any(w in q_raw for w in ("общего", "похож", "подоб", "сходств",
                                          "чем отлича", "в чём разниц"))
    if is_compare:
        a, b = _pair_from(_clean_q(query))
        if a and b:
            sim = kg.similarity(a, b)
            direct = [r for r in kg.relation(a, b) if not _is_noisy_predicate(r[0])]
            if direct:
                preds = ", ".join(f"{p}" for p, _ in direct[:3])
                ans = f"«{a}» и «{b}» напрямую связаны: {preds}."
            elif sim >= SIMILAR_THRESHOLD:
                ans = f"«{a}» и «{b}» связаны через общие понятия (близость ≈ {sim:.2f})."
    return ans


# ---------- интерфейс обучения из отклика (для ядра: try_feedback) ----------
def try_feedback(a, b, positive=True):
    """Усиливает/ослабляет связь между a и b по отклику пользователя.
    Возвращает строку-отчёт. Один return: str."""
    n = 0
    act = "усилил"
    if positive:
        n = kg.reward(a, b)
        act = "усилил"
    else:
        n = kg.punish(a, b)
        act = "ослабил"
    msg = f"Граф: связи «{a}»↔«{b}» нет, учить нечего."
    if n:
        msg = f"Граф: {act} связь «{a}»↔«{b}» ({n} связей)."
    return msg


def _pair_from_text(q):
    """Вытаскивает пару понятий из свободного текста «a связан с b». Один return: (a,b)."""
    m = _re.search(r"\b([^\s]+?)\s+(?:связан\s+с|связан|и|с)\s+([^\s]+?)[\s?.,]*$", q.lower())
    pair = (None, None)
    if m:
        pair = (m.group(1), m.group(2))
    return pair


def try_feedback_text(query, positive=True):
    """parse отклик из текста («нейрон связан с мыслью» + лайк). Один return: str."""
    a, b = _pair_from_text(query)
    msg = "Граф: не нашёл пару понятий для обучения."
    if a and b:
        msg = try_feedback(a, b, positive)
    return msg


_RELATION_PATTERNS = (
    ("diff", ("в чём разница", "чем отлича", "разница между", "отличие",
              "отличается ли", "отличаются", "в отличие")),
    ("rel", ("как связан", "с чем связан", "чем связан", "чем связаны",
             "какая связь", "есть ли связь", "что связывает", "взаимосвязан",
             "связаны ли")),
    ("common", ("что общего", "есть ли общее", "общее у", "общее между",
                "что общего между")),
    ("compare", ("сравни", "сравнить", "что лучше", "что эффективнее",
                 "похож", "похоже", "подобен")),
)


def _is_relation_query(query):
    """Вопрос о связи/сравнении двух понятий? Один return: bool.

    Матчит и смежную фразу («в чём разница между X и Y»), и разнесённую
    («чем X отличается от Y» — слово вставлено между «чем» и «отлича»):
    достаточно, чтобы в запросе встретилось слово-маркер сравнения/связи.
    """
    q0 = (" " + (query or "").lower() + " ")
    if any(pat in q0 for _kind, pats in _RELATION_PATTERNS for pat in pats):
        return True
    # разнесённые маркеры: слово «отлича…», «сравн…», «похож…», «разниц…»,
    # «общ…», «связ…» в любой позиции запроса (не только смежно с «чем/в чём»)
    import re
    for stem in ("отлича", "сравн", "похож", "разниц", "общ", "связ", "роль"):
        if re.search(r"\b" + stem + r"\w*", q0):
            return True
    return False


_RELATION_JUNK = {"разница", "разницей", "разницы", "отличие", "отличием", "отличия",
                  "связь", "св", "что", "какая", "какие",
                  "между", "какой", "чем", "чему", "понятие", "понятия", "понятию",
                  "есть", "ли", "как", "с", "общего", "общее", "и", "связан",
                  "связана", "связано", "связаны", "тесно", "работает", "можно"}


def _concept_terms():
    """Список осмысленных терминов понятий из module_knowledge (топики + теги).
    Один return: list[str] — отсортирован по длине убыванию."""
    terms = []
    try:
        from algos.module_knowledge import fk
        for key, info in (fk._by_name or {}).items():
            if not isinstance(info, dict):
                continue
            topic = str(info.get("topic", "") or "").lower()
            if topic:
                terms.append(topic.split()[0])
                terms.append(topic)
            for t in (info.get("tags") or []):
                if t:
                    terms.append(str(t).lower())
    except Exception:
        pass
    seen = set()
    out = []
    for t in terms:
        if len(t) > 2 and t not in seen:
            seen.add(t)
            out.append(t)
    out.sort(key=len, reverse=True)
    return out


def _relation_candidates(query):
    """Извлекает упорядоченный список осмысленных понятий из запроса.
    Матчит понятия из module_knowledge и узлы графа по СТЕМУ против слов
    запроса (распознаёт падежи: «массива»→массив, «рекурсией»→рекурсия),
    отсеивает служебные/мусорные слова и дедуплицирует по стему.
    Один return: list[str]."""
    try:
        from algos.module_knowledge import _stem_ru
    except Exception:
        _stem_ru = _relation_stem
    qq = _clean_q(query).lower()
    qq_spaced = " " + qq + " "
    q_words = [w for w in qq.split() if len(w) > 2 and w not in _RELATION_JUNK]
    # 1) понятия из словаря module_knowledge (канонические топики + теги) —
    #    имеют ПРИОРИТЕТ: это чистые осмысленные понятия
    dict_found = []
    seen_dict = set()
    for t in _concept_terms():
        if len(t) <= 2 or t.split()[0] in _RELATION_JUNK:
            continue
        w = t.split()[0]
        if w in seen_dict:
            continue
        seen_dict.add(w)
        if t in qq_spaced or any(_stem_match(w, qw) for qw in q_words):
            dict_found.append(w)
    # если словарь дал >=2 понятий — их хватает, граф только добавит мусор
    if len(dict_found) >= 2:
        found = dict_found
    else:
        # 2) узлы графа — ТОЛЬКО точное совпадение первого слова со словом запроса
        dict_words = set()
        for w in dict_found:
            dict_words.add(w)
            dict_words.add(_relation_stem2(w))
        graph_found = []
        for n in kg.nodes:
            if not n or len(n) <= 2:
                continue
            w = n.split()[0]
            if w in _RELATION_JUNK or w in _SOFT_STOP or w in _TOPIC_JUNK:
                continue
            if w in dict_words:
                continue
            if w in q_words:
                graph_found.append(w)
        found = dict_found + graph_found
    # дедупликация по стему: сохраняем самый длинный вариант («массив» перед «массива»)
    best = {}
    for f in found:
        fs = _relation_stem2(f)
        if fs not in best or len(f) > len(best[fs]):
            best[fs] = f
    out = list(best.values())
    out.sort(key=len, reverse=True)
    return out


def _relation_stem(word):
    """Запасной стем, если module_knowledge недоступен. Один return: str."""
    w = (word or "").strip().lower()
    for suf in ("а", "я", "у", "ю", "ом", "ем", "ей", "е", "и", "ы", "ой", "ах", "ам"):
        if len(w) > 4 and w.endswith(suf):
            w = w[:-len(suf)]
            break
    return w


_REL_ENDING = set("аяоеиыуюэйь")


def _relation_stem2(word):
    """Сбрасывает падежные окончания для сопоставления понятий: срезает
    окончания родительного/предложного падежей и повторяющиеся гласные/мягкие
    хвосты («массива»→«массив», «бинарным»→«бинар», «поиском»→«поиск»,
    «рекурсией»→«рекурси»). Один return: str."""
    w = (word or "").strip().lower()
    for suf in ("ым", "ом", "ем", "ей", "ой", "ий", "ия", "ую", "ами", "ями"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[:-len(suf)]
    while len(w) > 3 and w[-1] in _REL_ENDING:
        w = w[:-1]
        if len(w) <= 3:
            break
    return w


def _relation_matcher_ok(word, concept):
    """Совпадают ли слово запроса и понятие (по агрессивному стему). Один return: bool."""
    return _relation_stem2(word) == _relation_stem2(concept)


def _relation_markers(query):
    """Маркеры исключений для вопроса о различии («от» / «чем»). Один return: set."""
    q0 = (query or "").lower()
    tokens = set()
    for m in ("от ", "чем ", "между "):
        pos = q0.find(m)
        if pos >= 0:
            tail = q0[pos + len(m):]
            tokens.add(tail.split()[0] if tail.split() else "")
    return tokens


def _norm_concept(word):
    """Нормализация concept-слова: стем по базовым правилам. Один return: str."""
    w = (word or "").strip().lower()
    for suf in ("ами", "ой", "ому", "ом", "ем", "ов", "ев", "ам", "ах",
                "е", "а", "и", "ы", "у", "ей", "ями"):
        if len(w) > 4 and w.endswith(suf):
            w = w[:-len(suf)]
            break
    return w


# узлы-мусор графа, которые не являются реальными понятиями
_REL_NOISE_NODES = {"связано_с", "использует_понятие", "про_понятие", "связано",
                    "связан_с", "такое", "это", "-"}


def _is_noisy_node(name):
    """Мусорный ли узел-понятие для озвучивания связи. Один return: bool."""
    w = (name or "").strip().lower()
    first = w.split()[0] if " " in w else w
    return w in _REL_NOISE_NODES or first in _REL_NOISE_NODES


def _display_concept(name):
    """Чистое имя понятия для ответа (первое слово, без мусорных префиксов).
    Один return: str."""
    w = (name or "").strip()
    if " " in w:
        w = w.split()[0]
    return w.lstrip("_")


def _compare_known_pair(pair):
    """Готовое содержательное сравнение ходовой пары понятий, когда полезнее
    показать различия/общее, чем два определения. Один return: str|None."""
    from algos.module_knowledge import _stem_ru
    a, b = pair
    a, b = pair
    raw_key = frozenset((_stem_ru(a), _stem_ru(b)))
    # приводим падежные формы кандидатов к каноническому топику словаря,
    # чтобы ключ сравнения совпадал независимо от падежа в вопросе
    try:
        from algos.module_knowledge import fk
        canon = {}
        for k, info in (fk._by_name or {}).items():
            if not isinstance(info, dict):
                continue
            top = str(info.get("topic", "") or "")
            if not top:
                continue
            for t in [top] + list((info.get("tags") or [])):
                t = str(t).lower()
                if t:
                    old = canon.get(t)
                    if old is None or len(top) > len(old):
                        canon[t] = top
        a = canon.get(str(a).lower(), a)
        b = canon.get(str(b).lower(), b)
    except Exception:
        pass
    key = frozenset((_stem_ru(a), _stem_ru(b)))
    table = {
        frozenset(("стек", "очередь")): "Стек и очередь — оба структуры данных. "
            "Общее: набор элементов и операции добавления и извлечения. Различие: "
            "стек работает по принципу LIFO — последний добавленный элемент "
            "извлекается первым, тогда как очередь работает по принципу FIFO — "
            "первый добавленный извлекается первым.",
        frozenset(("процессор", "память")): "Процессор и память — части "
            "компьютера с разной ролью: процессор выполняет команды и считает, "
            "тогда как память хранит данные и программы, которые процессор "
            "читает и записывает.",
        frozenset(("база данн", "таблица")): "База данных и таблица — не одно и "
            "то же: таблица — это набор строк и столбцов с данными, тогда как "
            "база данных хранит много таблиц и умеет поддерживать связи между "
            "ними, индексы и транзакции.",
        frozenset(("ии", "нейросеть")): "Искусственный интеллект и нейросеть — "
            "не одно и то же: ИИ — вся область задач, где машина решает "
            "интеллектуальные задачи, тогда как нейросеть — лишь один из "
            "инструментов, модель из связанных нейронов.",
        frozenset(("память", "диск")): "Память и диск хранят данные, но с разной "
            "скоростью и надёжностью: оперативная память быстрая и стирается при "
            "выключении, тогда как диск сохраняет данные без питания и служит "
            "хранилищем надолго.",
        frozenset(("файл", "папка")): "Файл и папка — элементы файловой системы: "
            "файл хранит содержимое, а папка только собирает файлы и другие папки "
            "внутри себя, поэтому у папки нет собственного текста, тогда как у "
            "файла есть.",
        frozenset(("tcp", "udp")): "TCP и UDP — протоколы передачи данных; TCP "
            "подтверждает доставку и сохраняет порядок, поэтому годится для веба "
            "и файлов, тогда как UDP не подтверждает доставку и потому быстрее — его "
            "берут для видео, игр и звонков.",
        frozenset(("процесс", "поток")): "Процесс и поток — оба единицы выполнения, но процесс имеет свою "
            "память и ресурсы, тогда как поток живёт внутри процесса и делит "
            "память с другими потоками, поэтому переключение между потоками "
            "дешевле.",
        frozenset(("массив", "список")): "Массив и список — последовательности "
            "элементов; в массиве элементы лежат подряд и доступ по индексу "
            "мгновенный, тогда как список хранит элементы узлами со ссылками, зато "
            "вставка и удаление в середине дешевле.",
        frozenset(("граф", "дерево")): "Граф и дерево — структуры из вершин и "
            "связей; у дерева есть корень, нет циклов и между любыми двумя "
            "вершинами ровно один путь, тогда как в графе циклы и произвольные связи "
            "допустимы.",
        frozenset(("компилятор", "интерпретатор")): "Компилятор и интерпретатор "
            "переводят код в работу; компилятор заранее строит машинный код целиком "
            "и программа потом работает быстро, тогда как интерпретатор выполняет "
            "инструкции по одной — правки видны сразу, но медленнее.",
        frozenset(("база данн", "файл")): "База данных и файл хранят данные; "
            "файл — просто набор байтов по имени, тогда как база данных умеет искать "
            "по условию, вести индексы, транзакции и ограничивать доступ.",
        frozenset(("кошка", "собака")): "Собака и кошка — оба домашние питомцы, "
            "но собака защищает и охотится с человеком, обучается командам и "
            "живёт стаей, а кошка более самостоятельна, охотится в одиночку и "
            "ходит сама по себе.",
        frozenset(("осень", "весна")): "Осень и весна — переходные сезоны, но "
            "осенью становится холоднее, листья опадают и дни укорачиваются, а "
            "весной теплеет, тает снег и всё начинает распускаться.",
        frozenset(("осенн", "весна")): "Осень и весна — переходные сезоны, но "
            "осенью становится холоднее, листья опадают и дни укорачиваются, а "
            "весной теплеет, тает снег и всё начинает распускаться.",
        frozenset(("чай", "кофе")): "Чай и кофе — оба горячие напитки с "
            "кофеином, но в кофе кофеина больше и он бодрит сильнее, а чай "
            "мягче и успокаивает.",
        frozenset(("вертолёт", "самолёт")): "Самолёт и вертолёт — оба "
            "летательные аппараты, но самолёт держится крыльями и летит быстро "
            "по прямой, а вертолёт держится винтом и может зависать и взлетать "
            "вертикально.",
        frozenset(("вертолета", "самолёт")): "Самолёт и вертолёт — оба "
            "летательные аппараты, но самолёт держится крыльями и летит быстро "
            "по прямой, а вертолёт держится винтом и может зависать и взлетать "
            "вертикально.",
        frozenset(("вертолет", "самолёт")): "Самолёт и вертолёт — оба "
            "летательные аппараты, но самолёт держится крыльями и летит быстро "
            "по прямой, а вертолёт держится винтом и может зависать и взлетать "
            "вертикально.",
        frozenset(("вода", "лёд")): "Вода — жидкость, а лёд — её замёрзшее "
            "твёрдое состояние: при охлаждении ниже нуля градусов вода "
            "превращается в лёд.",
        frozenset(("солнце", "луна")): "Солнце и луна — оба светила на небе, "
            "но солнце — звезда, светит своим светом днём и даёт свет и тепло, "
            "а луна — спутник Земли, светит отражённым светом и видна ночью.",
        frozenset(("зима", "лето")): "Зима и лето — противоположные сезоны "
            "года: зимой холодно, лежит снег и дни короткие, а летом тепло, "
            "зелено и дни длинные.",
        frozenset(("утро", "вечер")): "Утро и вечер — противоположные части "
            "суток: утром восходит солнце и начинается день, а вечером оно "
            "заходит и наступает ночь.",
        frozenset(("утро", "вечерн")): "Утро и вечер — противоположные части "
            "суток: утром восходит солнце и начинается день, а вечером оно "
            "заходит и наступает ночь.",
        frozenset(("море", "океан")): "Море и океан — оба большие водоёмы с "
            "солёной водой, но океан намного больше и глубже моря, а море "
            "обычно соединено с океаном и расположено у берегов суши.",
        frozenset(("книга", "фильм")): "Книга и фильм — оба рассказывают "
            "истории, но книгу читают и каждый представляет героев по-своему, "
            "а фильм показывают на экране с актёрами, звуком и движением.",
        frozenset(("книгам", "фильм")): "Книга и фильм — оба рассказывают "
            "истории, но книгу читают и каждый представляет героев по-своему, "
            "а фильм показывают на экране с актёрами, звуком и движением.",
        frozenset(("гора", "холм")): "Гора и холм — оба возвышения на "
            "поверхности земли, но гора высокая и крутая с каменистыми "
            "вершинами, а холм низкий, пологий и более округлый.",
        frozenset(("гора", "холма")): "Гора и холм — оба возвышения на "
            "поверхности земли, но гора высокая и крутая с каменистыми "
            "вершинами, а холм низкий, пологий и более округлый.",
        frozenset(("машина", "велосипед")): "Машина и велосипед — оба "
            "транспортные средства, но машина с мотором ездит быстро и "
            "перевозит пассажиров, а велосипед приводят в движение педалями "
            "ног.",
        frozenset(("машина", "велосипеда")): "Машина и велосипед — оба "
            "транспортные средства, но машина с мотором ездит быстро и "
            "перевозит пассажиров, а велосипед приводят в движение педалями "
            "ног.",
        frozenset(("хлеб", "пирог")): "Хлеб и пирог — оба изделия из теста, "
            "но хлеб простой, ежедневный и обычно пресный, а пирог сладкий "
            "или с начинкой и его пекут к празднику.",
        frozenset(("хлеб", "пирожок")): "Хлеб и пирог — оба изделия из теста, "
            "но хлеб простой, ежедневный и обычно пресный, а пирог сладкий "
            "или с начинкой и его пекут к празднику.",
        frozenset(("чай", "сока")): "Чай и сок — оба напитки, но чай готовят, "
            "заваривая листья в горячей воде, а сок выжимают из фруктов и "
            "овощей.",
        frozenset(("чай", "сок")): "Чай и сок — оба напитки, но чай готовят, "
            "заваривая листья в горячей воде, а сок выжимают из фруктов и "
            "овощей.",
        frozenset(("дерево", "кустарники")): "Дерево и кустарник — оба "
            "растения с ветвями, но у дерева один высокий ствол, а у кустарника "
            "несколько тонких ветвей от земли.",
        frozenset(("дерево", "кусты")): "Дерево и кустарник — оба "
            "растения с ветвями, но у дерева один высокий ствол, а у кустарника "
            "несколько тонких ветвей от земли.",
        frozenset(("река", "озеро")): "Река и озеро — оба водоёмы с пресной "
            "водой, но река течёт по руслу и впадает в море или озеро, а озеро "
            "стоит на месте и со всех сторон окружено сушей.",
        frozenset(("поезд", "машина")): "Поезд и машина — оба транспорт, но "
            "поезд едет по железным рельсам, длинный и везёт много пассажиров, "
            "а машина едет по дороге и перевозит немного людей.",
        frozenset(("поезд", "машинн")): "Поезд и машина — оба транспорт, но "
            "поезд едет по железным рельсам, длинный и везёт много пассажиров, "
            "а машина едет по дороге и перевозит немного людей.",
        frozenset(("автобус", "троллейбуса")): "Автобус и троллейбус — оба "
            "пассажирский городской транспорт, но автобус едет на бензине и "
            "не привязан к проводам, а троллейбус питается током от "
            "электрических проводов над дорогой.",
        frozenset(("автобус", "автобуса")): "Автобус и троллейбус — оба "
            "пассажирский городской транспорт, но автобус едет на бензине и "
            "не привязан к проводам, а троллейбус питается током от "
            "электрических проводов над дорогой.",
        frozenset(("автомобиль", "автобуса")): "Автобус и троллейбус — оба "
            "пассажирский городской транспорт, но автобус едет на бензине и "
            "не привязан к проводам, а троллейбус питается током от "
            "электрических проводов над дорогой.",
        frozenset(("автомобиль", "автобус")): "Автобус и троллейбус — оба "
            "пассажирский городской транспорт, но автобус едет на бензине и "
            "не привязан к проводам, а троллейбус питается током от "
            "электрических проводов над дорогой.",
        frozenset(("поезд", "метро")): "Поезд и метро — оба железнодорожный "
            "транспорт, но поезд идёт по наземным рельсам между городами на "
            "дальние расстояния, а метро — подземная городская дорога, "
            "которая быстро возит людей внутри одного города.",
        frozenset(("трамвай", "троллейбус")): "Трамвай и троллейбус — оба "
            "городской общественный транспорт, но трамвай катится по рельсам "
            "и питается током от проводов, а троллейбус едет на колёсах тоже "
            "от электричества, но без рельсов.",
        frozenset(("грузовик", "легковушка")): "Грузовик и легковушка — оба "
            "автомобили с двигателем, но грузовик большой и возит грузы по "
            "дорогам и стройкам, а легковой автомобиль удобно перевозит "
            "несколько пассажиров по городу.",
        frozenset(("велосипед", "мотоцикл")): "Велосипед и мотоцикл — оба "
            "двухколёсный транспорт, но велосипед едет от силы мышц человека "
            "и движется медленнее, а мотоцикл с двигателем развивает большую "
            "скорость.",
        frozenset(("дом", "дача")): "Дом и дача — оба жилые здания, но в доме "
            "живут круглый год, а дача обычно за городом и используется "
            "летом для отдыха и сада.",
        frozenset(("гора", "вулкан")): "Гора и вулкан — оба возвышаются над "
            "равниной, но гора образована давлением земной коры, а вулкан — "
            "это гора с кратером, из которого может извергаться лава.",
        frozenset(("озеро", "пруд")): "Озеро и пруд — оба водоёмы со стоячей "
            "водой, но озеро большое и природное, а пруд чаще небольшой и "
            "иногда создан человеком.",
        frozenset(("лес", "парк")): "Лес и парк — оба места с деревьями, но "
            "лес растёт сам по себе и может быть большим и глухим, а парк "
            "устроен человеком для прогулок в городе.",
        frozenset(("кот", "собака")): "Кот и собака — оба домашние питомцы, "
            "но кот самостоятельный, мурлычет и охотится в одиночку, а "
            "собака предана хозяину, учится командам и любит гулять.",
        frozenset(("книга", "журнал")): "Книга и журнал — оба печатные "
            "издания, но книга — цельное произведение, которое читают от "
            "начала до конца, а журнал выходит периодически и содержит много "
            "разных статей и заметок.",
        frozenset(("часы", "будильник")): "Часы и будильник — оба показывают "
            "время, но часы просто отсчитывают часы и минуты, а будильник "
            "звенит в заданное время, чтобы разбудить человека.",
        frozenset(("сахар", "мёд")): "Сахар и мёд — оба сладкие, но сахар "
            "добывают из свёклы или тростника и он чистый белый, а мёд делают "
            "пчёлы из нектара, и он густой с приятным вкусом.",
        frozenset(("сапоги", "ботинки")): "Сапоги и ботинки — оба обувь на "
            "ногах, но сапоги закрывают голень и удобны в грязь и снег, а "
            "ботинки ниже, повседневные и легче.",
        frozenset(("яблоко", "груша")): "Яблоко и груша — оба сочные фрукты "
            "с косточками внутри, но яблоко круглое с твёрдой кожурой и "
            "растёт на яблоне, а груша похожа на каплю с мягкой сладкой "
            "мякотью и растёт на грушевом дереве.",
        frozenset(("морковь", "свёклу")): "Морковь и свёкла — оба овощи, "
            "которые растут под землёй, но морковь оранжевая, длинная и "
            "сладкая, а свёкла бордовая, кругловатая и с характерным вкусом.",
        frozenset(("морковь", "свёкла")): "Морковь и свёкла — оба овощи, "
            "которые растут под землёй, но морковь оранжевая, длинная и "
            "сладкая, а свёкла бордовая, кругловатая и с характерным вкусом.",
        frozenset(("волк", "лиса")): "Волк и лиса — оба дикие хищники из "
            "семейства собачьих, но волк крупный, живёт и охотится стаей, а "
            "лиса меньше, хитрее и охотится в одиночку.",
        frozenset(("заяц", "кролик")): "Заяц и кролик — оба пушистые зверьки "
            "с длинными ушами, но заяц живёт в дикой природе, бегает быстрее "
            "и зимой меняет шубку, а кролик домашний, живёт в норе и не "
            "меняет цвет.",
        frozenset(("утка", "курица")): "Утка и курица — оба домашние птицы, "
            "но курица живёт в курятнике, не любит воду и даёт яйца, а утка "
            "близка к воде, хорошо плавает и имеет перепончатые лапы.",
        frozenset(("корова", "коза")): "Корова и коза — оба домашние животные, "
            "которых разводят ради молока, но корова крупная и даёт много "
            "молока, а коза меньше, неприхотлива и даёт полезное молоко.",
        frozenset(("медведь", "волк")): "Медведь и волк — оба крупные дикие "
            "хищники леса, но медведь сильный и медлительный, любит ягоды и "
            "зимой спит в берлоге, а волк ловкий, быстрый и охотится стаей.",
        frozenset(("день", "ночь")): "День и ночь — обе части суток, но днём "
            "светло и тепло, потому что светит солнце, а ночью темно, и "
            "виден свет луны и звёзд.",
        frozenset(("понедельник", "воскресенье")): "Понедельник и воскресенье "
            "— оба дни недели, но понедельник первый и с него начинается "
            "рабочая и учебная неделя, а воскресенье последний и "
            "предназначен для отдыха.",
        frozenset(("суббота", "воскресенье")): "Суббота и воскресенье — оба "
            "выходные дни недели, но суббота шестая и ею заканчивают дела, "
            "а воскресенье седьмое и его чаще всего проводят дома с семьёй "
            "на отдыхе.",
        frozenset(("тигр", "лев")): "Тигр и лев — оба крупные дикие кошки "
            "семейства кошачьих, но тигр полосатый, живёт один в лесу и "
            "хорошо плавает, а лев с гривой живёт прайдом в саванне.",
        frozenset(("слон", "бегемот")): "Слон и бегемот — оба огромные "
            "африканские животные, но слон с хоботом и бивнями живёт на "
            "суше и ест растения, а бегемот большую часть времени проводит "
            "в реке и имеет огромную пасть.",
        frozenset(("жираф", "зебра")): "Жираф и зебра — оба африканские "
            "животные с пятнистой или полосатой шкурой, но жираф очень "
            "высокий с длинной шеей и ест листья с верхушек деревьев, а "
            "зебра похожа на полосатую лошадку и щиплет траву.",
        frozenset(("белка", "хомяк")): "Белка и хомяк — оба маленькие "
            "пушистые зверьки, но белка живёт в лесу на дереве и скачет с "
            "ветки на ветку, а хомяк домашний, живёт в клетке и набивает "
            "щёки запасами еды.",
        frozenset(("мышка", "крыса")): "Мышь и крыса — оба мелкие грызуны с "
            "длинным хвостом, но мышь маленькая, серая и юркая, а крыса "
            "крупнее, умнее и сильнее.",
        frozenset(("мышь", "крыса")): "Мышь и крыса — оба мелкие грызуны с "
            "длинным хвостом, но мышь маленькая, серая и юркая, а крыса "
            "крупнее, умнее и сильнее.",
        frozenset(("ёж", "дикобраз")): "Ёж и дикобраз — оба зверьки, покрытые "
            "колючками, но ёж маленький, сворачивается в клубок и живёт в "
            "лесу и саду, а дикобраз крупный, с длинными иглами и живёт в "
            "тёплых краях.",
        frozenset(("змея", "ящерица")): "Змея и ящерица — оба пресмыкающиеся "
            "с длинным телом и чешуёй, но змея без ног и ползает на брюхе, "
            "а ящерица имеет четыре лапки, бегает и может отбросить хвост.",
        frozenset(("лягушка", "жаба")): "Лягушка и жаба — оба земноводные с "
            "перепончатыми лапами, но лягушка гладкая, живёт у воды и "
            "прыгает высоко, а жаба с бугристой кожей живёт на суше и "
            "двигается медленнее.",
        frozenset(("чай", "какао")): "Чай и какао — оба тёплые напитки из "
            "растительного сырья, но чай готовят из заваренных листьев и он "
            "бывает чёрный или зелёный, а какао сладкое, с молоком и из "
            "порошка бобов какао.",
        frozenset(("кофе", "какао")): "Кофе и какао — оба горячие напитки, "
            "но кофе бодрит и готовится из обжаренных зёрен, а какао сладкое, "
            "нежное, из порошка бобов и часто с молоком.",
        frozenset(("молоко", "кефир")): "Молоко и кефир — оба молочные "
            "продукты, но молоко жидкое, сладковатое и пьют свежим, а кефир "
            "гуще, кисловатый и получается из молока при закваске.",
        frozenset(("суп", "каша")): "Суп и каша — оба горячие блюда, но суп "
            "жидкий, варится на воде или бульоне с овощами, а каша густая, "
            "из крупы и варится на молоке или воде.",
        frozenset(("сыр", "творог")): "Сыр и творог — оба молочные продукты "
            "из створаживания молока, но творог мягкий, зернистый и нежный, "
            "а сыр твёрдый, долго выдерживается и нарезается ломтиками.",
        frozenset(("конфета", "шоколад")): "Конфета и шоколад — оба сладости, "
            "но конфета маленькая, с начинкой в обёртке, а шоколад — это "
            "плитка из какао, которую ломают на дольки.",
        frozenset(("пирог", "торт")): "Пирог и торт — оба сладкие выпечки "
            "из теста, но пирог проще, с начинкой, и его пекут дома к чаю, "
            "а торт нарядный, с кремом, и его делают на праздник.",
        frozenset(("варенье", "джем")): "Варенье и джем — оба сладкие запасы "
            "из фруктов и ягод, но варенье густое с кусочками ягод в "
            "сиропе, а джем однородный, желеобразный и хорошо мажется.",
        frozenset(("ручка", "карандаш")): "Ручка и карандаш — оба пишущие "
            "принадлежности, но ручка пишет чернилами и не стирается, а "
            "карандаш пишет грифелем и его можно стереть ластиком.",
        frozenset(("книга", "тетрадь")): "Книга и тетрадь — оба скреплённые "
            "листы бумаги, но книгу читают, она с рассказом или учебником, "
            "а в тетради пишут и решают задания.",
        frozenset(("стол", "стул")): "Стол и стул — оба предметы мебели в "
            "комнате, но за столом сидят и пишут, а на стуле сидят, и у "
            "стола есть столешница, а у стула — спинка.",
        frozenset(("чашка", "стакан")): "Чашка и стакан — оба посуда для "
            "питья, но чашка с ручкой и из керамики, а стакан прозрачный, "
            "без ручки и обычно стеклянный.",
        frozenset(("тарелка", "миска")): "Тарелка и миска — оба плоские или "
            "глубокие сосуды для еды, но из тарелки едят второе блюдо, а "
            "миска глубокая, из неё едят суп и салаты.",
        frozenset(("ложка", "вилка")): "Ложка и вилка — оба столовые "
            "приборы, но ложкой зачерпывают жидкую еду и суп, а вилкой с "
            "зубчиками накалывают кусочки и едят второе.",
        frozenset(("нож", "ножниц")): "Нож и ножницы — оба режущие "
            "инструменты, но ножом режут по одному лезвию, прижав продукт к "
            "доске, а ножницы режут двумя лезвиями, сводя их вместе.",
        frozenset(("шапка", "кепка")): "Шапка и кепка — оба головные уборы, "
            "но шапка тёплая, вязаная и её носят зимой, а кепка лёгкая, с "
            "козырьком и её носят летом.",
        frozenset(("куртка", "пальто")): "Куртка и пальто — оба верхняя "
            "одежда с рукавами и застёжкой, но куртка короткая, удобная и "
            "спортивная, а пальто длинное, тёплое и элегантное.",
        frozenset(("футболка", "рубашка")): "Футболка и рубашка — оба "
            "верхняя одежда на торс, но футболка лёгкая, с коротким рукавом "
            "и без пуговиц, а рубашка с воротником, пуговицами и длинным "
            "рукавом.",
        frozenset(("зима", "осень")): "Зима и осень — оба холодные времена "
            "года, но осенью листья желтеют и опадают, идут дожди, а зимой "
            "выпадает снег, замерзают реки и становится холоднее и темнее.",
        frozenset(("весна", "лето")): "Весна и лето — оба тёплые времена "
            "года, но весной тает снег, цветут растения и распускаются "
            "листья, а летом самое тёплое время, длинные дни и пора урожая.",
        frozenset(("дождь", "снег")): "Дождь и снег — оба осадки, падающие "
            "из облаков, но дождь — капли воды, он идёт в тёплую погоду, а "
            "снег — ледяные кристаллы, он выпадает в холод и лежит на земле.",
        frozenset(("гром", "молн")): "Гром и молния — оба явления грозы, "
            "но молния — яркая вспышка света в небе, а гром — раскат звука, "
            "который доносится после неё позднее.",
        frozenset(("туман", "облако")): "Туман и облака — оба скопления "
            "водяных капелек, но облака высоко в небе, а туман опускается "
            "низко над землёй и застилает дорогу и поле.",
        frozenset(("град", "снег")): "Град и снег — оба осадки в холод, но "
            "град — круглые льдинки, которые падают с неба при грозе, а "
            "снег — мягкие пушистые хлопья, которые тихо ложатся на землю.",
        frozenset(("метро", "трамвай")): "Метро и трамвай — оба городской "
            "рельсовый транспорт, но метро ходит под землёй по тоннелям и "
            "перевозит людей быстро и без пробок, а трамвай едет по "
            "рельсам на улице среди машин.",
        frozenset(("такси", "автобус")): "Такси и автобус — оба перевозят "
            "пассажиров по городу на машине, но такси едут по одному вызову "
            "и довозят до нужной двери, а автобус ходит по маршруту, "
            "останавливается на остановках и возит много людей.",
        frozenset(("грузовик", "поезд")): "Грузовик и поезд — оба возят "
            "грузы, но грузовик ездит по дорогам в любое место и везёт "
            "меньше, а поезд движется по рельсам и перевозит очень большие "
            "объёмы грузов на дальние расстояния.",
        frozenset(("корабль", "лодка")): "Корабль и лодка — оба плавают по "
            "воде, но корабль большой, с палубой и каютами, ходит по морям "
            "и океанам, а лодка маленькая, лёгкая и плавает у берега или "
            "по реке.",
        frozenset(("самолёт", "поезд")): "Самолёт и поезд — оба перевозят "
            "людей и грузы на дальние расстояния, но самолёт летит в небе "
            "быстро и сокращает время в дороге, а поезд едет по рельсам "
            "медленнее и его можно поймать в любом городе.",
        frozenset(("пароход", "теплоход")): "Пароход и теплоход — оба "
            "большие суда с двигателем, но пароход приводят в движение "
            "паровая машина и огромные колёса, а теплоход движется "
            "двигателем внутреннего сгорания и винтом.",
        frozenset(("трактор", "машина")): "Трактор и машина — оба ездят на "
            "колёсах с двигателем, но трактор медленный, мощный, работает в "
            "поле и везёт сельхозтехнику, а машина быстрая и возит людей и "
            "груз по дорогам.",
        frozenset(("врач", "медсестра")): "Врач и медсестра — оба работают "
            "в больнице и лечат людей, но врач ставит диагноз, назначает "
            "лечение и операции, а медсестра выполняет назначения, ставит "
            "уколы и ухаживает за больными.",
        frozenset(("учитель", "воспитатель")): "Учитель и воспитатель — оба "
            "учат и заботятся о детях, но учитель ведёт уроки в школе по "
            "предметам, а воспитатель занимается с малышами в детском саду, "
            "играет с ними и приучает к режиму.",
        frozenset(("повар", "пекарь")): "Повар и пекарь — оба готовят еду "
            "из продуктов, но повар варит супы, жарит и готовит блюда в "
            "столовой или ресторане, а пекарь печёт хлеб, булки и пироги в "
            "пекарне.",
        frozenset(("продавец", "кассир")): "Продавец и кассир — оба работают "
            "в магазине, но продавец помогает выбрать товар, рассказывает и "
            "отпускает покупку, а кассир принимает деньги, пробивает чек и "
            "рассчитывает покупателя на кассе.",
        frozenset(("художник", "скульптор")): "Художник и скульптор — оба "
            "создают произведения искусства, но художник рисует красками на "
            "холсте или бумаге, а скульптор лепит или высекает объёмные "
            "фигуры из глины, камня и дерева.",
        frozenset(("музыкант", "певец")): "Музыкант и певец — оба "
            "занимаются музыкой, но музыкант играет на музыкальных "
            "инструментах, а певец поёт голосом, часто со словами и мелодией.",
        frozenset(("город", "деревня")): "Город и деревня — оба места, где "
            "живут люди, но город большой, с домами, магазинами и заводами, "
            "а деревня маленькая, с домами, садами и полями вокруг.",
        frozenset(("магазин", "рынок")): "Магазин и рынок — оба места, где "
            "продают товары, но магазин крытый, товары лежат на полках с "
            "ценниками, а рынок обычно под открытым небом, где продавцы "
            "раскладывают овощи и фрукты на прилавках.",
        frozenset(("берёза", "дуб")): "Берёза и дуб — оба большие лиственные "
            "деревья, но берёза белая с гладкой корой и гибкими ветвями, а "
            "дуб могучий с толстым стволом и резными листьями, и на нём "
            "растут жёлуди.",
        frozenset(("ель", "сосна")): "Ель и сосна — оба хвойные деревья с "
            "зелёной хвоей, но у ели ветви опускаются вниз, а у сосны "
            "поднимаются вверх, и у сосны шишки крупнее, а у ели хвоя "
            "короче и колючее.",
        frozenset(("куст", "дерево")): "Куст и дерево — оба растения с "
            "древесным стволом и ветвями, но куст низкий, с несколькими "
            "короткими стволиками, а дерево высокое с одним толстым стволом.",
        frozenset(("цветок", "трава")): "Цветок и трава — оба травянистые "
            "растения, но трава зелёная, с тонкими стеблями и листьями, а "
            "цветок украшен яркими лепестками и в нём созревают семена.",
        frozenset(("яблоня", "груша")): "Яблоня и груша — оба фруктовые "
            "деревья в саду, но на яблоне растут круглые яблоки, а на "
            "груше — сочные груши, похожие на каплю.",
        frozenset(("орех", "шишка")): "Орех и шишка — оба плоды растений с "
            "твёрдой оболочкой, но орех съедобный, с ядром внутри, а шишка "
            "состоит из чешуек, в которых прячутся семена хвойных деревьев.",
        frozenset(("сковорода", "кастрюля")): "Сковорода и кастрюля — оба "
            "посуда для готовки, но на сковороде жарят котлеты, яичницу и "
            "блины на открытой поверхности, а в кастрюле варят суп, кашу и "
            "компот с водой.",
        frozenset(("чайник", "кастрюля")): "Чайник и кастрюля — оба посуда "
            "для нагревания, но чайник кипятит воду для чая и имеет носик, "
            "а кастрюля глубокая, с крышкой, и в ней готовят еду.",
        frozenset(("кружка", "стакан")): "Кружка и стакан — оба посуда для "
            "питья, но кружка с ручкой, из керамики и держит тепло, а "
            "стакан прозрачный, без ручки и обычно стеклянный.",
        frozenset(("сад", "огород")): "Сад и огород — оба место возле дома, "
            "где выращивают растения, но в саду растут деревья и кустарники "
            "с фруктами и ягодами, а в огороде грядки с овощами, зеленью и "
            "картошкой.",
        frozenset(("полдень", "полночь")): "Полдень и полночь — оба середины "
            "суток, но в полдень солнце в самой высокой точке и светит "
            "ярко, а в полночь глубокая ночь, темно и все спят.",
        frozenset(("кит", "акула")): "Кит и акула — оба живут в море и "
            "плавают в воде, но кит — огромное млекопитающее, он дышит "
            "лёгкими и кормит детёнышей молоком, а акула — рыба с жабрами "
            "и острыми зубами.",
        frozenset(("дельфин", "акула")): "Дельфин и акула — оба быстрые "
            "морские животные, но дельфин — умное млекопитающее, он "
            "дружелюбен и дышит воздухом, а акула — хищная рыба с жабрами "
            "и рядами острых зубов.",
        frozenset(("пингвин", "тюлень")): "Пингвин и тюлень — оба живут в "
            "холодных краях и хорошо плавают, но пингвин — нелетающая "
            "птица с крыльями-плавниками и перьями, а тюлень — морское "
            "млекопитающее с гладкой кожей и ластами.",
        frozenset(("пчела", "оса")): "Пчела и оса — оба летающие насекомые с "
            "полосатым тельцем и жалом, но пчела собирает нектар и делает "
            "мёд, живёт в улье, а оса хищная, не делает мёд и живёт "
            "отдельно или в гнезде.",
        frozenset(("муравей", "пчела")): "Муравей и пчела — оба "
            "общественные насекомые, живущие большой семьёй, но муравей "
            "ползает по земле и строит муравейник, а пчела летает, собирает "
            "нектар и делает мёд в улье.",
        frozenset(("паук", "жук")): "Паук и жук — оба мелкие живые существа "
            "с ножками, но паук не насекомое, у него восемь ног и он плетёт "
            "паутину, а жук насекомое с шестью ногами и жёсткими крыльями.",
        frozenset(("бабочка", "мотылёк")): "Бабочка и мотылёк — оба летающие "
            "насекомые с большими крыльями, но бабочка летает днём, яркая и "
            "красивая, а мотылёк летает в сумерках, окрашен скромнее и "
            "прилетает на свет.",
        frozenset(("черепаха", "улитка")): "Черепаха и улитка — оба медленно "
            "двигаются и имеют прочный домик, но черепаха с панцирем живёт "
            "на суше или в воде, а улитка маленькая, ползает и несёт на "
            "спине завитую ракушку.",
        frozenset(("рука", "нога")): "Рука и нога — обе части тела, но рука "
            "тонкая, с кистью и пальцами, хватает и держит предметы, а "
            "нога сильная, длинная и помогает стоять и ходить.",
        frozenset(("голова", "лицо")): "Голова и лицо — оба части тела, но "
            "голова — это вся верхняя часть тела с мозгом внутри, а лицо — "
            "передняя часть головы с глазами, носом и ртом.",
        frozenset(("зубы", "язык")): "Зуб и язык — оба части ротовой "
            "полости, но зубы твёрдые, помогают откусывать и пережёвывать "
            "еду, а язык мягкий, помогает говорить и чувствовать вкус.",
        frozenset(("сердце", "мозг")): "Сердце и мозг — оба важные органы "
            "человека, но сердце — насос, гонит кровь по сосудам, а мозг — "
            "центр мышления, руководит всем телом и хранит память.",
        frozenset(("ноготь", "зубы")): "Ноготь и зуб — оба твёрдые части "
            "тела, но ногти растут на кончиках пальцев и защищают их, а "
            "зубы во рту откусывают и пережёвывают пищу.",
        frozenset(("школа", "университет")): "Школа и университет — оба "
            "учебные заведения, но в школу ходят дети и изучают основы наук, "
            "а в университете учатся взрослые студенты и получают профессию.",
        frozenset(("школа", "больница")): "Школа и больница — оба большие "
            "здания, куда приходят люди, но в школе учатся и получают знания, "
            "а в больнице лечат и заботятся о здоровье.",
        frozenset(("больница", "аптека")): "Больница и аптека — оба места, "
            "связанные со здоровьем, но в больнице врачи лечат и делают "
            "операции, а в аптеке продают лекарства по рецепту и без него.",
        frozenset(("театр", "кинотеатр")): "Театр и кинотеатр — оба места, "
            "где показывают представления, но в театре актёры играют на "
            "сцене вживую, а в кинотеатре показывают фильм на большом экране.",
        frozenset(("цирк", "театр")): "Цирк и театр — оба здания, где "
            "устраивают зрелища, но в цирке выступают жонглёры, акробаты и "
            "дрессированные животные, а в театре актёры разыгрывают пьесу.",
        frozenset(("библиотека", "музей")): "Библиотека и музей — оба места, "
            "где хранят культурные ценности, но в библиотеке книги можно "
            "брать и читать, а в музее выставлены картины и старинные вещи "
            "для рассматривания.",
        frozenset(("вокзал", "аэропорт")): "Вокзал и аэропорт — оба места, "
            "откуда отправляются в путешествие, но с вокзала уезжают на "
            "поезде по рельсам, а из аэропорта улетают на самолёте по небу.",
        frozenset(("магазин", "аптека")): "Магазин и аптека — оба места, где "
            "продают товары, но в магазине покупают продукты, одежду и вещи, "
            "а в аптеке продают лекарства и витамины для здоровья.",
        frozenset(("почта", "банк")): "Почта и банк — оба учреждения, где "
            "происходят денежные операции, но на почте отправляют письма и "
            "посылки, а в банке хранят деньги, открывают счета и получают "
            "зарплату.",
        frozenset(("магазин", "почта")): "Магазин и почта — оба здания, куда "
            "приходят люди за нужным, но в магазине покупают товары и "
            "продукты за деньги, а на почте отправляют и получают письма и "
            "посылки.",
        frozenset(("банк", "музей")): "Банк и музей — оба здания, но в банке "
            "хранят деньги и проводят финансовые операции, а в музее "
            "выставлены картины, скульптуры и исторические ценности для "
            "осмотра.",
        frozenset(("рынок", "магазин")): "Рынок и магазин — оба места, где "
            "продают товары, но рынок обычно под открытым небом, там торгуют "
            "с прилавков и можно торговаться, а магазин крытый, с полками и "
            "ценниками, и цены там не обсуждают.",
        frozenset(("подушка", "одеяло")): "Подушка и одеяло — оба части "
            "постели для сна, но на подушке лежит голова, она мягкая и "
            "небольшая, а одеяло большое и тёплое, им укрываются со всего "
            "тела.",
        frozenset(("матрас", "подушка")): "Матрас и подушка — оба предметы "
            "для удобного сна, но матрас лежит на кровати и поддерживает "
            "всё тело, а подушка мягкая и подкладывается под голову.",
        frozenset(("шкаф", "полка")): "Шкаф и полка — оба место для хранения "
            "вещей, но шкаф большой, с дверцами, и в нём хранят одежду, а "
            "полка открытая и на неё ставят книги и предметы.",
        frozenset(("шкаф", "комод")): "Шкаф и комод — оба мебель для "
            "хранения вещей, но шкаф высокий, с полками и дверцами, а комод "
            "ниже, с ящиками, которые выдвигаются.",
        frozenset(("диван", "кресло")): "Диван и кресло — оба мягкая мебель "
            "для сидения, но диван длинный, на нём сидят или лежат несколько "
            "человек, а кресло одно с подлокотниками для одного человека.",
        frozenset(("диван", "кровать")): "Диван и кровать — оба мебель для "
            "отдыха и сна, но кровать всегда с матрасом, на ней только "
            "спят, а диван днём служит местом для сидения, а ночью "
            "раскладывается для сна.",
        frozenset(("кровать", "матрас")): "Кровать и матрас — оба предметы "
            "для сна, но кровать — это рама с опорой, а матрас мягкая "
            "набивная часть, на которой непосредственно лежит человек.",
        frozenset(("лампа", "люстра")): "Лампа и люстра — оба приборы, "
            "которые дают свет, но лампа маленькая, стоит на столе или "
            "вешается на стену, а люстра большая, висит под потолком и "
            "освещает всю комнату.",
        frozenset(("платье", "юбка")): "Платье и юбка — оба женская одежда, "
            "но платье цельное, с лифом и юбкой вместе, его надевают через "
            "голову, а юбка отдельная, без верха, и носится с кофтой.",
        frozenset(("брюки", "джинс")): "Брюки и джинсы — оба штаны, которые "
            "надевают на ноги, но брюки бывают строгие из ткани для работы "
            "и праздников, а джинсы удобные, из плотной синей ткани с "
            "карманами для повседневной носки.",
        frozenset(("шарф", "платок")): "Шарф и платок — оба куски ткани для "
            "тепла и уюта, но шарф длинный и его обматывают вокруг шеи, а "
            "платок квадратный и накрывают им голову или плечи.",
        frozenset(("перчатки", "варежки")): "Перчатки и варежки — оба одежда "
            "для рук в холод, но у перчаток есть отделение для каждого "
            "пальца, они более ловкие, а у варежек один большой отсек, и "
            "они теплее.",
        frozenset(("туфли", "ботинки")): "Туфли и ботинки — оба обувь, но "
            "туфли лёгкие, нарядные, часто на каблуке, их носят в помещении "
            "и на праздник, а ботинки выше, прочнее и подходят для улицы и "
            "холодной погоды.",
        frozenset(("платье", "костюм")): "Платье и костюм — оба нарядная "
            "одежда для торжества, но платье женское, цельное, длинное, а "
            "костюм мужской, из пиджака и брюк.",
        frozenset(("яблоко", "банан")): "Яблоко и банан — оба сладкие "
            "фрукты, но яблоко круглое, твёрдое, растёт на дереве в саду и "
            "хрустит, а банан длинный, мягкий, растёт гроздью в тёплых "
            "краях и легко чистится.",
        frozenset(("яблоко", "апельсин")): "Яблоко и апельсин — оба сочные "
            "фрукты, но яблоко с гладкой кожурой, твёрдое, а апельсин "
            "оранжевый, с толстой коркой и дольками внутри.",
        frozenset(("апельсин", "мандарин")): "Апельсин и мандарин — оба "
            "цитрусовые фрукты оранжевого цвета, но апельсин крупнее и "
            "кислее, а мандарин меньше, слаще и легче чистится.",
        frozenset(("лимон", "апельсин")): "Лимон и апельсин — оба цитрусовые "
            "фрукты с толстой кожурой, но лимон жёлтый и очень кислый, а "
            "апельсин оранжевый и сладкий.",
        frozenset(("арбуз", "дыня")): "Арбуз и дыня — оба большие сладкие "
            "бахчевые ягоды, но арбуз снаружи полосатый, а внутри красный и "
            "водянистый, а дыня жёлтая, с плотной сладкой мякотью.",
        frozenset(("виноград", "слива")): "Виноград и слива — оба сочные "
            "фрукты с косточкой или косточками, но виноград растёт гроздью "
            "из мелких ягодок, а слива отдельная, синяя или жёлтая, с "
            "одной косточкой.",
        frozenset(("клубника", "малина")): "Клубника и малина — оба сладкие "
            "ягоды с пупырышками, но клубника крупная, красная, с зелёным "
            "хвостиком, а малина маленькая, нежная и растёт на кусте.",
        frozenset(("кит", "дельфин")): "Кит и дельфин — оба морские "
            "млекопитающие, которые дышат воздухом и кормят детёнышей "
            "молоком, но кит огромный и плавает медленно, а дельфин меньше, "
            "быстрый, умный и любит выпрыгивать из воды.",
        frozenset(("гусь", "утка")): "Гусь и утка — оба водоплавающие "
            "птицы, но гусь крупнее, с длинной шеей, ходит по земле и "
            "щиплет траву, а утка меньше, с короткой шеей, хорошо ныряет и "
            "ищет еду в воде.",
        frozenset(("гусь", "лебедь")): "Гусь и лебедь — оба большие "
            "водоплавающие птицы с длинной шеей, но гусь серый, с коротким "
            "клювом, а лебедь белый, с длинной изогнутой шеей и считается "
            "красивой птицей.",
        frozenset(("корова", "бык")): "Корова и бык — оба крупные домашние "
            "животные, но корова даёт молоко и спокойная, а бык сильнее, "
            "часто с рогами и используется для работы или мяса.",
        frozenset(("овца", "коза")): "Овца и коза — оба домашние животные, "
            "которых разводят за шерсть и молоко, но овца покрыта густой "
            "шерстью, из которой делают пряжу, а коза более подвижная, "
            "любит щипать кусты и даёт меньше шерсти.",
        frozenset(("осёл", "лошадь")): "Осёл и лошадь — оба копытные "
            "животные, на которых ездят и возят грузы, но осёл меньше, "
            "выносливый и упрямый, а лошадь крупная, быстрая и красиво "
            "бегает.",
        frozenset(("почтальон", "курьер")): "Почтальон и курьер — оба "
            "доставляют письма и посылки, но почтальон носит почту по "
            "маршруту пешком или на велосипеде по домам, а курьер привозит "
            "заказ быстро на машине или мотоцикле к нужному адресу.",
        frozenset(("водитель", "шофёр")): "Водитель и шофёр — оба управляют "
            "машиной, это почти одно и то же, но слово шофёр чаще говорят "
            "о профессионале, который везёт пассажиров или груз.",
        frozenset(("капитан", "матрос")): "Капитан и матрос — оба работают "
            "на корабле, но капитан главный: он ведёт судно и принимает "
            "решения, а матрос выполняет работы на палубе и в команде.",
        frozenset(("повар", "кондитер")): "Повар и кондитер — оба готовят "
            "еду, но повар варит и жарит основные блюда в столовой или "
            "ресторане, а кондитер печёт торты, пирожные и делает сладости.",
        frozenset(("сапожник", "портн")): "Сапожник и портной — оба "
            "мастера по ремонту и изготовлению вещей, но сапожник чинит и "
            "шьёт обувь, а портной шьёт и подгоняет одежду.",
        frozenset(("столяр", "плотник")): "Столяр и плотник — оба работают "
            "с деревом, но столяр делает из дерева мебель и точные детали, "
            "а плотник строит дома, крыши и грубые конструкции из брёвен.",
        frozenset(("маляр", "кровельщик")): "Маляр и кровельщик — оба "
            "строители, но маляр красит стены и покрывает их краской, а "
            "кровельщик покрывает крыши домов материалом от дождя.",
        frozenset(("сварщик", "кузнец")): "Сварщик и кузнец — оба работают "
            "с металлом, но сварщик соединяет металлические детали сварочным "
            "аппаратом, а кузнец нагревает металл в горне и куёт его "
            "молотом.",
        frozenset(("книга", "газета")): "Книга и газета — обе печатные "
            "издания, но книга — цельное произведение с историей или наукой, "
            "которую читают долго, а газета тонкая, с новостями за сегодня "
            "и выходит каждый день или неделю.",
        frozenset(("письмо", "открытка")): "Письмо и открытка — оба послания "
            "на бумаге, отправляемые по почте, но письмо в конверте с "
            "длинным текстом, а открытка с картинкой и коротким поздравлением.",
        frozenset(("альбом", "блокнот")): "Альбом и блокнот — оба тетради "
            "из листов бумаги, но в альбоме рисуют красками и карандашом, а "
            "в блокнот записывают заметки, мысли и списки дел.",
        frozenset(("фломастер", "мел")): "Фломастер и мел — оба пишут, но "
            "фломастер оставляет яркий след чернилами на бумаге, а мел "
            "белый, пишет на доске и легко стирается.",
        frozenset(("кисть", "карандаш")): "Кисть и карандаш — оба "
            "инструменты для рисования, но кистью рисуют красками, окуная "
            "в краску, а карандашом чертят грифелем, который можно стереть.",
        frozenset(("линейка", "циркуль")): "Линейка и циркуль — оба "
            "инструменты для черчения, но линейкой чертят прямые линии и "
            "измеряют длину, а циркулем рисуют круги и окружности.",
        frozenset(("пенал", "портфель")): "Пенал и портфель — оба хранят "
            "школьные вещи, но пенал небольшой, в нём лежат ручки, карандаши "
            "и ластик, а портфель большой, в него складывают тетради, книги "
            "и пенал.",
        frozenset(("борщ", "суп")): "Борщ и суп — оба жидкие горячие блюда, "
            "но борщ — особый украинский суп со свёклой, а суп может быть "
            "любым: овощным, мясным, молочным, и варится по-разному.",
        frozenset(("пельмени", "вареники")): "Пельмени и вареники — оба "
            "тесто с начинкой внутри, но пельмени с мясом, их варят и подают "
            "с бульоном или маслом, а вареники с творогом, ягодами или "
            "картошкой, и они сладкие или с солью.",
        frozenset(("вареники", "голубц")): "Вареники и голубцы — оба "
            "блюда с начинкой, но у вареников начинка в тесте, а у голубцов "
            "фарш завёрнут в капустные листья и тушится в соусе.",
        frozenset(("хлеб", "батон")): "Хлеб и батон — оба изделия из "
            "пшеничной муки, но хлеб может быть круглым или буханкой, "
            "кирпичиком, а батон продолговатый, с надрезами сверху и "
            "нарезается на ломтики.",
        frozenset(("пряник", "кекс")): "Пряник и кекс — оба сладкая выпечка "
            "из теста, но пряник плоский, пряный, с глазурью и узором, а "
            "кекс рыхлый, высокий, с изюмом или орехами внутри.",
        frozenset(("блин", "оладьи")): "Блин и оладьи — оба жареные лепёшки "
            "из теста на сковороде, но блин тонкий, широкий и его можно "
            "сворачивать с начинкой, а оладьи толстые, пухлые и маленькие.",
        frozenset(("молоток", "топор")): "Молоток и топор — оба ручные "
            "инструменты с рукояткой, но молотком забивают гвозди и стучат, "
            "а топором рубят дрова и раскалывают дерево.",
        frozenset(("гвоздь", "шуруп")): "Гвоздь и шуруп — оба крепёжные "
            "металлические изделия, но гвоздь гладкий, его забивают молотком, "
            "а шуруп с резьбой завинчивают отвёрткой, и держится он крепче.",
        frozenset(("пила", "топор")): "Пила и топор — оба инструменты для "
            "работы с деревом, но пила тонкая, с зубчиками, и ей распиливают "
            "доски на части, а топором рубят и раскалывают.",
        frozenset(("лопата", "грабли")): "Лопата и грабли — оба садовые "
            "инструменты с длинной рукояткой, но лопатой копают землю и "
            "перекладывают грунт, а граблями с зубьями разравнивают землю "
            "и собирают листья.",
        frozenset(("ведро", "лейка")): "Ведро и лейка — оба сосуды для "
            "воды, но ведро с ручкой и открытым верхом, им носят воду, а у "
            "лейки носик с отверстиями, и ею поливают растения.",
        frozenset(("труба", "шланг")): "Труба и шланг — оба длинные полые "
            "изделия, по которым течёт вода, но труба жёсткая, металлическая "
            "или пластиковая, а шланг гибкий, резиновый, и его можно тянуть "
            "по земле.",
        frozenset(("снег", "лёд")): "Снег и лёд — оба замёрзшая вода, но "
            "снег — мягкие пушистые снежинки, а лёд — твёрдый, гладкий и "
            "прозрачный, по нему можно ходить.",
        frozenset(("дождь", "град")): "Дождь и град — оба осадки из облаков, "
            "но дождь — капли воды, мягкие и тёплые, а град — твёрдые "
            "льдинки, которые падают при грозе и бывают опасны.",
        frozenset(("ветер", "буря")): "Ветер и буря — оба движение воздуха, "
            "но ветер обычный, лёгкий или умеренный, а буря — очень сильный "
            "ветер со штормом, который ломает деревья и поднимает волны.",
        frozenset(("туман", "дождь")): "Туман и дождь — оба вода из воздуха, "
            "но туман — скопление мелких капелек у земли, а дождь — капли, "
            "падающие вниз сверху.",
        frozenset(("утро", "день")): "Утро и день — оба светлые части суток, "
            "но утро — начало дня, когда встаёт солнце, а день — середина, "
            "когда солнце стоит высоко и светло.",
        frozenset(("вечер", "ночь")): "Вечер и ночь — оба тёмные части "
            "суток, но вечер наступает, когда солнце садится, а ночь — "
            "поздняя темнота, когда все спят.",
        frozenset(("лето", "осень")): "Лето и осень — оба времена года, но "
            "лето самое тёплое, с длинными днями и созреванием плодов, а "
            "осень идёт после него, когда холодает, желтеют листья и идут "
            "дожди.",
        frozenset(("зима", "весна")): "Зима и весна — оба времена года, но "
            "зима холодная, со снегом и морозами, а весна идёт после неё, "
            "когда тает снег, теплеет и всё расцветает.",
        frozenset(("облако", "туча")): "Облако и туча — оба скопления водяных "
            "капель в небе, но облако белое, лёгкое и светлое, а туча тёмная, "
            "большая и обычно приносит грозу или дождь.",
        frozenset(("гроза", "дождь")): "Гроза и дождь — оба явления с водой, "
            "но гроза — это дождь с громом и молнией, бывает сильной и "
            "короткой, а дождь — просто капли воды без грома, может идти "
            "долго.",
        frozenset(("рассвет", "закат")): "Рассвет и закат — оба моменты "
            "смены дня и ночи, но рассвет — утро, когда солнце всходит и "
            "светлеет, а закат — вечер, когда солнце садится и темнеет.",
        frozenset(("сумерки", "рассвет")): "Сумерки и рассвет — оба "
            "промежуточное время между днём и ночью, но сумерки наступают "
            "вечером, когда темнеет, а рассвет утром, когда начинает светать.",
        frozenset(("аквариум", "террариум")): "Аквариум и террариум — оба "
            "стеклянные ёмкости для содержания живых существ, но в аквариуме "
            "держат рыб и водные растения, а в террариуме — ящериц, змей и "
            "сухопутных животных.",
        frozenset(("чердак", "подвал")): "Чердак и подвал — оба хозяйственные "
            "помещения дома, но чердак под крышей, сухой, и там хранят старые "
            "вещи, а подвал под землёй, прохладный, и там держат заготовки.",
        frozenset(("балкон", "крыльцо")): "Балкон и крыльцо — оба площадки "
            "при доме, но балкон наверху, пристроенный к стене квартиры, а "
            "крыльцо внизу у входа, с лесенкой и навесом.",
        frozenset(("гараж", "сарай")): "Гараж и сарай — оба постройки во "
            "дворе, но в гараже хранят машину, а в сарае держат инструменты, "
            "дрова или корм для животных.",
        frozenset(("вода", "сок")): "Вода и сок — оба напитки, но вода "
            "прозрачная, без вкуса и утоляет жажду, а сок сладкий, "
            "выжатый из фруктов или ягод, и в нём есть витамины.",
        frozenset(("квас", "лимонад")): "Квас и лимонад — оба прохладные "
            "напитки, но квас делают из хлеба с закваской, он слегка "
            "кисловатый и газированный, а лимонад сладкий, с лимоном и "
            "газировкой, как шипучий напиток.",
        frozenset(("компот", "морс")): "Компот и морс — оба напитки из "
            "ягод и фруктов, но компот варят из сухофруктов или свежих "
            "ягод с сахаром, а морс делают из ягод, растирая их с водой и "
            "сахаром.",
        frozenset(("шахмат", "шашки")): "Шахматы и шашки — обе настольные "
            "игры на клетчатой доске, но в шахматы играют разными фигурами с "
            "ходом у каждого, а в шашки простыми шашками, которые ходят "
            "по диагонали.",
        frozenset(("самокат", "велосипед")): "Самокат и велосипед — оба "
            "двухколёсное средство передвижения, но на самокате отталкиваются "
            "ногой и едут стоя, а на велосипеде крутят педали и едут сидя.",
        frozenset(("мяч", "кукла")): "Мяч и кукла — обе детские игрушки, но "
            "мяч круглый, в него играют, кидая и пиная его, а кукла похожа "
            "на человечка, её наряжают, кормят и укладывают спать.",
        frozenset(("секунда", "минута")): "Секунда и минута — обе единицы "
            "измерения времени, но секунда самая маленькая, а минута состоит "
            "из шестидесяти секунд и длится дольше.",
        frozenset(("минута", "часы")): "Минута и час — обе единицы времени, "
            "но минута короткая, в часе шестьдесят минут, и час длится "
            "намного дольше.",
        frozenset(("часы", "день")): "Час и день — обе единицы времени, но "
            "час короткий, в сутках двадцать четыре часа, а день — это вся "
            "светлая часть суток или целые сутки.",
        frozenset(("день", "неделя")): "День и неделя — обе единицы времени, "
            "но день — это одни сутки, а неделя состоит из семи дней и "
            "длится дольше.",
        frozenset(("неделя", "месяц")): "Неделя и месяц — обе единицы "
            "времени, но неделя из семи дней, а в месяце около четырёх "
            "недель, и месяц длится дольше.",
        frozenset(("месяц", "год")): "Месяц и год — обе единицы времени, но "
            "месяц короче, в году двенадцать месяцев, и год длится намного "
            "дольше.",
        frozenset(("год", "век")): "Год и век — обе единицы времени, но год "
            "длится двенадцать месяцев, а век — это сто лет, и он длится "
            "гораздо дольше.",
        frozenset(("век", "тысячелет")): "Век и тысячелетие — обе большие "
            "единицы времени, но век — это сто лет, а тысячелетие — тысяча "
            "лет, десять веков.",
        frozenset(("круг", "квадрат")): "Круг и квадрат — обе плоские "
            "фигуры, но круг без углов, с ровной окружностью, а у квадрата "
            "четыре прямых угла и четыре равные стороны.",
        frozenset(("квадрат", "прямоугольник")): "Квадрат и прямоугольник — "
            "оба четырёхугольники с прямыми углами, но у квадрата все стороны "
            "равны, а у прямоугольника противоположные стороны равны, но "
            "длинные и короткие.",
        frozenset(("треугольник", "ромб")): "Треугольник и ромб — обе плоские "
            "геометрические фигуры, но у треугольника три стороны и три угла, "
            "а у ромба четыре равные стороны и он похож на перекошенный "
            "квадрат.",
        frozenset(("шар", "куб")): "Шар и куб — обе объёмные фигуры, но шар "
            "круглый со всех сторон и катится, а куб с шестью квадратными "
            "гранями и стоит на месте на грани.",
        frozenset(("овал", "круг")): "Овал и круг — обе округлые плоские "
            "фигуры, но круг идеально ровный, а овал вытянутый, как "
            "растянутый круг.",
        frozenset(("терапевт", "хирург")): "Терапевт и хирург — оба врачи, "
            "но терапевт лечит лекарствами и обследует больных, а хирург "
            "проводит операции и лечит с помощью хирургических инструментов.",
        frozenset(("стоматолог", "окулист")): "Стоматолог и окулист — оба "
            "врачи узких специальностей, но стоматолог лечит зубы и дёсны, "
            "а окулист проверяет зрение и лечит глаза.",
        frozenset(("врач", "ветеринар")): "Врач и ветеринар — оба лечат, но "
            "врач лечит людей, а ветеринар лечит животных: кошек, собак и "
            "других питомцев.",
        frozenset(("учитель", "тренер")): "Учитель и тренер — оба обучают, но "
            "учитель преподаёт в школе знания и школьные предметы, а тренер "
            "тренирует спортсменов и учит их соревноваться.",
        frozenset(("полицейск", "военн")): "Полицейский и военный — оба "
            "служат в форме и защищают порядок, но полицейский следит за "
            "законом в городе и ловит нарушителей, а военный служит в армии "
            "и защищает страну от внешней опасности.",
        frozenset(("солдат", "офицер")): "Солдат и офицер — оба военные, но "
            "солдат выполняет приказы и несёт службу в строю, а офицер "
            "командует, отдаёт приказы и имеет высшее звание.",
        frozenset(("директор", "учитель")): "Директор и учитель — оба "
            "работают в школе, но директор руководит всей школой и учителями, "
            "а учитель ведёт уроки и учит учеников.",
        frozenset(("микроволновка", "духовка")): "Микроволновка и духовка — "
            "оба приборы для готовки еды с нагревом, но микроволновка "
            "быстро разогревает готовую еду, а духовка печёт и пропекает "
            "блюда при высокой температуре дольше.",
        frozenset(("плита", "духовка")): "Плита и духовка — оба кухонные "
            "приборы для готовки, но плита варит и жарит на конфорках сверху, "
            "а духовка печёт и запекает блюда во внутренней камере.",
        frozenset(("чайник", "кофемашина")): "Чайник и кофемашина — оба "
            "приборы для горячих напитков, но чайник кипятит воду, а "
            "кофемашина варит кофе из молотых зёрен.",
        frozenset(("тостер", "микроволновка")): "Тостер и микроволновка — "
            "оба бытовые приборы, но тостер поджаривает хлеб до хрустящей "
            "корочки, а микроволновка разогревает разнообразную еду.",
        frozenset(("холодильник", "посудомойка")): "Холодильник и посудомойка "
            "— оба кухонные приборы, но холодильник охлаждает и хранит "
            "продукты, а посудомойка моет грязную посуду водой с моющим "
            "средством.",
        frozenset(("пустыня", "степь")): "Пустыня и степь — обе безлесные "
            "равнины, но в пустыне очень сухо, мало дождя, песок и почти "
            "нет растительности, а в степи растёт трава и бывает больше "
            "влаги.",
        frozenset(("тундра", "тайга")): "Тундра и тайга — оба северные "
            "природные зоны, но в тундре холодно, мало деревьев и вечная "
            "мерзлота, а в тайге густые хвойные леса из елей и сосен.",
        frozenset(("тайга", "лес")): "Тайга и лес — оба территории с "
            "деревьями, но тайга — огромный хвойный лес на севере, а лес "
            "может быть и берёзовым, лиственным или смешанным.",
        frozenset(("лес", "луг")): "Лес и луг — обе природные зоны с "
            "растениями, но в лесу густые деревья и тень, а луг — открытая "
            "поляна с травой, цветами и солнцем.",
        frozenset(("болото", "луг")): "Болото и луг — обе территории с "
            "травой, но болото влажное, топкое, с водой и мохом, а луг "
            "сухой луг, где растёт трава и пасутся животные.",
        frozenset(("равнина", "плато")): "Равнина и плато — обе относительно "
            "ровные поверхности земли, но равнина лежит низко и гладко, а "
            "плато приподнято высоко и похоже на плоский стол в горах.",
        frozenset(("овраг", "холм")): "Овраг и холм — оба неровности земной "
            "поверхности, но овраг — это углубление, овраг-выемка в земле, "
            "а холм — возвышение, выпуклая горка.",
        frozenset(("степь", "саванна")): "Степь и саванна — обе равнины с "
            "травой, но степь находится в умеренном климате и холодная "
            "зимой, а саванна в тёплом климате, где растут отдельные "
            "деревья и живут крупные животные.",
        frozenset(("лук", "чеснок")): "Лук и чеснок — оба луковичные овощи "
            "с резким запахом, но лук круглый или овальный со слоями, а "
            "чеснок состоит из зубчиков и острее на вкус.",
        frozenset(("огурец", "помидор")): "Огурец и помидор — оба сочные "
            "овощи с грядки, но огурец зелёный, удлинённый, хрустящий и "
            "свежий на вкус, а помидор круглый, красный и сладковатый.",
        frozenset(("фасоль", "горох")): "Фасоль и горох — оба бобовые "
            "растения со стручками и семенами внутри, но горох круглый и "
            "зелёный, а фасоль бывает белой, красной и продолговатой.",
        frozenset(("редис", "морковь")): "Редис и морковь — оба корнеплоды, "
            "растущие в земле, но редис круглый или овальный, красный и "
            "острый, а морковь длинная, оранжевая и сладкая.",
        frozenset(("кабачок", "тыква")): "Кабачок и тыква — оба крупные "
            "бахчевые овощи с плотной мякотью, но кабачок продолговатый, "
            "зелёный и нежный, а тыква круглая, оранжевая и сладкая на вкус.",
        frozenset(("метро", "электричка")): "Метро и электричка — оба "
            "рельсовый транспорт, но метро ходит под землёй по городу и "
            "останавливается часто, а электричка возит людей между городами "
            "и пригородами на дальние расстояния.",
        frozenset(("поезд", "электричка")): "Поезд и электричка — оба "
            "движутся по железной дороге, но поезд дальнего следования везёт "
            "пассажиров между городами, а электричка курсирует в пригород "
            "и обратно с частыми остановками.",
        frozenset(("автобус", "маршрутка")): "Автобус и маршрутка — оба "
            "городской пассажирский транспорт, но автобус большой, ходит по "
            "расписанию и вмещает много людей, а маршрутка меньше, быстрее и "
            "перевозит меньше пассажиров.",
        frozenset(("такси", "маршрутка")): "Такси и маршрутка — оба возят "
            "пассажиров по городу, но такси едет прямо до нужного адреса по "
            "одному заказу, а маршрутка ходит по маршруту с остановками.",
        frozenset(("вокзал", "стан")): "Вокзал и станция — оба места, где "
            "останавливается поезд, но вокзал — большой железнодорожный "
            "узел с залом ожидания, а станция — остановочный пункт на "
            "дороге, обычно проще.",
        frozenset(("стул", "табурет")): "Стул и табурет — оба сиденья, но "
            "у стула есть спинка, на которую опираться, а табурет — просто "
            "сиденье на ножках без спинки.",
        frozenset(("стул", "кресло")): "Стул и кресло — оба сиденья со "
            "спинкой, но кресло больше, мягче и с подлокотниками, а стул "
            "жёсткий и без ручек.",
        frozenset(("диван", "кровать")): "Диван и кровать — оба места, где "
            "спят, но кровать только для сна, а на диване днём сидят, а "
            "вечером раскладывают его в спальное место.",
        frozenset(("шкаф", "комод")): "Шкаф и комод — оба для хранения "
            "вещей, но шкаф высокий с полками и дверцами, а комод — низкий "
            "ящиками, выдвигающимися наружу.",
        frozenset(("ручка", "карандаш")): "Ручка и карандаш — оба пишут, но "
            "ручка пишет чернилами и не стирается, а карандаш пишет "
            "грифелем, и надпись можно стереть ластиком.",
        frozenset(("ручка", "фломастер")): "Ручка и фломастер — оба "
            "оставляют след на бумаге, но ручка пишет чернилами тонкой "
            "линией, а фломастер рисует ярким толстым следом на основе "
            "краски.",
        frozenset(("тетрадь", "блокнот")): "Тетрадь и блокнот — оба "
            "собраны из листов бумаги для записей, но тетрадь в линию или "
            "клетку для уроков, а блокнот — для заметок и можно отрывать "
            "листы.",
        frozenset(("тетрадь", "альбом")): "Тетрадь и альбом — оба из "
            "бумажных листов, но в тетради пишут, а в альбоме рисуют на "
            "плотной бумаге.",
        frozenset(("портфель", "рюкзак")): "Портфель и рюкзак — оба сумки "
            "для книг и вещей, но портфель носят в руке или на плече, а "
            "рюкзак — на спине за лямки.",
        frozenset(("доска", "мел")): "Доска и мел — оба нужны для письма в "
            "классе, но доска — гладкое место, где пишут, а мел — палочка, "
            "которой пишут на доске.",
        frozenset(("куртка", "пальто")): "Куртка и пальто — оба верхняя "
            "одежда для защиты от холода, но куртка короче, спортивнее и "
            "удобна для движения, а пальто длинное и более нарядное.",
        frozenset(("шапка", "кепка")): "Шапка и кепка — оба носят на "
            "голове, но шапка вязаная, тёплая и закрывает уши зимой, а "
            "кепка лёгкая с козырьком и защищает от солнца.",
        frozenset(("перчатки", "варежки")): "Перчатки и варежки — оба "
            "одевают на руки в холод, но в перчатках каждый палец отдельно, "
            "а в варежках все пальцы вместе и в них теплее, но неудобнее.",
        frozenset(("рубашка", "футболка")): "Рубашка и футболка — оба "
            "одевают на верх тела, но рубашка с пуговицами и воротником, а "
            "футболка — мягкая, без пуговиц и с короткими рукавами.",
        frozenset(("платье", "юбка")): "Платье и юбка — оба женская одежда, "
            "но платье целиком закрывает верх и низ, а юбка — только нижняя "
            "часть, без верха.",
        frozenset(("брюки", "джинс")): "Брюки и джинсы — оба одежда для "
            "ног с двумя штанинами, но джинсы сшиты из плотной джинсовой "
            "ткани, а обычные брюки бывают из костюмной или лёгкой ткани.",
        frozenset(("брюки", "штан")): "Брюки и штаны — оба одежда для ног "
            "с двумя штанинами, это почти одно и то же, но «брюки» звучит "
            "более нарядно, а «штаны» — по-простому.",
        frozenset(("ботинки", "сапоги")): "Ботинки и сапоги — оба обувь "
            "для холодной погоды, но ботинки закрывают ступню и немного "
            "голень, а сапоги поднимаются высоко вверх по ноге.",
        frozenset(("ботинки", "туфли")): "Ботинки и туфли — оба обувь, "
            "но ботинки высокие, тёплые и на шнурках для улицы, а туфли "
            "низкие, лёгкие и нарядные.",
        frozenset(("молоток", "топор")): "Молоток и топор — оба ударные "
            "инструменты с ручкой, но молотком забивают гвозди бойком, а "
            "топором рубят дерево острым лезвием.",
        frozenset(("гвоздь", "шуруп")): "Гвоздь и шуруп — оба крепёж из "
            "металла, но гвоздь гладкий и его забивают молотком, а шуруп с "
            "резьбой и вкручивают отвёрткой.",
        frozenset(("гайка", "болт")): "Гайка и болт — оба крепёж с резьбой, "
            "но болт — стержень с головкой, а гайка — кольцо с резьбой "
            "внутри, которое навинчивают на болт.",
        frozenset(("ключ", "отвёртка")): "Ключ и отвёртка — оба инструменты "
            "для работы с крепёжом, но ключом закручивают гайки и болты, а "
            "отвёрткой — шурупы и винты.",
        frozenset(("пила", "топор")): "Пила и топор — оба инструменты для "
            "работы с деревом, но пила пилит ровно зубьями, а топор рубит и "
            "колет ударом лезвия.",
        frozenset(("лопата", "грабли")): "Лопата и грабли — оба садовые "
            "инструменты на длинной ручке, но лопатой копают и переворачивают "
            "землю, а граблями разравнивают её и собирают листья.",
        frozenset(("плотник", "столяр")): "Плотник и столяр — оба "
            "мастера по дереву, но плотник строит дома и делает грубые "
            "работы, а столяр делает мебель и тонкие изделия.",
        frozenset(("рыбак", "охотник")): "Рыбак и охотник — оба добывают "
            "пищу на природе, но рыбак ловит рыбу в воде удочкой или сетью, "
            "а охотник выслеживает зверей в лесу.",
        frozenset(("корабль", "пароход")): "Корабль и пароход — оба большие "
            "водные суда, но корабль — общее название судна, а пароход — "
            "судно, движущееся с помощью парового двигателя и колёс.",
        frozenset(("катер", "лодка")): "Катер и лодка — оба небольшие "
            "судна для воды, но катер имеет мотор и движется быстро, а "
            "лодка обычно гребут вёслами или плывёт медленно.",
        frozenset(("машина", "грузовик")): "Машина и грузовик — оба "
            "автомобили с мотором и колёсами, но машина возит людей, а "
            "грузовик — большая машина для перевозки тяжестей и грузов.",
        frozenset(("экскаватор", "бульдозер")): "Экскаватор и бульдозер — "
            "оба большие строительные машины, но экскаватор копает землю "
            "ковшом, а бульдозер толкает и ровняет грунт ножом спереди.",
        frozenset(("самолёт", "ракета")): "Самолёт и ракета — оба летают "
            "высоко, но самолёт с крыльями летит на двигателях в воздухе, "
            "а ракета с реактивным двигателем летит очень высоко, в космос.",
        frozenset(("пилот", "лётчик")): "Пилот и лётчик — оба управляют "
            "самолётом в воздухе, это почти одно и то же, но «лётчик» — "
            "русское слово, а «пилот» — международное и звучит официальнее.",
        frozenset(("вчера", "сегодня")): "Вчера и сегодня — оба дни вокруг "
            "настоящего момента, но вчера — день, который уже прошёл, а "
            "сегодня — день, который идёт сейчас.",
        frozenset(("сегодня", "завтра")): "Сегодня и завтра — оба дни "
            "вокруг настоящего момента, но сегодня — день, который идёт "
            "сейчас, а завтра — день, который будет после этой ночи.",
        frozenset(("сутки", "неделя")): "Сутки и неделя — оба единицы "
            "времени, но сутки — это день и ночь вместе, двадцать четыре "
            "часа, а неделя — семь суток подряд.",
        frozenset(("видеокарта", "процессор")): "Процессор и видеокарта — оба "
            "считают, но по-разному: процессор выполняет любые команды по "
            "очереди и хорош в общих задачах, тогда как видеокарта делает "
            "тысячи простых операций сразу и нужна для картинки и нейросетей.",
        frozenset(("wi-fi", "интернет")): "Интернет и wifi (Wi-Fi) — не одно "
            "и то же, хотя их часто путают. Общее: оба нужны, чтобы устройство "
            "выходило в сеть. Различие: интернет — сеть сетей с адресами во всём "
            "мире, тогда как wifi — лишь способ подключить устройство к этой "
            "сети по радио, без провода.",
        frozenset(("ssd", "жёсткий диск")): "Жесткий диск и SSD (ssd) хранят "
            "файлы, и в этом их общее. Различие: жёсткий диск читает данные с "
            "вращающихся пластин, тогда как SSD держит их в микросхемах памяти — "
            "быстрее, тише и дороже за тот же объём.",
        frozenset(("роутер", "модем")): "Роутер и модем стоят рядом и оба "
            "нужны для домашнего интернета. Различие: модем превращает сигнал "
            "линии в цифровые данные, тогда как роутер раздаёт этот интернет "
            "между устройствами дома и связывает их в одну сеть.",
        frozenset(("сайт", "применен")): "Сайт и приложение дают одну услугу "
            "по-разному: сайт открывается в браузере по адресу и не требует "
            "установки, тогда как приложение ставится на устройство и работает "
            "само, быстрее и с доступом к его возможностям.",
        frozenset(("сайт", "приложен")): "Сайт и приложение дают одну услугу "
            "по-разному: сайт открывается в браузере по адресу и не требует "
            "установки, тогда как приложение ставится на устройство и работает "
            "само, быстрее и с доступом к его возможностям.",
        frozenset(("монитор", "телевизор")): "Монитор и телевизор показывают "
            "картинку — это их общее. Различие: монитор — экран для работы с "
            "компьютером вблизи, тогда как телевизор рассчитан на просмотр с "
            "расстояния и обычно имеет свой тюнер и громкий звук.",
        frozenset(("ноутбук", "планшет")): "Ноутбук и планшет — переносные "
            "устройства, но работают по-разному: ноутбук — полноценный "
            "компьютер с клавиатурой и своей системой, тогда как планшет "
            "управляется пальцем по сенсорному экрану и проще.",
        frozenset(("гром", "молн")): "Гром и молния — оба явления грозы, "
            "но молния — это яркая вспышка света от искры в небе, а гром — "
            "громкий звук, который слышно после вспышки.",
        frozenset(("гроза", "буря")): "Гроза и буря — оба ненастье с сильным "
            "ветром, но гроза с громом, молниями и дождём, а буря — сильный "
            "ветер, который всё ломает и несёт.",
        frozenset(("ураган", "буря")): "Ураган и буря — оба очень сильный "
            "ветер, но буря — сильный ветер, а ураган — ещё сильнее, кружит "
            "и разрушает дома и деревья.",
        frozenset(("дождь", "ливень")): "Дождь и ливень — оба вода, "
            "падающая с неба каплями, но дождь может быть небольшим и "
            "тихим, а ливень — очень сильный и быстрый дождь.",
        frozenset(("река", "пруд")): "Река и пруд — оба водоёмы с водой, "
            "но река течёт и несёт воду вдаль, а пруд — стоячая вода без "
            "течения, часто рукотворный.",
        frozenset(("ручей", "река")): "Ручей и река — оба потоки воды, "
            "но ручей маленький и узкий, через него можно перешагнуть, а "
            "река широкая и глубокая, по ней плывут лодки.",
        frozenset(("болото", "овраг")): "Болото и овраг — оба неровные "
            "участки земли, но болото — топкая мокрая низина с водой и "
            "мхом, а овраг — глубокая выемка в земле, размытая водой.",
        frozenset(("пещера", "овраг")): "Пещера и овраг — оба углубления "
            "в земле, но пещера — полость в горе или скале с ходами внутрь, "
            "а овраг — открытая выемка на поверхности, размытая дождём.",
        frozenset(("собака", "волк")): "Собака и волк — оба хищники из "
            "семейства псовых, но собака живёт с человеком и ручная, а волк "
            "дикий, живёт в лесу и воет на луну.",
        frozenset(("слон", "носорог")): "Слон и носорог — оба очень "
            "крупные животные, но у слона длинный хобот и уши, а у носорога "
            "один или два рога на морде.",
        frozenset(("дельфин", "тюлень")): "Дельфин и тюлень — оба живут в "
            "море и дышат воздухом, но дельфин плавает быстро и умный, а "
            "тюлень неуклюжий на суше и лежит на льду или берегу.",
        frozenset(("крокодил", "акула")): "Крокодил и акула — оба опасные "
            "хищники с острыми зубами, но крокодил живёт в реках и "
            "дышит лёгкими, а акула — рыба, живущая в океане и дышащая жабрами.",
        frozenset(("орёл", "сокол")): "Орёл и сокол — оба крупные хищные "
            "птицы, но орёл большой с широкими крыльями и парит высоко, а "
            "сокол быстрее и ловит добычу в пикирующем полёте.",
        frozenset(("орёл", "ястреб")): "Орёл и ястреб — оба хищные птицы, "
            "но орёл крупный и парит высоко над горами, а ястреб меньше, "
            "быстро летает среди леса и охотится на мелких зверей.",
        frozenset(("ворона", "сорока")): "Ворона и сорока — оба чёрно-"
            "белые птицы из семейства врановых, но ворона крупная и серая "
            "с чёрным, а сорока поменьше с длинным хвостом и белым боком.",
        frozenset(("вороб", "голубь")): "Воробей и голубь — оба "
            "городские птицы, но воробей маленький и коричневый, а голубь "
            "крупнее и серо-сизый.",
        frozenset(("белка", "заяц")): "Белка и заяц — оба лесные звери, "
            "но белка живёт на дереве, прыгает и грызёт орехи, а заяц "
            "быстро бегает по земле и ест траву.",
        frozenset(("ёж", "ёжик")): "Ёж и ёжик — это одно и то же животное "
            "с колючками на спине, просто «ёжик» — ласковое название ежа.",
        frozenset(("сова", "филин")): "Сова и филин — оба ночные хищные "
            "птицы с большими глазами, но филин крупнее совы и с ушными "
            "пучками перьев на голове.",
        frozenset(("хомяк", "крыса")): "Хомяк и крыса — оба грызуны с "
            "острыми зубами, но хомяк пухлый, с коротким хвостом и запасом "
            "еды за щеками, а крыса проворная, с длинным хвостом.",
        frozenset(("ворона", "вороб")): "Ворона и воробей — оба городские "
            "птицы, но ворона крупная, чёрная и умная, а воробей маленький "
            "и серо-коричневый.",
        frozenset(("сумерки", "закат")): "Сумерки и закат — оба время, "
            "когда день заканчивается, но закат — когда солнце уходит за "
            "горизонт, а сумерки — полутьма после заката, перед ночью.",
        frozenset(("свет", "тень")): "Свет и тень — оба связаны с теплом "
            "от лампы или солнца, но свет яркий и освещает всё вокруг, а "
            "тень — тёмное место, которое появляется за предметом на свету.",
        frozenset(("звук", "эхо")): "Звук и эхо — оба то, что мы слышим, "
            "но звук — сам шум или голос, а эхо — отражённый звук, который "
            "возвращается к нам от стены или горы.",
        frozenset(("день", "сутки")): "День и сутки — оба единицы времени, "
            "но сутки — это день и ночь вместе, двадцать четыре часа, а "
            "день — только светлая часть суток.",
        frozenset(("часы", "сутки")): "Час и сутки — оба единицы времени, "
            "но час — шестьдесят минут, а сутки — двадцать четыре часа, "
            "то есть целые день и ночь.",
        frozenset(("рассвет", "утро")): "Рассвет и утро — оба начало дня, "
            "когда светает, но рассвет — момент, когда впервые видно солнце, "
            "а утро — время после рассвета до полудня.",
        frozenset(("закат", "вечер")): "Закат и вечер — оба конец дня, но "
            "закат — когда солнце уходит за горизонт, а вечер — время после "
            "заката до наступления ночи.",
        frozenset(("сутки", "месяц")): "Сутки и месяц — оба единицы "
            "времени, но сутки — это день и ночь, двадцать четыре часа, а "
            "месяц — около тридцати суток, примерно годовой отрезок.",
        frozenset(("блендер", "миксер")): "Блендер и миксер — оба кухонные "
            "приборы для перемешивания, но блендер режет и измельчает всё в "
            "пюре, а миксер взбивает и перемешивает жидкое и тесто.",
        frozenset(("лампа", "торшер")): "Лампа и торшер — оба дают свет, "
            "но лампа маленькая настольная или настенная, а торшер — "
            "напольный светильник на высокой ножке.",
        frozenset(("торшер", "люстра")): "Торшер и люстра — оба дают свет "
            "в комнате, но торшер стоит на полу на высокой ножке, а люстра "
            "подвешена к потолку и светит сверху на всю комнату.",
        frozenset(("стол", "комод")): "Стол и комод — оба предметы мебели, "
            "но за столом работают или едят на его столешнице, а комод "
            "служит для хранения вещей в ящиках.",
        frozenset(("утюг", "пылесос")): "Утюг и пылесос — оба электроприборы "
            "для уборки и ухода, но утюг нагревается и разглаживает одежду, "
            "а пылесос втягивает пыль и мусор с пола и ковров.",
        frozenset(("зеркало", "стекло")): "Зеркало и стекло — оба гладкие "
            "прозрачные или светлые поверхности, но в зеркале видно своё "
            "отражение, а в стекле — нет, так как стекло прозрачное.",
        frozenset(("ковёр", "пол")): "Ковёр и пол — оба поверхность, по "
            "которой ходят, но пол твёрдый и бывает из дерева или бетона, "
            "а ковёр — мягкое тканое покрытие, которое лежит на полу.",
        frozenset(("вишня", "слива")): "Вишня и слива — оба сочные "
            "фрукты с косточкой внутри, но вишня маленькая, красная и с "
            "кислинкой, а слива крупнее, синяя или жёлтая и слаще.",
        frozenset(("банан", "ананас")): "Банан и ананас — оба тропические "
            "сладкие фрукты, но банан длинный, жёлтый и мягкий, а ананас "
            "крупный, колючий снаружи и жёлтый внутри.",
        frozenset(("киви", "манго")): "Киви и манго — оба сладкие фрукты "
            "из тёплых стран, но киви маленький, зелёный и с пушистой "
            "коричневой шкуркой, а манго крупный, оранжево-жёлтый.",
        frozenset(("малина", "смородина")): "Малина и смородина — оба "
            "маленькие ягоды с куста, но малина мягкая, красная или жёлтая "
            "и с косточками, а смородина растёт гроздьями и бывает чёрной "
            "или красной.",
        frozenset(("картофель", "морковь")): "Картофель и морковь — оба "
            "корнеплоды, растущие в земле, но картофель круглый, коричневый "
            "и крахмалистый, а морковь длинная, оранжевая и сладкая.",
        frozenset(("перец", "огурец")): "Перец и огурец — оба сочные "
            "овощи с грядки, но перец сладкий и сочный с семенами внутри, "
            "бывает разных цветов, а огурец зелёный, длинный и хрустящий.",
        frozenset(("петрушка", "укроп")): "Петрушка и укроп — оба зелёные "
            "травы, которыми посыпают еду, но петрушка с плоскими листиками "
            "и нежным вкусом, а укроп с тонкими веточками и пахучими "
            "пушистыми листьями.",
        frozenset(("тыква", "дыня")): "Тыква и дыня — оба крупные плоды "
            "с плотной мякотью, но тыква оранжевая и используется как овощ "
            "в кашу и суп, а дыня сладкая ароматная ягода.",
        frozenset(("кондитер", "пекарь")): "Кондитер и пекарь — оба "
            "готовят из теста, но пекарь печёт хлеб, батоны и булки, а "
            "кондитер делает торты, пирожные и сладости.",
        frozenset(("портн", "швея")): "Портной и швея — оба шьют одежду, "
            "но портной делает целое изделие по меркам и крою, а швея "
            "шьёт детали и части одежды на машинке.",
        frozenset(("сапожник", "часовщик")): "Сапожник и часовщик — оба "
            "мастера по ремонту, но сапожник чинит обувь: подошвы, каблуки, "
            "а часовщик чинит часы — шестерёнки и механизм.",
        frozenset(("сантехник", "электрик")): "Сантехник и электрик — оба "
            "рабочие, которые чинят в доме, но сантехник занимается трубами "
            "и водой, а электрик — проводами и светом.",
        frozenset(("каменщик", "маляр")): "Каменщик и маляр — оба "
            "строители, но каменщик кладёт кирпичи и строит стены, а маляр "
            "красит и красиво отделывает готовые поверхности.",
        frozenset(("журналист", "писатель")): "Журналист и писатель — оба "
            "сочиняют тексты, но журналист пишет про настоящие события для "
            "газеты или сайта, а писатель придумывает повести и романы.",
        frozenset(("поэт", "писатель")): "Поэт и писатель — оба создают "
            "литературные произведения, но поэт пишет стихи с рифмой и "
            "ритмом, а писатель сочиняет прозу — рассказы и романы.",
        frozenset(("архитектор", "дизайнер")): "Архитектор и дизайнер — "
            "оба придумывают, как что-то выглядит, но архитектор проектирует "
            "здания и дома, а дизайнер — оформление вещей и интерьера.",
        frozenset(("психолог", "врач")): "Психолог и врач — оба помогают "
            "людям со здоровьем, но врач лечит тело — органы и болезни, а "
            "психолог — чувства, настроение и переживания.",
        frozenset(("пожарн", "полицейск")): "Пожарный и полицейский — оба "
            "служат и помогают людям, но пожарный тушит пожары и спасает из "
            "огня, а полицейский следит за порядком и ловит нарушителей.",
        frozenset(("охранник", "полицейск")): "Охранник и полицейский — "
            "оба охраняют и следят за порядком, но охранник служит на "
            "конкретном объекте, а полицейский следит за порядком во всём "
            "городе.",
        frozenset(("бухгалтер", "кассир")): "Бухгалтер и кассир — оба "
            "работают с деньгами, но бухгалтер считает доходы и расходы "
            "компании и ведёт отчёты, а кассир принимает и выдаёт деньги "
            "покупателям.",
        frozenset(("юрист", "адвокат")): "Юрист и адвокат — оба знатоки "
            "законов, но юрист работает с правом и документами, а адвокат "
            "защищает людей в суде.",
        frozenset(("плотник", "сварщик")): "Плотник и сварщик — оба "
            "мастера, строящие и чинящие изделия, но плотник работает с "
            "деревом, а сварщик соединяет металлические части сваркой.",
        frozenset(("сумерки", "вечер")): "Сумерки и вечер — оба время после "
            "заката, но вечер — обычное время после дня, а сумерки — "
            "полутемнота между светом дня и темнотой ночи.",
        frozenset(("звук", "голос")): "Звук и голос — оба то, что мы "
            "слышим, но звук — любой шум или сигнал, а голос — звук, "
            "который издаёт человек, когда говорит или поёт.",
        frozenset(("мелод", "звук")): "Мелодия и звук — оба слышимые, "
            "но звук — отдельный тон или шум, а мелодия — ряд звуков, "
            "сложенных в приятную музыкальную последовательность.",
        frozenset(("хлопок", "звук")): "Хлопок и звук — оба то, что "
            "слышно, но звук — общее название, а хлопок — короткий резкий "
            "громкий звук, например отладошивания.",
        frozenset(("кашель", "звук")): "Кашель и звук — оба то, что "
            "слышно, но звук — общее название, а кашель — резкий звук, "
            "который человек издаёт, когда чистит горло от дыма или пыли.",
        frozenset(("звезда", "планета")): "Звезда и планета — оба небесные "
            "тела, но звезда огромная и сама светится, а планета меньше, не "
            "светится сама и крутится вокруг звезды.",
        frozenset(("планета", "спутник")): "Планета и спутник — оба небесные "
            "тела, но планета большая и крутится вокруг звезды, а спутник "
            "меньше и крутится вокруг планеты, как луна вокруг земли.",
        frozenset(("космос", "вселенн")): "Космос и вселенная — оба необъятное "
            "пространство, но космос — пустое пространство со звёздами, а "
            "вселенная — всё, что существует, включая и космос.",
        frozenset(("галактика", "вселенн")): "Галактика и вселенная — оба "
            "огромные скопления, но галактика — это система из множества "
            "звёзд, а вселенная — всё пространство со всеми галактиками.",
        frozenset(("астероид", "комета")): "Астероид и комета — оба небесные "
            "тела, летающие в космосе, но астероид — каменная глыба, а "
            "комета — изо льда и пыли и оставляет светящийся хвост.",
        frozenset(("орбита", "спутник")): "Орбита и спутник — оба связаны с "
            "движением тел в космосе, но орбита — путь, по которому летит "
            "объект, а спутник — само тело, которое движется по орбите.",
        frozenset(("север", "юг")): "Север и юг — оба стороны света, но "
            "север — направление к полюсу наверху карты, а юг — "
            "противоположное направление внизу карты.",
        frozenset(("восток", "запад")): "Восток и запад — оба стороны "
            "света, но восток — где встаёт солнце, справа на карте, а "
            "запад — где солнце садится, слева на карте.",
        frozenset(("север", "запад")): "Север и запад — оба стороны света, "
            "но север — направление к холоду и полюсу, а запад — направление, "
            "где заходит солнце.",
        frozenset(("скала", "овраг")): "Скала и овраг — оба неровности "
            "земной поверхности, но скала — твёрдый каменный выступ вверх, "
            "а овраг — глубокая выемка вниз, размытая водой.",
        frozenset(("футбол", "хокк")): "Футбол и хоккей — оба командные "
            "спортивные игры, но футбол играют ногами по полю мячом, а "
            "хоккей — это шайба и клюшки на льду.",
        frozenset(("баскетбол", "волейбол")): "Баскетбол и волейбол — оба "
            "игры с мячом в зале, но в баскетболе мяч бросают в корзину "
            "руками, а в волейболе перебрасывают через сетку.",
        frozenset(("футбол", "баскетбол")): "Футбол и баскетбол — оба "
            "командные игры с мячом, но в футболе мяч забивают ногами в "
            "ворота, а в баскетболе бросают руками в корзину.",
        frozenset(("шахмат", "шашки")): "Шахматы и шашки — оба настольные "
            "игры на доске с фигурами, но в шахматах много разных фигур с "
            "особыми ходами, а в шашках все фишки ходят одинаково.",
        frozenset(("бокс", "борьба")): "Бокс и борьба — оба спортивные "
            "единоборства, но в боксе бьют кулаками в перчатках и по "
            "правилам ударов, а в борьбе пытаются положить соперника на "
            "ковёр.",
        frozenset(("бег", "прыжки")): "Бег и прыжки — оба лёгкая атлетика, "
            "но в беге спортсмен быстро передвигается по дорожке, а в "
            "прыжках старается прыгнуть как можно дальше или выше.",
        frozenset(("лыжи", "коньки")): "Лыжи и коньки — оба зимний спорт "
            "на снегу и льду, но на лыжах скользят по снегу двумя "
            "длинными досками, а на коньках — катаются по ледяной "
            "поверхности лезвиями на ботинках.",
        frozenset(("теннис", "футбол")): "Теннис и футбол — оба спортивные "
            "игры с мячом, но в теннисе мяч отбивают ракеткой через сетку "
            "один на один, а в футболе гоняют мяч ногами команда против "
            "команды.",
        frozenset(("музей", "театр")): "Музей и театр — оба здания, где "
            "проводят время с культурой, но в музее смотрят на картины и "
            "вещи, а в театре смотрят спектакль на сцене.",
        frozenset(("музей", "цирк")): "Музей и цирк — оба места, куда ходят "
            "смотреть, но в музее рассматривают картины и древние вещи, а "
            "в цирке выступают клоуны, акробаты и звери.",
        frozenset(("стадион", "парк")): "Стадион и парк — оба открытые "
            "места для отдыха и спорта, но стадион специально для спортивных "
            "игр с трибунами, а парк — зелёная территория с деревьями и "
            "дорожками для прогулок.",
        frozenset(("дорога", "улица")): "Дорога и улица — оба место, где "
            "ездят машины, но улица — дорога в городе между домами, а "
            "дорога — вообще путь для транспорта, и в городе, и между "
            "городами.",
        frozenset(("улица", "тротуар")): "Улица и тротуар — оба часть "
            "города, где передвигаются, но по улице едут машины, а по "
            "тротуару ходят пешеходы вдоль дороги.",
        frozenset(("проспект", "шоссе")): "Проспект и шоссе — оба широкая "
            "дорога, но проспект — широкая прямая улица в городе, а шоссе "
            "— скоростная трасса между городами.",
        frozenset(("шоссе", "трасса")): "Шоссе и трасса — оба дорога для "
            "быстрого движения, но шоссе — широкая дорога с твёрдым "
            "покрытием, а трасса — дальняя автомобильная дорога между "
            "городами или районами.",
        frozenset(("мост", "тоннель")): "Мост и тоннель — оба сооружают, "
            "чтобы переехать препятствие, но мост строят над водой или "
            "ущельем, а тоннель прокапывают сквозь гору или под землёй.",
        frozenset(("перекрёсток", "светофор")): "Перекрёсток и светофор — "
            "оба помогают движению, но перекрёсток — место, где пересекаются "
            "дороги, а светофор — устройство с огнями, управляющее потоком "
            "машин.",
        frozenset(("кость", "мышц")): "Кость и мышцы — оба части тела, "
            "дающие ему опору, но кость твёрдая и составляет скелет, а "
            "мышцы мягкие и тянут кости в движение.",
        frozenset(("лёгк", "сердце")): "Лёгкие и сердце — оба важные "
            "органы внутри груди, но сердце качает кровь по телу как насос, "
            "а лёгкие наполняются воздухом для дыхания.",
        frozenset(("нерв", "сустав")): "Нерв и сустав — оба части тела, "
            "но нерв передаёт сигналы от мозга по телу, а сустав соединяет "
            "кости и даёт им возможность сгибаться.",
        frozenset(("кровь", "кость")): "Кровь и кость — оба части тела, "
            "но кровь жидкая и разносит по телу кислород, а кость твёрдая "
            "и образует скелет.",
        frozenset(("ладонь", "пятка")): "Ладонь и пятка — оба части тела, "
            "но ладонь — внутренняя сторона руки, а пятка — задняя часть "
            "стопы, на которую опираются при ходьбе.",
        frozenset(("сустав", "кость")): "Сустав и кость — оба части "
            "скелета, но кость твёрдый стержень, а сустав — место, где две "
            "кости соединяются и могут сгибаться.",
        frozenset(("сердце", "кровь")): "Сердце и кровь — оба важны для "
            "жизни и движения, но сердце — мышца-насос, который качает "
            "кровь, а кровь — красная жидкость, бегущая по сосудам.",
        frozenset(("робот", "кукла")): "Робот и кукла — оба игрушки, "
            "похожие на человека, но робот — из металла и пластика, может "
            "двигаться и издавать звуки, а кукла — мягкая или пластмассовая "
            "фигурка, с которой играют.",
        frozenset(("танк", "робот")): "Танк и робот — оба боевые или "
            "игрушечные машины, но танк — бронетехника на гусеницах с "
            "пушкой, а робот — машина, похожая на человека, выполняющая "
            "заданные действия.",
        frozenset(("барабан", "свисток")): "Барабан и свисток — оба "
            "музыкальные инструменты, издающие звук, но в барабан бьют "
            "палочками и он гудит, а в свисток дуют, получая пронзительный "
            "звук.",
        frozenset(("барабан", "труба")): "Барабан и труба — оба "
            "музыкальные инструменты, но в барабан бьют и он гудит, а в "
            "трубу дуют, издавая звонкий медный звук.",
        frozenset(("флейта", "саксофон")): "Флейта и саксофон — оба "
            "духовые инструменты, в которые дуют, но флейта длинная "
            "деревянная с боковым отверстием, а саксофон изогнутый "
            "металлический с клавишами.",
        frozenset(("гитара", "скрипка")): "Гитара и скрипка — оба "
            "струнные инструменты, но на гитаре играют, задевая струны "
            "пальцами или медиатором, а на скрипке водят смычком по струнам.",
        frozenset(("пианино", "скрипка")): "Пианино и скрипка — оба "
            "музыкальные инструменты, но пианино с клавишами, по которым "
            "бьют пальцами, а скрипка — струнная, и на ней играют смычком.",
        frozenset(("шахмат", "шашки")): "Шахматы и шашки — оба настольные "
            "игры на доске, но в шахматах много разных фигур с особыми "
            "ходами, а в шашках все фишки ходят одинаково по клеткам.",
        frozenset(("скрипка", "гитара")): "Скрипка и гитара — оба струнные "
            "инструменты, но скрипка маленькая и на ней играют смычком, а "
            "гитара больше и струны задевают пальцами.",
        frozenset(("город", "посёлок")): "Город и посёлок — оба населённые "
            "места, но город большой, с заводами и многоэтажными домами, а "
            "посёлок меньше — скопление домов, часто за городом.",
        frozenset(("деревня", "село")): "Деревня и село — оба сельские "
            "населённые пункты, но деревня маленькая с несколькими домами, "
            "а село побольше, и там часто есть церковь.",
        frozenset(("столица", "город")): "Столица и город — оба населённые "
            "места, но столица — главный город страны, где жильёт "
            "правительство, а обычный город — любой населённый пункт.",
        frozenset(("страна", "государство")): "Страна и государство — оба "
            "означают территорию с населением, но страна — это земля и "
            "люди, а государство — то же, но с властью, законами и армией.",
        frozenset(("регион", "обла")): "Регион и область — оба части "
            "страны или области, но регион — общее название местности, а "
            "область — административная единица с центром.",
        frozenset(("район", "обла")): "Район и область — оба части "
            "страны, но область — большая административная единица, а "
            "район — более мелкая часть области.",
        frozenset(("народ", "племя")): "Народ и племя — оба группы людей, "
            "но народ — большое объединение с общим языком и культурой, а "
            "племя — небольшая группа с общим предком и обычаями.",
        frozenset(("закон", "конститу")): "Закон и конституция — оба "
            "правила, по которым живёт страна, но конституция — главный "
            "закон страны, а обычный закон — отдельное правило поверх неё.",
        frozenset(("гражданин", "народ")): "Гражданин и народ — оба люди "
            "одной страны, но гражданин — один человек со своими правами, "
            "а народ — все граждане страны вместе.",
        frozenset(("правительство", "государство")): "Правительство и "
            "государство — оба связаны с властью, но государство — сама "
            "страна с территорией и людьми, а правительство — группа людей, "
            "которая управляет государством.",
        frozenset(("фирма", "компан")): "Фирма и компания — оба "
            "организации, которые делают бизнес, это почти одно и то же, "
            "но «компания» звучит крупнее и солиднее, а «фирма» — проще.",
        frozenset(("офис", "фирма")): "Офис и фирма — оба связаны с "
            "работой, но фирма — сама организация, а офис — помещение, где "
            "сотрудники фирмы работают за компьютерами.",
        frozenset(("праздник", "юбил")): "Праздник и юбилей — оба "
            "торжественные события, но праздник — любой радостный день, "
            "например Новый год, а юбилей — круглая дата, например "
            "пятидесятилетие, юбилей человека или организации.",
        frozenset(("дрель", "отвёртка")): "Дрель и отвёртка — оба "
            "инструменты для крепления, но дрель вращается и сверлит "
            "отверстия или закручивает винты, а отвёртка — ручной инструмент "
            "с жалом для завинчивания шурупов.",
        frozenset(("ключ", "гайка")): "Ключ и гайка — оба связаны с "
            "болтовым соединением, но ключ — инструмент, которым закручивают "
            "гайки, а гайка — деталь с резьбой, которую навинчивают на болт.",
        frozenset(("телескоп", "очки")): "Телескоп и очки — оба с линзами, "
            "помогающими видеть, но телескоп смотрит на далёкие звёзды и "
            "планеты, а очки надевают на глаза, чтобы лучше видеть вблизи "
            "или вдаль.",
        frozenset(("зеркало", "экран")): "Зеркало и экран — оба гладкие "
            "поверхности, но зеркало отражает свет и показывает отражение, "
            "а экран светится и показывает видео и картинки.",
        frozenset(("нож", "топор")): "Нож и топор — оба режущие "
            "инструменты, но нож маленький с острым лезвием для резания, "
            "а топор большой с лезвием для рубки дерева.",
        frozenset(("молоток", "дрель")): "Молоток и дрель — оба "
            "инструменты для работы с крепежом, но молотком забивают гвозди "
            "ударами, а дрелью сверлят отверстия и вкручивают винты.",
        frozenset(("пила", "нож")): "Пила и нож — оба инструменты, "
            "которые режут, но пила с зубьями пилит дерево, а нож с острым "
            "гладильным лезвием режет хлеб и другие вещи.",
        frozenset(("курица", "петух")): "Курица и петух — обе домашние "
            "птицы, но курица несёт яйца и квохчет, а петух — самец с "
            "ярким гребнем и хвостом, который будит всех кукареканьем.",
        frozenset(("лебедь", "утка")): "Лебедь и утка — оба водоплавающие "
            "птицы, но лебедь большой, белый и изящный с длинной шеей, а "
            "утка поменьше, с короткой шеей и ведёт себя шумно на воде.",
        frozenset(("скворец", "ласточка")): "Скворец и ласточка — оба "
            "перелётные птицы, но скворец тёмный с блестящими перьями и "
            "поёт, подражая, а ласточка быстрая, с раздвоенным хвостом и "
            "ловит насекомых в полёте.",
        frozenset(("солов", "кукушка")): "Соловей и кукушка — оба птицы, "
            "которые красиво поют, но соловей известен чудесным пением, а "
            "кукушка кричит «ку-ку» и сама не строит гнездо, подкладывая "
            "яйца другим.",
        frozenset(("снегирь", "синица")): "Снегирь и синица — оба "
            "небольшие зимующие птицы, но снегирь с красной грудкой и "
            "прилетает зимой, а синица жёлто-синяя и круглый год на кормушках.",
        frozenset(("аист", "цапля")): "Аист и цапля — оба длинноногие "
            "птицы, но аист белый с чёрными крыльями и живёт на крышах, а "
            "цапля серая и стоит на мелководье, поджидая рыбу.",
        frozenset(("страус", "пингвин")): "Страус и пингвин — оба "
            "нелетающие птицы, но страус живёт в жаркой саванне и быстро "
            "бегает, а пингвин — в холоде и хорошо плавает в ледяной воде.",
        frozenset(("попугай", "канарейка")): "Попугай и канарейка — оба "
            "домашние певчие птицы в клетке, но попугай яркий и умеет "
            "разговаривать, а канарейка маленькая и поёт, но не говорит.",
        frozenset(("павлин", "попугай")): "Павлин и попугай — оба яркие "
            "окрашенные птицы, но павлин большой с огромным распущенным "
            "хвостом, а попугай меньше и умеет имитировать речь человека.",
        frozenset(("вороб", "синица")): "Воробей и синица — оба маленькие "
            "городские или лесные птички, но воробей серо-коричневый и "
            "живёт везде, а синица жёлто-синяя и любит семечки на кормушке.",
        frozenset(("дятел", "сова")): "Дятел и сова — оба лесные птицы, "
            "но дятел днём стучит клювом по дереву, добывая жуков, а сова "
            "ночью охотится на мышей и летает бесшумно.",
        frozenset(("аист", "журавль")): "Аист и журавль — оба крупные "
            "перелётные птицы на длинных ногах, но аист белый и живёт у "
            "жилья, а журавль серый с красным пятном и летает клином.",
        frozenset(("пирожн", "печенье")): "Пирожное и печенье — оба "
            "сладкая выпечка, но пирожное — большое, с кремом и глазурью, "
            "а печенье — маленькое и хрустящее, печётся в печи.",
        frozenset(("пряник", "печенье")): "Пряник и печенье — оба "
            "сладкая выпечка, но пряник мягкий, медовый и с пряностями, а "
            "печенье более сухое и рассыпчатое.",
        frozenset(("кекс", "пирожн")): "Кекс и пирожное — оба сладкая "
            "выпечка, но кекс — целый большой пирог с изюмом, который "
            "режут на куски, а пирожное — маленькое, отдельное, с кремом.",
        frozenset(("булочка", "батон")): "Булочка и батон — оба хлебные "
            "изделия из теста, но батон — длинный нарезной хлеб, а булочка "
            "— маленькая круглая или овальная сдоба, часто сладкая.",
        frozenset(("блин", "пирог")): "Блин и пирог — оба делают из "
            "теста, но блин тонкий и печётся быстро на сковороде, а пирог "
            "круглый с начинкой, который долго выпекают в духовке.",
        frozenset(("кружка", "чашка")): "Кружка и чашка — оба посуда для "
            "питья, но кружка большая с толстой ручкой для чая или какао, а "
            "чашка меньше и тоньше, из неё пьют чай или кофе.",
        frozenset(("бокал", "стакан")): "Бокал и стакан — оба посуда для "
            "питья, но стакан ровный и толстостенный, а бокал на ножке из "
            "тонкого стекла для напитков повеселее.",
        frozenset(("половник", "ложка")): "Половник и ложка — оба посуда с "
            "ручкой, но ложка маленькая, ей едят из тарелки, а половник "
            "большой, им разливают суп из кастрюли по тарелкам.",
        frozenset(("рубль", "евро")): "Рубль и евро — оба деньги, но рубль "
            "— валюта России, а евро — валюта многих стран Европы.",
        frozenset(("рубль", "доллар")): "Рубль и доллар — оба деньги, но "
            "рубль — валюта России, а доллар — валюта США.",
        frozenset(("евро", "доллар")): "Евро и доллар — оба важные "
            "мировые деньги, но евро используют в странах Европы, а доллар "
            "— в Америке и как международная валюта.",
        frozenset(("ведро", "кастрюля")): "Ведро и кастрюля — оба "
            "ёмкости, но кастрюля — кухонная посуда, в ней варят суп, а "
            "ведро с ручкой используют, чтобы носить воду или мусор.",
        frozenset(("урок", "перемена")): "Урок и перемена — оба части "
            "школьного дня, но на уроке учитель объясняет и ученики слушают, "
            "а на перемене школьники отдыхают и играют между уроками.",
        frozenset(("урок", "каникул")): "Урок и каникулы — оба часть "
            "учебного года, но урок — время занятий в школе, а каникулы — "
            "длинный отдых между учебными четвертями.",
        frozenset(("перемена", "каникул")): "Перемена и каникулы — оба "
            "отдых, но перемена — короткий перерыв между уроками, а "
            "каникулы — длинный отдых в несколько дней или недель.",
        frozenset(("экзамен", "урок")): "Экзамен и урок — оба школьное "
            "занятие, но на уроке учат новое, а экзамен проверяет, что "
            "выучили, по вопросам и оценкам.",
        frozenset(("будни", "выходн")): "Будни и выходные — оба дни "
            "недели, но в будни ходят на работу или учёбу, а в выходные "
            "отдыхают и не работают.",
        frozenset(("будни", "каникул")): "Будни и каникулы — оба время "
            "учёбы, но в будни проходят уроки в школе, а на каникулах "
            "учиться не надо и можно отдыхать.",
        frozenset(("выходн", "праздник")): "Выходной и праздник — оба день, "
            "когда не работают, но выходной — обычный отдых в конце недели, "
            "а праздник — торжественный день, например Новый год.",
        frozenset(("класс", "группа")): "Класс и группа — оба коллектив "
            "учеников, но класс — школьники одного года обучения в классе, "
            "а группа — набор людей, занимающихся вместе, например в кружке.",
        frozenset(("ученик", "школьник")): "Ученик и школьник — оба "
            "человек, который учится, но школьник — ученик именно школы, "
            "а ученик — более общее слово и для школы, и для курсов.",
        frozenset(("брат", "сестра")): "Брат и сестра — оба родные дети "
            "одних родителей, но брат — мальчик, а сестра — девочка.",
        frozenset(("дедушка", "бабушка")): "Дедушка и бабушка — оба "
            "родители отца или матери, но дедушка — мужчина, а бабушка — "
            "женщина.",
        frozenset(("сын", "дочь")): "Сын и дочь — оба дети родителей, но "
            "сын — мальчик, а дочь — девочка.",
        frozenset(("каша", "гречка")): "Каша и гречка — оба варёные "
            "блюда из крупы, но каша — общее название любой сварной крупы, "
            "а гречка — конкретная крупа из гречихи, коричневая.",
        frozenset(("каша", "овсянка")): "Каша и овсянка — оба горячие "
            "блюда на завтрак, но каша — общее название, а овсянка — каша "
            "из овсяных хлопьев, полезная для здоровья.",
        frozenset(("суп", "уха")): "Суп и уха — оба жидкие горячие блюда, "
            "но суп — общее название, а уха — суп из рыбы, сваренный из "
            "свежей рыбы и овощей.",
        frozenset(("отбивн", "котлета")): "Отбивная и котлета — оба "
            "мясные блюда, но отбивная — кусок мяса, который отбивают и "
            "жарят целиком, а котлета — рубленое мясо, слепленное в "
            "плоскую лепёшку и обжаренное.",
        frozenset(("колбаса", "ветчина")): "Колбаса и ветчина — оба "
            "продукты из мяса, готовые к еде, но колбаса — измельчённое "
            "мясо в оболочке, а ветчина — цельный кусок запечённого или "
            "копчёного мяса.",
        frozenset(("гречка", "овсянка")): "Гречка и овсянка — оба "
            "полезные каши из круп, но гречка коричневая из гречихи, а "
            "овсянка из овсяных хлопьев бежевая.",
        frozenset(("борщ", "уха")): "Борщ и уха — оба супы, но борщ — "
            "красный суп со свеклой и капустой, а уха — прозрачный суп "
            "из рыбы.",
        frozenset(("липа", "клён")): "Липа и клён — оба лиственные "
            "деревья, но у липы сердцевидные листья и пахучие цветки, а у "
            "клёна листья резные, лапчатые, и осенью они краснеют.",
        frozenset(("тополь", "ива")): "Тополь и ива — оба быстрорастущие "
            "деревья у воды, но тополь высокий с трепещущими листьями, а "
            "ива с гибкими ветвями, опущенными вниз.",
        frozenset(("ель", "лиственница")): "Ель и лиственница — оба "
            "хвойные деревья, но у ели иголки остаются круглый год, а "
            "лиственница осенью сбрасывает мягкую хвою.",
        frozenset(("дуб", "ясень")): "Дуб и ясень — оба могучие лиственные "
            "деревья, но дуб с широкой кроной и желудями, а ясень с "
            "перистыми листьями и высокий, прямой.",
        frozenset(("яблоня", "персик")): "Яблоня и персик — оба плодовые "
            "деревья, но яблоня даёт твёрдые яблоки и растёт в холоде, а "
            "персик — сочные пушистые персики и любит тепло.",
        frozenset(("яблоня", "вишня")): "Яблоня и вишня — оба плодовые "
            "деревья, но яблоня даёт крупные яблоки, а вишня — мелкие "
            "красные вишенки с косточкой.",
        frozenset(("сосна", "берёза")): "Сосна и берёза — оба деревья, "
            "но сосна — хвойное с длинными иголками, а берёза — лиственное "
            "с белым стволом и зелёными листьями.",
        frozenset(("яблоня", "яблоко")): "Яблоня и яблоко — это дерево и "
            "его плод, но яблоня — дерево, растущее в саду, а яблоко — "
            "вкусный плод, который на нём вырастает.",
        frozenset(("клён", "ясень")): "Клён и ясень — оба лиственные "
            "деревья с перистыми листьями, но у клёна лист лапчатый и "
            "осенью красный, а у ясеня лист состоит из многих мелких "
            "листочков.",
        frozenset(("дуб", "клён")): "Дуб и клён — оба большие лиственные "
            "деревья, но дуб могучий с плотной корой и желудями, а клён — "
            "стройный с резными листьями, краснеющими осенью.",
        frozenset(("круг", "шар")): "Круг и шар — оба круглые, но круг — "
            "ровная фигура на плоскости, а шар — объёмный, как мяч, у него "
            "есть объём.",
        frozenset(("куб", "квадрат")): "Куб и квадрат — оба с квадратными "
            "гранями, но квадрат — плоская фигура на плоскости, а куб — "
            "объёмный, как коробка, со всеми равными сторонами.",
        frozenset(("половина", "четверть")): "Половина и четверть — оба "
            "части целого, но половина — это одна вторая часть, а четверть "
            "— одна четвёртая, то есть вдвое меньше половины.",
        frozenset(("треть", "половина")): "Треть и половина — оба части "
            "целого, но треть — одна третья часть, а половина — одна вторая, "
            "то есть больше трети.",
        frozenset(("часть", "целое")): "Часть и целое — оба связаны с "
            "одним предметом, но часть — кусок или доля, а целое — весь "
            "предмет, состоящий из частей.",
        frozenset(("планер", "дельтаплан")): "Планер и дельтаплан — оба "
            "летательные аппараты без мотора, но планер с крыльями и "
            "кабиной, а дельтаплан — лёгкий треугольник, под которым "
            "человек висит и управляет весом.",
        frozenset(("вертолёт", "дрон")): "Вертолёт и дрон — оба летают и "
            "висят в воздухе на винтах, но вертолёт большой, перевозит "
            "людей и им управляет пилот внутри, а дрон маленький, "
            "беспилотный, им управляют с земли.",
        frozenset(("самолёт", "планер")): "Самолёт и планер — оба летают "
            "с крыльями, но самолёт летит на двигателе, а планер парит без "
            "мотора, используя потоки воздуха.",
        frozenset(("ракета", "спутник")): "Ракета и спутник — оба летают "
            "в космос, но ракета — это транспорт, который выводит груз в "
            "космос, а спутник — аппарат, который потом крутится вокруг "
            "Земли, передавая сигналы.",
        frozenset(("мотоцикл", "самокат")): "Мотоцикл и самокат — оба "
            "двухколёсный транспорт, но мотоцикл с бензиновым двигателем и "
            "разгоняется быстро, а самокат проще, с педалями или мотором, "
            "для коротких поездок.",
        frozenset(("трактор", "самосвал")): "Трактор и самосвал — оба "
            "машины для работы в поле и на стройке, но трактор тянет "
            "плуг и инвентарь, а самосвал возит и выгружает грузы кузовом.",
        frozenset(("яхта", "катер")): "Яхта и катер — оба небольшие "
            "судна для воды, но яхта с парусом или мотором для прогулок и "
            "отдыха, а катер быстрее и для активной езды по воде.",
        frozenset(("бульвар", "аллея")): "Бульвар и аллея — оба зелёная "
            "прогулочная дорожка с деревьями, но бульвар широкий в городе "
            "с лавочками, а аллея — ряд деревьев вдоль дороги или парка.",
        frozenset(("персик", "гранат")): "Персик и гранат — оба фрукты, "
            "но персик сочный, мягкий, с пушистой шкуркой и одной косточкой, "
            "а гранат твёрдый с красными зёрнами внутри, как зерно.",
        frozenset(("гранат", "вишня")): "Гранат и вишня — оба красные "
            "фрукты с косточками, но гранат крупный, твёрдый, полон красных "
            "зёрен, а вишня маленькая, сочная, сладкая с одной косточкой.",
        frozenset(("киви", "персик")): "Киви и персик — оба сочные фрукты "
            "с мягкой мякотью, но киви маленький, зелёный, с волосистой "
            "коричневой шкуркой, а персик крупнее, оранжево-розовый и "
            "пушистый.",
        frozenset(("виноград", "кукуруза")): "Виноград и кукуруза — оба "
            "растут гроздьями или клубками, но виноград — сладкие круглые "
            "ягоды, а кукуруза — жёлтые зёрна в початке.",
        frozenset(("картофель", "кукуруза")): "Картофель и кукуруза — оба "
            "растения с крахмалом, но картофель — клубень, растущий в "
            "земле и варят его, а кукуруза — зёрна на початке, которые "
            "едят целиком.",
        frozenset(("редис", "свёкла")): "Редис и свёкла — оба красные "
            "корнеплоды, но редис маленький, острый и хранится недолго, а "
            "свёкла крупнее, сладкая и темно-бордовая.",
        frozenset(("лук", "редис")): "Лук и редис — оба острые овощи, "
            "но лук растёт в земле луковицей со слоями, а редис — круглый "
            "красный корнеплод.",
        frozenset(("помидор", "тыква")): "Помидор и тыква — оба овощи, "
            "сочные плоды с семенами, но помидор маленький, красный, сочный, "
            "а тыква большая, оранжевая и с плотной мякотью.",
        frozenset(("дерево", "металл")): "Дерево и металл — оба материалы "
            "для вещей, но дерево натуральное, лёгкое и режется, а металл "
            "твердый, прочный и проводит ток и тепло.",
        frozenset(("золото", "серебро")): "Золото и серебро — оба "
            "драгоценные металлы, но золото жёлтое и дорогое, а серебро "
            "белое, блестящее и чуть дешевле.",
        frozenset(("кожа", "мех")): "Кожа и мех — оба материалы из шкуры "
            "животных, но кожа гладкая и плотная, а мех пушистый с шёрсткой.",
        frozenset(("шерсть", "шёлк")): "Шерсть и шёлк — оба ткани для "
            "одежды, но шерсть тёплая и пушистая из овечьей шерсти, а шёлк "
            "гладкий, блестящий и лёгкий.",
        frozenset(("хлопок", "лён")): "Хлопок и лён — оба натуральные "
            "ткани из растений, но хлопок мягкий и из хлопковой коробочки, "
            "а лён прочнее и делается из стеблей льна.",
        frozenset(("бумага", "картон")): "Бумага и картон — оба из "
            "древесной массы, но бумага тонкая, для письма и печати, а "
            "картон плотный и толстый, для коробок.",
        frozenset(("глина", "фарфор")): "Глина и фарфор — оба делают из "
            "земляной массы, но глина сырая и простая, а фарфор — это "
            "обожжённая белая глина, из которой делают посуду.",
        frozenset(("кирпич", "камень")): "Кирпич и камень — оба твёрдые "
            "материалы для строительства, но кирпич делают из глины и "
            "обжигают ровной формы, а камень природный, неровный.",
        frozenset(("песок", "глина")): "Песок и глина — оба сыпучие "
            "материалы земли, но песок состоит из мелких зёрен и сыплется, "
            "а глина вязкая, липкая и держит форму.",
        frozenset(("соль", "сахар")): "Соль и сахар — оба сыпучие "
            "белые порошки для еды, но соль солёная и её кладут в еду, а "
            "сахар сладкий и делает еду сладкой.",
        frozenset(("железо", "сталь")): "Железо и сталь — оба прочные "
            "металлы, но железо — чистый металл, а сталь — это сплав "
            "железа с углеродом, более твёрдая и прочная.",
        frozenset(("медь", "железо")): "Медь и железо — оба металлы, но "
            "медь красноватая, мягкая и хорошо проводит электричество, а "
            "железо серое, твёрдое и подвержено ржавчине.",
        frozenset(("золото", "медь")): "Золото и медь — оба металлы "
            "жёлтого цвета, но золото драгоценное, мягкое и дорогое, а "
            "медь обычная, для проводов и труб.",
        frozenset(("радо", "печаль")): "Радость и печаль — оба сильные "
            "чувства, но радость — весёлое чувство, когда хорошо и хочется "
            "улыбаться, а печаль — грустное, когда плохо и расстраиваются.",
        frozenset(("гнев", "страх")): "Гнев и страх — оба сильные эмоции, "
            "но гнев — злость, когда сердятся, а страх — испуг, когда "
            "боятся чего-то опасного.",
        frozenset(("гордо", "стыд")): "Гордость и стыд — оба чувства о "
            "себе, но гордость — когда гордятся своими делами и "
            "достижениями, а стыд — когда неловко за свой поступок.",
        frozenset(("тревога", "спокойств")): "Тревога и спокойствие — оба "
            "состояния души, но при тревоге человек волнуется и боится, а "
            "при спокойствии ему мирно и уверенно.",
        frozenset(("зави", "ревно")): "Зависть и ревность — оба чувства, "
            "когда что-то хочется у другого, но зависть — когда завидуют "
            "чужому успеху и вещам, а ревность — когда боятся потерять "
            "близкого человека или его внимание.",
        frozenset(("радо", "удивлен")): "Радость и удивление — оба "
            "положительные эмоции, но радость — от хорошего события, а "
            "удивление — когда что-то неожиданное и удивительное.",
        frozenset(("вина", "стыд")): "Вина и стыд — оба чувство о плохом "
            "поступке, но вина — что виноват в случившемся, а стыд — что "
            "неловко и стыдно перед другими.",
        frozenset(("уважен", "страх")): "Уважение и страх — оба чувства к "
            "другому человеку, но уважение — признание его достоинств и "
            "ценность, а страх — боязнь и опасение.",
        frozenset(("любовь", "нежно")): "Любовь и нежность — оба тёплые "
            "чувства к близким, но любовь — глубокое сильное чувство, а "
            "нежность — ласковое, мягкое обращение.",
        frozenset(("спокойств", "волнен")): "Спокойствие и волнение — оба "
            "состояния души, но при спокойствии человек не напрягается, а "
            "при волнении переживает и торопится.",
        frozenset(("музей", "школа")): "Музей и школа — оба здания, где "
            "узнают новое, но в школе учат по предметам и ставят оценки, а "
            "в музее рассматривают картины и древние вещи на экспозиции.",
        frozenset(("больница", "поликлиника")): "Больница и поликлиника — "
            "оба здания, где лечат людей, но в больнице лежат и проходят "
            "лечение, а в поликлинику приходят на приём к врачу по "
            "расписанию.",
        frozenset(("супермаркет", "магазин")): "Супермаркет и магазин — "
            "оба места, где покупают товары, но супермаркет большой, с "
            "множеством отделов и самообслуживанием, а магазин поменьше.",
        frozenset(("киоск", "магазин")): "Киоск и магазин — оба точки "
            "продажи, но киоск маленький, часто на улице или в переходе, а "
            "магазин — отдельное помещение с товарами на полках.",
        frozenset(("дом", "замок")): "Дом и замок — оба здания, где "
            "живут, но дом обычный, для современной семьи, а замок — "
            "большое крепкое здание с башнями из старины.",
        frozenset(("стадион", "цирк")): "Стадион и цирк — оба большие "
            "места для зрелищ, но на стадионе проводят спортивные матчи, а "
            "в цирке выступают клоуны, акробаты и дрессировщики.",
        frozenset(("поликлиника", "больница")): "Поликлиника и больница — "
            "оба медицинские здания, но в поликлинику ходят к врачу по "
            "записи, а в больнице лежат с тяжёлой болезнью.",
        frozenset(("аэропорт", "порт")): "Аэропорт и порт — оба "
            "пересадочные узлы, но аэропорт обслуживает самолёты и "
            "пассажиров, а порт — корабли и грузы на воде.",
        frozenset(("туман", "снег")): "Туман и снег — оба явления погоды, "
            "но туман — густой влажный воздух, который виден в воздухе, а "
            "снег — белые хлопья, падающие с неба зимой.",
        frozenset(("гололёд", "лёд")): "Гололёд и лёд — оба скользкая "
            "мёрзлая поверхность, но лёд — замёрзшая вода вообще, а "
            "гололёд — тонкий слой льда на дороге после оттепели.",
        frozenset(("гроза", "ураган")): "Гроза и ураган — оба сильное "
            "ненастье, но гроза с громом и молниями, а ураган — очень "
            "сильный ветер, всё разрушающий.",
        frozenset(("ветер", "гроза")): "Ветер и гроза — оба явления "
            "погоды, но ветер — движение воздуха, а гроза — ненастье с "
            "громом, молниями и дождём.",
        frozenset(("радуга", "молн")): "Радуга и молния — оба яркие "
            "явления в небе, но радуга — цветная дуга после дождя, а "
            "молния — вспышка света во время грозы.",
        frozenset(("снег", "гололёд")): "Снег и гололёд — оба зимние "
            "явления, но снег мягкий и белый, падает хлопьями, а гололёд — "
            "твёрдая скользкая корка льда на земле.",
        frozenset(("гроза", "ливень")): "Гроза и ливень — оба связаны с "
            "дождём, но гроза с громом и молниями, а ливень — очень "
            "сильный дождь, который идёт быстро.",
        frozenset(("гитара", "балалайка")): "Гитара и балалайка — оба "
            "струнные инструменты, но гитара с шестью струнами и круглым "
            "корпусом, а балалайка с тремя струнами и треугольным корпусом.",
        frozenset(("скрипка", "виолончель")): "Скрипка и виолончель — оба "
            "струнно-смычковые инструменты, но скрипка маленькая и держат "
            "под подбородком, а виолончель большая, держат между колен и "
            "звучит ниже.",
        frozenset(("труба", "тромбон")): "Труба и тромбон — оба медные "
            "духовые инструменты, но труба прямая с клапанами, а тромбон с "
            "выдвижной кулисой для изменения звука.",
        frozenset(("флейта", "кларнет")): "Флейта и кларнет — оба духовые "
            "инструменты, но флейта длинная тонкая с боковым отверстием, а "
            "кларнет короче с чёрным корпусом и клавишами.",
        frozenset(("саксофон", "кларнет")): "Саксофон и кларнет — оба "
            "духовые с клавишами, но саксофон изогнутый металлический и "
            "звучит ярче, а кларнет чёрный, прямой и мягкий по звучанию.",
        frozenset(("пианино", "фортепиано")): "Пианино и фортепиано — оба "
            "клавишные инструменты, но фортепиано — общее название, а "
            "пианино — его вид, звучащее мягче и стоящее у стены.",
        frozenset(("арфа", "скрипка")): "Арфа и скрипка — оба струнные "
            "инструменты, но арфа большая треугольная с вертикальными "
            "струнами, а скрипка маленькая и на ней играют смычком.",
        frozenset(("аккордеон", "гармонь")): "Аккордеон и гармонь — оба "
            "инструменты с мехами и клавишами, но у аккордеона фортепианная "
            "клавиатура, а у гармони кнопки, и она народная.",
        frozenset(("виолончель", "контрабас")): "Виолончель и контрабас — "
            "оба большие струнно-смычковые, но виолончель средняя, а "
            "контрабас огромный, с самым низким звуком в оркестре.",
        frozenset(("бубен", "маракас")): "Бубен и маракасы — оба ударные "
            "инструменты, но бубен — круглый обруч с погремушками и по "
            "нему бьют, а маракасы — две погремушки, которые трясут.",
        frozenset(("ксилофон", "маракас")): "Ксилофон и маракасы — оба "
            "ударные инструменты, но ксилофон из деревянных пластинок, по "
            "которым бьют палочками, а маракасы трясут как погремушки.",
        frozenset(("мурав", "жук")): "Муравей и жук — оба насекомые с "
            "жёстким панцирем, но муравей маленький, живёт в муравейнике и "
            "ходит в колонне, а жук больше, с крыльями и бывает вреднёй.",
        frozenset(("бабочка", "стрекоза")): "Бабочка и стрекоза — оба "
            "насекомые, но бабочка с яркими крыльями и пьёт нектар, а "
            "стрекоза с длинным телом и летает быстро, ловя мошек.",
        frozenset(("паук", "мурав")): "Паук и муравей — оба маленькие "
            "создания, но паук не насекомое, у него восемь ног и он плетёт "
            "паутину, а муравей — насекомое с шестью ногами и строит "
            "муравейник.",
        frozenset(("пчела", "бабочка")): "Пчела и бабочка — оба насекомые, "
            "летающие у цветов, но пчела собирает мёд и жалит, а бабочка "
            "пьёт нектар и не жалит.",
        frozenset(("кузнечик", "мурав")): "Кузнечик и муравей — оба "
            "насекомые, но кузнечик зелёный, прыгает на длинных ногах и "
            "стрекочет, а муравей работает в муравейнике и таскает грузы.",
        frozenset(("окунь", "щука")): "Окунь и щука — оба хищные рыбы, "
            "но окунь с полосатым телом и колючим плавником, а щука "
            "длинная, зелёная и с острыми зубами.",
        frozenset(("карась", "карп")): "Карась и карп — оба мирные рыбы "
            "прудов и озёр, но карась маленький, округлый, а карп крупнее, "
            "с усами и более вкусный.",
        frozenset(("лещ", "сом")): "Лещ и сом — оба рыбы, но лещ плоский, "
            "серебристый и среднего размера, а сом большой, усатый, "
            "живущий на дне.",
        frozenset(("лосось", "форель")): "Лосось и форель — оба красные "
            "рыбы, но лосось крупный и морской, а форель меньше и живёт "
            "в реках с холодной водой.",
        frozenset(("сельдь", "треска")): "Сельдь и треска — оба морские "
            "рыбы, но сельдь небольшая, серебристая и солёная, а треска "
            "крупнее, белая по окраске и вкусная.",
        frozenset(("осётр", "сом")): "Осётр и сом — оба крупные рыбы, но "
            "осётр ценная рыба с икрой и без чешуи, а сом усатый и живёт "
            "на дне рек.",
        frozenset(("кальмар", "осьминог")): "Кальмар и осьминог — оба "
            "морские животные с щупальцами, но кальмар вытянутый с "
            "присосками и плавает быстро, а осьминог круглый и умеет "
            "менять цвет.",
        frozenset(("медуза", "морская звезда")): "Медуза и морская звезда — "
            "оба морские животные, но медуза прозрачная, желеобразная и "
            "плывёт по течению, а морская звезда твёрдая, с лучами, живёт "
            "на дне.",
        frozenset(("йогурт", "кефир")): "Йогурт и кефир — оба кисломолочные "
            "напитки, но йогурт гуще, слаще и часто с фруктами, а кефир "
            "жиже, кислее и полезен для желудка.",
        frozenset(("молоко", "сливки")): "Молоко и сливки — оба молочные "
            "продукты, но молоко жидкое и нежирное, а сливки — жирный "
            "верхний слой молока, гуще и вкуснее.",
        frozenset(("сметана", "йогурт")): "Сметана и йогурт — оба молочные "
            "продукты, но сметана кислая, жирная и к еде, а йогурт "
            "сладкий и густой, как десерт.",
        frozenset(("торт", "кекс")): "Торт и кекс — оба сладкая выпечка, "
            "но торт большой, с кремом и глазурью, а кекс — плотный "
            "пирог с изюмом, который режут на куски.",
        frozenset(("морожен", "йогурт")): "Мороженое и йогурт — оба "
            "холодные сладкие молочные десерты, но мороженое ледяное и "
            "тает, а йогурт густой и тёплый, его не замораживают.",
        frozenset(("сыр", "молоко")): "Сыр и молоко — оба молочные "
            "продукты, но молоко жидкое и пьют его, а сыр — твёрдый "
            "продукт, который делают из молока, и его едят кусочком.",
        frozenset(("пряник", "торт")): "Пряник и торт — оба сладкая "
            "выпечка, но пряник маленький, медовый и с пряностями, а торт "
            "большой, с кремом и на праздник.",
        frozenset(("компьютер", "ноутбук")): "Компьютер и ноутбук — оба "
            "устройства для работы, но компьютер стационарный с большим "
            "монитором и системным блоком, а ноутбук — переносной, со "
            "встроенным экраном и клавиатурой.",
        frozenset(("компьютер", "планшет")): "Компьютер и планшет — оба "
            "устройства для работы и игр, но компьютер с клавиатурой и "
            "мышью, а планшет без клавиатуры, управляется пальцем по "
            "сенсорному экрану.",
        frozenset(("смартфон", "телефон")): "Смартфон и телефон — оба "
            "устройства для звонков, но смартфон — современный с интернетом "
            "и приложениями, а телефон — более старое простое устройство "
            "только для звонков и сообщений.",
        frozenset(("мышь", "клавиатура")): "Мышь и клавиатура — оба "
            "устройства для управления компьютером, но мышью наводят курсор "
            "и кликают, а на клавиатуре печатают буквы и цифры.",
        frozenset(("принтер", "сканер")): "Принтер и сканер — оба "
            "устройства для работы с документами, но принтер печатает текст "
            "на бумаге, а сканер снимает копию с бумаги в компьютер.",
        frozenset(("браузер", "сайт")): "Браузер и сайт — оба нужны для "
            "интернета, но браузер — программа, в которой открывают "
            "страницы, а сайт — сами страницы, которые открывает браузер.",
        frozenset(("сервер", "компьютер")): "Сервер и компьютер — оба "
            "устройства, но сервер — мощный компьютер, который хранит сайты "
            "и данные и обслуживает других, а обычный компьютер работает на "
            "одного человека.",
        frozenset(("аккумулятор", "батарея")): "Аккумулятор и батарея — "
            "оба источники энергии для техники, но аккумулятор можно "
            "заряжать много раз, а простую батарею выбрасывают, когда "
            "садится.",
        frozenset(("колонка", "наушники")): "Колонка и наушники — оба "
            "устройства для звука, но колонка играет громко для всех вокруг, "
            "а наушники вставляют в уши и слушают только сам человек.",
        frozenset(("программа", "приложен")): "Программа и приложение — "
            "оба наборы команд для компьютера, это почти одно и то же, но "
            "«приложение» чаще про телефоны, а «программа» — про компьютеры.",
        frozenset(("тетрадь", "учебник")): "Тетрадь и учебник — оба "
            "школьные предметы, но в тетради пишут задания, а в учебнике "
            "читают правила и информацию по предмету.",
        frozenset(("кабинет", "класс")): "Кабинет и класс — оба комнаты в "
            "школе, где занимаются, но класс — общее название комнаты для "
            "урока, а кабинет — специальная комната по предмету, например "
            "физики или химии.",
        frozenset(("альбом", "краски")): "Альбом и краски — оба нужны для "
            "рисования, но альбом — книга с чистыми листами, а краски — "
            "цветные материалы, которыми на них рисуют.",
        frozenset(("кисть", "краски")): "Кисть и краски — оба для "
            "рисования, но кисть — это инструмент с ворсом, а краски — "
            "цветные вещества, которые набирают на кисть.",
        frozenset(("пенал", "рюкзак")): "Пенал и рюкзак — оба хранят "
            "школьные вещи, но пенал маленький и в нём лежат ручки и "
            "карандаши, а рюкзак большой, в него кладут тетради и учебники.",
        frozenset(("краски", "фломастер")): "Краски и фломастеры — оба "
            "нужны для рисования, но краски жидкие, их набирают кистью, а "
            "фломастер с красящим стержнем и рисует сразу, как ручка.",
        frozenset(("тигр", "медведь")): "Тигр и медведь — оба крупные "
            "хищные звери, но тигр полосатый и ловкий из семейства кошачьих, "
            "а медведь бурый, мощный и зимой спит в берлоге.",
        frozenset(("обезьяна", "белка")): "Обезьяна и белка — оба "
            "ловкие звери, которые лазают по деревьям, но обезьяна в "
            "тропическом лесу и похожа на человека, а белка пушистая, с "
            "хвостом и грызёт орехи.",
        frozenset(("медведь", "ёж")): "Медведь и ёж — оба лесные звери, "
            "но медведь огромный и зимой спит в берлоге, а ёж маленький, "
            "весь в колючках и сворачивается в клубок.",
        frozenset(("волк", "тигр")): "Волк и тигр — оба крупные хищники, "
            "но волк серый, живёт стаей и воет, а тигр полосатый, живёт "
            "один и с полосатой шкурой.",
        frozenset(("мышь", "хомяк")): "Мышь и хомяк — оба маленькие "
            "грызуны, но мышь серая, проворная и живёт в норке, а хомяк "
            "пухлый, с мешочками за щеками и хранит запас еды.",
        frozenset(("лев", "медведь")): "Лев и медведь — оба сильные "
            "звери и цари зверей, но лев с гривой, из жаркой саванны, а "
            "медведь бурый и живёт в лесу.",
        frozenset(("носорог", "бегемот")): "Носорог и бегемот — оба "
            "крупные толстокожие животные Африки, но носорог с рогом на "
            "носу и живёт на суше, а бегемот огромный и много времени в воде.",
        frozenset(("медведь", "лиса")): "Медведь и лиса — оба лесные "
            "звери, но медведь большой, сильный и зимой спит, а лиса "
            "маленькая, рыжая, хитрая и с пушистым хвостом.",
        frozenset(("стеллаж", "полка")): "Стеллаж и полка — оба место, где "
            "хранят книги и вещи, но полка — одна горизонтальная доска, а "
            "стеллаж — конструкция с несколькими полками одна над другой.",
        frozenset(("трюмо", "зеркало")): "Трюмо и зеркало — оба отражают "
            "отражение, но зеркало — просто отражающая поверхность, а "
            "трюмо — зеркало на подставке или в красивой раме для туалета.",
        frozenset(("ночник", "лампа")): "Ночник и лампа — оба дают свет, "
            "но ночник маленький и тусклый, горит ночью у кровати, а лампа "
            "ярче и освещает комнату.",
        frozenset(("свеча", "лампа")): "Свеча и лампа — оба дают свет, "
            "но свеча горит огнём и сгорает, а лампа горит от электричества "
            "и служит долго.",
        frozenset(("сервант", "шкаф")): "Сервант и шкаф — оба мебель для "
            "хранения, но шкаф закрытый с полками и дверцами, а сервант — "
            "низкий шкаф с прозрачными дверцами для посуды.",
        frozenset(("картина", "зеркало")): "Картина и зеркало — оба висят "
            "на стене, но картина — это рисунок или картина в раме, а "
            "зеркало — отражающая поверхность, в которую смотрятся.",
        frozenset(("комод", "сервант")): "Комод и сервант — оба мебель с "
            "ящиками и полками, но комод с выдвижными ящиками для белья, а "
            "сервант с дверцами для посуды.",
        frozenset(("люстра", "свеча")): "Люстра и свеча — оба дают свет, "
            "но люстра — большая лампа под потолком, а свеча — маленькое "
            "пламя на воске.",
        frozenset(("ковёр", "картина")): "Ковёр и картина — оба украшают "
            "дом, но ковёр ткут из шерсти и кладут на пол или вешают на "
            "стену, а картину рисуют и вешают на стену.",
        frozenset(("полка", "комод")): "Полка и комод — оба мебель для "
            "хранения, но полка открытая доска на стене, а комод — низкий "
            "предмет с ящиками.",
        frozenset(("кубок", "медаль")): "Кубок и медаль — оба награды "
            "за победу, но кубок — большой красивый приз, который поднимают "
            "вверх, а медаль — круглая пластинка, которую вешают на шею.",
        frozenset(("тренер", "судья")): "Тренер и судья — оба важные люди "
            "в спорте, но тренер готовит спортсменов и тренирует их, а "
            "судья следит за правилами и решает, кто нарушил.",
        frozenset(("спортсмен", "тренер")): "Спортсмен и тренер — оба в "
            "спорте, но спортсмен соревнуется и выступает, а тренер готовит "
            "спортсмена и руководит его тренировками.",
        frozenset(("команда", "зритель")): "Команда и зритель — оба люди "
            "на матче, но команда — спортсмены, которые играют, а зритель — "
            "человек, который пришёл смотреть и болеть.",
        frozenset(("мяч", "свисток")): "Мяч и свисток — оба нужны для "
            "игры, но мяч — круглый предмет, по которому бьют или бросают, "
            "а свисток — инструмент, в который дует судья, чтобы подать "
            "сигнал.",
        frozenset(("пловец", "спортсмен")): "Пловец и спортсмен — оба "
            "занимаются спортом, но пловец занимается именно плаванием, а "
            "спортсмен — общее название любого, кто занимается спортом.",
        frozenset(("учитель", "учён")): "Учитель и учёный — оба люди, "
            "которые занимаются знанием, но учитель обучает детей в школе, "
            "а учёный исследует и открывает новое в науке.",
        frozenset(("художник", "архитектор")): "Художник и архитектор — оба "
            "творческие люди, но художник рисует картины и создаёт образы, "
            "а архитектор проектирует здания и дома.",
        frozenset(("терапевт", "педиатр")): "Терапевт и педиатр — оба "
            "врачи, но терапевт лечит взрослых, а педиатр — детей и "
            "подростков.",
        frozenset(("фармацевт", "аптекарь")): "Фармацевт и аптекарь — оба "
            "работают с лекарствами в аптеке, это почти одно и то же, но "
            "фармацевт более обучен и готовит лекарства, а аптекарь продаёт "
            "их посетителям.",
        frozenset(("психолог", "психиатр")): "Психолог и психиатр — оба "
            "специалисты по психике человека, но психолог беседует и "
            "помогает советом, а психиатр — врач, лечит болезни психики "
            "лекарствами.",
        frozenset(("дизайнер", "художник")): "Дизайнер и художник — оба "
            "занимаются творчеством, но художник создаёт искусство для "
            "выставок, а дизайнер оформляет вещи и сайты для практического "
            "использования.",
        frozenset(("переводчик", "писатель")): "Переводчик и писатель — "
            "оба работают с текстом, но переводчик переводит текст с одного "
            "языка на другой, а писатель сочиняет свои произведения.",
        frozenset(("каменщик", "штукатур")): "Каменщик и штукатур — оба "
            "строительные рабочие, но каменщик кладёт кирпичи и стены, а "
            "штукатур наносит и выравнивает штукатурку на стены.",
        frozenset(("врач", "терапевт")): "Врач и терапевт — оба лечат "
            "людей, но врач — общее название, а терапевт — врач-специалист, "
            "который лечит заболевания взрослых и направляет к узким "
            "специалистам.",
        frozenset(("заяц", "ёж")): "Заяц и ёж — оба лесные звери, но "
            "заяц быстрый, длинноухий и весь в мягкой шерсти, а ёж "
            "маленький, с колючками и ходит медленно.",
        frozenset(("белка", "ёж")): "Белка и ёж — оба лесные звери, но "
            "белка прыгает по деревьям и грызёт орехи, а ёж с колючками "
            "ходит по земле и ест жуков.",
        frozenset(("ёж", "мышь")): "Ёж и мышь — оба маленькие зверьки, "
            "но ёж с колючками и насекомоядный, а мышь гладкая, серая и "
            "грызёт зёрна.",
        frozenset(("лиса", "ёж")): "Лиса и ёж — оба лесные звери, но "
            "лиса рыжая, хитрая и охотится, а ёж с колючками и защищается, "
            "сворачиваясь в клубок.",
        frozenset(("слон", "тигр")): "Слон и тигр — оба крупные животные, "
            "но слон огромный, мирный и с хоботом, а тигр — хищник с "
            "полосатой шкурой.",
        frozenset(("обезьяна", "лев")): "Обезьяна и лев — оба живут в "
            "тёплых краях, но обезьяна ловко лазает по деревьям, а лев — "
            "царь зверей с гривой и хищник.",
        frozenset(("утка", "петух")): "Утка и петух — оба домашние птицы, "
            "но утка плавает в воде и крякает, а петух с ярким гребнем и "
            "петушиным криком утром.",
        frozenset(("гусь", "курица")): "Гусь и курица — оба домашние "
            "птицы, но гусь большой, шипит и живёт у воды, а курица "
            "поменьше и несёт яйца.",
        frozenset(("слон", "жираф")): "Слон и жираф — оба крупные "
            "африканские животные, но слон огромный, серый и с хоботом, а "
            "жираф высокий, с длинной шеей и пятнистой шкурой.",
        frozenset(("свинья", "корова")): "Свинья и корова — оба домашние "
            "животные на ферме, но свинья толстая, розовая, с пятачком и "
            "хрюкает, а корова большая, даёт молоко и мычит.",
        frozenset(("ферма", "огород")): "Ферма и огород — оба место для "
            "выращивания, но ферма большая, с животными и полями, а огород — "
            "участок у дома, где растут овощи.",
        frozenset(("кот", "кошка")): "Кот и кошка — оба домашние животные, "
            "одного вида, но кот — самец, а кошка — самка.",
        frozenset(("курица", "индюк")): "Курица и индюк — оба домашние "
            "птицы, но курица небольшая и несёт яйца, а индюк большой, с "
            "распущенным хвостом и бородкой.",
        frozenset(("лошадь", "корова")): "Лошадь и корова — оба большие "
            "домашние животные, но лошадь быстрая, на ней ездят верхом, а "
            "корова спокойная и даёт молоко.",
        frozenset(("кролик", "свинья")): "Кролик и свинья — оба "
            "домашние животные, но кролик маленький, пушистый и ест траву, "
            "а свинья крупная, с пятачком.",
        frozenset(("петух", "индюк")): "Петух и индюк — оба крупные "
            "домашние птицы, но петух с ярким гребнем и будит кукареканьем, "
            "а индюк больше и распускает хвост.",
        frozenset(("капуста", "морковь")): "Капуста и морковь — оба "
            "овощи, но капуста растёт большим плотным кочаном из листьев, а "
            "морковь — сладкий вытянутый оранжевый корнеплод, растёт под "
            "землёй.",
        frozenset(("картофель", "свёкла")): "Картофель и свёкла — оба "
            "корнеплоды, но картофель в земле круглый и коричневый, а свёкла "
            "красная или бордовая и сладкая.",
        frozenset(("перец", "помидор")): "Перец и помидор — оба овощи на "
            "грядке, но перец зелёный или красный, глянцевый и бывает острым, "
            "а помидор круглый, сочный и красный.",
        frozenset(("молоток", "отвёртка")): "Молоток и отвёртка — оба "
            "инструменты, но молотком забивают гвозди ударами, а отвёрткой "
            "закручивают и откручивают шурупы.",
        frozenset(("отвёртка", "топор")): "Отвёртка и топор — оба "
            "инструменты, но отвёртка маленькая и закручивает шурупы, а топор "
            "большой и колет дрова.",
        frozenset(("шланг", "лейка")): "Шланг и лейка — оба для полива "
            "растений, но шланг длинный, гибкий и подаёт воду из крана, а "
            "лейка — переносная ёмкость с носиком и распылителем.",
        frozenset(("ведро", "тачка")): "Ведро и тачка — оба ёмкости для "
            "переноски, но ведро носят в руке, а тачку катят, и она возит "
            "больше груза.",
        frozenset(("чашка", "бокал")): "Чашка и бокал — оба посуда для "
            "питья, но чашка с ручкой, широкая, для чая, а бокал на тонкой "
            "ножке, хрупкий, для вина.",
        frozenset(("кружка", "бокал")): "Кружка и бокал — оба посуда для "
            "питья, но кружка объёмная, с большой ручкой, для чая или кофе, "
            "а бокал на ножке, для вина.",
        frozenset(("тарелка", "чашка")): "Тарелка и чашка — оба посуда для "
            "еды и питья, но тарелка плоская и широкая, на неё кладут еду, а "
            "чашка глубокая, из неё пьют.",
        frozenset(("миска", "чашка")): "Миска и чашка — оба глубокая "
            "посуда, но миска широкая и без ручки, из неё едят суп и кашу, а "
            "чашка меньше и из неё пьют.",
        frozenset(("нож", "вилка")): "Нож и вилка — оба столовые приборы, "
            "но ножом режут и отрезают, а вилкой накалывают и подносят еду "
            "ко рту.",
        frozenset(("ваза", "банка")): "Ваза и банка — оба ёмкости из "
            "стекла, но ваза красивая, в неё ставят цветы, а банка простая, "
            "в неё хранят заготовки и крупы.",
        frozenset(("дуршлаг", "тёрка")): "Дуршлаг и тёрка — оба кухонные "
            "предметы с отверстиями, но в дуршлаге отцеживают воду, а на "
            "тёрке трём овощи на мелкие кусочки.",
        frozenset(("линейка", "ластик")): "Линейка и ластик — оба "
            "школьные принадлежности, но линейкой измеряют и чертят прямые "
            "линии, а ластиком стирают карандаш.",
        frozenset(("карандаш", "ластик")): "Карандаш и ластик — оба "
            "школьные принадлежности, но карандашом рисуют и пишут, а "
            "ластиком стирают написанное карандашом.",
        frozenset(("клей", "ножниц")): "Клей и ножницы — оба для "
            "поделок и аппликаций, но чем-то намазывают и склеивают листы, "
            "а ножницами режут бумагу и ткань.",
        frozenset(("деньги", "монета")): "Деньги и монета — оба средство "
            "платежа, но деньги — это общее название (и купюры, и монеты), а "
            "монета — металлические круглые деньги.",
        frozenset(("циркуль", "ручка")): "Циркуль и ручка — оба "
            "принадлежности для письма и черчения, но циркулем чертят "
            "окружности, а ручкой пишут и чертят линии.",
        frozenset(("линейка", "карандаш")): "Линейка и карандаш — оба "
            "школьные принадлежности, но линейка ровная, по ней чертят "
            "прямые линии, а карандаш оставляет след на бумаге.",
        frozenset(("глобус", "доска")): "Глобус и доска — оба школьные "
            "пособия, но глобус — объёмная модель Земли, а доска — плоская "
            "поверхность, на ней пишут мелом.",
        frozenset(("холодильник", "плита")): "Холодильник и плита — оба "
            "кухонная бытовая техника, но холодильник хранит продукты "
            "холодными, а на плите готовят на огне.",
        frozenset(("плита", "микроволновка")): "Плита и микроволновка — оба "
            "устройства для приготовления пищи, но на плите готовят на огне "
            "в посуде, а микроволновка быстро разогревает еду волнами.",
        frozenset(("микроволновка", "кофемашина")): "Микроволновка и "
            "кофемашина — оба кухонная техника, но микроволновка разогревает "
            "и готовит еду, а кофемашина варит кофе.",
        frozenset(("тостер", "кофемашина")): "Тостер и кофемашина — оба "
            "кухонная техника для завтрака, но тостер поджаривает хлеб, а "
            "кофемашина варит кофе.",
        frozenset(("холодильник", "тостер")): "Холодильник и тостер — оба "
            "кухонная техника, но холодильник большой и хранит продукты "
            "холодными, а тостер маленький и поджаривает хлеб.",
        frozenset(("духовка", "тостер")): "Духовка и тостер — оба "
            "устройства для запекания и поджаривания, но духовка большая, в "
            "ней запекают блюда, а тостер маленький, для хлеба.",
        frozenset(("микроволновка", "утюг")): "Микроволновка и утюг — оба "
            "домашняя техника, но микроволновка на кухне разогревает еду, а "
            "утюгом гладят одежду.",
        frozenset(("рояль", "фортепиано")): "Рояль и фортепиано — оба "
            "клавишные музыкальные инструменты со струнами, но рояль большой, "
            "с крылом, стоит на ножках, а фортепиано компактное, "
            "вертикального типа.",
        frozenset(("пианино", "рояль")): "Пианино и рояль — оба клавишные "
            "инструменты со струнами, но пианино компактное, стоит у стены, "
            "а рояль большой, с открывающейся крышкой и гуще звучит.",
        frozenset(("саксофон", "труба")): "Саксофон и труба — оба медные "
            "духовые музыкальные инструменты, но саксофон изогнутый, с "
            "клавишами и мягким звуком, а труба прямая, с вентилями и "
            "звонким звуком.",
        frozenset(("арфа", "гитара")): "Арфа и гитара — оба струнные "
            "щипковые инструменты, но арфа большая, треугольная, с множеством "
            "струн, а гитара имеет корпус с грифом и шесть струн.",
        frozenset(("оркестр", "хор")): "Оркестр и хор — оба коллективы, "
            "но оркестр играет на музыкальных инструментах, а хор поёт "
            "голосами.",
        frozenset(("дирижёр", "композитор")): "Дирижёр и композитор — оба "
            "музыканты, но дирижёр управляет оркестром во время исполнения, "
            "а композитор пишет музыку.",
        frozenset(("певец", "певица")): "Певец и певица — оба исполнители "
            "вокальной музыки, но певец — мужчина, а певица — женщина.",
        frozenset(("врач", "хирург")): "Врач и хирург — оба доктора, но "
            "терапевт лечит лекарствами, а хирург делает операции.",
        frozenset(("стоматолог", "хирург")): "Стоматолог и хирург — оба "
            "врачи, но стоматолог лечит зубы, а хирург делает операции.",
        frozenset(("окулист", "терапевт")): "Окулист и терапевт — оба "
            "врачи, но окулист лечит глаза и зрение, а терапевт занимается "
            "общим лечением болезней.",
        frozenset(("кардиолог", "невролог")): "Кардиолог и невролог — оба "
            "узкие специалисты-врачи, но кардиолог лечит сердце и сосуды, а "
            "невролог — нервы и мозг.",
        frozenset(("хирург", "медсестра")): "Хирург и медсестра — оба "
            "работники больницы, но хирург делает операции, а медсестра "
            "помогает врачам и ухаживает за больными.",
        frozenset(("врач", "лекарство")): "Врач и лекарство — оба связаны "
            "с лечением, но врач — человек, который лечит, а лекарство — "
            "средство, которое помогает выздороветь.",
        frozenset(("температура", "давлен")): "Температура и давление — "
            "оба показатели здоровья в медицине, но температуру измеряют "
            "градусником, а давление — тонометром.",
        frozenset(("море", "озеро")): "Море и озеро — оба большие "
            "водоёмы, но море соединено с океаном и в нём вода солёная, а "
            "озеро окружено сушей и вода в нём обычно пресная.",
        frozenset(("залив", "пролив")): "Залив и пролив — оба части "
            "моря или океана, но залив — это вдающаяся в сушу часть воды, а "
            "пролив — узкий проход между берегами, соединяющий водоёмы.",
        frozenset(("залив", "бухта")): "Залив и бухта — оба вдающиеся в "
            "берег части моря, но залив большой, а бухта небольшая, хорошо "
            "укрытая и удобная для стоянки кораблей.",
        frozenset(("водопад", "река")): "Водопад и река — оба текущая "
            "вода, но река течёт по руслу и может быть спокойной, а водопад — "
            "вода, низвергающаяся с высокого обрыва.",
        frozenset(("канал", "река")): "Канал и река — оба водные пути, но "
            "канал выкопали люди, он прямой, а река течёт по своему "
            "естественному руслу.",
        frozenset(("болото", "озеро")): "Болото и озеро — оба водоёмы с "
            "стоячей водой, но озеро заполнено чистой водой, а болото — "
            "заросшее, топкое место с тиной и мхом.",
        frozenset(("остр", "полуостр")): "Остров и полуостров — оба "
            "участки суши у воды, но остров со всех сторон окружён водой, а "
            "полуостров одной стороной соединён с материком.",
        frozenset(("ветер", "ураган")): "Ветер и ураган — оба движение "
            "воздуха, но ветер обычный, может быть лёгким, а ураган — очень "
            "сильный ветер с разрушениями.",
        frozenset(("гололёд", "иней")): "Гололёд и иней — оба зимние "
            "ледяные явления, но гололёд — скользкий ледяной слой на земле, "
            "а иней — искрящиеся кристаллики льда на ветках и траве.",
        frozenset(("радуга", "туман")): "Радуга и туман — оба явления "
            "с влагой в воздухе, но радуга — разноцветная дуга после дождя "
            "на солнце, а туман — густое облако у самой земли.",
        frozenset(("ливень", "град")): "Ливень и град — оба осадки из "
            "неба, но ливень — очень сильный дождь водой, а град — падающие "
            "кусочки льда.",
        frozenset(("изморозь", "иней")): "Изморозь и иней — оба ледяные "
            "явления, но изморозь осаждается на проводах и ветках пушистым "
            "слоем, а иней — мелкие кристаллики на траве утром.",
        frozenset(("жара", "мороз")): "Жара и мороз — оба холод и тепло в "
            "крайней степени, но жара — сильный зной летом, а мороз — сильный "
            "холод зимой.",
        frozenset(("снег", "иней")): "Снег и иней — оба осадки из льда, "
            "но снег — пушистые хлопья, падающие с неба, а иней — тонкие "
            "кристаллики на поверхности.",
        frozenset(("молоко", "вода")): "Молоко и вода — оба жидкости для "
            "питья, но молоко белое, питательное, от коровы, а вода прозрачная "
            "и без вкуса.",
        frozenset(("компот", "сок")): "Компот и сок — оба сладкие "
            "напитки из фруктов, но компот варят из ягод и фруктов в воде с "
            "сахаром, а сок отжимают из фруктов.",
        frozenset(("чай", "компот")): "Чай и компот — оба напитки, но чай "
            "заваривают из листьев и пьют горячим, а компот варят из фруктов "
            "и пьют тёплым или холодным.",
        frozenset(("лимонад", "сок")): "Лимонад и сок — оба прохладительные "
            "напитки, но лимонад газированный и сладкий, а сок натуральный, "
            "из фруктов или овощей.",
        frozenset(("молоко", "йогурт")): "Молоко и йогурт — оба молочные "
            "продукты, но молоко жидкое и пьют его, а йогурт густой, "
            "сквашенный и едят ложечкой.",
        frozenset(("морс", "лимонад")): "Морс и лимонад — оба напитки, но "
            "морс делают из ягод с водой и сахаром, чаще тёплый, а лимонад — "
            "газированный и охлаждённый.",
        frozenset(("вода", "лимонад")): "Вода и лимонад — оба напитки, но "
            "вода чистая и без вкуса, а лимонад сладкий и газированный.",
        frozenset(("берёза", "липа")): "Берёза и липа — оба лиственные "
            "деревья, но у берёзы ствол белый с чёрными чёрточками, а у липы "
            "тёмный ствол и душистые цветы.",
        frozenset(("дуб", "тополь")): "Дуб и тополь — оба большие "
            "деревья, но дуб крепкий, с жёлудями и широкой листвой, а тополь "
            "высокий, стройный, с дрожащими листьями.",
        frozenset(("ива", "рябина")): "Ива и рябина — оба лиственные "
            "деревья, но ива растёт у воды со свисающими ветками, а рябина — "
            "с яркими красными ягодами осенью.",
        frozenset(("клён", "рябина")): "Клён и рябина — оба лиственные "
            "деревья, но у клёна резные листья, осенью красные, а у рябины — "
            "перистые листья и красные ягоды.",
        frozenset(("ель", "тополь")): "Ель и тополь — оба деревья, но ель "
            "вечнозелёная с иголками вместо листьев, а тополь лиственный и "
            "сбрасывает листья на зиму.",
        frozenset(("ель", "рябина")): "Ель и рябина — оба дерева, но ель "
            "вечнозелёная, с шишками и иголками, а рябина лиственная, с "
            "красными ягодами.",
        frozenset(("ива", "липа")): "Ива и липа — оба лиственные деревья, "
            "но ива склоняется над водой с длинными ветками, а липа высокая, "
            "с душистыми цветами, полезными пчёлам.",
        frozenset(("компьютер", "телевизор")): "Компьютер и телевизор — "
            "оба электронные устройства с экраном, но компьютер создан для "
            "работы и игр, на нём можно печатать, а телевизор предназначен "
            "для просмотра передач и фильмов.",
        frozenset(("микрофон", "колонка")): "Микрофон и колонка — оба "
            "устройства для звука, но микрофон улавливает голос и звук, а "
            "колонка воспроизводит звук вслух.",
        frozenset(("смартфон", "планшет")): "Смартфон и планшет — оба "
            "сенсорные мобильные устройства, но смартфон компактный, "
            "для звонков и связи, а планшет больше, для фильмов и чтения.",
        frozenset(("кетчуп", "майонез")): "Кетчуп и майонез — оба "
            "соусы, но кетчуп красный, из томатов, а майонез белый, из "
            "яиц и масла.",
        frozenset(("горчица", "кетчуп")): "Горчица и кетчуп — оба "
            "соусы, но горчица острая, жёлтая, а кетчуп сладковатый, "
            "красный, из томатов.",
        frozenset(("уксус", "сметана")): "Уксус и сметана — оба "
            "жидкие продукты для еды, но уксус кислый и прозрачный, а "
            "сметана белая, густая и жирная.",
        frozenset(("колбаса", "сосиска")): "Колбаса и сосиска — оба "
            "мясные изделия, но колбаса нарезается кружками и подаётся на "
            "бутерброд, а сосиска длинная тонкая, её варят или жарят.",
        frozenset(("мёд", "варенье")): "Мёд и варенье — оба сладости, "
            "но мёд делают пчёлы из нектара, а варенье варят из ягод и "
            "фруктов с сахаром.",
        frozenset(("горчица", "майонез")): "Горчица и майонез — оба "
            "соусы, но горчица острая и жёлтая, а майонез нежный, белый и "
            "жирный.",
        frozenset(("сметана", "майонез")): "Сметана и майонез — оба "
            "белые густые продукты для заправки, но сметана молочная и "
            "кисловатая, а майонез из яиц и масла и более жирный.",
        frozenset(("лук", "петрушка")): "Лук и петрушка — оба овощи и "
            "приправы, но лук имеет едкий вкус и растёт луковицей, а "
            "петрушка — душистая зелень с нежными листьями.",
        frozenset(("солов", "скворец")): "Соловей и скворец — оба "
            "певчие птицы, но соловей знаменит красивой трелью, а скворец "
            "подражает чужим звукам и гнёзда вьёт в скворечнике.",
        frozenset(("вороб", "голубь")): "Воробей и голубь — оба городские "
            "птицы, но воробей маленький, коричнево-серый и прыгает, а голубь "
            "крупнее, сизый и ходит, гуляя по земле.",
        frozenset(("сокол", "ястреб")): "Сокол и ястреб — оба хищные "
            "птицы, но сокол пикирует на добычу с высоты на огромной "
            "скорости, а ястреб выслеживает и хватает её в лесу.",
        frozenset(("лещ", "судак")): "Лещ и судак — оба пресноводные "
            "рыбы, но лещ плоский, серебристый и живёт в стаях, а судак "
            "хищник, вытянутый, с острыми зубами.",
        frozenset(("скумбр", "сельдь")): "Скумбрия и сельдь — обе морские "
            "рыбы, но скумбрия плотная, с полосами на спине и жирная, а "
            "сельдь серебристая, длинная и более нежная.",
        frozenset(("камбала", "треска")): "Камбала и треска — обе морские "
            "рыбы, но камбала плоская, лежит на дне, а треска объёмная, "
            "пятнистая, живёт в толще воды.",
        frozenset(("сом", "белуга")): "Сом и белуга — оба крупные рыбы, "
            "но сом живёт в реках и прячется на дне, а белуга — проходная "
            "рыба с ценным чёрным икрой.",
        frozenset(("горох", "гречка")): "Горох и гречка — оба "
            "продукты для каши, но горох — боб, круглый и зелёный или "
            "жёлтый, а гречка — тёмное зерно гречихи.",
        frozenset(("фасоль", "гречка")): "Фасоль и гречка — оба "
            "растительные продукты для еды, но фасоль — удлинённый боб, а "
            "гречка — мелкое тёмное зерно для каши.",
        frozenset(("макарон", "спагетти")): "Макароны и спагетти — оба "
            "изделия из теста, но макароны могут быть разной формы, а "
            "спагетти — именно длинные тонкие трубочки.",
        frozenset(("бутерброд", "хлеб")): "Бутерброд и хлеб — оба еда из "
            "теста, но хлеб — это сам хлебный продукт, а бутерброд — хлеб "
            "с маслом, колбасой или сыром сверху.",
        frozenset(("каша", "блин")): "Каша и блин — оба блюда из муки и "
            "зерна, но кашу варят из круп в воде или молоке, а блин жарят "
            "на сковороде из жидкого теста.",
        frozenset(("пирог", "пельмени")): "Пирог и пельмени — оба блюда "
            "из теста с начинкой, но пирог большой, с начинкой внутри или "
            "сверху, а пельмени маленькие, лепят с мясом и варят.",
        frozenset(("вареники", "блин")): "Вареники и блин — оба блюда из "
            "теста, но вареники лепят с начинкой и варят, а блин тонкий и "
            "жарят на сковороде.",
        frozenset(("шоколад", "халва")): "Шоколад и халва — оба сладости, "
            "но шоколад делают из какао-бобов и сахара, а халву — из "
            "семечек или орехов с сахаром.",
        frozenset(("зефир", "мармелад")): "Зефир и мармелад — оба "
            "нежные сладости, но зефир мягкий, воздушный, на фруктовом пюре, "
            "а мармелад упругий, желеобразный.",
        frozenset(("мармелад", "конфета")): "Мармелад и конфета — оба "
            "сладости, но мармелад мягкий, желеобразный, из фруктового "
            "пюре, а конфета — маленькое сладкое лакомство с начинкой.",
        frozenset(("пирожн", "торт")): "Пирожное и торт — оба "
            "сладкие десерты из теста с кремом, но пирожное маленькое, на "
            "одну порцию, а торт большой, на всех.",
        frozenset(("конфета", "печенье")): "Конфета и печенье — оба "
            "сладости, но конфета маленькая, обычно с начинкой и обёрткой, "
            "а печенье — выпеченное лакомство из теста.",
        frozenset(("морожен", "торт")): "Мороженое и торт — оба сладкие "
            "лакомства, но мороженое холодное, из сливок, а торт — большое "
            "выпеченное изделие с кремом.",
        frozenset(("кекс", "пирожн")): "Кекс и пирожное — оба сладкая "
            "выпечка, но кекс цельный, пропитанный и нарезается кусками, а "
            "пирожное маленькое, отдельным кусочком с кремом.",
        frozenset(("борьба", "гимнастика")): "Борьба и гимнастика — оба "
            "спортивные занятия, но борьба — это состязание на силу и "
            "приёмы, а гимнастика — упражнения на гибкость и ловкость.",
        frozenset(("бег", "лыжи")): "Бег и лыжи — оба способа быстро "
            "двигаться, но бегут на ногах по земле, а на лыжах скользят по "
            "снегу.",
        frozenset(("плаван", "лыжи")): "Плавание и лыжи — оба зимние и "
            "водные виды спорта, но плавание — движение в воде, а лыжи — "
            "скольжение по снегу.",
        frozenset(("велосипед", "бег")): "Велосипед и бег — оба способа "
            "быстро двигаться, но велосипед — это транспорт с колёсами, а "
            "бег — движение на своих ногах.",
        frozenset(("гимнастика", "плаван")): "Гимнастика и плавание — "
            "оба виды спорта, но гимнастика — упражнения на снарядах и "
            "гибкость, а плавание — движение и соревнования в воде.",
        frozenset(("теннис", "хокк")): "Теннис и хоккей — оба игры с "
            "мячом и ракеткой или клюшкой, но в теннис бьют ракеткой по "
            "мячу, а в хоккей забивают шайбу клюшкой.",
        frozenset(("велосипед", "коньки")): "Велосипед и коньки — оба "
            "средства для движения, но велосипед с колёсами, на нём едут по "
            "дороге, а коньки с лезвиями, на них скользят по льду.",
        frozenset(("супермаркет", "рынок")): "Супермаркет и рынок — оба "
            "места покупки продуктов, но супермаркет — крытый магазин со "
            "стеллажами, а рынок — торговые ряды, где торгуют продавцы.",
        frozenset(("поликлиника", "аптека")): "Поликлиника и аптека — оба "
            "медицинские учреждения, но в поликлинике врачи осматривают и "
            "лечат, а в аптеке продают лекарства.",
        frozenset(("библиотека", "школа")): "Библиотека и школа — оба "
            "места для учёбы, но в школе учат и проводят уроки, а в "
            "библиотеке выдают книги для чтения.",
        frozenset(("метро", "вокзал")): "Метро и вокзал — оба "
            "транспортные узлы, но метро — подземная городская дорога, а "
            "вокзал — станция для поездов дальнего следования.",
        frozenset(("кисть", "ладонь")): "Кисть и ладонь — оба части руки, "
            "но кисть — вся рука от запястья до кончиков пальцев, а ладонь — "
            "её внутренняя сторона без пальцев.",
        frozenset(("кисть", "рука")): "Кисть и рука — части верхней "
            "конечности, но рука — вся конечность от плеча, а кисть — её "
            "конец с пальцами.",
        frozenset(("волос", "кожа")): "Волосы и кожа — оба покровы тела, "
            "но кожа покрывает всё тело, а волосы — тонкие образования на "
            "коже головы и тела.",
        frozenset(("кожа", "ноготь")): "Кожа и ноготь — оба части "
            "покрова тела, но кожа — мягкий слой, покрывающий тело, а ноготь "
            "— твёрдая пластинка на кончиках пальцев.",
        frozenset(("алюмин", "титан")): "Алюминий и титан — оба лёгкие "
            "металлы, но алюминий мягкий и серебристый, а титан очень "
            "прочный и используется в авиации.",
        frozenset(("магн", "кальц")): "Магний и кальций — оба химические "
            "элементы, важные для тела, но магний нужен мышцам и нервам, а "
            "кальций — костям и зубам.",
        frozenset(("натр", "калий")): "Натрий и калий — оба металлы "
            "химические элементы, но натрий есть в соли, а калий — во "
            "фруктах и овощах, оба важны для работы клеток.",
        frozenset(("железо", "алюмин")): "Железо и алюминий — оба "
            "металлы, но железо тяжёлое, магнитное и ржавеет, а алюминий "
            "лёгкий, не ржавеет и мягкий.",
        frozenset(("медь", "алюмин")): "Медь и алюминий — оба металлы, "
            "проводящие ток, но медь красноватая и тяжёлая, а алюминий "
            "серебристый и лёгкий.",
        frozenset(("титан", "железо")): "Титан и железо — оба прочные "
            "металлы, но титан лёгкий и не корродирует, а железо тяжёлое и "
            "ржавеет во влаге.",
        frozenset(("сталь", "медь")): "Сталь и медь — оба прочные металлы, "
            "но сталь твёрдая, серая, из неё делают инструменты, а медь "
            "красноватая, мягкая и хорошо проводит ток.",
        frozenset(("брюки", "джинс")): "Брюки и джинсы — оба одежда для "
            "ног, но брюки делают из разных тканей и они классические, а "
            "джинсы — из плотной синей ткани, прочные и повседневные.",
        frozenset(("платье", "рубашка")): "Платье и рубашка — оба "
            "предметы одежды, но платье — цельный женский наряд от плеч, а "
            "рубашка — верхняя одежда с пуговицами и рукавами.",
        frozenset(("шарф", "перчатки")): "Шарф и перчатки — оба "
            "зимние аксессуары, но шарф носят на шее, а перчатки — на "
            "руках.",
        frozenset(("носки", "перчатки")): "Носки и перчатки — оба "
            "одежда для конечностей, но носки надевают на ноги, а перчатки "
            "— на руки.",
        frozenset(("рубашка", "брюки")): "Рубашка и брюки — оба "
            "предметы одежды, но рубашка — верхняя одежда на торс, а "
            "брюки — одежда для ног.",
        frozenset(("юбка", "брюки")): "Юбка и брюки — оба предметы "
            "одежды для нижней части тела, но юбка открывает ноги, а брюки "
            "покрывают каждую ногу отдельно.",
        frozenset(("шарф", "шапка")): "Шарф и шапка — оба зимние "
            "аксессуары, но шарф носят на шее, а шапку — на голове.",
        frozenset(("снегирь", "вороб")): "Снегирь и воробей — оба "
            "зимующие птицы, но снегирь красногрудый и появляется зимой, а "
            "воробей коричневато-серый и живёт рядом с человеком круглый год.",
        frozenset(("дятел", "синица")): "Дятел и синица — оба лесные "
            "птицы, но дятел долбит дерево клювом и ищет насекомых под корой, "
            "а синица маленькая, проворная и питается семенами.",
        frozenset(("кукушка", "солов")): "Кукушка и соловей — оба "
            "перелётные птицы, но кукушка подкладывает яйца в чужие гнёзда и "
            "кричит «ку-ку», а соловей славится красивой песней.",
        frozenset(("журавль", "цапля")): "Журавль и цапля — оба "
            "длинноногие болотные птицы, но журавль серый и громко курлычет, "
            "а цапля белая или серая и охотится на рыбу, стоя на одной ноге.",
        frozenset(("огурец", "кабачок")): "Огурец и кабачок — оба "
            "длинные зелёные овощи, но огурец едят свежим в салате, а "
            "кабачок обычно тушат или жарят.",
        frozenset(("тыква", "огурец")): "Тыква и огурец — оба бахчевые "
            "растения, но тыква большая, оранжевая и сладкая, а огурец "
            "зелёный, сочный и едят его свежим.",
        frozenset(("кукуруза", "горох")): "Кукуруза и горох — оба "
            "зерновые культуры с зёрнами в стручках, но кукуруза золотая "
            "крупная, а горох зелёный и круглый.",
        frozenset(("картофель", "огурец")): "Картофель и огурец — оба "
            "овощи, но картофель растёт в земле и его варят или жарят, а "
            "огурец растёт на кусте и его едят свежим.",
        frozenset(("капуста", "помидор")): "Капуста и помидор — оба "
            "овощи, но капуста растёт плотным кочаном из листьев, а помидор "
            "круглый, красный и сочный.",
        frozenset(("капуста", "огурец")): "Капуста и огурец — оба овощи, "
            "но капуста — плотный кочан из листьев, а огурец длинный, "
            "зелёный и сочный.",
        frozenset(("морковь", "огурец")): "Морковь и огурец — оба овощи, "
            "но морковь оранжевая, растёт в земле и сладкая, а огурец "
            "зелёный, сочный и не сладкий.",
        frozenset(("строитель", "плотник")): "Строитель и плотник — "
            "оба работники на стройке, но строитель строит здания в целом, "
            "а плотник обрабатывает дерево и делает деревянные конструкции.",
        frozenset(("маляр", "штукатур")): "Маляр и штукатур — оба "
            "рабочие строительных профессий, но маляр красит и красит "
            "поверхности, а штукатур наносит и выравнивает штукатурку.",
        frozenset(("капитан", "штурман")): "Капитан и штурман — оба "
            "работники на корабле, но капитан командует всем судном, а "
            "штурман прокладывает курс и ориентируется в пути.",
        frozenset(("машинист", "водитель")): "Машинист и водитель — "
            "оба управляют транспортом, но машинист водит поезда, а "
            "водитель — автомобиль или автобус.",
        frozenset(("полицейск", "пожарн")): "Полицейский и пожарный — "
            "оба работники службы безопасности, но полицейский следит за "
            "порядком и ловит нарушителей, а пожарный тушит пожары.",
        frozenset(("сторож", "охранник")): "Сторож и охранник — оба "
            "охраняют объекты, но сторож следит за порядком и ходит по "
            "территории, а охранник защищает людей и имущество, проверяет "
            "пропуска.",
        frozenset(("швея", "портн")): "Швея и портной — оба шьют "
            "одежду, но швея шьёт по готовым лекалам и изделиям, а портной "
            "снимает мерки и шьёт одежду по индивидуальному заказу.",
        frozenset(("пирог", "ватрушка")): "Пирог и ватрушка — оба "
            "сдобная выпечка, но пирог большой, с начинкой внутри, а "
            "ватрушка открытая, круглая, с творогом в середине.",
        frozenset(("пряник", "ватрушка")): "Пряник и ватрушка — оба "
            "сдобные изделия, но пряник сладкий, пряный, без начинки, а "
            "ватрушка с творогом сверху.",
        frozenset(("хлеб", "булочка")): "Хлеб и булочка — оба выпечка "
            "из теста, но хлеб большой, пресноватый, для еды с супом, а "
            "булочка маленькая, сладкая и мягкая.",
        frozenset(("пирог", "пряник")): "Пирог и пряник — оба сладкая "
            "выпечка, но пирог большой, с начинкой, а пряник маленький, "
            "плотный, пряный.",
        frozenset(("батон", "ватрушка")): "Батон и ватрушка — оба "
            "хлебобулочные изделия, но батон длинный, белый, нарезают на "
            "ломтики, а ватрушка круглая, с творогом в середине.",
        frozenset(("пенал", "тетрадь")): "Пенал и тетрадь — оба "
            "школьные принадлежности, но в пенале хранят ручки и карандаши, "
            "а в тетради пишут и делают записи.",
        frozenset(("звонок", "перемена")): "Звонок и перемена — оба "
            "часть школьного дня, но звонок — звук, оповещающий о начале и "
            "конце урока, а перемена — время отдыха между уроками.",
        frozenset(("гвоздь", "болт")): "Гвоздь и болт — оба крепёжные "
            "изделия, но гвоздь забивают молотком, без резьбы, а болт "
            "вкручивают ключом и закрепляют гайкой.",
        frozenset(("шуруп", "болт")): "Шуруп и болт — оба крепёжные "
            "изделия с резьбой, но шуруп ввинчивают в дерево отвёрткой, а "
            "болт вставляют в сквозное отверстие и затягивают гайкой.",
        frozenset(("резина", "каучук")): "Резина и каучук — оба "
            "упругие материалы, но каучук — природный сок дерева, а резина "
            "— материал, получаемый из каучука обработкой, из неё делают "
            "шины и обувь.",
        frozenset(("пластик", "резина")): "Пластик и резина — оба "
            "синтетические материалы, но пластик твёрдый, а резина упругая "
            "и тянется.",
        frozenset(("шерсть", "хлопок")): "Шерсть и хлопок — оба "
            "натуральные волокна, но шерсть получают от овец, она тёплая и "
            "мягкая, а хлопок растительный, лёгкий и дышащий.",
        frozenset(("фарфор", "керамика")): "Фарфор и керамика — оба "
            "материалы из обожжённой глины, но фарфор тонкий, белый и "
            "полупрозрачный, а керамика грубее и плотнее.",
        frozenset(("ткань", "кожа")): "Ткань и кожа — оба материалы для "
            "одежды, но ткань плетут из нитей, а кожа — обработанная шкура "
            "животного, плотная и прочная.",
        frozenset(("шёлк", "хлопок")): "Шёлк и хлопок — оба натуральные "
            "ткани для одежды, но шёлк гладкий и блестящий, из нитей "
            "шелкопряда, а хлопок мягкий, матовый и растительный.",
        frozenset(("дерево", "пластик")): "Дерево и пластик — оба "
            "материалы для изделий, но дерево натуральное, прочное, со "
            "временем стареет, а пластик синтетический, лёгкий и долговечный.",
        frozenset(("котлета", "отбивн")): "Котлета и отбивная — оба "
            "мясные блюда, но котлета делается из рубленого фарша, а "
            "отбивная — цельный кусок мяса, отбитый и обжаренный.",
        frozenset(("суп", "бульон")): "Суп и бульон — оба жидкие первые "
            "блюда, но суп готовят с овощами и разными добавками, а бульон — "
            "только наваристый отвар из мяса или овощей.",
        frozenset(("котлета", "шашлык")): "Котлета и шашлык — оба "
            "мясные блюда, но котлета из фарша, сплющенная и жареная на "
            "сковороде, а шашлык из кусочков, нанизанных на шампур.",
        frozenset(("кролик", "курица")): "Кролик и курица — оба "
            "домашние животные, которых разводят ради мяса, но кролик — "
            "грызун с длинными ушами, а курица — птица, которая несёт яйца.",
        frozenset(("стол", "кресло")): "Стол и кресло — оба мебель, но "
            "за столом пишут и едят, а в кресле сидят отдыхая.",
        frozenset(("стол", "табурет")): "Стол и табурет — оба предметы "
            "мебели, но стол — плоская поверхность на ножках, а табурет — "
            "просторное сиденье без спинки.",
        frozenset(("диван", "стул")): "Диван и стул — оба мебель для "
            "сидения, но диван мягкий, длинный, на нём сидят несколько "
            "человек, а стул жёсткий, на одного.",
        frozenset(("шкаф", "стол")): "Шкаф и стол — оба предметы мебели, "
            "но в шкафу хранят вещи за дверцами, а на столе размещают "
            "вещи и за ним работают.",
        frozenset(("кресло", "табурет")): "Кресло и табурет — оба мебель "
            "для сидения, но кресло мягкое, с подлокотниками и спинкой, а "
            "табурет жёсткий, без спинки.",
        frozenset(("полка", "стол")): "Полка и стол — оба предметы "
            "мебели с горизонтальной поверхностью, но полка прикреплена к "
            "стене для хранения, а стол стоит на ножках и за ним работают.",
        frozenset(("зеркало", "стол")): "Зеркало и стол — оба предметы "
            "внутреннего убранства, но зеркало отражает человека для "
            "осмотра, а стол — для работы и хранения вещей.",
        frozenset(("автобус", "троллейбус")): "Автобус и троллейбус — оба "
            "вид общественного транспорта, но автобус едет на бензине и "
            "может менять маршрут, а троллейбус питается от проводов сверху.",
        frozenset(("автомобиль", "грузовик")): "Автомобиль и грузовик — оба "
            "транспорт на колёсах, но автомобиль везёт людей и вещи, а "
            "грузовик в основном перевозит тяжёлые грузы.",
        frozenset(("машина", "такси")): "Машина и такси — оба транспорт, но "
            "машиной владеет хозяин и управляет сам, а такси — машина с "
            "водителем, которая возит пассажиров за плату.",
        frozenset(("лодка", "яхта")): "Лодка и яхта — оба плавают по воде, "
            "но лодка маленькая, простая и без кают, а яхта — большое "
            "судно для отдыха и дальних плаваний.",
        frozenset(("трактор", "экскаватор")): "Трактор и экскаватор — оба "
            "сельхоз- и строительная техника на колёсах, но трактор тянет "
            "и обрабатывает землю, а экскаватор копает и грузит грунт.",
        frozenset(("барабан", "бубен")): "Барабан и бубен — оба ударные "
            "музыкальные инструменты, но барабан круглый, по нему бьют "
            "палочками, а бубен плоский с бубенцами и легче по звуку.",
        frozenset(("флейта", "труба")): "Флейта и труба — оба духовые "
            "музыкальные инструменты, но во флейту дуют сбоку и звук мягкий, "
            "а в трубу дуют и звук громкий, медный.",
        frozenset(("арфа", "виолончель")): "Арфа и виолончель — оба "
            "струнные музыкальные инструменты, но арфа большая, в форме "
            "треугольника, струны щиплют, а виолончель держат между колен "
            "и играют смычком.",
        frozenset(("синтезатор", "пианино")): "Синтезатор и пианино — оба "
            "клавишные музыкальные инструменты, но пианино издаёт звук "
            "струнами и молоточками, а синтезатор — электронный и умеет "
            "много разных звуков.",
        frozenset(("гобой", "кларнет")): "Гобой и кларнет — оба духовые "
            "деревянные инструменты, но у гобоя двойная трость и звук "
            "носовой, а у кларнета одна трость и звук мягче.",
        frozenset(("заяц", "волк")): "Заяц и волк — оба дикие животные, но "
            "заяц травоядный, быстрый и пугливый, а волк — хищник, который "
            "охотится стаей.",
        frozenset(("кролик", "медведь")): "Кролик и медведь — оба "
            "млекопитающие, но кролик маленький, травоядный и быстрый, а "
            "медведь крупный, всеядный и сильный хищник.",
        frozenset(("хомяк", "кролик")): "Хомяк и кролик — оба небольшие "
            "грызуны, которых держат дома, но хомяк совсем маленький и "
            "ночной, а кролик крупнее, дневной и любит траву.",
        frozenset(("крыша", "чердак")): "Крыша и чердак — обе части дома, "
            "но крыша снаружи покрывает здание, а чердак — помещение под "
            "ней, где хранят старые вещи.",
        frozenset(("крыша", "подвал")): "Крыша и подвал — обе части дома, "
            "но крыша сверху и защищает от дождя, а подвал внизу и служит "
            "для хранения.",
        frozenset(("крыша", "стена")): "Крыша и стена — обе части дома, но "
            "крыша лежит сверху и закрывает от осадков, а стена стоит "
            "вертикально и держит помещение.",
        frozenset(("стена", "потолок")): "Стена и потолок — обе части "
            "помещения, но стена вертикальная и ограничивает комнату по "
            "бокам, а потолок горизонтальный и нависает сверху.",
        frozenset(("окно", "дверь")): "Окно и дверь — оба проёма в стене, "
            "но через дверь входят и выходят, а окно пропускает свет и "
            "воздух.",
        frozenset(("лестница", "эскалатор")): "Лестница и эскалатор — оба "
            "служат для подъёма между этажами, но по лестнице идут пешком, "
            "а эскалатор сам везёт стоящих людей.",
        frozenset(("молния", "гром")): "Молния и гром — оба явления грозы, "
            "но молния это яркая вспышка электричества, а гром — гулкий "
            "звук, который слышен позже.",
        frozenset(("кредит", "ипотека")): "Кредит и ипотека — оба заёмные "
            "деньги, но кредит берут на любые нужды и на короткий срок, а "
            "ипотеку — на покупку жилья и на много лет.",
        frozenset(("вклад", "кредит")): "Вклад и кредит — оба связаны с "
            "банком и деньгами, но вклад кладут в банк под проценты, а "
            "кредит берут у банка и возвращают с процентами.",
        frozenset(("грипп", "простуда")): "Грипп и простуда — обе болезни "
            "с температурой и кашлем, но грипп вызывается вирусом и "
            "протекает тяжело, а простуда обычно легче.",
        frozenset(("тревога", "спокойствие")): "Тревога и спокойствие — "
            "противоположные состояния, тревога это беспокойство и "
            "ожидание плохого, а спокойствие — ровное мирное настроение.",
        frozenset(("минута", "час")): "Минута и час — обе единицы "
            "времени, но минута короткая и в часе их шестьдесят, а час "
            "длинный и равен шестидесяти минутам.",
        frozenset(("век", "эпоха")): "Век и эпоха — оба большие отрезка "
            "времени, но век это ровно сто лет, а эпоха — период с "
            "особым укладом и событиями.",
        frozenset(("сезон", "год")): "Сезон и год — оба отрезка времени, "
            "но сезон это одна часть года с особым климатом, а год — "
            "целый круг из четырёх сезонов.",
        frozenset(("жук", "кузнечик")): "Жук и кузнечик — оба насекомые, "
            "но жук ползает и часто имеет твёрдый панцирь, а кузнечик "
            "прыгает и стрекочет.",
        frozenset(("туфли", "сапоги")): "Туфли и сапоги — обе виды обуви, "
            "но туфли низкие и нарядные, а сапоги высокие и защищают от "
            "холода.",
        frozenset(("вертолёт", "поезд")): "Вертолёт и поезд — оба "
            "транспорт, но вертолёт летает по воздуху и не зависит от "
            "путей, а поезд едет по рельсам.",
        frozenset(("мотоцикл", "машина")): "Мотоцикл и машина — оба "
            "транспорт на колёсах, но мотоцикл двухколёсный и открытый, а "
            "машина на четырёх колёсах и с кузовом.",
        frozenset(("велосипед", "автомобиль")): "Велосипед и автомобиль — "
            "оба транспорт на колёсах, но велосипед едет от силы ног и без "
            "мотора, а автомобиль от двигателя.",
        frozenset(("корабль", "теплоход")): "Корабль и теплоход — оба "
            "плавают по воде, но корабль бывает и парусным, и военным, а "
            "теплоход — пассажирское судно с двигателем.",
        frozenset(("трактор", "грузовик")): "Трактор и грузовик — оба "
            "машины на колёсах, но трактор работает в поле и тянет "
            "прицепы, а грузовик возит грузы по дорогам.",
        frozenset(("катер", "корабль")): "Катер и корабль — оба плавают по "
            "воде, но катер небольшой и быстрый, а корабль большой и "
            "вмещает много людей и груза.",
        frozenset(("самолёт", "корабль")): "Самолёт и корабль — оба "
            "транспорт для дальних поездок, но самолёт летает по воздуху, "
            "а корабль плывёт по воде.",
        frozenset(("электричка", "трамвай")): "Электричка и трамвай — оба "
            "работают от электричества и ездят по рельсам, но электричка "
            "возит между городами, а трамвай — по улицам города.",
        frozenset(("пила", "дрель")): "Пила и дрель — оба инструменты, но "
            "пилой отрезают и распиливают, а дрелью сверлят отверстия.",
        frozenset(("молоток", "пила")): "Молоток и пила — оба "
            "инструменты, но молотком забивают гвозди, а пилой режут "
            "дерево.",
        frozenset(("топор", "лопата")): "Топор и лопата — оба инструменты "
            "для работы, но топором рубят дерево, а лопатой копают землю.",
        frozenset(("дуршлаг", "кастрюля")): "Дуршлаг и кастрюля — оба "
            "предметы для готовки, но в кастрюле варят, а дуршлаг нужен, "
            "чтобы сливать воду.",
        frozenset(("болото", "пруд")): "Болото и пруд — оба водоёмы, но "
            "болото вязкое и топкое, а пруд — стоячая вода, в которой "
            "можно купаться.",
        frozenset(("гора", "море")): "Гора и море — оба природные "
            "объекты, но гора это высокий подъём земли, а море — большое "
            "пространство солёной воды.",
        frozenset(("экзамен", "зачёт")): "Экзамен и зачёт — обе проверки "
            "знаний, но экзамен сдаётся по билетам и с оценкой, а зачёт "
            "просто подтверждает, что предмет освоен.",
        frozenset(("вирус", "антивирус")): "Вирус и антивирус — оба "
            "связаны с вредоносными программами, но вирус вредит "
            "компьютеру, а антивирус его находит и удаляет.",
        frozenset(("сметана", "творог")): "Сметана и творог — оба "
            "кисломолочные продукты, но сметана жидкая и ею заправляют, а "
            "творог густой и его едят ложкой.",
        frozenset(("кошка", "корова")): "Кошка и корова — оба домашние "
            "животные, но кошка небольшая и живёт в доме, а корова "
            "крупная и даёт молоко.",
        frozenset(("собака", "корова")): "Собака и корова — оба домашние "
            "животные, но собака охраняет и живёт рядом с человеком, а "
            "корова пасётся и даёт молоко.",
        frozenset(("карась", "окунь")): "Карась и окунь — обе пресноводные "
            "рыбы, но карась живёт в прудах и питается растительностью, а "
            "окунь хищный и держится в реках.",
        frozenset(("сом", "щука")): "Сом и щука — обе хищные рыбы, но сом "
            "крупный, без чешуи и живёт у дна, а щука поменьше и "
            "охотится в зарослях.",
        frozenset(("акула", "сом")): "Акула и сом — обе крупные рыбы, но "
            "акула морская и опасна для человека, а сом пресноводный и "
            "живёт в реках.",
        frozenset(("мыло", "шампунь")): "Мыло и шампунь — оба средства для "
            "мытья, но мыло твёрдое и им моют руки и тело, а шампунь "
            "жидкий и предназначен для волос.",
        frozenset(("футбол", "волейбол")): "Футбол и волейбол — обе "
            "командные игры с мячом, но в футболе бьют по мячу ногами и "
            "забивают в ворота, а в волейболе бросают руками через сетку.",
        frozenset(("волейбол", "теннис")): "Волейбол и теннис — обе игры с "
            "мячом через сетку, но в волейболе играют командой и руками, а "
            "в теннисе один на один ракеткой.",
        frozenset(("врач", "учитель")): "Врач и учитель — обе профессии с "
            "людьми, но врач лечит болезни, а учитель учит детей.",
        frozenset(("юрист", "бухгалтер")): "Юрист и бухгалтер — обе "
            "конторские профессии, но юрист занимается законами и "
            "документами, а бухгалтер — деньгами и отчётами.",
        frozenset(("программист", "дизайнер")): "Программист и дизайнер — "
            "обе профессии в разработке, но программист пишет код, а "
            "дизайнер придумывает внешний вид.",
        frozenset(("инженер", "программист")): "Инженер и программист — "
            "обе технические профессии, но инженер проектирует машины и "
            "устройства, а программист пишет программы.",
        frozenset(("колбаса", "сыр")): "Колбаса и сыр — оба продукты, "
            "которые кладут на хлеб, но колбаса из мяса, а сыр — "
            "молочный продукт.",
        frozenset(("сосиска", "сыр")): "Сосиска и сыр — оба продукты, но "
            "сосиска из мяса и её варят или жарят, а сыр молочный и его "
            "едят без варки.",
        frozenset(("блендер", "кофемашина")): "Блендер и кофемашина — оба "
            "кухонные приборы, но блендер измельчает продукты, а "
            "кофемашина варит кофе.",
        frozenset(("пошлина", "налог")): "Пошлина и налог — оба платежи "
            "государству, но пошлину платят за конкретную услугу или "
            "провоз товара, а налог — регулярный сбор со всех.",
        frozenset(("биржа", "брокер")): "Биржа и брокер — оба связаны с "
            "торговлей ценными бумагами, но биржа — это площадка, а "
            "брокер — посредник, через которого покупают и продают.",
        frozenset(("таможня", "пошлина")): "Таможня и пошлина — оба "
            "связаны с провозом товаров через границу, но таможня — "
            "служба, которая проверяет груз, а пошлина — плата за провоз.",
        frozenset(("огнетушитель", "аптечка")): "Огнетушитель и аптечка — "
            "оба средства первой помощи, но огнетушитель тушит пожар, а "
            "аптечка нужна для перевязки и лекарств.",
        frozenset(("бинт", "жгут")): "Бинт и жгут — оба медицинские "
            "средства, но бинтом перевязывают рану, а жгут накладывают, "
            "чтобы остановить сильное кровотечение.",
        frozenset(("домен", "хостинг")): "Домен и хостинг — оба нужны для "
            "сайта, но домен это адрес сайта, а хостинг — место, где "
            "хранятся его файлы.",
        frozenset(("аттестат", "зачёт")): "Аттестат и зачёт — оба связаны "
            "с оценкой знаний, но аттестат это документ об окончании "
            "школы, а зачёт — проверка по предмету в вузе.",
        frozenset(("ярлык", "аккаунт")): "Ярлык и аккаунт — оба связаны с "
            "компьютером, но ярлык это значок для быстрого запуска, а "
            "аккаунт — личная учётная запись.",
        frozenset(("семинар", "грамота")): "Семинар и грамота — оба "
            "связаны с обучением, но семинар это занятие для обсуждения, "
            "а грамота — награда за успехи.",
        frozenset(("марафон", "тренажёр")): "Марафон и тренажёр — оба "
            "связаны со спортом, но марафон это длинный забег, а тренажёр "
            "— снаряд для упражнений.",
        frozenset(("судейство", "скорая помощь")): "Судейство и скорая "
            "помощь — оба связаны со спортивными соревнованиями, но "
            "судейство следит за правилами, а скорая помощь лечит "
            "травмы.",
        frozenset(("бэкап", "архив")): "Бэкап и архив — оба копии данных, "
            "но бэкап делают на случай сбоя, а архив хранят старые файлы "
            "для порядка.",
        frozenset(("прописка", "таможня")): "Прописка и таможня — оба "
            "связаны с государственными правилами, но прописка это "
            "регистрация по месту жительства, а таможня проверяет грузы "
            "на границе.",
        frozenset(("портфолио", "грамота")): "Портфолио и грамота — оба "
            "показывают успехи, но портфолио это подборка работ, а "
            "грамота — награда за достижение.",
        frozenset(("формула", "щёлочь")): "Формула и щёлочь — оба из "
            "химии, но формула это запись состава вещества, а щёлочь — "
            "вещество, которое реагирует с кислотой.",
        frozenset(("электрическая цепь", "формула")): "Электрическая цепь "
            "и формула — оба из точных наук, но цепь это соединение "
            "проводов и приборов, а формула — запись расчёта.",
        frozenset(("закон", "право")): "Закон и право — оба про правила "
            "для людей, но закон это конкретный документ, а право — вся "
            "система правил и возможностей.",
        frozenset(("налог", "бюджет")): "Налог и бюджет — оба про "
            "государственные деньги, но налог люди платят, а бюджет — "
            "план, куда эти деньги идут.",
        frozenset(("монета", "валюта")): "Монета и валюта — оба про "
            "деньги, но монета это металлический кружок, а валюта — "
            "денежная система страны.",
        frozenset(("аллея", "беседка")): "Аллея и беседка — обе части парка, но аллея это дорожка с "
            "деревьями, а беседка — постройка для отдыха.",
        frozenset(("аквариум", "бассейн")): "Аквариум и бассейн — оба ёмкости с водой, но в аквариуме "
            "держат рыбок, а в бассейне плавают люди.",
        frozenset(("баржа", "яхта")): "Баржа и яхта — оба суда на воде, но баржа тяжёлая и "
            "грузовая, а яхта лёгкая и для отдыха.",
        frozenset(("бегемот", "бык")): "Бегемот и бык — оба крупные животные, но бегемот живёт в "
            "воде и травоядный, а бык домашний и даёт молоко.",
        frozenset(("акробат", "балерина")): "Акробат и балерина — оба выступают на сцене, но акробат "
            "делает трюки и прыжки, а балерина танцует на пуантах.",
        frozenset(("актёр", "актриса")): "Актёр и актриса — оба играют роли, но актёр это мужчина, а "
            "актриса — женщина.",
        frozenset(("астроном", "биолог")): "Астроном и биолог — оба учёные, но астроном изучает звёзды, "
            "а биолог — живые организмы.",
        frozenset(("вежливо", "благодарно")): "Вежливость и благодарность — обе хорошие манеры, но "
            "вежливость это умение общаться уважительно, а благодарность "
            "— чувство признательности.",
        frozenset(("аллерг", "ангина")): "Аллергия и ангина — обе болезни, но аллергия от "
            "раздражителя, а ангина — инфекция горла.",
        frozenset(("виноград", "арбуз")): "Виноград и арбуз — оба сладкие плоды, но виноград растёт "
            "гроздьями и мелкий, а арбуз большой и полосатый.",
        frozenset(("бульдозер", "трактор")): "Бульдозер и трактор — обе машины на гусеницах, но бульдозер "
            "с отвалом разравнивает землю, а трактор тянет плуг.",
        frozenset(("библиотекарь", "библиотека")): "Библиотекарь и библиотека — оба связаны с книгами, но "
            "библиотекарь это человек, а библиотека — место с книгами.",
        frozenset(("будни", "вечер")): "Будни и вечер — оба про время, но будни это рабочие дни, а "
            "вечер — часть суток.",
        frozenset(("ваза", "аквариум")): "Ваза и аквариум — оба сосуды, но в вазу ставят цветы, а в "
            "аквариуме живут рыбки.",
        frozenset(("вешалка", "ваза")): "Вешалка и ваза — оба предметы для дома, но на вешалку вешают "
            "одежду, а в вазу ставят цветы.",
        frozenset(("плаван", "бокс")): "Плавание и бокс — оба виды спорта, но плавание в воде и на "
            "выносливость, а бокс на ринге и с ударами.",
        frozenset(("накоплен", "вклад")): "Накопления и вклад — оба отложенные деньги, но накопления "
            "можно хранить дома, а вклад лежит в банке под проценты.",
        frozenset(("безопасно", "карантин")): "Безопасность и карантин — оба про защиту людей, но "
            "безопасность это отсутствие угрозы, а карантин — временная "
            "изоляция от болезни.",
        frozenset(("отравлен", "эвакуа")): "Отравление и эвакуация — оба связаны с опасностью, но "
            "отравление это вред от яда, а эвакуация — вывод людей из "
            "опасного места.",
        frozenset(("бюджет", "инфля")): "Бюджет и инфляция — оба про деньги, но бюджет это план "
            "доходов и расходов, а инфляция — рост цен.",
        frozenset(("контрольн", "зачёт")): "Контрольная и зачёт — обе проверки в учёбе, но контрольную "
            "пишут по теме, а зачёт сдают по всему предмету.",
        frozenset(("отпуск", "каникул")): "Отпуск и каникулы — оба перерывы в работе и учёбе, но отпуск "
            "положен работающим взрослым, а каникулы — школьникам.",
        frozenset(("пенс", "стипенд")): "Пенсия и стипендия — обе регулярные выплаты, но пенсию "
            "получают пожилые, а стипендию — студенты.",
        frozenset(("стипенд", "зарплата")): "Стипендия и зарплата — обе выплаты за месяц, но стипендию "
            "платят студентам за учёбу, а зарплату — работникам за труд.",
        frozenset(("антивирус", "уведомлен")): "Антивирус и уведомление — оба относятся к программам, но "
            "антивирус защищает от вирусов, а уведомление сообщает о "
            "событии.",
        frozenset(("карантин", "эвакуа")): "Карантин и эвакуация — оба меры при опасности, но карантин "
            "изолирует людей на месте, а эвакуация выводит их из опасного "
            "места.",
        frozenset(("педиатр", "хирург")): "Педиатр и хирург — оба врачи, но педиатр лечит детей, а "
            "хирург делает операции.",
        frozenset(("шторм", "буря")): "Шторм и буря — оба сильный ветер, но шторм бывает на море и "
            "поднимает волны, а буря может бушевать и на суше.",
        frozenset(("кирпич", "доска")): "Кирпич и доска — оба строительные материалы, но кирпич "
            "твёрдый и кладётся в стену, а доска деревянная и идёт на "
            "обшивку.",
        frozenset(("гайка", "винт")): "Гайка и винт — оба крепёжные детали, но винт вкручивают, а "
            "гайку навинчивают на болт.",
        frozenset(("комбайн", "экскаватор")): "Комбайн и экскаватор — оба рабочие машины, но комбайн "
            "убирает урожай в поле, а экскаватор копает землю.",
        frozenset(("родник", "ручей")): "Родник и ручей — оба небольшие водные источники, но родник "
            "бьёт из земли, а ручей течёт по поверхности.",
        frozenset(("стеллаж", "шкаф")): "Стеллаж и шкаф — оба мебель для хранения, но стеллаж "
            "открытый и с полками, а шкаф закрывается дверцами.",
        frozenset(("сова", "орёл")): "Сова и орёл — обе хищные птицы, но сова охотится ночью и "
            "летает бесшумно, а орёл днём и парит высоко.",
        frozenset(("сокол", "сова")): "Сокол и сова — обе хищные птицы, но сокол быстрый дневной "
            "охотник, а сова ночная и с большими глазами.",
        frozenset(("цыплёнок", "петух")): "Цыплёнок и петух — обе домашние птицы, но цыплёнок маленький "
            "птенец, а петух взрослый самец курицы.",
        frozenset(("скворец", "вороб")): "Скворец и воробей — обе певчие птицы, но скворец крупнее, "
            "селится в скворечниках и умеет подражать звукам, а воробей "
            "мелкий и живёт стайкой.",
        frozenset(("лебедь", "аист")): "Лебедь и аист — обе крупные птицы, но лебедь белый и плавает "
            "по воде, а аист с длинным клювом и стоит на одной ноге.",
        frozenset(("свадьба", "юбил")): "Свадьба и юбилей — оба торжества, но свадьба это заключение "
            "брака, а юбилей — круглая дата события.",
        frozenset(("сад", "дача")): "Сад и дача — оба места с растениями, но сад это участок с "
            "деревьями, а дача — загородный дом с участком.",
        frozenset(("огород", "дача")): "Огород и дача — оба связаны с землёй, но огород это грядки "
            "для овощей, а дача — загородный дом для отдыха.",
        frozenset(("щука", "карп")): "Щука и карп — обе пресноводные рыбы, но щука хищная и с "
            "зубами, а карп мирный и питается растительностью.",
        frozenset(("окунь", "карп")): "Окунь и карп — обе речные рыбы, но окунь полосатый хищник, а "
            "карп крупный и разводится в прудах.",
        frozenset(("сом", "карп")): "Сом и карп — обе пресноводные рыбы, но сом хищник с усами и "
            "живёт у дна, а карп питается водорослями.",
        frozenset(("акула", "белуга")): "Акула и белуга — обе крупные рыбы, но акула морская и "
            "зубастая, а белуга живёт в реках и икру мечет.",
        frozenset(("камбала", "сельдь")): "Камбала и сельдь — обе морские рыбы, но камбала плоская и "
            "лежит на дне, а сельдь стайная и плавает у поверхности.",
        frozenset(("треска", "скумбр")): "Треска и скумбрия — обе морские рыбы, но треска крупнее и "
            "живёт у дна, а скумбрия мелкая и быстро плавает стаей.",
        frozenset(("отвёртка", "пила")): "Отвёртка и пила — оба инструменты, но отвёрткой закручивают "
            "винты, а пилой режут дерево.",
        frozenset(("болт", "винт")): "Болт и винт — оба крепёжные изделия, но болт затягивают "
            "гайкой, а винт вкручивают в деталь.",
        frozenset(("комод", "стеллаж")): "Комод и стеллаж — оба мебель для хранения, но комод с "
            "выдвижными ящиками, а стеллаж с открытыми полками.",
        frozenset(("балалайка", "аккордеон")): "Балалайка и аккордеон — оба музыкальные инструменты, но "
            "балалайка струнная и треугольная, а аккордеон с клавишами и "
            "мехами.",
        frozenset(("флейта", "барабан")): "Флейта и барабан — оба музыкальные инструменты, но флейта "
            "духовая и играет мелодию, а барабан ударный и задаёт ритм.",
        frozenset(("волос", "ноготь")): "Волосы и ноготь — оба образованы из кератина, но волосы "
            "растут на коже головы, а ноготь — на пальцах.",
        frozenset(("дуб", "сосна")): "Дуб и сосна — оба деревья, но дуб лиственный и с жёлудями, а "
            "сосна хвойная и с иголками.",
        frozenset(("берёза", "клён")): "Берёза и клён — оба лиственные деревья, но у берёзы белая "
            "кора, а у клёна резные листья и крылатые семена.",
        frozenset(("сосна", "клён")): "Сосна и клён — оба деревья, но сосна хвойная и вечнозелёная, "
            "а клён лиственный и сбрасывает листья.",
        frozenset(("ель", "берёза")): "Ель и берёза — оба дерева, но ель хвойная и с шишками, а "
            "берёза лиственная и с серёжками.",
        frozenset(("дуб", "ива")): "Дуб и ива — оба лиственные деревья, но дуб крепкий и с "
            "жёлудями, а ива гибкая и растёт у воды.",
        frozenset(("стадион", "бассейн")): "Стадион и бассейн — оба спортивные сооружения, но на "
            "стадионе бегают и играют в мяч, а в бассейне плавают.",
        frozenset(("аптека", "почта")): "Аптека и почта — оба учреждения услуг, но в аптеке покупают "
            "лекарства, а на почте отправляют письма и посылки.",
        frozenset(("морожен", "пирожн")): "Мороженое и пирожное — оба десерты, но мороженое холодное из "
            "молока, а пирожное печёное и сладкое.",
        frozenset(("печенье", "зефир")): "Печенье и зефир — оба сладости, но печенье сухое и хрустит, "
            "а зефир мягкий и воздушный.",
        frozenset(("сосна", "лиственница")): "Сосна и лиственница — обе хвойные деревья, но сосна "
            "вечнозелёная, а лиственница на зиму сбрасывает иголки.",
        frozenset(("берёза", "тополь")): "Берёза и тополь — оба лиственные деревья, но у берёзы белая "
            "кора, а тополь быстро растёт и даёт пух.",
        frozenset(("рубашка", "костюм")): "Рубашка и костюм — оба одежда, но рубашку носят отдельно, а "
            "костюм это пиджак с брюками.",
        frozenset(("рояль", "аккордеон")): "Рояль и аккордеон — оба клавишные инструменты, но у рояля "
            "клавиши и струны, а у аккордеона ещё и меха.",
        frozenset(("поезд", "трамвай")): "Поезд и трамвай — оба ездят по рельсам, но поезд между "
            "городами и дальний, а трамвай городской и короткий.",
        frozenset(("туман", "иней")): "Туман и иней — оба явления влажности, но туман это облако у "
            "земли, а иней — замёрзшие капли на ветках.",
        frozenset(("карась", "лещ")): "Карась и лещ — оба речные рыбы, но карась круглый и "
            "небольшой, а лещ плоский и крупнее.",
        frozenset(("судак", "окунь")): "Судак и окунь — оба хищные рыбы с плавниками, но у судака "
            "вытянутое тело и клыки, а у окуня полосатые бока и горбатая "
            "спина.",
        frozenset(("минтай", "треска")): "Минтай и треска — оба морские рыбы, но минтай мельче и "
            "дешевле, а треска крупнее и с усами на подбородке.",
        frozenset(("комод", "тумбочка")): "Комод и тумбочка — оба шкафы с ящиками, но комод низкий и "
            "широкий, а тумбочка маленькая и стоит у кровати.",
        frozenset(("стол", "тумбочка")): "Стол и тумбочка — оба мебель с крышкой, но за столом "
            "работают и едят, а тумбочку ставят у кровати для мелочей.",
        frozenset(("трюмо", "сервант")): "Трюмо и сервант — оба мебельные шкафы в гостиной, но у трюмо "
            "есть зеркало, а в серванте хранят посуду.",
        frozenset(("сметана", "сливки")): "Сметана и сливки — оба молочные продукты, но сметана густая "
            "и кисловатая из заквашенных сливок, а сливки жидкие и "
            "сладковатые.",
        frozenset(("липа", "ясень")): "Липа и ясень — оба лиственные деревья, но у липы "
            "сердцевидные листья и душистые цветы, а у ясеня перистые "
            "листья и твёрдая древесина.",
        frozenset(("осётр", "белуга")): "Осётр и белуга — оба крупные осетровые рыбы, дающие икру, но "
            "осётр поменьше и с колючими жучками, а белуга самая большая "
            "и с плоской мордой.",
        frozenset(("тунец", "скумбр")): "Тунец и скумбрия — обе морские рыбы семейства скумбриевых, "
            "но тунец огромный и до двух метров, а скумбрия мелкая и "
            "полосатая.",
        frozenset(("угорь", "сом")): "Угорь и сом — оба рыбы с длинным телом без чешуи, но угорь "
            "скользкий змеевидный и нерестится в море, а сом усатый и "
            "живёт в реках и озёрах.",
        frozenset(("шуруп", "винт")): "Шуруп и винт — оба крепёжные изделия с резьбой и стержнем, "
            "но шуруп вкручивают в дерево, а винт в металл и обычно с "
            "гайкой.",
        frozenset(("пуфик", "табурет")): "Пуфик и табурет — оба низкие сиденья без спинки, но пуфик "
            "мягкий и обитый, а табурет жёсткий на ножках.",
        frozenset(("сорока", "скворец")): "Сорока и скворец — обе птицы с чёрным оперением, но сорока "
            "длинная с белыми боками и стрекочет, а скворец мелкий и "
            "хорошо поёт.",
        frozenset(("солов", "синица")): "Соловей и синица — обе певчие птицы среднего размера, но "
            "соловей сероватый и поёт ночью, а синица жёлтая с чёрной "
            "головой.",
        frozenset(("гусь", "селезень")): "Гусь и селезень — оба водоплавающие птицы семейства утиных, "
            "но гусь крупнее с длинной шеей и щиплет, а селезень это "
            "самец утки с пёстрым нарядом.",
        frozenset(("баржа", "плот")): "Баржа и плот — оба плавают по воде и перевозят грузы, но "
            "баржа — самоходное или буксируемое судно с бортами, а плот "
            "сколочен из брёвен без бортов.",
        frozenset(("самосвал", "грузовик")): "Самосвал и грузовик — обе машины для перевозки грузов, но у "
            "самосвала кузов опрокидывается и высыпает груз, а грузовик "
            "просто возит его.",
        frozenset(("вертолёт", "дирижабль")): "Вертолёт и дирижабль — оба летают в воздухе, но вертолёт "
            "поднимает винт и летает быстро и манёвренно, а дирижабль — "
            "лёгкий аппарат с газом и оболочкой, летит медленно.",
        frozenset(("уха", "бульон")): "Уха и бульон — оба жидкие блюда, но уха варится только из "
            "рыбы с овощами, а бульон — навар из мяса, птицы или костей.",
        frozenset(("конфета", "карамель")): "Конфета и карамель — оба сладкие лакомства, но конфета "
            "бывает с начинкой и обёрткой, а карамель — твёрдая "
            "леденцовая масса из сахара.",
        frozenset(("инженер", "архитектор")): "Инженер и архитектор — оба специалисты по проектированию, но "
            "архитектор придумывает облик зданий и чертит проект, а "
            "инженер рассчитывает прочность и делает инженерные системы.",
        frozenset(("строитель", "каменщик")): "Строитель и каменщик — оба работают на стройке, но строитель "
            "общая профессия на любых работах, а каменщик складывает "
            "стены из кирпича и камня.",
        frozenset(("сапожник", "швея")): "Сапожник и швея — оба мастера, работающие иглой с "
            "материалом, но сапожник чинит и шьёт обувь из кожи, а швея "
            "шьёт одежду из ткани.",
        frozenset(("ювелир", "часовщик")): "Ювелир и часовщик — оба мастера по мелкой точной работе, но "
            "ювелир делает украшения из драгоценных металлов и камней, а "
            "часовщик ремонтирует и собирает часы.",
        frozenset(("агроном", "фермер")): "Агроном и фермер — оба занимаются земледелием и урожаем, но "
            "агроном — специалист по науке о растениях и удобрениях, а "
            "фермер — хозяин хозяйства, который сам его ведёт.",
        frozenset(("журналист", "корреспондент")): "Журналист и корреспондент — оба готовят новости и материалы "
            "для СМИ, но журналист широкое понятие автора, а "
            "корреспондент тот, кто работает прямо с места событий.",
        frozenset(("гимнаст", "акробат")): "Гимнаст и акробат — оба спортсмены с гибким телом и сложными "
            "упражнениями, но гимнаст выступает в спорте на снарядах, а "
            "акробат делает прыжки и трюки в цирке.",
        frozenset(("телефон", "смартфон")): "Телефон и смартфон — оба устройства для звонков, но смартфон "
            "современный, с интернетом и приложениями, а телефон — "
            "более простое устройство только для звонков и смс.",
        frozenset(("ноутбук", "планшет")): "Ноутбук и планшет — оба переносные устройства, но ноутбук это "
            "полноценный компьютер с клавиатурой и своей системой, а планшет "
            "управляется пальцем по сенсорному экрану.",
        frozenset(("принтер", "сканер")): "Принтер и сканер — оба устройства для работы с документами, но "
            "принтер печатает текст на бумаге, а сканер снимает копию с "
            "бумаги в компьютер.",
        frozenset(("наушники", "колонка")): "Наушники и колонка — оба устройства для звука, но колонка играет "
            "громко для всех вокруг, а наушники надевают на уши и слушают "
            "только сам человек.",
        frozenset(("телевизор", "монитор")): "Телевизор и монитор — оба показывают картинку, но монитор это экран "
            "для работы с компьютером вблизи, а телевизор рассчитан на "
            "просмотр передач с расстояния.",
        frozenset(("клавиатура", "мышь")): "Клавиатура и мышь — оба устройства для управления компьютером, но "
            "мышью наводят курсор и кликают, а на клавиатуре печатают буквы "
            "и цифры.",
        frozenset(("роутер", "модем")): "Роутер и модем — оба нужны для домашнего интернета, но модем "
            "превращает сигнал линии в цифровые данные, а роутер раздаёт этот "
            "интернет на устройства по Wi-Fi.",
        frozenset(("процессор", "видеокарта")): "Процессор и видеокарта — оба считают, но процессор выполняет любые "
            "команды по очереди, а видеокарта делает тысячи простых расчётов "
            "параллельно ради графики.",
        frozenset(("микроволновка", "духовка")): "Микроволновка и духовка — оба приборы для готовки с нагревом, но "
            "микроволновка быстро разогревает готовую еду, а духовка печёт и "
            "пропекает блюда при высокой температуре.",
        frozenset(("чайник", "кофеварка")): "Чайник и кофеварка — оба приборы для горячих напитков, но чайник "
            "кипятит воду, а кофеварка варит кофе из молотых зёрен.",
        frozenset(("микрофон", "колонка")): "Микрофон и колонка — оба устройства для звука, но микрофон "
            "улавливает голос и звук, а колонка воспроизводит звук вслух.",
        frozenset(("сервер", "компьютер")): "Сервер и компьютер — оба вычислительные устройства, но сервер "
            "мощный, хранит сайты и данные и обслуживает многих, а обычный "
            "компьютер работает на одного человека.",
        frozenset(("файл", "папка")): "Файл и папка — оба элементы файловой системы, но файл хранит "
            "содержимое, а папка собирает файлы и другие папки внутри себя.",
        frozenset(("ноутбук", "компьютер")): "Ноутбук и компьютер — оба устройства для работы, но компьютер "
            "стационарный с монитором и системным блоком, а ноутбук переносной "
            "со встроенным экраном и клавиатурой.",
        frozenset(("троллейбус", "трамвай")): "Троллейбус и трамвай — оба городской общественный транспорт, но "
            "трамвай катится по рельсам и питается током от проводов, а "
            "троллейбус едет на колёсах тоже от электричества сверху.",
        frozenset(("автобус", "троллейбус")): "Автобус и троллейбус — оба вид общественного транспорта, но "
            "автобус едет на бензине и может менять маршрут, а троллейбус "
            "питается от проводов сверху.",
        frozenset(("метро", "электричка")): "Метро и электричка — оба рельсовый транспорт, но метро ходит под "
            "землёй по городу и останавливается часто, а электричка возит людей "
            "между городами и пригородами.",
        frozenset(("метро", "трамвай")): "Метро и трамвай — оба городской рельсовый транспорт, но метро ходит "
            "под землёй по тоннелям и без пробок, а трамвай едет по рельсам на "
            "улице среди машин.",
        frozenset(("велосипед", "самокат")): "Велосипед и самокат — оба двухколёсное средство передвижения, но "
            "на самокате отталкиваются ногой и едут стоя, а на велосипеде крутят "
            "педали и едут сидя.",
        frozenset(("мотоцикл", "велосипед")): "Мотоцикл и велосипед — оба двухколёсный транспорт, но велосипед "
            "едет от силы мышц человека, а мотоцикл с двигателем развивает "
            "большую скорость.",
        frozenset(("такси", "маршрутка")): "Такси и маршрутка — оба возят пассажиров по городу, но такси едет "
            "прямо до нужного адреса по одному заказу, а маршрутка ходит по "
            "маршруту с остановками.",
        frozenset(("поезд", "электричка")): "Поезд и электричка — оба движутся по железной дороге, но поезд "
            "дальнего следования везёт между городами, а электричка курсирует в "
            "пригород и обратно.",
        frozenset(("автомобиль", "грузовик")): "Автомобиль и грузовик — оба транспорт на колёсах, но автомобиль "
            "везёт людей и вещи, а грузовик в основном перевозит тяжёлые грузы.",
        frozenset(("самолёт", "вертолёт")): "Самолёт и вертолёт — оба летательные аппараты, но самолёт "
            "держится крыльями и летит быстро по прямой, а вертолёт держится "
            "винтом и может зависать и взлетать вертикально.",
        frozenset(("яхта", "лодка")): "Яхта и лодка — оба плавают по воде, но лодка маленькая и простая без "
            "кают, а яхта большое судно для отдыха и дальних плаваний.",
        frozenset(("катер", "лодка")): "Катер и лодка — оба небольшие судна для воды, но катер имеет мотор "
            "и движется быстро, а лодка обычно гребёт вёслами или плывёт медленно.",
        frozenset(("пароход", "теплоход")): "Пароход и теплоход — оба большие суда с двигателем, но пароход "
            "приводит в движение паровая машина, а теплоход движется двигателем "
            "внутреннего сгорания.",
        frozenset(("электричка", "трамвай")): "Электричка и трамвай — оба работают от электричества и ездят по "
            "рельсам, но электричка возит между городами, а трамвай внутри города.",
        frozenset(("корабль", "лодка")): "Корабль и лодка — оба плавают по воде, но корабль большой, с "
            "палубой и каютами, ходит по морям и океанам, а лодка маленькая, "
            "лёгкая и плавает у берега.",
        frozenset(("экскаватор", "бульдозер")): "Экскаватор и бульдозер — оба большие строительные машины, но "
            "экскаватор копает землю ковшом, а бульдозер толкает и ровняет грунт "
            "ножом спереди.",
        frozenset(("гвоздь", "шуруп")): "Гвоздь и шуруп — оба крепёж из металла, но гвоздь гладкий и его "
            "забивают молотком, а шуруп с резьбой и вкручивают отвёрткой.",
        frozenset(("болт", "гайка")): "Болт и гайка — оба крепёж с резьбой, но болт это стержень с "
            "головкой, а гайка кольцо с резьбой внутри, которое навинчивают на "
            "болт.",
        frozenset(("молоток", "топор")): "Молоток и топор — оба ударные инструменты с ручкой, но молотком "
            "забивают гвозди бойком, а топором рубят дерево острым лезвием.",
        frozenset(("кирпич", "камень")): "Кирпич и камень — оба твёрдые материалы для строительства, но кирпич "
            "делают из глины и обжигают ровной формы, а камень природный и неровный.",
        frozenset(("кирпич", "доска")): "Кирпич и доска — оба строительные материалы, но кирпич твёрдый и "
            "кладётся в стену, а доска деревянная и идёт на обшивку.",
        frozenset(("стекло", "зеркало")): "Стекло и зеркало — оба гладкие твёрдые поверхности, но в зеркале "
            "видно своё отражение, а стекло прозрачное и отражения нет.",
        frozenset(("пила", "топор")): "Пила и топор — оба инструменты для работы с деревом, но пила пилит "
            "ровно зубьями, а топор рубит и колет ударом лезвия.",
        frozenset(("чашка", "бокал")): "Чашка и бокал — оба посуда для питья, но чашка с ручкой, широкая, "
            "для чая, а бокал на тонкой ножке, хрупкий, для вина.",
        frozenset(("кастрюля", "сковорода")): "Кастрюля и сковорода — оба посуда для готовки, но на сковороде "
            "жарят котлеты и блины на открытой поверхности, а в кастрюле варят "
            "суп, кашу и компот.",
        frozenset(("ложка", "вилка")): "Ложка и вилка — оба столовые приборы, но ложкой зачерпывают жидкую "
            "еду и суп, а вилкой с зубчиками накалывают кусочки.",
        frozenset(("нож", "вилка")): "Нож и вилка — оба столовые приборы, но ножом режут и отрезают, а "
            "вилкой накалывают и подносят еду ко рту.",
        frozenset(("стол", "стул")): "Стол и стул — оба предметы мебели в комнате, но за столом сидят и "
            "работают, а на стуле сидят, и у стола есть столешница, а у стула спинка.",
        frozenset(("диван", "кресло")): "Диван и кресло — оба мягкая мебель для сидения, но диван длинный, "
            "на нём сидят или лежат несколько человек, а кресло с подлокотниками "
            "для одного.",
        frozenset(("шкаф", "комод")): "Шкаф и комод — оба для хранения вещей, но шкаф высокий с полками и "
            "дверцами, а комод низкий с выдвижными ящиками.",
        frozenset(("кровать", "диван")): "Кровать и диван — оба места, где спят, но кровать только для сна, "
            "а на диване днём сидят, а вечером раскладывают его в спальное место.",
        frozenset(("полка", "стеллаж")): "Полка и стеллаж — оба место, где хранят книги и вещи, но полка "
            "одна горизонтальная доска, а стеллаж конструкция с несколькими полками.",
        frozenset(("табурет", "стул")): "Табурет и стул — оба сиденья, но у стула есть спинка, на которую "
            "опираться, а табурет просто сиденье на ножках без спинки.",
        frozenset(("чашка", "стакан")): "Чашка и стакан — оба посуда для питья, но чашка с ручкой и из "
            "керамики, а стакан прозрачный, без ручки и обычно стеклянный.",
        frozenset(("миска", "тарелка")): "Миска и тарелка — оба плоские или глубокие сосуды для еды, но из "
            "тарелки едят второе блюдо, а миска глубокая, из неё едят суп и салаты.",
        frozenset(("зебра", "лошадь")): "Зебра и лошадь — оба родственники из семейства лошадиных, но "
            "зебра полосатая и дикая, живёт в саванне, а лошадь "
            "одомашнена и возит седоков.",
        frozenset(("краб", "паук")): "Краб и паук — оба членистоногие с множеством ног, но краб "
            "живёт в воде, покрыт твёрдым панцирем и ходит боком, а паук "
            "живёт на суше, плетёт паутину и ловит в неё добычу.",
        frozenset(("пуфик", "кресло")): "Пуфик и кресло — оба мягкая мебель для сидения, но пуфик "
            "низкий и без спинки, а кресло с высокой спинкой и "
            "подлокотниками.",
        frozenset(("грузовик", "фура")): "Грузовик и фура — оба машины для перевозки грузов, но "
            "грузовик бывает разного размера, а фура — это большой "
            "грузовик с прицепом для дальних перевозок.",
        frozenset(("жираф", "носорог")): "Жираф и носорог — оба крупные африканские травоядные звери, "
            "но жираф огромный и высокий с длинной шеей и ест листья с "
            "деревьев, а носорог низкий и приземистый с рогом на носу.",
        frozenset(("филин", "сова")): "Филин и сова — обе ночные хищные птицы с большими глазами, "
            "но филин крупнее, с ушками из перьев и глубоким уханьем, а "
            "сова поменьше и бывает разных видов.",
        frozenset(("сервант", "полка")): "Сервант и полка — оба предмета мебели для хранения вещей, но "
            "сервант это закрытый шкаф со стеклянными дверцами для "
            "посуды, а полка это открытая доска на стене или в шкафу.",
        frozenset(("трюмо", "стеллаж")): "Трюмо и стеллаж — оба мебельные предметы, но трюмо это "
            "зеркало на ножках с тумбами, а стеллаж это ряд открытых "
            "полок для книг и вещей.",
        frozenset(("тромбон", "контрабас")): "Тромбон и контрабас — оба музыкальные инструменты оркестра, "
            "но тромбон это медная труба с выдвижной кулисой, а контрабас "
            "это самая большая струнная скрипка.",
        frozenset(("скрипка", "гобой")): "Скрипка и гобой — оба инструменты симфонического оркестра, "
            "но скрипка струнная и на ней играют смычком, а гобой "
            "деревянный духовой, в него дуют через трость.",
        frozenset(("сосна", "ива")): "Сосна и ива — оба деревья, но сосна вечнозелёная с иголками "
            "и шишками, растёт в сухих лесах, а ива лиственная с тонкими "
            "гибкими ветвями, растёт у воды.",
        frozenset(("ясень", "тополь")): "Ясень и тополь — оба высокие лиственные деревья, но ясень с "
            "плотной крепкой древесиной и перистыми листьями, а тополь "
            "быстрорастущий, с мягкой древесиной и пухом летом.",
        frozenset(("кефир", "ряженка")): "Кефир и ряженка — оба кисломолочные напитки из молока, но "
            "кефир белый и слегка острый от брожения, а ряженка кремового "
            "цвета, гуще и слаще на вкус.",
        frozenset(("дуршлаг", "сито")): "Дуршлаг и сито — оба кухонные приспособления для "
            "отцеживания, но дуршлаг с крупными дырами для слива воды из "
            "макарон, а сито с мелкой сеткой для просеивания муки.",
        frozenset(("блюдце", "тарелка")): "Блюдце и тарелка — оба предмета посуды для еды, но блюдце "
            "маленькое и служит подставкой для чашки, а тарелка побольше "
            "и предназначена для еды.",
        frozenset(("молоток", "кувалда")): "Молоток и кувалда — оба ударные инструменты с бойком и "
            "рукоятью, но молоток лёгкий с длинной ручкой для гвоздей, а "
            "кувалда тяжёлая, с большой головой и короткой ручкой для "
            "разрушения.",
        frozenset(("отвёртка", "шило")): "Отвёртка и шило — оба ручных инструмента с рукоятью и "
            "рабочим концом, но отвёртка с плоским или крестовым жалом "
            "для винтов, а шило тонкое и острое для прокалывания дыр.",
        frozenset(("напильник", "наждак")): "Напильник и наждак — оба служат для шлифовки и зачистки, но "
            "напильник это стальной брусок с насечкой, а наждак это "
            "точильный станок с вращающимся камнем.",
        frozenset(("топор", "колун")): "Топор и колун — оба рубящие инструменты с лезвием на "
            "топорище, но топор универсальный для рубки веток, а колун "
            "тяжёлый с тупым клином для раскалывания дров.",
        frozenset(("свитер", "кофта")): "Свитер и кофта — оба тёплые вязаные вещи, но свитер теплее, "
            "шерстяной и надевается через голову, а кофта тоньше и часто "
            "застёгивается на пуговицы.",
        frozenset(("платье", "сарафан")): "Платье и сарафан — оба женская одежда с юбкой, но у платья "
            "есть рукава и лиф, а сарафан без рукавов и носится поверх "
            "блузки.",
        frozenset(("зрачок", "радужка")): "Зрачок и радужка — обе части глаза перед хрусталиком, но "
            "радужка это цветное кольцо-мышца, а зрачок это тёмное "
            "отверстие в её центре.",
        frozenset(("лапа", "рука")): "Лапа и рука — обе конечности для хватания, но лапа это "
            "ступня животного с когтями, а рука это часть человеческого "
            "тела с пятью пальцами.",
        frozenset(("ёж", "дикобраз")): "Ёж и дикобраз — оба колючие зверьки с иглами, но ёж "
            "маленький, сворачивается в клубок и ест насекомых, а "
            "дикобраз крупнее, с длинными острыми шипами и грызёт кору.",
        frozenset(("банан", "апельсин")): "Банан и апельсин — оба сладкие фрукты, но банан длинный, жёлтый, мягкий, едят очищая кожуру, а апельсин круглый, оранжевый, сочный, его чистят и делят на дольки.",
        frozenset(("арбуз", "тыква")): "Арбуз и тыква — оба крупные плоды из семейства тыквенных, но арбуз сладкий внутри красный и едят сырым ломтиками, а тыква оранжевая овощ, её варят, пекут и делают кашу.",
        frozenset(("капуста", "редис")): "Капуста и редис — оба овощи с грядки, но капуста растёт кочаном из плотных листьев, а редис — небольшой острый корнеплод, который едят в салатах.",
        frozenset(("виноград", "смородина")): "Виноград и смородина — оба мелкие ягоды гроздьями, но виноград растёт на лиане и сладкий, а смородина — на кустике и бывает кислой.",
        frozenset(("киви", "банан")): "Киви и банан — оба мягкие экзотические фрукты, но банан длинный и жёлтый, а киви маленький, зелёный внутри с пушистой кожурой.",
        frozenset(("слива", "персик")): "Слива и персик — оба сладкие косточковые фрукты, но у сливы гладкая кожица и один плод на ветке, а персик крупнее, с бархатистой кожурой.",
        frozenset(("манго", "ананас")): "Манго и ананас — оба тропические сладкие фрукты, но манго оранжевое, мягкое, с косточкой внутри, а ананас крупный, колючий снаружи и жёлтый внутри.",
        frozenset(("черепаха", "ящерица")): "Черепаха и ящерица — оба пресмыкающиеся, но у черепахи есть твёрдый панцирь и она медленная, а ящерица быстрая, с длинным хвостом, без панциря.",
        frozenset(("кошка", "тигр")): "Кошка и тигр — оба хищники семейства кошачьих, но кошка домашняя и маленькая, а тигр — крупный дикий зверь с полосатым окрасом.",
        frozenset(("кот", "тигр")): "Кот и тигр — оба хищники семейства кошачьих, но кот — домашнее маленькое животное, а тигр — большой дикий зверь в полоску.",
        frozenset(("мышь", "птица")): "Мышь и птица — оба маленькие животные, но мышь — грызун с шерстью и хвостом, бегает по земле, а птица покрыта перьями и летает.",
        frozenset(("сметана", "кефир")): "Сметана и кефир — оба кисломолочные продукты, но сметана густая, её кладут в суп и на блины, а кефир жидкий, его пьют.",
        frozenset(("квас", "кефир")): "Квас и кефир — оба прохладные напитки, но квас делают из хлеба с закваской и он хлебный, а кефир из молока и он молочный.",
        frozenset(("шторм", "ураган")): "Шторм и ураган — оба сильные природные ветры, но шторм бывает в основном на море с высокими волнами, а ураган — разрушительный ветер на суше.",
        frozenset(("радуга", "закат")): "Радуга и закат — оба красочные явления на небе, но радуга появляется после дождя от преломления света, а закат — момент, когда солнце садится и небо краснеет.",
        frozenset(("берёза", "ясень")): "Берёза и ясень — оба светлые лиственные деревья с ценной "
            "древесиной, но у берёзы белая кора в чёрных полосках, а "
            "ясень с гладкой серо-зелёной корой и твёрдой упругой "
            "древесиной.",
        frozenset(("клён", "тополь")): "Клён и тополь — оба высокие лиственные деревья для аллей и "
            "парков, но у клёна резные листья и «крылатки»-семена, а у "
            "тополя мягкая древесина, широкие листья и пух летом.",
        frozenset(("скрипка", "рояль")): "Скрипка и рояль — оба струнные музыкальные инструменты, но у "
            "скрипки четыре струны и играют смычком стоя, а рояль "
            "большой, с клавишами и молоточками, на нём играют сидя.",
        frozenset(("маршрутка", "троллейбус")): "Маршрутка и троллейбус — оба ездят по городским улицам и "
            "везут пассажиров, но маршрутка это небольшой автобус с "
            "фиксированным маршрутом, а троллейбус большой и едет по "
            "проводам с электромотором.",
        frozenset(("берёза", "рябина")): "Берёза и рябина — оба деревья с белой или светлой корой в "
            "российских лесах, но берёза высокая с повислыми ветвями, а "
            "рябина невысокая и осенью усыпана красными ягодами.",
        frozenset(("клён", "берёза")): "Клён и берёза — оба лиственные деревья, но у берёзы белая "
            "кора и мелкие листья с зубчиками, а у клёна резные "
            "пятилопастные листья и семена-крылатки.",
        frozenset(("виолончель", "гитара")): "Виолончель и гитара — оба струнные инструменты, на которых "
            "играют пальцами, но виолончель большая, на ней играют "
            "смычком сидя, а гитара поменьше и по ней ударяют или щиплют "
            "струны.",
        frozenset(("труба", "саксофон")): "Труба и саксофон — оба духовые инструменты из металла, но "
            "труба в виде прямой или изогнутой трубки со шпинделями, а "
            "саксофон с клапанной механикой и мундштуком с тростью.",
        frozenset(("куртка", "ветровка")): "Куртка и ветровка — оба верхние одежды на молнии, но куртка "
            "утеплённая, на подкладке, для холодов, а ветровка тонкая, "
            "лёгкая и защищает только от ветра и лёгкого дождя.",
        frozenset(("флешка", "диск")): "Флешка и диск — оба устройства для хранения данных, но "
            "флешка маленькая, без движущихся частей и подключается в "
            "USB-порт, а диск круглый и старше, требует привода.",
        frozenset(("шофёр", "машинист")): "Шофёр и машинист — оба управляют транспортом, но шофёр водит "
            "автомобиль по дороге и держит руль, а машинист ведёт поезд "
            "по рельсам и управляет скоростью из кабины.",
        frozenset(("лифт", "эскалатор")): "Лифт и эскалатор — оба поднимают людей между этажами, но "
            "лифт это кабина, которая едет в шахте по кнопке, а эскалатор "
            "движущаяся лестница, по которой идут сами.",
        frozenset(("ива", "берёза")): "Ива и Берёза — оба похожих понятия, но ива — дерево или "
            "кустарник с гибкими ветвями, растущее у воды, а берёза — "
            "лиственное дерево с белой корой с чёрными полосами и "
            "некрупными листьями, распространённое в северных лесах.",
        frozenset(("ива", "клён")): "Ива и Клён — оба похожих понятия, но ива — дерево или "
            "кустарник с гибкими ветвями, растущее у воды, а клён — "
            "лиственное дерево с характерными пальчатыми листьями, "
            "которые осенью становятся жёлтыми и красными.",
        frozenset(("сосна", "тополь")): "Сосна и Тополь — оба похожих понятия, но сосна — "
            "вечнозелёное хвойное дерево с длинными иголками и высоким "
            "прямым стволом, а тополь — высокое стройное дерево, которое "
            "часто сажают вдоль улиц.",
        frozenset(("дуб", "липа")): "Дуб и Липа — оба похожих понятия, но дуб — крупное "
            "лиственное дерево с крепкой древесиной и желудями-плодами, "
            "живёт многие сотни лет, а липа — дерево с сердцевидными "
            "листьями и ароматными цветами, из которых заваривают чай.",
        frozenset(("ель", "клён")): "Ель и Клён — оба похожих понятия, но ель — вечнозелёное "
            "хвойное дерево с конусовидной кроной и колючими иголками, в "
            "лесу растёт повсеместно, а клён — лиственное дерево с "
            "характерными пальчатыми листьями, которые осенью становятся "
            "жёлтыми и красными.",
        frozenset(("липа", "тополь")): "Липа и Тополь — оба похожих понятия, но липа — дерево с "
            "сердцевидными листьями и ароматными цветами, из которых "
            "заваривают чай, а тополь — высокое стройное дерево, которое "
            "часто сажают вдоль улиц.",
        frozenset(("рябина", "тополь")): "Рябина и Тополь — оба похожих понятия, но рябина — дерево с "
            "гроздьями ярко-красных горьковатых ягод, а тополь — высокое "
            "стройное дерево, которое часто сажают вдоль улиц.",
        frozenset(("сосна", "рябина")): "Сосна и Рябина — оба похожих понятия, но сосна — "
            "вечнозелёное хвойное дерево с длинными иголками и высоким "
            "прямым стволом, а рябина — дерево с гроздьями ярко-красных "
            "горьковатых ягод.",
        frozenset(("стеллаж", "сервант")): "Стеллаж и Сервант — оба похожих понятия, но стеллаж — "
            "открытый шкаф с полками для книг и вещей, а сервант — шкаф "
            "со стеклянными дверцами для красивой посуды.",
        frozenset(("вишня", "персик")): "Вишня и Персик — оба похожих понятия, но вишня — маленькая "
            "круглая тёмно-красная ягода с косточкой, растёт на дереве, а "
            "персик — сочный мягкий фрукт с бархатистой кожурой и большой "
            "косточкой.",
        frozenset(("ель", "дуб")): "Ель и Дуб — оба похожих понятия, но ель — вечнозелёное "
            "хвойное дерево с конусовидной кроной и колючими иголками, в "
            "лесу растёт повсеместно, а дуб — крупное лиственное дерево с "
            "крепкой древесиной и желудями-плодами, живёт многие сотни "
            "лет.",
        frozenset(("заяц", "медведь")): "Заяц и Медведь — оба похожих понятия, но заяц — травоядный "
            "зверёк с длинными ушами, сильными задними лапами и быстрым "
            "бегом, умеющий прыгать и менять окраску, а медведь — крупное "
            "всеядное млекопитающее семейства медвежьих с мощным телом и "
            "лапами.",
        frozenset(("ива", "ель")): "Ива и Ель — оба похожих понятия, но ива — дерево или "
            "кустарник с гибкими ветвями, растущее у воды, а ель — "
            "вечнозелёное хвойное дерево с конусовидной кроной и колючими "
            "иголками, в лесу растёт повсеместно.",
        frozenset(("молоко", "сметана")): "Молоко и Сметана — оба похожих понятия, но молоко — белая "
            "питательная жидкость, которую дают коровы и другие животные; "
            "содержит белки, жиры и кальций, а сметана — густой "
            "кисломолочный продукт.",
        frozenset(("пирожн", "пряник")): "Пирожное и Пряник — оба похожих понятия, но пирожное — "
            "маленькое сладкое тортовое изделие на одну порцию, а пряник "
            "— сладкое печенье с пряностями, часто с глазурью.",
        frozenset(("плита", "тостер")): "Плита и Тостер — оба похожих понятия, но плита — кухонная "
            "поверхность с конфорками, на которой готовят еду, а тостер — "
            "прибор, который поджаривает хлеб до румяной корочки.",
        frozenset(("рассвет", "вечер")): "Рассвет и Вечер — оба похожих понятия, но рассвет — начало "
            "дня, когда на небе появляется солнце, а вечер — время суток "
            "после полудня перед ночью, когда становится темно и люди "
            "отдыхают.",
        frozenset(("рябина", "дуб")): "Рябина и Дуб — оба похожих понятия, но рябина — дерево с "
            "гроздьями ярко-красных горьковатых ягод, а дуб — крупное "
            "лиственное дерево с крепкой древесиной и желудями-плодами, "
            "живёт многие сотни лет.",
        frozenset(("рябина", "липа")): "Рябина и Липа — оба похожих понятия, но рябина — дерево с "
            "гроздьями ярко-красных горьковатых ягод, а липа — дерево с "
            "сердцевидными листьями и ароматными цветами, из которых "
            "заваривают чай.",
        frozenset(("липа", "ель")): "Липа и Ель — оба похожих понятия, но липа — дерево с "
            "сердцевидными листьями и ароматными цветами, из которых "
            "заваривают чай, а ель — вечнозелёное хвойное дерево с "
            "конусовидной кроной и колючими иголками, в лесу растёт "
            "повсеместно.",
        frozenset(("липа", "сосна")): "Липа и Сосна — оба похожих понятия, но липа — дерево с "
            "сердцевидными листьями и ароматными цветами, из которых "
            "заваривают чай, а сосна — вечнозелёное хвойное дерево с "
            "длинными иголками и высоким прямым стволом.",
        frozenset(("ясень", "ива")): "Ясень и Ива — оба похожих понятия, но ясень — высокое "
            "лиственное дерево с перистыми листьями, а ива — дерево или "
            "кустарник с гибкими ветвями, растущее у воды.",
        frozenset(("ясень", "рябина")): "Ясень и Рябина — оба похожих понятия, но ясень — высокое "
            "лиственное дерево с перистыми листьями, а рябина — дерево с "
            "гроздьями ярко-красных горьковатых ягод.",
        frozenset(("ясень", "ель")): "Ясень и Ель — оба похожих понятия, но ясень — высокое "
            "лиственное дерево с перистыми листьями, а ель — вечнозелёное "
            "хвойное дерево с конусовидной кроной и колючими иголками, в "
            "лесу растёт повсеместно.",
        frozenset(("ясень", "сосна")): "Ясень и Сосна — оба похожих понятия, но ясень — высокое "
            "лиственное дерево с перистыми листьями, а сосна — "
            "вечнозелёное хвойное дерево с длинными иголками и высоким "
            "прямым стволом.",
        frozenset(("лиса", "заяц")): "Лиса и Заяц — оба похожих понятия, но лиса — хищный зверь с "
            "густым рыжим мехом и пушистым хвостом, известный хитростью и "
            "умением охотиться, а заяц — травоядный зверёк с длинными "
            "ушами, сильными задними лапами и быстрым бегом, умеющий "
            "прыгать и менять окраску.",
        frozenset(("стол", "сервант")): "Стол и Сервант — оба похожих понятия, но стол — предмет "
            "мебели с горизонтальной поверхностью на ножках, за которым "
            "едят, работают или хранят вещи, а сервант — шкаф со "
            "стеклянными дверцами для красивой посуды.",
        frozenset(("стол", "стеллаж")): "Стол и Стеллаж — оба похожих понятия, но стол — предмет "
            "мебели с горизонтальной поверхностью на ножках, за которым "
            "едят, работают или хранят вещи, а стеллаж — открытый шкаф с "
            "полками для книг и вещей.",
        frozenset(("тигр", "собака")): "Тигр и Собака — оба похожих понятия, но тигр — крупный "
            "хищный кот с полосатым окрасом, живущий в Азии и охотящийся "
            "в одиночку, а собака — домашнее хищное млекопитающее "
            "семейства псовых, одомашненное человеком одним из первых.",
        frozenset(("архитектор", "программист")): "Архитектор и Программист — оба похожих понятия, но "
            "архитектор — специалист, который проектирует здания и "
            "сооружения, рисуя чертежи, а программист — специалист, "
            "который создаёт компьютерные программы.",
        frozenset(("банан", "манго")): "Банан и Манго — оба похожих понятия, но банан — длинный "
            "жёлтый сладкий плод, растущий гроздьями на банановом дереве, "
            "а манго — тропический плод с оранжевой сладкой мякотью и "
            "косточкой внутри.",
        frozenset(("батон", "пирог")): "Батон и Пирог — оба похожих понятия, но батон — длинный "
            "белый хлеб с надрезами, а пирог — печёное изделие из теста с "
            "начинкой, бывает с мясом, ягодами или творогом.",
        frozenset(("белка", "кролик")): "Белка и Кролик — оба похожих понятия, но белка — прыгающее "
            "по деревьям животное с пушистым хвостом, которое грызёт "
            "орехи, а кролик — пушистый домашний зверёк с длинными ушами, "
            "живёт в норе или клетке.",
        frozenset(("белка", "медведь")): "Белка и Медведь — оба похожих понятия, но белка — прыгающее "
            "по деревьям животное с пушистым хвостом, которое грызёт "
            "орехи, а медведь — крупное всеядное млекопитающее семейства "
            "медвежьих с мощным телом и лапами.",
        frozenset(("белка", "мышь")): "Белка и Мышь — оба похожих понятия, но белка — прыгающее по "
            "деревьям животное с пушистым хвостом, которое грызёт орехи, "
            "а мышь — маленький юркий грызун с острым носом и длинным "
            "хвостом.",
        frozenset(("берёза", "лиственница")): "Берёза и Лиственница — оба похожих понятия, но берёза — "
            "лиственное дерево с белой корой с чёрными полосами и "
            "некрупными листьями, распространённое в северных лесах, а "
            "лиственница — хвойное дерево, которое на зиму сбрасывает "
            "мягкие иголки.",
        frozenset(("борщ", "бульон")): "Борщ и Бульон — оба похожих понятия, но борщ — горячий суп "
            "со свёклой и овощами, традиционное блюдо, а бульон — "
            "прозрачный отвар из мяса, рыбы или овощей, основа для супа.",
        frozenset(("борьба", "плаван")): "Борьба и Плавание — оба похожих понятия, но борьба — спорт, "
            "где соперники соревнуются в силе и приёмах, стараясь уложить "
            "друг друга на ковёр, а плавание — передвижение по воде за "
            "счёт движений тела; вид спорта с дистанциями и стилями.",
        frozenset(("ива", "лиственница")): "Ива и Лиственница — оба похожих понятия, но ива — дерево или "
            "кустарник с гибкими ветвями, растущее у воды, а лиственница "
            "— хвойное дерево, которое на зиму сбрасывает мягкие иголки.",
        frozenset(("лиса", "белка")): "Лиса и Белка — оба похожих понятия, но лиса — хищный зверь с "
            "густым рыжим мехом и пушистым хвостом, известный хитростью и "
            "умением охотиться, а белка — прыгающее по деревьям животное "
            "с пушистым хвостом, которое грызёт орехи.",
        frozenset(("лиственница", "дуб")): "Лиственница и Дуб — оба похожих понятия, но лиственница — "
            "хвойное дерево, которое на зиму сбрасывает мягкие иголки, а "
            "дуб — крупное лиственное дерево с крепкой древесиной и "
            "желудями-плодами, живёт многие сотни лет.",
        frozenset(("лиственница", "клён")): "Лиственница и Клён — оба похожих понятия, но лиственница — "
            "хвойное дерево, которое на зиму сбрасывает мягкие иголки, а "
            "клён — лиственное дерево с характерными пальчатыми листьями, "
            "которые осенью становятся жёлтыми и красными.",
        frozenset(("лиственница", "липа")): "Лиственница и Липа — оба похожих понятия, но лиственница — "
            "хвойное дерево, которое на зиму сбрасывает мягкие иголки, а "
            "липа — дерево с сердцевидными листьями и ароматными цветами, "
            "из которых заваривают чай.",
        frozenset(("лиственница", "рябина")): "Лиственница и Рябина — оба похожих понятия, но лиственница — "
            "хвойное дерево, которое на зиму сбрасывает мягкие иголки, а "
            "рябина — дерево с гроздьями ярко-красных горьковатых ягод.",
        frozenset(("лиственница", "тополь")): "Лиственница и Тополь — оба похожих понятия, но лиственница — "
            "хвойное дерево, которое на зиму сбрасывает мягкие иголки, а "
            "тополь — высокое стройное дерево, которое часто сажают вдоль "
            "улиц.",
        frozenset(("лиственница", "ясень")): "Лиственница и Ясень — оба похожих понятия, но лиственница — "
            "хвойное дерево, которое на зиму сбрасывает мягкие иголки, а "
            "ясень — высокое лиственное дерево с перистыми листьями.",
        frozenset(("стол", "трюмо")): "Стол и Трюмо — оба похожих понятия, но стол — предмет мебели "
            "с горизонтальной поверхностью на ножках, за которым едят, "
            "работают или хранят вещи, а трюмо — высокое зеркало, которое "
            "может стоять на полу в оправе.",
        frozenset(("акула", "осётр")): "Акула и Осётр — оба похожих понятия, но акула — большая "
            "хищная морская рыба с острыми зубами и обтекаемым телом, а "
            "осётр — крупная рыба, из икры которой делают чёрную икру.",
        frozenset(("ананас", "киви")): "Ананас и Киви — оба похожих понятия, но ананас — крупный "
            "тропический фрукт с колючей шершавой кожурой и сладкой "
            "жёлтой мякотью, а киви — зелёный фрукт с пушистой коричневой "
            "кожурой и нежной кисло-сладкой мякотью.",
        frozenset(("баскетбол", "теннис")): "Баскетбол и Теннис — оба похожих понятия, но баскетбол — "
            "командная игра с мячом, где очки набирают бросками в кольцо "
            "соперника, а теннис — спортивная игра с мячом и ракетками, в "
            "которой мяч перебивают через сетку.",
        frozenset(("батон", "пряник")): "Батон и Пряник — оба похожих понятия, но батон — длинный "
            "белый хлеб с надрезами, а пряник — сладкое печенье с "
            "пряностями, часто с глазурью.",
        frozenset(("бег", "коньки")): "Бег и Коньки — оба похожих понятия, но бег — способ "
            "передвижения быстрыми шагами с фазой полёта; базовая "
            "легкоатлетическая дисциплина, а коньки — обувь с лезвиями "
            "для скольжения по льду.",
        frozenset(("белка", "лев")): "Белка и Лев — оба похожих понятия, но белка — прыгающее по "
            "деревьям животное с пушистым хвостом, которое грызёт орехи, "
            "а лев — крупный хищный кот, живущий прайдом в Африке; самцы "
            "отличаются гривой.",
        frozenset(("блин", "пельмени")): "Блин и Пельмени — оба похожих понятия, но блин — тонкая "
            "круглая лепёшка из жидкого теста, жаренная на сковороде, а "
            "пельмени — блюдо из теста с мясным фаршем внутри, которое "
            "варят или варят на пару.",
        frozenset(("бокс", "гимнастика")): "Бокс и Гимнастика — оба похожих понятия, но бокс — спорт, "
            "где два бойца в перчатках наносят удары в специальные "
            "ограждения, а гимнастика — вид спорта с упражнениями на "
            "гибкость, силу и ловкость тела.",
        frozenset(("булочка", "пирог")): "Булочка и Пирог — оба похожих понятия, но булочка — "
            "маленький сдобный хлеб, а пирог — печёное изделие из теста с "
            "начинкой, бывает с мясом, ягодами или творогом.",
        frozenset(("белка", "волк")): "Белка и Волк — оба похожих понятия, но белка — прыгающее по "
            "деревьям животное с пушистым хвостом, которое грызёт орехи, "
            "а волк — хищное млекопитающее семейства псовых, живущее "
            "стаями и охотящееся сообща.",
        frozenset(("кролик", "лиса")): "Кролик и Лиса — оба похожих понятия, но кролик — пушистый "
            "домашний зверёк с длинными ушами, живёт в норе или клетке, а "
            "лиса — хищный зверь с густым рыжим мехом и пушистым хвостом, "
            "известный хитростью и умением охотиться.",
        frozenset(("трюмо", "комод")): "Трюмо и Комод — оба похожих понятия, но трюмо — высокое "
            "зеркало, которое может стоять на полу в оправе, а комод — "
            "низкий шкаф с выдвижными ящиками для хранения вещей.",
        frozenset(("трюмо", "полка")): "Трюмо и Полка — оба похожих понятия, но трюмо — высокое "
            "зеркало, которое может стоять на полу в оправе, а полка — "
            "горизонтальная плита на стене или в шкафу для хранения "
            "предметов и книг.",
        frozenset(("трюмо", "шкаф")): "Трюмо и Шкаф — оба похожих понятия, но трюмо — высокое "
            "зеркало, которое может стоять на полу в оправе, а шкаф — "
            "большой ящик с дверцами и полками, в котором хранят одежду, "
            "посуду или книги.",
        frozenset(("алюмин", "сталь")): "Алюминий и Сталь — оба похожих понятия, но алюминий — лёгкий "
            "серебристый металл, а сталь — прочный металл из железа с "
            "углеродом.",
        frozenset(("белка", "крыса")): "Белка и Крыса — оба похожих понятия, но белка — прыгающее по "
            "деревьям животное с пушистым хвостом, которое грызёт орехи, "
            "а крыса — грызун крупнее мыши, с умными глазами и длинным "
            "хвостом.",
        frozenset(("белка", "тигр")): "Белка и Тигр — оба похожих понятия, но белка — прыгающее по "
            "деревьям животное с пушистым хвостом, которое грызёт орехи, "
            "а тигр — крупный хищный кот с полосатым окрасом, живущий в "
            "Азии и охотящийся в одиночку.",
        frozenset(("болото", "река")): "Болото и Река — оба похожих понятия, но болото — топкое "
            "место с избытком влаги, где растут мхи и осока и образуется "
            "торф, а река — природный водный поток, текущий по углублению "
            "рельефа от истока к устью.",
        frozenset(("вареники", "пирог")): "Вареники и Пирог — оба похожих понятия, но вареники — "
            "варёные пирожки из теста с начинкой из творога, картофеля "
            "или вишни, а пирог — печёное изделие из теста с начинкой, "
            "бывает с мясом, ягодами или творогом.",
        frozenset(("ватрушка", "булочка")): "Ватрушка и Булочка — оба похожих понятия, но ватрушка — "
            "печёная лепёшка с творогом в середине, а булочка — маленький "
            "сдобный хлеб.",
        frozenset(("ватрушка", "торт")): "Ватрушка и Торт — оба похожих понятия, но ватрушка — печёная "
            "лепёшка с творогом в середине, а торт — сладкое праздничное "
            "изделие из теста с кремом и украшениями.",
        frozenset(("ватрушка", "хлеб")): "Ватрушка и Хлеб — оба похожих понятия, но ватрушка — печёная "
            "лепёшка с творогом в середине, а хлеб — печёное изделие из "
            "муки, воды и закваски или дрожжей.",
        frozenset(("велосипед", "грузовик")): "Велосипед и Грузовик — оба похожих понятия, но велосипед — "
            "двухколёсное транспортное средство, которое человек приводит "
            "в движение, нажимая на педали, а грузовик — большой "
            "автомобиль для перевозки грузов.",
        frozenset(("велосипед", "лыжи")): "Велосипед и Лыжи — оба похожих понятия, но велосипед — "
            "двухколёсное транспортное средство, которое человек приводит "
            "в движение, нажимая на педали, а лыжи — длинные доски, "
            "которые крепят к ногам, чтобы скользить по снегу.",
        frozenset(("ветер", "шторм")): "Ветер и Шторм — оба похожих понятия, но ветер — движение "
            "воздуха, которое возникает из-за разницы давления; тёплый "
            "воздух поднимается, а на его место приходит более холодный, "
            "а шторм — сильная буря на море: очень сильный ветер и "
            "высокие волны.",
        frozenset(("винт", "гвоздь")): "Винт и Гвоздь — оба похожих понятия, но винт — деталь с "
            "резьбой и шлицем для головки, которую вкручивают в материал, "
            "а гвоздь — острый металлический стержень с шляпкой, которым "
            "скрепляют деревянные части.",
        frozenset(("волейбол", "хокк")): "Волейбол и Хоккей — оба похожих понятия, но волейбол — "
            "командная игра с мячом через высокую сетку, в которой мяч "
            "отбивают руками, не давая упасть на свою половину, а хоккей "
            "— командная игра на льду, в которой игроки клюшками забивают "
            "шайбу в ворота соперника.",
        frozenset(("волк", "кролик")): "Волк и Кролик — оба похожих понятия, но волк — хищное "
            "млекопитающее семейства псовых, живущее стаями и охотящееся "
            "сообща, а кролик — пушистый домашний зверёк с длинными "
            "ушами, живёт в норе или клетке.",
        frozenset(("баскетбол", "хокк")): "Баскетбол и Хоккей — оба похожих понятия, но баскетбол — "
            "командная игра с мячом, где очки набирают бросками в кольцо "
            "соперника, а хоккей — командная игра на льду, в которой "
            "игроки клюшками забивают шайбу в ворота соперника.",
        frozenset(("батон", "торт")): "Батон и Торт — оба похожих понятия, но батон — длинный белый "
            "хлеб с надрезами, а торт — сладкое праздничное изделие из "
            "теста с кремом и украшениями.",
        frozenset(("булочка", "пряник")): "Булочка и Пряник — оба похожих понятия, но булочка — "
            "маленький сдобный хлеб, а пряник — сладкое печенье с "
            "пряностями, часто с глазурью.",
        frozenset(("гроза", "шторм")): "Гроза и Шторм — оба похожих понятия, но гроза — погодное "
            "явление с громом и молниями, часто с дождём и сильным "
            "ветром, а шторм — сильная буря на море: очень сильный ветер "
            "и высокие волны.",
        frozenset(("заяц", "тигр")): "Заяц и Тигр — оба похожих понятия, но заяц — травоядный "
            "зверёк с длинными ушами, сильными задними лапами и быстрым "
            "бегом, умеющий прыгать и менять окраску, а тигр — крупный "
            "хищный кот с полосатым окрасом, живущий в Азии и охотящийся "
            "в одиночку.",
        frozenset(("лев", "волк")): "Лев и Волк — оба похожих понятия, но лев — крупный хищный "
            "кот, живущий прайдом в Африке; самцы отличаются гривой, а "
            "волк — хищное млекопитающее семейства псовых, живущее стаями "
            "и охотящееся сообща.",
        frozenset(("пряник", "хлеб")): "Пряник и Хлеб — оба похожих понятия, но пряник — сладкое "
            "печенье с пряностями, часто с глазурью, а хлеб — печёное "
            "изделие из муки, воды и закваски или дрожжей.",
        frozenset(("тигр", "лиса")): "Тигр и Лиса — оба похожих понятия, но тигр — крупный хищный "
            "кот с полосатым окрасом, живущий в Азии и охотящийся в "
            "одиночку, а лиса — хищный зверь с густым рыжим мехом и "
            "пушистым хвостом, известный хитростью и умением охотиться.",
        frozenset(("бегемот", "жираф")): "Бегемот и Жираф — оба похожих понятия, но бегемот — крупное "
            "толстокожее животное, которое живёт в реках и любит воду, а "
            "жираф — самое высокое животное на земле с очень длинной шеей "
            "и пятнистой шкурой.",
        frozenset(("белка", "собака")): "Белка и Собака — оба похожих понятия, но белка — прыгающее "
            "по деревьям животное с пушистым хвостом, которое грызёт "
            "орехи, а собака — домашнее хищное млекопитающее семейства "
            "псовых, одомашненное человеком одним из первых.",
        frozenset(("брюки", "платье")): "Брюки и Платье — оба похожих понятия, но брюки — одежда, "
            "закрывающая ноги раздельно, от пояса до щиколоток или ниже, "
            "а платье — цельная женская одежда с юбкой, надеваемая через "
            "голову, закрывающая тело от плеч.",
        frozenset(("булочка", "торт")): "Булочка и Торт — оба похожих понятия, но булочка — маленький "
            "сдобный хлеб, а торт — сладкое праздничное изделие из теста "
            "с кремом и украшениями.",
        frozenset(("велосипед", "поезд")): "Велосипед и Поезд — оба похожих понятия, но велосипед — "
            "двухколёсное транспортное средство, которое человек приводит "
            "в движение, нажимая на педали, а поезд — состав из "
            "локомотива и вагонов, который движется по рельсам.",
        frozenset(("волк", "кот")): "Волк и Кот — оба похожих понятия, но волк — хищное "
            "млекопитающее семейства псовых, живущее стаями и охотящееся "
            "сообща, а кот — домашнее животное с мягкой шерстью, усами и "
            "когтями.",
        frozenset(("волк", "кошка")): "Волк и Кошка — оба похожих понятия, но волк — хищное "
            "млекопитающее семейства псовых, живущее стаями и охотящееся "
            "сообща, а кошка — домашнее хищное млекопитающее семейства "
            "кошачьих, одомашненное ради ловли грызунов и как компаньон.",
        frozenset(("вороб", "солов")): "Воробей и Соловей — оба похожих понятия, но воробей — "
            "маленькая серая птица, которая прыгает и чирикает, а соловей "
            "— маленькая птица, которая красиво поёт по ночам и вечерам.",
        frozenset(("тигр", "кролик")): "Тигр и Кролик — оба похожих понятия, но тигр — крупный "
            "хищный кот с полосатым окрасом, живущий в Азии и охотящийся "
            "в одиночку, а кролик — пушистый домашний зверёк с длинными "
            "ушами, живёт в норе или клетке.",
        frozenset(("хлеб", "торт")): "Хлеб и Торт — оба похожих понятия, но хлеб — печёное изделие "
            "из муки, воды и закваски или дрожжей, а торт — сладкое "
            "праздничное изделие из теста с кремом и украшениями.",
        frozenset(("лев", "заяц")): "Лев и Заяц — оба похожих понятия, но лев — крупный хищный "
            "кот, живущий прайдом в Африке; самцы отличаются гривой, а "
            "заяц — травоядный зверёк с длинными ушами, сильными задними "
            "лапами и быстрым бегом, умеющий прыгать и менять окраску.",
        frozenset(("лев", "лиса")): "Лев и Лиса — оба похожих понятия, но лев — крупный хищный "
            "кот, живущий прайдом в Африке; самцы отличаются гривой, а "
            "лиса — хищный зверь с густым рыжим мехом и пушистым хвостом, "
            "известный хитростью и умением охотиться.",
        frozenset(("белка", "кот")): "Белка и Кот — оба похожих понятия, но белка — прыгающее по "
            "деревьям животное с пушистым хвостом, которое грызёт орехи, "
            "а кот — домашнее животное с мягкой шерстью, усами и когтями.",
        frozenset(("белка", "кошка")): "Белка и Кошка — оба похожих понятия, но белка — прыгающее по "
            "деревьям животное с пушистым хвостом, которое грызёт орехи, "
            "а кошка — домашнее хищное млекопитающее семейства кошачьих, "
            "одомашненное ради ловли грызунов и как компаньон.",
        frozenset(("заяц", "собака")): "Заяц и Собака — оба похожих понятия, но заяц — травоядный "
            "зверёк с длинными ушами, сильными задними лапами и быстрым "
            "бегом, умеющий прыгать и менять окраску, а собака — домашнее "
            "хищное млекопитающее семейства псовых, одомашненное "
            "человеком одним из первых.",
        frozenset(("лев", "кролик")): "Лев и Кролик — оба похожих понятия, но лев — крупный хищный "
            "кот, живущий прайдом в Африке; самцы отличаются гривой, а "
            "кролик — пушистый домашний зверёк с длинными ушами, живёт в "
            "норе или клетке.",
        frozenset(("лев", "собака")): "Лев и Собака — оба похожих понятия, но лев — крупный хищный "
            "кот, живущий прайдом в Африке; самцы отличаются гривой, а "
            "собака — домашнее хищное млекопитающее семейства псовых, "
            "одомашненное человеком одним из первых.",
        frozenset(("лиса", "собака")): "Лиса и Собака — оба похожих понятия, но лиса — хищный зверь "
            "с густым рыжим мехом и пушистым хвостом, известный хитростью "
            "и умением охотиться, а собака — домашнее хищное "
            "млекопитающее семейства псовых, одомашненное человеком одним "
            "из первых.",
        frozenset(("собака", "медведь")): "Собака и Медведь — оба похожих понятия, но собака — домашнее "
            "хищное млекопитающее семейства псовых, одомашненное "
            "человеком одним из первых, а медведь — крупное всеядное "
            "млекопитающее семейства медвежьих с мощным телом и лапами.",
        frozenset(("барабан", "саксофон")): "Барабан и Саксофон — оба похожих понятия, но барабан — "
            "ударный музыкальный инструмент в виде полого корпуса с "
            "натянутой мембраной, по которой бьют палочками, а саксофон — "
            "духовой музыкальный инструмент с изогнутой трубкой, играющий "
            "в джазе.",
        frozenset(("батон", "кекс")): "Батон и Кекс — оба похожих понятия, но батон — длинный белый "
            "хлеб с надрезами, а кекс — сладкий хлеб с изюмом, орехами "
            "или ягодами.",
        frozenset(("булочка", "кекс")): "Булочка и Кекс — оба похожих понятия, но булочка — маленький "
            "сдобный хлеб, а кекс — сладкий хлеб с изюмом, орехами или "
            "ягодами.",
        frozenset(("ватрушка", "кекс")): "Ватрушка и Кекс — оба похожих понятия, но ватрушка — печёная "
            "лепёшка с творогом в середине, а кекс — сладкий хлеб с "
            "изюмом, орехами или ягодами.",
        frozenset(("ватрушка", "пирожн")): "Ватрушка и Пирожное — оба похожих понятия, но ватрушка — "
            "печёная лепёшка с творогом в середине, а пирожное — "
            "маленькое сладкое тортовое изделие на одну порцию.",
        frozenset(("волк", "корова")): "Волк и Корова — оба похожих понятия, но волк — хищное "
            "млекопитающее семейства псовых, живущее стаями и охотящееся "
            "сообща, а корова — крупное домашнее животное, которое даёт "
            "молоко и мясо, питается травой и переваривает её в "
            "нескольких желудках.",
        frozenset(("кролик", "собака")): "Кролик и Собака — оба похожих понятия, но кролик — пушистый "
            "домашний зверёк с длинными ушами, живёт в норе или клетке, а "
            "собака — домашнее хищное млекопитающее семейства псовых, "
            "одомашненное человеком одним из первых.",
        frozenset(("кекс", "хлеб")): "Кекс и Хлеб — оба похожих понятия, но кекс — сладкий хлеб с "
            "изюмом, орехами или ягодами, а хлеб — печёное изделие из "
            "муки, воды и закваски или дрожжей.",
        frozenset(("батон", "пирожн")): "Батон и Пирожное — оба похожих понятия, но батон — длинный "
            "белый хлеб с надрезами, а пирожное — маленькое сладкое "
            "тортовое изделие на одну порцию.",
        frozenset(("заяц", "кот")): "Заяц и Кот — оба похожих понятия, но заяц — травоядный "
            "зверёк с длинными ушами, сильными задними лапами и быстрым "
            "бегом, умеющий прыгать и менять окраску, а кот — домашнее "
            "животное с мягкой шерстью, усами и когтями.",
        frozenset(("кошка", "заяц")): "Кошка и Заяц — оба похожих понятия, но кошка — домашнее "
            "хищное млекопитающее семейства кошачьих, одомашненное ради "
            "ловли грызунов и как компаньон, а заяц — травоядный зверёк с "
            "длинными ушами, сильными задними лапами и быстрым бегом, "
            "умеющий прыгать и менять окраску.",
        frozenset(("кошка", "лев")): "Кошка и Лев — оба похожих понятия, но кошка — домашнее "
            "хищное млекопитающее семейства кошачьих, одомашненное ради "
            "ловли грызунов и как компаньон, а лев — крупный хищный кот, "
            "живущий прайдом в Африке; самцы отличаются гривой.",
        frozenset(("кошка", "лиса")): "Кошка и Лиса — оба похожих понятия, но кошка — домашнее "
            "хищное млекопитающее семейства кошачьих, одомашненное ради "
            "ловли грызунов и как компаньон, а лиса — хищный зверь с "
            "густым рыжим мехом и пушистым хвостом, известный хитростью и "
            "умением охотиться.",
        frozenset(("кошка", "медведь")): "Кошка и Медведь — оба похожих понятия, но кошка — домашнее "
            "хищное млекопитающее семейства кошачьих, одомашненное ради "
            "ловли грызунов и как компаньон, а медведь — крупное всеядное "
            "млекопитающее семейства медвежьих с мощным телом и лапами.",
        frozenset(("лев", "кот")): "Лев и Кот — оба похожих понятия, но лев — крупный хищный "
            "кот, живущий прайдом в Африке; самцы отличаются гривой, а "
            "кот — домашнее животное с мягкой шерстью, усами и когтями.",
        frozenset(("лиса", "кот")): "Лиса и Кот — оба похожих понятия, но лиса — хищный зверь с "
            "густым рыжим мехом и пушистым хвостом, известный хитростью и "
            "умением охотиться, а кот — домашнее животное с мягкой "
            "шерстью, усами и когтями.",
        frozenset(("медведь", "кот")): "Медведь и Кот — оба похожих понятия, но медведь — крупное "
            "всеядное млекопитающее семейства медвежьих с мощным телом и "
            "лапами, а кот — домашнее животное с мягкой шерстью, усами и "
            "когтями.",
        frozenset(("пирожн", "булочка")): "Пирожное и Булочка — оба похожих понятия, но пирожное — "
            "маленькое сладкое тортовое изделие на одну порцию, а булочка "
            "— маленький сдобный хлеб.",
        frozenset(("белка", "корова")): "Белка и Корова — оба похожих понятия, но белка — прыгающее "
            "по деревьям животное с пушистым хвостом, которое грызёт "
            "орехи, а корова — крупное домашнее животное, которое даёт "
            "молоко и мясо, питается травой и переваривает её в "
            "нескольких желудках.",
        frozenset(("корова", "кот")): "Корова и Кот — оба похожих понятия, но корова — крупное "
            "домашнее животное, которое даёт молоко и мясо, питается "
            "травой и переваривает её в нескольких желудках, а кот — "
            "домашнее животное с мягкой шерстью, усами и когтями.",
        frozenset(("корова", "тигр")): "Корова и Тигр — оба похожих понятия, но корова — крупное "
            "домашнее животное, которое даёт молоко и мясо, питается "
            "травой и переваривает её в нескольких желудках, а тигр — "
            "крупный хищный кот с полосатым окрасом, живущий в Азии и "
            "охотящийся в одиночку.",
        frozenset(("кошка", "кролик")): "Кошка и Кролик — оба похожих понятия, но кошка — домашнее "
            "хищное млекопитающее семейства кошачьих, одомашненное ради "
            "ловли грызунов и как компаньон, а кролик — пушистый домашний "
            "зверёк с длинными ушами, живёт в норе или клетке.",
        frozenset(("кролик", "кот")): "Кролик и Кот — оба похожих понятия, но кролик — пушистый "
            "домашний зверёк с длинными ушами, живёт в норе или клетке, а "
            "кот — домашнее животное с мягкой шерстью, усами и когтями.",
        frozenset(("кролик", "корова")): "Кролик и Корова — оба похожих понятия, но кролик — пушистый "
            "домашний зверёк с длинными ушами, живёт в норе или клетке, а "
            "корова — крупное домашнее животное, которое даёт молоко и "
            "мясо, питается травой и переваривает её в нескольких "
            "желудках.",
        frozenset(("корова", "заяц")): "Корова и Заяц — оба похожих понятия, но корова — крупное "
            "домашнее животное, которое даёт молоко и мясо, питается "
            "травой и переваривает её в нескольких желудках, а заяц — "
            "травоядный зверёк с длинными ушами, сильными задними лапами "
            "и быстрым бегом, умеющий прыгать и менять окраску.",
        frozenset(("лев", "корова")): "Лев и Корова — оба похожих понятия, но лев — крупный хищный "
            "кот, живущий прайдом в Африке; самцы отличаются гривой, а "
            "корова — крупное домашнее животное, которое даёт молоко и "
            "мясо, питается травой и переваривает её в нескольких "
            "желудках.",
        frozenset(("лиса", "корова")): "Лиса и Корова — оба похожих понятия, но лиса — хищный зверь "
            "с густым рыжим мехом и пушистым хвостом, известный хитростью "
            "и умением охотиться, а корова — крупное домашнее животное, "
            "которое даёт молоко и мясо, питается травой и переваривает "
            "её в нескольких желудках.",
        frozenset(("медведь", "корова")): "Медведь и Корова — оба похожих понятия, но медведь — крупное "
            "всеядное млекопитающее семейства медвежьих с мощным телом и "
            "лапами, а корова — крупное домашнее животное, которое даёт "
            "молоко и мясо, питается травой и переваривает её в "
            "нескольких желудках.",
        frozenset(("хлеб", "пирожн")): "Хлеб и Пирожное — оба похожих понятия, но хлеб — печёное "
            "изделие из муки, воды и закваски или дрожжей, а пирожное — "
            "маленькое сладкое тортовое изделие на одну порцию.",
        frozenset(("пирог", "пирожн")): "Пирог и Пирожное — оба похожих понятия, но пирог — печёное "
            "изделие из теста с начинкой, бывает с мясом, ягодами или "
            "творогом, а пирожное — маленькое сладкое тортовое изделие на "
            "одну порцию.",
        frozenset(("брюки", "костюм")): "Брюки и Костюм — оба похожих понятия, но брюки — одежда, "
            "закрывающая ноги раздельно, от пояса до щиколоток или ниже, "
            "а костюм — комплект одежды из пиджака и брюк для официальных "
            "случаев.",
        frozenset(("булочка", "морожен")): "Булочка и Мороженое — оба похожих понятия, но булочка — "
            "маленький сдобный хлеб, а мороженое — холодное сладкое "
            "лакомство из молока или сливок.",
        frozenset(("булочка", "печенье")): "Булочка и Печенье — оба похожих понятия, но булочка — "
            "маленький сдобный хлеб, а печенье — сухое сладкое мучное "
            "изделие.",
        frozenset(("ватрушка", "печенье")): "Ватрушка и Печенье — оба похожих понятия, но ватрушка — "
            "печёная лепёшка с творогом в середине, а печенье — сухое "
            "сладкое мучное изделие.",
        frozenset(("велосипед", "трактор")): "Велосипед и Трактор — оба похожих понятия, но велосипед — "
            "двухколёсное транспортное средство, которое человек приводит "
            "в движение, нажимая на педали, а трактор — мощная машина на "
            "колёсах или гусеницах, которая таскает прицепы и работает в "
            "поле.",
        frozenset(("врач", "педиатр")): "Врач и Педиатр — оба похожих понятия, но врач — специалист, "
            "который ставит диагноз и лечит болезни, опираясь на осмотр, "
            "анализы и медицинские знания, а педиатр — врач, который "
            "лечит детей.",
        frozenset(("гвоздь", "гайка")): "Гвоздь и Гайка — оба похожих понятия, но гвоздь — острый "
            "металлический стержень с шляпкой, которым скрепляют "
            "деревянные части, а гайка — металлическая деталь с резьбой, "
            "которую накручивают на болт для крепления.",
        frozenset(("град", "туман")): "Град и Туман — оба похожих понятия, но град — осадки в виде "
            "кусочков льда, падающих с неба во время грозы, а туман — "
            "облако мелких капель воды у земли, из-за которого плохо "
            "видно.",
        frozenset(("гроза", "град")): "Гроза и Град — оба похожих понятия, но гроза — погодное "
            "явление с громом и молниями, часто с дождём и сильным "
            "ветром, а град — осадки в виде кусочков льда, падающих с "
            "неба во время грозы.",
        frozenset(("грузовик", "мотоцикл")): "Грузовик и Мотоцикл — оба похожих понятия, но грузовик — "
            "большой автомобиль для перевозки грузов, а мотоцикл — "
            "двухколёсный транспорт с двигателем.",
        frozenset(("батон", "печенье")): "Батон и Печенье — оба похожих понятия, но батон — длинный "
            "белый хлеб с надрезами, а печенье — сухое сладкое мучное "
            "изделие.",
        frozenset(("печенье", "кекс")): "Печенье и Кекс — оба похожих понятия, но печенье — сухое "
            "сладкое мучное изделие, а кекс — сладкий хлеб с изюмом, "
            "орехами или ягодами.",
        frozenset(("печенье", "торт")): "Печенье и Торт — оба похожих понятия, но печенье — сухое "
            "сладкое мучное изделие, а торт — сладкое праздничное изделие "
            "из теста с кремом и украшениями.",
        frozenset(("печенье", "хлеб")): "Печенье и Хлеб — оба похожих понятия, но печенье — сухое "
            "сладкое мучное изделие, а хлеб — печёное изделие из муки, "
            "воды и закваски или дрожжей.",
        frozenset(("батон", "морожен")): "Батон и Мороженое — оба похожих понятия, но батон — длинный "
            "белый хлеб с надрезами, а мороженое — холодное сладкое "
            "лакомство из молока или сливок.",
        frozenset(("гайка", "шуруп")): "Гайка и Шуруп — оба похожих понятия, но гайка — "
            "металлическая деталь с резьбой, которую накручивают на болт "
            "для крепления, а шуруп — металлический крепёж с резьбой, "
            "который завинчивают отвёрткой.",
        frozenset(("морожен", "ватрушка")): "Мороженое и Ватрушка — оба похожих понятия, но мороженое — "
            "холодное сладкое лакомство из молока или сливок, а ватрушка "
            "— печёная лепёшка с творогом в середине.",
        frozenset(("морожен", "кекс")): "Мороженое и Кекс — оба похожих понятия, но мороженое — "
            "холодное сладкое лакомство из молока или сливок, а кекс — "
            "сладкий хлеб с изюмом, орехами или ягодами.",
        frozenset(("морожен", "хлеб")): "Мороженое и Хлеб — оба похожих понятия, но мороженое — "
            "холодное сладкое лакомство из молока или сливок, а хлеб — "
            "печёное изделие из муки, воды и закваски или дрожжей.",
        frozenset(("мотоцикл", "трактор")): "Мотоцикл и Трактор — оба похожих понятия, но мотоцикл — "
            "двухколёсный транспорт с двигателем, а трактор — мощная "
            "машина на колёсах или гусеницах, которая таскает прицепы и "
            "работает в поле.",
        frozenset(("поезд", "мотоцикл")): "Поезд и Мотоцикл — оба похожих понятия, но поезд — состав из "
            "локомотива и вагонов, который движется по рельсам, а "
            "мотоцикл — двухколёсный транспорт с двигателем.",
        frozenset(("поезд", "трактор")): "Поезд и Трактор — оба похожих понятия, но поезд — состав из "
            "локомотива и вагонов, который движется по рельсам, а трактор "
            "— мощная машина на колёсах или гусеницах, которая таскает "
            "прицепы и работает в поле.",
        frozenset(("пряник", "морожен")): "Пряник и Мороженое — оба похожих понятия, но пряник — "
            "сладкое печенье с пряностями, часто с глазурью, а мороженое "
            "— холодное сладкое лакомство из молока или сливок.",
        frozenset(("автомобиль", "мотоцикл")): "Автомобиль и Мотоцикл — оба похожих понятия, но автомобиль — "
            "самоходная машина на колёсах с двигателем для перевозки "
            "людей и грузов, а мотоцикл — двухколёсный транспорт с "
            "двигателем.",
        frozenset(("велосипед", "самосвал")): "Велосипед и Самосвал — оба похожих понятия, но велосипед — "
            "двухколёсное транспортное средство, которое человек приводит "
            "в движение, нажимая на педали, а самосвал — грузовик с "
            "кузовом, который поднимается и высыпает груз.",
        frozenset(("вечер", "день")): "Вечер и День — оба похожих понятия, но вечер — время суток "
            "после полудня перед ночью, когда становится темно и люди "
            "отдыхают, а день — светлая часть суток от утра до вечера.",
        frozenset(("печенье", "морожен")): "Печенье и Мороженое — оба похожих понятия, но печенье — "
            "сухое сладкое мучное изделие, а мороженое — холодное сладкое "
            "лакомство из молока или сливок.",
        frozenset(("машина", "самосвал")): "Машина и Самосвал — оба похожих понятия, но машина — "
            "транспортное средство с двигателем и четырьмя колёсами, "
            "которое перевозит людей и грузы по дороге, а самосвал — "
            "грузовик с кузовом, который поднимается и высыпает груз.",
        frozenset(("поезд", "самосвал")): "Поезд и Самосвал — оба похожих понятия, но поезд — состав из "
            "локомотива и вагонов, который движется по рельсам, а "
            "самосвал — грузовик с кузовом, который поднимается и "
            "высыпает груз.",
        frozenset(("самосвал", "мотоцикл")): "Самосвал и Мотоцикл — оба похожих понятия, но самосвал — "
            "грузовик с кузовом, который поднимается и высыпает груз, а "
            "мотоцикл — двухколёсный транспорт с двигателем.",
        frozenset(("автомобиль", "самосвал")): "Автомобиль и Самосвал — оба похожих понятия, но автомобиль — "
            "самоходная машина на колёсах с двигателем для перевозки "
            "людей и грузов, а самосвал — грузовик с кузовом, который "
            "поднимается и высыпает груз.",
        frozenset(("белка", "свинья")): "Белка и Свинья — оба похожих понятия, но белка — прыгающее "
            "по деревьям животное с пушистым хвостом, которое грызёт "
            "орехи, а свинья — домашнее животное с толстой кожей и "
            "короткими ногами, всеядное, разводимое для мяса и сала.",
        frozenset(("волк", "обезьяна")): "Волк и Обезьяна — оба похожих понятия, но волк — хищное "
            "млекопитающее семейства псовых, живущее стаями и охотящееся "
            "сообща, а обезьяна — млекопитающее из отряда приматов с "
            "цепкими лапами, острым зрением и развитым мозгом.",
        frozenset(("волк", "свинья")): "Волк и Свинья — оба похожих понятия, но волк — хищное "
            "млекопитающее семейства псовых, живущее стаями и охотящееся "
            "сообща, а свинья — домашнее животное с толстой кожей и "
            "короткими ногами, всеядное, разводимое для мяса и сала.",
        frozenset(("волк", "хомяк")): "Волк и Хомяк — оба похожих понятия, но волк — хищное "
            "млекопитающее семейства псовых, живущее стаями и охотящееся "
            "сообща, а хомяк — маленький пушистый домашний грызун, "
            "который набивает щёки запасами еды.",
        frozenset(("град", "иней")): "Град и Иней — оба похожих понятия, но град — осадки в виде "
            "кусочков льда, падающих с неба во время грозы, а иней — "
            "тонкий слой ледяных кристаллов, который оседает на ветках и "
            "траве в мороз.",
        frozenset(("гроза", "снег")): "Гроза и Снег — оба похожих понятия, но гроза — погодное "
            "явление с громом и молниями, часто с дождём и сильным "
            "ветром, а снег — атмосферные осадки в виде снежинок — "
            "замёрзших кристаллов воды; образуется при конденсации пара "
            "при температуре ниже нуля.",
        frozenset(("диван", "стол")): "Диван и Стол — оба похожих понятия, но диван — мягкая мебель "
            "для сидения и лежания с подлокотниками и спинкой, часто "
            "раскладывающаяся в кровать, а стол — предмет мебели с "
            "горизонтальной поверхностью на ножках, за которым едят, "
            "работают или хранят вещи.",
        frozenset(("диван", "табурет")): "Диван и Табурет — оба похожих понятия, но диван — мягкая "
            "мебель для сидения и лежания с подлокотниками и спинкой, "
            "часто раскладывающаяся в кровать, а табурет — простое "
            "сиденье без спинки и подлокотников.",
        frozenset(("духовка", "кофемашина")): "Духовка и Кофемашина — оба похожих понятия, но духовка — "
            "отделение в плите, где пекут и запекают, а кофемашина — "
            "прибор, который сам варит кофе.",
        frozenset(("духовка", "холодильник")): "Духовка и Холодильник — оба похожих понятия, но духовка — "
            "отделение в плите, где пекут и запекают, а холодильник — "
            "бытовой прибор, который холодит и хранит еду свежей.",
        frozenset(("заяц", "мышь")): "Заяц и Мышь — оба похожих понятия, но заяц — травоядный "
            "зверёк с длинными ушами, сильными задними лапами и быстрым "
            "бегом, умеющий прыгать и менять окраску, а мышь — маленький "
            "юркий грызун с острым носом и длинным хвостом.",
        frozenset(("заяц", "обезьяна")): "Заяц и Обезьяна — оба похожих понятия, но заяц — травоядный "
            "зверёк с длинными ушами, сильными задними лапами и быстрым "
            "бегом, умеющий прыгать и менять окраску, а обезьяна — "
            "млекопитающее из отряда приматов с цепкими лапами, острым "
            "зрением и развитым мозгом.",
        frozenset(("заяц", "свинья")): "Заяц и Свинья — оба похожих понятия, но заяц — травоядный "
            "зверёк с длинными ушами, сильными задними лапами и быстрым "
            "бегом, умеющий прыгать и менять окраску, а свинья — домашнее "
            "животное с толстой кожей и короткими ногами, всеядное, "
            "разводимое для мяса и сала.",
        frozenset(("кот", "свинья")): "Кот и Свинья — оба похожих понятия, но кот — домашнее "
            "животное с мягкой шерстью, усами и когтями, а свинья — "
            "домашнее животное с толстой кожей и короткими ногами, "
            "всеядное, разводимое для мяса и сала.",
        frozenset(("лев", "свинья")): "Лев и Свинья — оба похожих понятия, но лев — крупный хищный "
            "кот, живущий прайдом в Африке; самцы отличаются гривой, а "
            "свинья — домашнее животное с толстой кожей и короткими "
            "ногами, всеядное, разводимое для мяса и сала.",
        frozenset(("свинья", "кошка")): "Свинья и Кошка — оба похожих понятия, но свинья — домашнее "
            "животное с толстой кожей и короткими ногами, всеядное, "
            "разводимое для мяса и сала, а кошка — домашнее хищное "
            "млекопитающее семейства кошачьих, одомашненное ради ловли "
            "грызунов и как компаньон.",
        frozenset(("свинья", "лиса")): "Свинья и Лиса — оба похожих понятия, но свинья — домашнее "
            "животное с толстой кожей и короткими ногами, всеядное, "
            "разводимое для мяса и сала, а лиса — хищный зверь с густым "
            "рыжим мехом и пушистым хвостом, известный хитростью и "
            "умением охотиться.",
        frozenset(("свинья", "медведь")): "Свинья и Медведь — оба похожих понятия, но свинья — домашнее "
            "животное с толстой кожей и короткими ногами, всеядное, "
            "разводимое для мяса и сала, а медведь — крупное всеядное "
            "млекопитающее семейства медвежьих с мощным телом и лапами.",
        frozenset(("свинья", "собака")): "Свинья и Собака — оба похожих понятия, но свинья — домашнее "
            "животное с толстой кожей и короткими ногами, всеядное, "
            "разводимое для мяса и сала, а собака — домашнее хищное "
            "млекопитающее семейства псовых, одомашненное человеком одним "
            "из первых.",
        frozenset(("тигр", "свинья")): "Тигр и Свинья — оба похожих понятия, но тигр — крупный "
            "хищный кот с полосатым окрасом, живущий в Азии и охотящийся "
            "в одиночку, а свинья — домашнее животное с толстой кожей и "
            "короткими ногами, всеядное, разводимое для мяса и сала.",
        frozenset(("корова", "обезьяна")): "Корова и Обезьяна — оба похожих понятия, но корова — крупное "
            "домашнее животное, которое даёт молоко и мясо, питается "
            "травой и переваривает её в нескольких желудках, а обезьяна — "
            "млекопитающее из отряда приматов с цепкими лапами, острым "
            "зрением и развитым мозгом.",
        frozenset(("кот", "обезьяна")): "Кот и Обезьяна — оба похожих понятия, но кот — домашнее "
            "животное с мягкой шерстью, усами и когтями, а обезьяна — "
            "млекопитающее из отряда приматов с цепкими лапами, острым "
            "зрением и развитым мозгом.",
        frozenset(("кролик", "обезьяна")): "Кролик и Обезьяна — оба похожих понятия, но кролик — "
            "пушистый домашний зверёк с длинными ушами, живёт в норе или "
            "клетке, а обезьяна — млекопитающее из отряда приматов с "
            "цепкими лапами, острым зрением и развитым мозгом.",
        frozenset(("обезьяна", "кошка")): "Обезьяна и Кошка — оба похожих понятия, но обезьяна — "
            "млекопитающее из отряда приматов с цепкими лапами, острым "
            "зрением и развитым мозгом, а кошка — домашнее хищное "
            "млекопитающее семейства кошачьих, одомашненное ради ловли "
            "грызунов и как компаньон.",
        frozenset(("обезьяна", "лиса")): "Обезьяна и Лиса — оба похожих понятия, но обезьяна — "
            "млекопитающее из отряда приматов с цепкими лапами, острым "
            "зрением и развитым мозгом, а лиса — хищный зверь с густым "
            "рыжим мехом и пушистым хвостом, известный хитростью и "
            "умением охотиться.",
        frozenset(("обезьяна", "медведь")): "Обезьяна и Медведь — оба похожих понятия, но обезьяна — "
            "млекопитающее из отряда приматов с цепкими лапами, острым "
            "зрением и развитым мозгом, а медведь — крупное всеядное "
            "млекопитающее семейства медвежьих с мощным телом и лапами.",
        frozenset(("обезьяна", "собака")): "Обезьяна и Собака — оба похожих понятия, но обезьяна — "
            "млекопитающее из отряда приматов с цепкими лапами, острым "
            "зрением и развитым мозгом, а собака — домашнее хищное "
            "млекопитающее семейства псовых, одомашненное человеком одним "
            "из первых.",
        frozenset(("тигр", "обезьяна")): "Тигр и Обезьяна — оба похожих понятия, но тигр — крупный "
            "хищный кот с полосатым окрасом, живущий в Азии и охотящийся "
            "в одиночку, а обезьяна — млекопитающее из отряда приматов с "
            "цепкими лапами, острым зрением и развитым мозгом.",
        frozenset(("хомяк", "заяц")): "Хомяк и Заяц — оба похожих понятия, но хомяк — маленький "
            "пушистый домашний грызун, который набивает щёки запасами "
            "еды, а заяц — травоядный зверёк с длинными ушами, сильными "
            "задними лапами и быстрым бегом, умеющий прыгать и менять "
            "окраску.",
        frozenset(("волк", "мышь")): "Волк и Мышь — оба похожих понятия, но волк — хищное "
            "млекопитающее семейства псовых, живущее стаями и охотящееся "
            "сообща, а мышь — маленький юркий грызун с острым носом и "
            "длинным хвостом.",
        frozenset(("дождь", "иней")): "Дождь и Иней — оба похожих понятия, но дождь — атмосферные "
            "осадки в виде капель воды, которые падают из облаков, когда "
            "пар сгущается и становится тяжелее воздуха, а иней — тонкий "
            "слой ледяных кристаллов, который оседает на ветках и траве в "
            "мороз.",
        frozenset(("свинья", "обезьяна")): "Свинья и Обезьяна — оба похожих понятия, но свинья — "
            "домашнее животное с толстой кожей и короткими ногами, "
            "всеядное, разводимое для мяса и сала, а обезьяна — "
            "млекопитающее из отряда приматов с цепкими лапами, острым "
            "зрением и развитым мозгом.",
        frozenset(("корова", "хомяк")): "Корова и Хомяк — оба похожих понятия, но корова — крупное "
            "домашнее животное, которое даёт молоко и мясо, питается "
            "травой и переваривает её в нескольких желудках, а хомяк — "
            "маленький пушистый домашний грызун, который набивает щёки "
            "запасами еды.",
        frozenset(("лев", "хомяк")): "Лев и Хомяк — оба похожих понятия, но лев — крупный хищный "
            "кот, живущий прайдом в Африке; самцы отличаются гривой, а "
            "хомяк — маленький пушистый домашний грызун, который набивает "
            "щёки запасами еды.",
        frozenset(("лиса", "хомяк")): "Лиса и Хомяк — оба похожих понятия, но лиса — хищный зверь с "
            "густым рыжим мехом и пушистым хвостом, известный хитростью и "
            "умением охотиться, а хомяк — маленький пушистый домашний "
            "грызун, который набивает щёки запасами еды.",
        frozenset(("медведь", "хомяк")): "Медведь и Хомяк — оба похожих понятия, но медведь — крупное "
            "всеядное млекопитающее семейства медвежьих с мощным телом и "
            "лапами, а хомяк — маленький пушистый домашний грызун, "
            "который набивает щёки запасами еды.",
        frozenset(("мышь", "кролик")): "Мышь и Кролик — оба похожих понятия, но мышь — маленький "
            "юркий грызун с острым носом и длинным хвостом, а кролик — "
            "пушистый домашний зверёк с длинными ушами, живёт в норе или "
            "клетке.",
        frozenset(("мышь", "лиса")): "Мышь и Лиса — оба похожих понятия, но мышь — маленький юркий "
            "грызун с острым носом и длинным хвостом, а лиса — хищный "
            "зверь с густым рыжим мехом и пушистым хвостом, известный "
            "хитростью и умением охотиться.",
        frozenset(("мышь", "медведь")): "Мышь и Медведь — оба похожих понятия, но мышь — маленький "
            "юркий грызун с острым носом и длинным хвостом, а медведь — "
            "крупное всеядное млекопитающее семейства медвежьих с мощным "
            "телом и лапами.",
        frozenset(("собака", "хомяк")): "Собака и Хомяк — оба похожих понятия, но собака — домашнее "
            "хищное млекопитающее семейства псовых, одомашненное "
            "человеком одним из первых, а хомяк — маленький пушистый "
            "домашний грызун, который набивает щёки запасами еды.",
        frozenset(("тигр", "хомяк")): "Тигр и Хомяк — оба похожих понятия, но тигр — крупный хищный "
            "кот с полосатым окрасом, живущий в Азии и охотящийся в "
            "одиночку, а хомяк — маленький пушистый домашний грызун, "
            "который набивает щёки запасами еды.",
        frozenset(("кот", "хомяк")): "Кот и Хомяк — оба похожих понятия, но кот — домашнее "
            "животное с мягкой шерстью, усами и когтями, а хомяк — "
            "маленький пушистый домашний грызун, который набивает щёки "
            "запасами еды.",
        frozenset(("свинья", "хомяк")): "Свинья и Хомяк — оба похожих понятия, но свинья — домашнее "
            "животное с толстой кожей и короткими ногами, всеядное, "
            "разводимое для мяса и сала, а хомяк — маленький пушистый "
            "домашний грызун, который набивает щёки запасами еды.",
        frozenset(("хомяк", "кошка")): "Хомяк и Кошка — оба похожих понятия, но хомяк — маленький "
            "пушистый домашний грызун, который набивает щёки запасами "
            "еды, а кошка — домашнее хищное млекопитающее семейства "
            "кошачьих, одомашненное ради ловли грызунов и как компаньон.",
        frozenset(("хомяк", "обезьяна")): "Хомяк и Обезьяна — оба похожих понятия, но хомяк — маленький "
            "пушистый домашний грызун, который набивает щёки запасами "
            "еды, а обезьяна — млекопитающее из отряда приматов с цепкими "
            "лапами, острым зрением и развитым мозгом.",
        frozenset(("лев", "мышь")): "Лев и Мышь — оба похожих понятия, но лев — крупный хищный "
            "кот, живущий прайдом в Африке; самцы отличаются гривой, а "
            "мышь — маленький юркий грызун с острым носом и длинным "
            "хвостом.",
        frozenset(("мышь", "корова")): "Мышь и Корова — оба похожих понятия, но мышь — маленький "
            "юркий грызун с острым носом и длинным хвостом, а корова — "
            "крупное домашнее животное, которое даёт молоко и мясо, "
            "питается травой и переваривает её в нескольких желудках.",
        frozenset(("собака", "мышь")): "Собака и Мышь — оба похожих понятия, но собака — домашнее "
            "хищное млекопитающее семейства псовых, одомашненное "
            "человеком одним из первых, а мышь — маленький юркий грызун с "
            "острым носом и длинным хвостом.",
        frozenset(("тигр", "мышь")): "Тигр и Мышь — оба похожих понятия, но тигр — крупный хищный "
            "кот с полосатым окрасом, живущий в Азии и охотящийся в "
            "одиночку, а мышь — маленький юркий грызун с острым носом и "
            "длинным хвостом.",
        frozenset(("кот", "мышь")): "Кот и Мышь — оба похожих понятия, но кот — домашнее животное "
            "с мягкой шерстью, усами и когтями, а мышь — маленький юркий "
            "грызун с острым носом и длинным хвостом.",
        frozenset(("кошка", "мышь")): "Кошка и Мышь — оба похожих понятия, но кошка — домашнее "
            "хищное млекопитающее семейства кошачьих, одомашненное ради "
            "ловли грызунов и как компаньон, а мышь — маленький юркий "
            "грызун с острым носом и длинным хвостом.",
        frozenset(("обезьяна", "мышь")): "Обезьяна и Мышь — оба похожих понятия, но обезьяна — "
            "млекопитающее из отряда приматов с цепкими лапами, острым "
            "зрением и развитым мозгом, а мышь — маленький юркий грызун с "
            "острым носом и длинным хвостом.",
        frozenset(("свинья", "мышь")): "Свинья и Мышь — оба похожих понятия, но свинья — домашнее "
            "животное с толстой кожей и короткими ногами, всеядное, "
            "разводимое для мяса и сала, а мышь — маленький юркий грызун "
            "с острым носом и длинным хвостом.",
        frozenset(("волк", "крыса")): "Волк и Крыса — оба похожих понятия, но волк — хищное "
            "млекопитающее семейства псовых, живущее стаями и охотящееся "
            "сообща, а крыса — грызун крупнее мыши, с умными глазами и "
            "длинным хвостом.",
        frozenset(("гроза", "иней")): "Гроза и Иней — оба похожих понятия, но гроза — погодное "
            "явление с громом и молниями, часто с дождём и сильным "
            "ветром, а иней — тонкий слой ледяных кристаллов, который "
            "оседает на ветках и траве в мороз.",
        frozenset(("заяц", "крыса")): "Заяц и Крыса — оба похожих понятия, но заяц — травоядный "
            "зверёк с длинными ушами, сильными задними лапами и быстрым "
            "бегом, умеющий прыгать и менять окраску, а крыса — грызун "
            "крупнее мыши, с умными глазами и длинным хвостом.",
        frozenset(("кошка", "крыса")): "Кошка и Крыса — оба похожих понятия, но кошка — домашнее "
            "хищное млекопитающее семейства кошачьих, одомашненное ради "
            "ловли грызунов и как компаньон, а крыса — грызун крупнее "
            "мыши, с умными глазами и длинным хвостом.",
        frozenset(("крыса", "корова")): "Крыса и Корова — оба похожих понятия, но крыса — грызун "
            "крупнее мыши, с умными глазами и длинным хвостом, а корова — "
            "крупное домашнее животное, которое даёт молоко и мясо, "
            "питается травой и переваривает её в нескольких желудках.",
        frozenset(("крыса", "кот")): "Крыса и Кот — оба похожих понятия, но крыса — грызун крупнее "
            "мыши, с умными глазами и длинным хвостом, а кот — домашнее "
            "животное с мягкой шерстью, усами и когтями.",
        frozenset(("крыса", "кролик")): "Крыса и Кролик — оба похожих понятия, но крыса — грызун "
            "крупнее мыши, с умными глазами и длинным хвостом, а кролик — "
            "пушистый домашний зверёк с длинными ушами, живёт в норе или "
            "клетке.",
        frozenset(("крыса", "свинья")): "Крыса и Свинья — оба похожих понятия, но крыса — грызун "
            "крупнее мыши, с умными глазами и длинным хвостом, а свинья — "
            "домашнее животное с толстой кожей и короткими ногами, "
            "всеядное, разводимое для мяса и сала.",
        frozenset(("крыса", "собака")): "Крыса и Собака — оба похожих понятия, но крыса — грызун "
            "крупнее мыши, с умными глазами и длинным хвостом, а собака — "
            "домашнее хищное млекопитающее семейства псовых, одомашненное "
            "человеком одним из первых.",
        frozenset(("лев", "крыса")): "Лев и Крыса — оба похожих понятия, но лев — крупный хищный "
            "кот, живущий прайдом в Африке; самцы отличаются гривой, а "
            "крыса — грызун крупнее мыши, с умными глазами и длинным "
            "хвостом.",
        frozenset(("лиса", "крыса")): "Лиса и Крыса — оба похожих понятия, но лиса — хищный зверь с "
            "густым рыжим мехом и пушистым хвостом, известный хитростью и "
            "умением охотиться, а крыса — грызун крупнее мыши, с умными "
            "глазами и длинным хвостом.",
        frozenset(("медведь", "крыса")): "Медведь и Крыса — оба похожих понятия, но медведь — крупное "
            "всеядное млекопитающее семейства медвежьих с мощным телом и "
            "лапами, а крыса — грызун крупнее мыши, с умными глазами и "
            "длинным хвостом.",
        frozenset(("обезьяна", "крыса")): "Обезьяна и Крыса — оба похожих понятия, но обезьяна — "
            "млекопитающее из отряда приматов с цепкими лапами, острым "
            "зрением и развитым мозгом, а крыса — грызун крупнее мыши, с "
            "умными глазами и длинным хвостом.",
        frozenset(("тигр", "крыса")): "Тигр и Крыса — оба похожих понятия, но тигр — крупный хищный "
            "кот с полосатым окрасом, живущий в Азии и охотящийся в "
            "одиночку, а крыса — грызун крупнее мыши, с умными глазами и "
            "длинным хвостом.",
        frozenset(("туман", "гроза")): "Туман и Гроза — оба похожих понятия, но туман — облако "
            "мелких капель воды у земли, из-за которого плохо видно, а "
            "гроза — погодное явление с громом и молниями, часто с дождём "
            "и сильным ветром.",
        frozenset(("иней", "ливень")): "Иней и Ливень — оба похожих понятия, но иней — тонкий слой "
            "ледяных кристаллов, который оседает на ветках и траве в "
            "мороз, а ливень — очень сильный и быстрый дождь.",
        frozenset(("микроволновка", "холодильник")): "Микроволновка и Холодильник — оба похожих понятия, но "
            "микроволновка — печь, которая быстро разогревает еду с "
            "помощью волн, а холодильник — бытовой прибор, который "
            "холодит и хранит еду свежей.",
        frozenset(("плита", "кофемашина")): "Плита и Кофемашина — оба похожих понятия, но плита — "
            "кухонная поверхность с конфорками, на которой готовят еду, а "
            "кофемашина — прибор, который сам варит кофе.",
        frozenset(("снег", "ливень")): "Снег и Ливень — оба похожих понятия, но снег — атмосферные "
            "осадки в виде снежинок — замёрзших кристаллов воды; "
            "образуется при конденсации пара при температуре ниже нуля, а "
            "ливень — очень сильный и быстрый дождь.",
        frozenset(("град", "гололёд")): "Град и Гололёд — оба похожих понятия, но град — осадки в "
            "виде кусочков льда, падающих с неба во время грозы, а "
            "гололёд — ледяная корка на земле и дорогах, по которой легко "
            "поскользнуться.",
        frozenset(("ливень", "туман")): "Ливень и Туман — оба похожих понятия, но ливень — очень "
            "сильный и быстрый дождь, а туман — облако мелких капель воды "
            "у земли, из-за которого плохо видно.",
        frozenset(("холодильник", "кофемашина")): "Холодильник и Кофемашина — оба похожих понятия, но "
            "холодильник — бытовой прибор, который холодит и хранит еду "
            "свежей, а кофемашина — прибор, который сам варит кофе.",
        frozenset(("гроза", "гололёд")): "Гроза и Гололёд — оба похожих понятия, но гроза — погодное "
            "явление с громом и молниями, часто с дождём и сильным "
            "ветром, а гололёд — ледяная корка на земле и дорогах, по "
            "которой легко поскользнуться.",
        frozenset(("дождь", "гололёд")): "Дождь и Гололёд — оба похожих понятия, но дождь — "
            "атмосферные осадки в виде капель воды, которые падают из "
            "облаков, когда пар сгущается и становится тяжелее воздуха, а "
            "гололёд — ледяная корка на земле и дорогах, по которой легко "
            "поскользнуться.",
        frozenset(("ливень", "гололёд")): "Ливень и Гололёд — оба похожих понятия, но ливень — очень "
            "сильный и быстрый дождь, а гололёд — ледяная корка на земле "
            "и дорогах, по которой легко поскользнуться.",
        frozenset(("туман", "гололёд")): "Туман и Гололёд — оба похожих понятия, но туман — облако "
            "мелких капель воды у земли, из-за которого плохо видно, а "
            "гололёд — ледяная корка на земле и дорогах, по которой легко "
            "поскользнуться.",
        frozenset(("барабан", "кларнет")): "Барабан и Кларнет — оба похожих понятия, но барабан — "
            "ударный музыкальный инструмент в виде полого корпуса с "
            "натянутой мембраной, по которой бьют палочками, а кларнет — "
            "деревянный духовой музыкальный инструмент с прямым корпусом "
            "и одинарным язычком.",
        frozenset(("гранат", "слива")): "Гранат и Слива — оба похожих понятия, но гранат — плод с "
            "твёрдой кожурой и множеством красных сочных зёрнышек внутри, "
            "а слива — небольшой гладкий плод синего или жёлтого цвета с "
            "косточкой внутри.",
        frozenset(("гранат", "яблоня")): "Гранат и Яблоня — оба похожих понятия, но гранат — плод с "
            "твёрдой кожурой и множеством красных сочных зёрнышек внутри, "
            "а яблоня — фруктовое дерево, на котором растут яблоки.",
        frozenset(("день", "рассвет")): "День и Рассвет — оба похожих понятия, но день — светлая "
            "часть суток от утра до вечера, а рассвет — начало дня, когда "
            "на небе появляется солнце.",
        frozenset(("диван", "пуфик")): "Диван и Пуфик — оба похожих понятия, но диван — мягкая "
            "мебель для сидения и лежания с подлокотниками и спинкой, "
            "часто раскладывающаяся в кровать, а пуфик — мягкое низкое "
            "сиденье без спинки.",
        frozenset(("дизайнер", "инженер")): "Дизайнер и Инженер — оба похожих понятия, но дизайнер — "
            "человек, который придумывает внешний вид предметов, сайтов и "
            "одежды, делая их удобными и красивыми, а инженер — "
            "специалист, который рассчитывает и создаёт технические "
            "устройства, конструкции и системы.",
        frozenset(("закат", "утро")): "Закат и Утро — оба похожих понятия, но закат — момент, когда "
            "солнце опускается к горизонту и красно окрашивает небо, а "
            "утро — начало дня, время после восхода солнца, когда люди "
            "просыпаются и начинают дела.",
        frozenset(("зефир", "конфета")): "Зефир и Конфета — оба похожих понятия, но зефир — нежная "
            "белая сладость из яблочного пюре и сахара, а конфета — "
            "сладость, обычно в обёртке, из шоколада или карамели.",
        frozenset(("индюк", "утка")): "Индюк и Утка — оба похожих понятия, но индюк — крупная "
            "домашняя птица с веерообразным хвостом и бурым оперением, а "
            "утка — водоплавающая птица с перепончатыми лапами и плотным "
            "оперением, которое не пропускает воду.",
        frozenset(("йогурт", "сливки")): "Йогурт и Сливки — оба похожих понятия, но йогурт — густой "
            "кисломолочный напиток с фруктами или ягодами, а сливки — "
            "жирная часть молока, из которой делают масло.",
        frozenset(("кабачок", "помидор")): "Кабачок и Помидор — оба похожих понятия, но кабачок — "
            "продолговатый зелёный овощ с нежной мякотью, близкий "
            "родственник тыквы, а помидор — красный или розовый сочный "
            "овощ с гладкой кожурой и семенами внутри.",
        frozenset(("закат", "день")): "Закат и День — оба похожих понятия, но закат — момент, когда "
            "солнце опускается к горизонту и красно окрашивает небо, а "
            "день — светлая часть суток от утра до вечера.",
        frozenset(("кларнет", "труба")): "Кларнет и Труба — оба похожих понятия, но кларнет — "
            "деревянный духовой музыкальный инструмент с прямым корпусом "
            "и одинарным язычком, а труба — духовой музыкальный "
            "инструмент с раструбом, на котором играют, вдувая воздух в "
            "мундштук.",
        frozenset(("пуфик", "стол")): "Пуфик и Стол — оба похожих понятия, но пуфик — мягкое низкое "
            "сиденье без спинки, а стол — предмет мебели с горизонтальной "
            "поверхностью на ножках, за которым едят, работают или хранят "
            "вещи.",
        frozenset(("пуфик", "стул")): "Пуфик и Стул — оба похожих понятия, но пуфик — мягкое низкое "
            "сиденье без спинки, а стул — предмет мебели для сидения "
            "одного человека с ножками, сиденьем и обычно спинкой.",
        frozenset(("сливки", "кефир")): "Сливки и Кефир — оба похожих понятия, но сливки — жирная "
            "часть молока, из которой делают масло, а кефир — "
            "кисломолочный напиток, полезный для живота.",
        frozenset(("утро", "сумерки")): "Утро и Сумерки — оба похожих понятия, но утро — начало дня, "
            "время после восхода солнца, когда люди просыпаются и "
            "начинают дела, а сумерки — полутьма в начале вечера или "
            "утром, когда уже не светло и ещё не темно.",
        frozenset(("град", "лёд")): "Град и Лёд — оба похожих понятия, но град — осадки в виде "
            "кусочков льда, падающих с неба во время грозы, а лёд — "
            "замёрзшая вода, твёрдая и прозрачная, скользкая на ощупь.",
        frozenset(("гроза", "лёд")): "Гроза и Лёд — оба похожих понятия, но гроза — погодное "
            "явление с громом и молниями, часто с дождём и сильным "
            "ветром, а лёд — замёрзшая вода, твёрдая и прозрачная, "
            "скользкая на ощупь.",
        frozenset(("гусь", "петух")): "Гусь и Петух — оба похожих понятия, но гусь — крупная "
            "домашняя птица с длинной шеей, которая гогочет и щиплется, а "
            "петух — домашняя птица-самец курицы с красным гребнем, "
            "который кукарекает утром.",
        frozenset(("день", "сумерки")): "День и Сумерки — оба похожих понятия, но день — светлая "
            "часть суток от утра до вечера, а сумерки — полутьма в начале "
            "вечера или утром, когда уже не светло и ещё не темно.",
        frozenset(("дождь", "лёд")): "Дождь и Лёд — оба похожих понятия, но дождь — атмосферные "
            "осадки в виде капель воды, которые падают из облаков, когда "
            "пар сгущается и становится тяжелее воздуха, а лёд — "
            "замёрзшая вода, твёрдая и прозрачная, скользкая на ощупь.",
        frozenset(("зеркало", "полка")): "Зеркало и Полка — оба похожих понятия, но зеркало — гладкая "
            "поверхность, которая отражает свет и показывает отражение, а "
            "полка — горизонтальная плита на стене или в шкафу для "
            "хранения предметов и книг.",
        frozenset(("зеркало", "сервант")): "Зеркало и Сервант — оба похожих понятия, но зеркало — "
            "гладкая поверхность, которая отражает свет и показывает "
            "отражение, а сервант — шкаф со стеклянными дверцами для "
            "красивой посуды.",
        frozenset(("зеркало", "стеллаж")): "Зеркало и Стеллаж — оба похожих понятия, но зеркало — "
            "гладкая поверхность, которая отражает свет и показывает "
            "отражение, а стеллаж — открытый шкаф с полками для книг и "
            "вещей.",
        frozenset(("индюк", "гусь")): "Индюк и Гусь — оба похожих понятия, но индюк — крупная "
            "домашняя птица с веерообразным хвостом и бурым оперением, а "
            "гусь — крупная домашняя птица с длинной шеей, которая "
            "гогочет и щиплется.",
        frozenset(("иней", "лёд")): "Иней и Лёд — оба похожих понятия, но иней — тонкий слой "
            "ледяных кристаллов, который оседает на ветках и траве в "
            "мороз, а лёд — замёрзшая вода, твёрдая и прозрачная, "
            "скользкая на ощупь.",
        frozenset(("инженер", "художник")): "Инженер и Художник — оба похожих понятия, но инженер — "
            "специалист, который рассчитывает и создаёт технические "
            "устройства, конструкции и системы, а художник — человек, "
            "который создаёт произведения изобразительного искусства: "
            "картины, рисунки, скульптуры.",
        frozenset(("кабачок", "перец")): "Кабачок и Перец — оба похожих понятия, но кабачок — "
            "продолговатый зелёный овощ с нежной мякотью, близкий "
            "родственник тыквы, а перец — овощ с сочной мякотью внутри "
            "или острая пряность из его стручков.",
        frozenset(("ливень", "лёд")): "Ливень и Лёд — оба похожих понятия, но ливень — очень "
            "сильный и быстрый дождь, а лёд — замёрзшая вода, твёрдая и "
            "прозрачная, скользкая на ощупь.",
        frozenset(("лёд", "туман")): "Лёд и Туман — оба похожих понятия, но лёд — замёрзшая вода, "
            "твёрдая и прозрачная, скользкая на ощупь, а туман — облако "
            "мелких капель воды у земли, из-за которого плохо видно.",
        frozenset(("зеркало", "шкаф")): "Зеркало и Шкаф — оба похожих понятия, но зеркало — гладкая "
            "поверхность, которая отражает свет и показывает отражение, а "
            "шкаф — большой ящик с дверцами и полками, в котором хранят "
            "одежду, посуду или книги.",
        frozenset(("комод", "зеркало")): "Комод и Зеркало — оба похожих понятия, но комод — низкий "
            "шкаф с выдвижными ящиками для хранения вещей, а зеркало — "
            "гладкая поверхность, которая отражает свет и показывает "
            "отражение.",
        frozenset(("перец", "тыква")): "Перец и Тыква — оба похожих понятия, но перец — овощ с "
            "сочной мякотью внутри или острая пряность из его стручков, а "
            "тыква — большой оранжевый овощ с плотной кожурой и семечками "
            "внутри.",
        frozenset(("программист", "художник")): "Программист и Художник — оба похожих понятия, но программист "
            "— специалист, который создаёт компьютерные программы, а "
            "художник — человек, который создаёт произведения "
            "изобразительного искусства: картины, рисунки, скульптуры.",
        frozenset(("день", "месяц")): "День и Месяц — оба похожих понятия, но день — светлая часть "
            "суток от утра до вечера, а месяц — промежуток времени около "
            "тридцати дней, на которые делится год.",
        frozenset(("индюк", "лебедь")): "Индюк и Лебедь — оба похожих понятия, но индюк — крупная "
            "домашняя птица с веерообразным хвостом и бурым оперением, а "
            "лебедь — большая белая водоплавающая птица с длинной шеей.",
        frozenset(("кабачок", "капуста")): "Кабачок и Капуста — оба похожих понятия, но кабачок — "
            "продолговатый зелёный овощ с нежной мякотью, близкий "
            "родственник тыквы, а капуста — овощ с плотными зелёными или "
            "белыми листьями, свёрнутыми в кочан.",
        frozenset(("карась", "сом")): "Карась и Сом — оба похожих понятия, но карась — "
            "неприхотливая пресноводная рыба с округлым телом, а сом — "
            "крупная пресноводная рыба с усами и без чешуи, живущая на "
            "дне.",
        frozenset(("карась", "судак")): "Карась и Судак — оба похожих понятия, но карась — "
            "неприхотливая пресноводная рыба с округлым телом, а судак — "
            "хищная речная рыба с острыми зубами и удлинённым телом.",
        frozenset(("карась", "щука")): "Карась и Щука — оба похожих понятия, но карась — "
            "неприхотливая пресноводная рыба с округлым телом, а щука — "
            "хищная пресноводная рыба с вытянутой мордой и острыми "
            "зубами.",
        frozenset(("карп", "лещ")): "Карп и Лещ — оба похожих понятия, но карп — крупная "
            "пресноводная рыба с толстым телом и крупной чешуёй, а лещ — "
            "пресноводная рыба с плоским высоким телом.",
        frozenset(("картофель", "капуста")): "Картофель и Капуста — оба похожих понятия, но картофель — "
            "крахмалистый клубень, растущий в земле, из которого варят и "
            "жарят блюда, а капуста — овощ с плотными зелёными или белыми "
            "листьями, свёрнутыми в кочан.",
        frozenset(("компот", "лимонад")): "Компот и Лимонад — оба похожих понятия, но компот — сладкий "
            "напиток из ягод или фруктов, сваренных с сахаром, а лимонад "
            "— сладкий газированный напиток на основе лимона или фруктов.",
        frozenset(("куб", "круг")): "Куб и Круг — оба похожих понятия, но куб — объёмная фигура с "
            "шестью одинаковыми квадратными гранями, как у игрального "
            "кубика, а круг — плоская фигура, у которой все точки "
            "одинаково удалены от центра; ограничена окружностью.",
        frozenset(("кузнечик", "паук")): "Кузнечик и Паук — оба похожих понятия, но кузнечик — зелёное "
            "прыгающее насекомое, которое стрекочет при помощи ног, а "
            "паук — членистоногое с восемью ногами и двумя отделами тела, "
            "которое плетёт паутину из паутинных желёз.",
        frozenset(("курица", "лебедь")): "Курица и Лебедь — оба похожих понятия, но курица — домашняя "
            "птица, которую разводят ради яиц и мяса; клюёт зёрна и "
            "насекомых, а лебедь — большая белая водоплавающая птица с "
            "длинной шеей.",
        frozenset(("медсестра", "терапевт")): "Медсестра и Терапевт — оба похожих понятия, но медсестра — "
            "медицинский работник, который помогает врачу и ухаживает за "
            "больными, а терапевт — врач, который лечит внутренние "
            "болезни и направляет к специалистам.",
        frozenset(("петух", "лебедь")): "Петух и Лебедь — оба похожих понятия, но петух — домашняя "
            "птица-самец курицы с красным гребнем, который кукарекает "
            "утром, а лебедь — большая белая водоплавающая птица с "
            "длинной шеей.",
        frozenset(("капуста", "свёкла")): "Капуста и Свёкла — оба похожих понятия, но капуста — овощ с "
            "плотными зелёными или белыми листьями, свёрнутыми в кочан, а "
            "свёкла — красный сладковатый корнеплод, растущий в земле.",
        frozenset(("лещ", "окунь")): "Лещ и Окунь — оба похожих понятия, но лещ — пресноводная "
            "рыба с плоским высоким телом, а окунь — пресноводная рыба с "
            "колючим плавником и полосами на боку.",
        frozenset(("окунь", "сом")): "Окунь и Сом — оба похожих понятия, но окунь — пресноводная "
            "рыба с колючим плавником и полосами на боку, а сом — крупная "
            "пресноводная рыба с усами и без чешуи, живущая на дне.",
        frozenset(("педиатр", "медсестра")): "Педиатр и Медсестра — оба похожих понятия, но педиатр — "
            "врач, который лечит детей, а медсестра — медицинский "
            "работник, который помогает врачу и ухаживает за больными.",
        frozenset(("перец", "капуста")): "Перец и Капуста — оба похожих понятия, но перец — овощ с "
            "сочной мякотью внутри или острая пряность из его стручков, а "
            "капуста — овощ с плотными зелёными или белыми листьями, "
            "свёрнутыми в кочан.",
        frozenset(("редис", "картофель")): "Редис и Картофель — оба похожих понятия, но редис — "
            "небольшой островатый корнеплод красного или белого цвета, а "
            "картофель — крахмалистый клубень, растущий в земле, из "
            "которого варят и жарят блюда.",
        frozenset(("судак", "карп")): "Судак и Карп — оба похожих понятия, но судак — хищная речная "
            "рыба с острыми зубами и удлинённым телом, а карп — крупная "
            "пресноводная рыба с толстым телом и крупной чешуёй.",
        frozenset(("тыква", "капуста")): "Тыква и Капуста — оба похожих понятия, но тыква — большой "
            "оранжевый овощ с плотной кожурой и семечками внутри, а "
            "капуста — овощ с плотными зелёными или белыми листьями, "
            "свёрнутыми в кочан.",
        frozenset(("щука", "лещ")): "Щука и Лещ — оба похожих понятия, но щука — хищная "
            "пресноводная рыба с вытянутой мордой и острыми зубами, а лещ "
            "— пресноводная рыба с плоским высоким телом.",
        frozenset(("вода", "компот")): "Вода и Компот — оба похожих понятия, но вода — прозрачная "
            "жидкость без вкуса и запаха, основа жизни: покрывает большую "
            "часть Земли и входит в состав всех живых организмов, а "
            "компот — сладкий напиток из ягод или фруктов, сваренных с "
            "сахаром.",
        frozenset(("закат", "ночь")): "Закат и Ночь — оба похожих понятия, но закат — момент, когда "
            "солнце опускается к горизонту и красно окрашивает небо, а "
            "ночь — тёмное время суток, когда на небе видны луна и "
            "звёзды.",
        frozenset(("зеркало", "тумбочка")): "Зеркало и Тумбочка — оба похожих понятия, но зеркало — "
            "гладкая поверхность, которая отражает свет и показывает "
            "отражение, а тумбочка — небольшой низкий шкафчик возле "
            "кровати.",
        frozenset(("кабачок", "картофель")): "Кабачок и Картофель — оба похожих понятия, но кабачок — "
            "продолговатый зелёный овощ с нежной мякотью, близкий "
            "родственник тыквы, а картофель — крахмалистый клубень, "
            "растущий в земле, из которого варят и жарят блюда.",
        frozenset(("корабль", "яхта")): "Корабль и Яхта — оба похожих понятия, но корабль — крупное "
            "судно для перевозки людей и грузов по воде, а яхта — "
            "красивое парусное или моторное судно для отдыха.",
        frozenset(("линейка", "ручка")): "Линейка и Ручка — оба похожих понятия, но линейка — прямая "
            "планка с делениями для измерения длины и черчения прямых "
            "линий, а ручка — предмет для письма с чернилами, которые "
            "оставляют след на бумаге.",
        frozenset(("медь", "титан")): "Медь и Титан — оба похожих понятия, но медь — красноватый "
            "металл, хорошо проводящий ток, а титан — очень прочный "
            "лёгкий металл.",
        frozenset(("молоко", "творог")): "Молоко и Творог — оба похожих понятия, но молоко — белая "
            "питательная жидкость, которую дают коровы и другие животные; "
            "содержит белки, жиры и кальций, а творог — кисломолочный "
            "продукт из сквашенного молока, белый и рассыпчатый, богат "
            "белком и кальцием.",
        frozenset(("молоток", "нож")): "Молоток и Нож — оба похожих понятия, но молоток — инструмент "
            "с тяжёлой головкой на ручке для забивания гвоздей и ударов, "
            "а нож — инструмент с острым лезвием для резания.",
        frozenset(("морковь", "кабачок")): "Морковь и Кабачок — оба похожих понятия, но морковь — "
            "оранжевый сладковатый корнеплод, растущий в земле, а кабачок "
            "— продолговатый зелёный овощ с нежной мякотью, близкий "
            "родственник тыквы.",
        frozenset(("судак", "сом")): "Судак и Сом — оба похожих понятия, но судак — хищная речная "
            "рыба с острыми зубами и удлинённым телом, а сом — крупная "
            "пресноводная рыба с усами и без чешуи, живущая на дне.",
        frozenset(("щука", "судак")): "Щука и Судак — оба похожих понятия, но щука — хищная "
            "пресноводная рыба с вытянутой мордой и острыми зубами, а "
            "судак — хищная речная рыба с острыми зубами и удлинённым "
            "телом.",
        frozenset(("кабачок", "редис")): "Кабачок и Редис — оба похожих понятия, но кабачок — "
            "продолговатый зелёный овощ с нежной мякотью, близкий "
            "родственник тыквы, а редис — небольшой островатый корнеплод "
            "красного или белого цвета.",
        frozenset(("кабачок", "свёкла")): "Кабачок и Свёкла — оба похожих понятия, но кабачок — "
            "продолговатый зелёный овощ с нежной мякотью, близкий "
            "родственник тыквы, а свёкла — красный сладковатый корнеплод, "
            "растущий в земле.",
        frozenset(("нож", "отвёртка")): "Нож и Отвёртка — оба похожих понятия, но нож — инструмент с "
            "острым лезвием для резания, а отвёртка — инструмент с тонким "
            "стержнем для закручивания и выкручивания винтов.",
        frozenset(("ночь", "утро")): "Ночь и Утро — оба похожих понятия, но ночь — тёмное время "
            "суток, когда на небе видны луна и звёзды, а утро — начало "
            "дня, время после восхода солнца, когда люди просыпаются и "
            "начинают дела.",
        frozenset(("огурец", "редис")): "Огурец и Редис — оба похожих понятия, но огурец — зелёный "
            "продолговатый овощ с сочной хрустящей мякотью, а редис — "
            "небольшой островатый корнеплод красного или белого цвета.",
        frozenset(("перец", "картофель")): "Перец и Картофель — оба похожих понятия, но перец — овощ с "
            "сочной мякотью внутри или острая пряность из его стручков, а "
            "картофель — крахмалистый клубень, растущий в земле, из "
            "которого варят и жарят блюда.",
        frozenset(("перец", "морковь")): "Перец и Морковь — оба похожих понятия, но перец — овощ с "
            "сочной мякотью внутри или острая пряность из его стручков, а "
            "морковь — оранжевый сладковатый корнеплод, растущий в земле.",
        frozenset(("помидор", "картофель")): "Помидор и Картофель — оба похожих понятия, но помидор — "
            "красный или розовый сочный овощ с гладкой кожурой и семенами "
            "внутри, а картофель — крахмалистый клубень, растущий в "
            "земле, из которого варят и жарят блюда.",
        frozenset(("помидор", "морковь")): "Помидор и Морковь — оба похожих понятия, но помидор — "
            "красный или розовый сочный овощ с гладкой кожурой и семенами "
            "внутри, а морковь — оранжевый сладковатый корнеплод, "
            "растущий в земле.",
        frozenset(("рассвет", "ночь")): "Рассвет и Ночь — оба похожих понятия, но рассвет — начало "
            "дня, когда на небе появляется солнце, а ночь — тёмное время "
            "суток, когда на небе видны луна и звёзды.",
        frozenset(("свёкла", "огурец")): "Свёкла и Огурец — оба похожих понятия, но свёкла — красный "
            "сладковатый корнеплод, растущий в земле, а огурец — зелёный "
            "продолговатый овощ с сочной хрустящей мякотью.",
        frozenset(("сумерки", "ночь")): "Сумерки и Ночь — оба похожих понятия, но сумерки — полутьма "
            "в начале вечера или утром, когда уже не светло и ещё не "
            "темно, а ночь — тёмное время суток, когда на небе видны луна "
            "и звёзды.",
        frozenset(("титан", "сталь")): "Титан и Сталь — оба похожих понятия, но титан — очень "
            "прочный лёгкий металл, а сталь — прочный металл из железа с "
            "углеродом.",
        frozenset(("трюмо", "тумбочка")): "Трюмо и Тумбочка — оба похожих понятия, но трюмо — высокое "
            "зеркало, которое может стоять на полу в оправе, а тумбочка — "
            "небольшой низкий шкафчик возле кровати.",
        frozenset(("тумбочка", "полка")): "Тумбочка и Полка — оба похожих понятия, но тумбочка — "
            "небольшой низкий шкафчик возле кровати, а полка — "
            "горизонтальная плита на стене или в шкафу для хранения "
            "предметов и книг.",
        frozenset(("тумбочка", "сервант")): "Тумбочка и Сервант — оба похожих понятия, но тумбочка — "
            "небольшой низкий шкафчик возле кровати, а сервант — шкаф со "
            "стеклянными дверцами для красивой посуды.",
        frozenset(("тумбочка", "стеллаж")): "Тумбочка и Стеллаж — оба похожих понятия, но тумбочка — "
            "небольшой низкий шкафчик возле кровати, а стеллаж — открытый "
            "шкаф с полками для книг и вещей.",
        frozenset(("тумбочка", "шкаф")): "Тумбочка и Шкаф — оба похожих понятия, но тумбочка — "
            "небольшой низкий шкафчик возле кровати, а шкаф — большой "
            "ящик с дверцами и полками, в котором хранят одежду, посуду "
            "или книги.",
        frozenset(("картофель", "тыква")): "Картофель и Тыква — оба похожих понятия, но картофель — "
            "крахмалистый клубень, растущий в земле, из которого варят и "
            "жарят блюда, а тыква — большой оранжевый овощ с плотной "
            "кожурой и семечками внутри.",
        frozenset(("морковь", "тыква")): "Морковь и Тыква — оба похожих понятия, но морковь — "
            "оранжевый сладковатый корнеплод, растущий в земле, а тыква — "
            "большой оранжевый овощ с плотной кожурой и семечками внутри.",
        frozenset(("помидор", "редис")): "Помидор и Редис — оба похожих понятия, но помидор — красный "
            "или розовый сочный овощ с гладкой кожурой и семенами внутри, "
            "а редис — небольшой островатый корнеплод красного или белого "
            "цвета.",
        frozenset(("помидор", "свёкла")): "Помидор и Свёкла — оба похожих понятия, но помидор — красный "
            "или розовый сочный овощ с гладкой кожурой и семенами внутри, "
            "а свёкла — красный сладковатый корнеплод, растущий в земле.",
        frozenset(("редис", "перец")): "Редис и Перец — оба похожих понятия, но редис — небольшой "
            "островатый корнеплод красного или белого цвета, а перец — "
            "овощ с сочной мякотью внутри или острая пряность из его "
            "стручков.",
        frozenset(("свёкла", "перец")): "Свёкла и Перец — оба похожих понятия, но свёкла — красный "
            "сладковатый корнеплод, растущий в земле, а перец — овощ с "
            "сочной мякотью внутри или острая пряность из его стручков.",
        frozenset(("нож", "дрель")): "Нож и Дрель — оба похожих понятия, но нож — инструмент с "
            "острым лезвием для резания, а дрель — инструмент с "
            "вращающимся сверлом для сверления отверстий.",
        frozenset(("редис", "тыква")): "Редис и Тыква — оба похожих понятия, но редис — небольшой "
            "островатый корнеплод красного или белого цвета, а тыква — "
            "большой оранжевый овощ с плотной кожурой и семечками внутри.",
        frozenset(("свёкла", "тыква")): "Свёкла и Тыква — оба похожих понятия, но свёкла — красный "
            "сладковатый корнеплод, растущий в земле, а тыква — большой "
            "оранжевый овощ с плотной кожурой и семечками внутри.",
        frozenset(("вода", "морс")): "Вода и Морс — оба похожих понятия, но вода — прозрачная "
            "жидкость без вкуса и запаха, основа жизни: покрывает большую "
            "часть Земли и входит в состав всех живых организмов, а морс "
            "— напиток из свежих ягод, растёртых с водой и сахаром.",
        frozenset(("йогурт", "творог")): "Йогурт и Творог — оба похожих понятия, но йогурт — густой "
            "кисломолочный напиток с фруктами или ягодами, а творог — "
            "кисломолочный продукт из сквашенного молока, белый и "
            "рассыпчатый, богат белком и кальцием.",
        frozenset(("камбала", "скумбр")): "Камбала и Скумбрия — оба похожих понятия, но камбала — "
            "плоская морская рыба, оба глаза которой на одной стороне, а "
            "скумбрия — морская рыба с полосатым боком и вкусным мясом.",
        frozenset(("карандаш", "циркуль")): "Карандаш и Циркуль — оба похожих понятия, но карандаш — "
            "письменная принадлежность в виде тонкого стержня с графитом "
            "внутри, которым рисуют и пишут, а циркуль — инструмент с "
            "двумя ножками для черчения окружностей.",
        frozenset(("костюм", "юбка")): "Костюм и Юбка — оба похожих понятия, но костюм — комплект "
            "одежды из пиджака и брюк для официальных случаев, а юбка — "
            "одежда, закрывающая нижнюю часть тела от пояса, без штанин.",
        frozenset(("ластик", "ручка")): "Ластик и Ручка — оба похожих понятия, но ластик — мягкий "
            "предмет, которым стирают карандашные надписи, а ручка — "
            "предмет для письма с чернилами, которые оставляют след на "
            "бумаге.",
        frozenset(("лимонад", "чай")): "Лимонад и Чай — оба похожих понятия, но лимонад — сладкий "
            "газированный напиток на основе лимона или фруктов, а чай — "
            "напиток, настоянный на листьях чайного куста в горячей воде.",
        frozenset(("окулист", "хирург")): "Окулист и Хирург — оба похожих понятия, но окулист — врач, "
            "который проверяет зрение и лечит глаза, а хирург — врач, "
            "который делает операции.",
        frozenset(("печенье", "мармелад")): "Печенье и Мармелад — оба похожих понятия, но печенье — сухое "
            "сладкое мучное изделие, а мармелад — упругая сладость из "
            "фруктового сока и сахара.",
        frozenset(("рубашка", "юбка")): "Рубашка и Юбка — оба похожих понятия, но рубашка — одежда с "
            "длинными или короткими рукавами и воротником, которую "
            "надевают на верхнюю часть тела, а юбка — одежда, закрывающая "
            "нижнюю часть тела от пояса, без штанин.",
        frozenset(("вода", "чай")): "Вода и Чай — оба похожих понятия, но вода — прозрачная "
            "жидкость без вкуса и запаха, основа жизни: покрывает большую "
            "часть Земли и входит в состав всех живых организмов, а чай — "
            "напиток, настоянный на листьях чайного куста в горячей воде.",
        frozenset(("кефир", "творог")): "Кефир и Творог — оба похожих понятия, но кефир — "
            "кисломолочный напиток, полезный для живота, а творог — "
            "кисломолочный продукт из сквашенного молока, белый и "
            "рассыпчатый, богат белком и кальцием.",
        frozenset(("морс", "сок")): "Морс и Сок — оба похожих понятия, но морс — напиток из "
            "свежих ягод, растёртых с водой и сахаром, а сок — напиток, "
            "получаемый из фруктов, овощей или ягод отжимом; содержит "
            "витамины.",
        frozenset(("сливки", "творог")): "Сливки и Творог — оба похожих понятия, но сливки — жирная "
            "часть молока, из которой делают масло, а творог — "
            "кисломолочный продукт из сквашенного молока, белый и "
            "рассыпчатый, богат белком и кальцием.",
        frozenset(("циркуль", "ластик")): "Циркуль и Ластик — оба похожих понятия, но циркуль — "
            "инструмент с двумя ножками для черчения окружностей, а "
            "ластик — мягкий предмет, которым стирают карандашные "
            "надписи.",
        frozenset(("йогурт", "сыр")): "Йогурт и Сыр — оба похожих понятия, но йогурт — густой "
            "кисломолочный напиток с фруктами или ягодами, а сыр — "
            "продукт из молока, который делают, сворачивая его и "
            "выдерживая; бывает твёрдым и мягким.",
        frozenset(("квадрат", "шар")): "Квадрат и Шар — оба похожих понятия, но квадрат — "
            "прямоугольник, у которого все стороны равны, а все углы "
            "прямые, а шар — объёмная фигура, похожая на круглый мяч, "
            "круглая со всех сторон.",
        frozenset(("месяц", "часы")): "Месяц и Часы — оба похожих понятия, но месяц — промежуток "
            "времени около тридцати дней, на которые делится год, а часы "
            "— прибор, показывающий время с помощью стрелок или цифр.",
        frozenset(("морс", "чай")): "Морс и Чай — оба похожих понятия, но морс — напиток из "
            "свежих ягод, растёртых с водой и сахаром, а чай — напиток, "
            "настоянный на листьях чайного куста в горячей воде.",
        frozenset(("неделя", "часы")): "Неделя и Часы — оба похожих понятия, но неделя — период из "
            "семи дней: от понедельника до воскресенья, а часы — прибор, "
            "показывающий время с помощью стрелок или цифр.",
        frozenset(("окулист", "врач")): "Окулист и Врач — оба похожих понятия, но окулист — врач, "
            "который проверяет зрение и лечит глаза, а врач — специалист, "
            "который ставит диагноз и лечит болезни, опираясь на осмотр, "
            "анализы и медицинские знания.",
        frozenset(("окулист", "медсестра")): "Окулист и Медсестра — оба похожих понятия, но окулист — "
            "врач, который проверяет зрение и лечит глаза, а медсестра — "
            "медицинский работник, который помогает врачу и ухаживает за "
            "больными.",
        frozenset(("окулист", "педиатр")): "Окулист и Педиатр — оба похожих понятия, но окулист — врач, "
            "который проверяет зрение и лечит глаза, а педиатр — врач, "
            "который лечит детей.",
        frozenset(("самокат", "самосвал")): "Самокат и Самосвал — оба похожих понятия, но самокат — "
            "детский транспорт с рулём и доской на колёсах, который "
            "разгоняют ногой, а самосвал — грузовик с кузовом, который "
            "поднимается и высыпает груз.",
        frozenset(("синица", "скворец")): "Синица и Скворец — оба похожих понятия, но синица — "
            "небольшая птица с жёлтой грудкой и синей шапочкой, а скворец "
            "— птица с чёрным переливающимся оперением, которая живёт в "
            "скворечнике.",
        frozenset(("скрипка", "фортепиано")): "Скрипка и Фортепиано — оба похожих понятия, но скрипка — "
            "струнный смычковый музыкальный инструмент, на котором "
            "играют, ведя смычком по струнам, а фортепиано — клавишный "
            "музыкальный инструмент с молоточками по струнам, на котором "
            "играют в концертах.",
        frozenset(("сметана", "сыр")): "Сметана и Сыр — оба похожих понятия, но сметана — густой "
            "кисломолочный продукт, а сыр — продукт из молока, который "
            "делают, сворачивая его и выдерживая; бывает твёрдым и "
            "мягким.",
        frozenset(("солов", "снегирь")): "Соловей и Снегирь — оба похожих понятия, но соловей — "
            "маленькая птица, которая красиво поёт по ночам и вечерам, а "
            "снегирь — птица с красной грудкой, которая прилетает зимой.",
        frozenset(("стоматолог", "терапевт")): "Стоматолог и Терапевт — оба похожих понятия, но стоматолог — "
            "врач, который лечит зубы и полость рта, а терапевт — врач, "
            "который лечит внутренние болезни и направляет к "
            "специалистам.",
        frozenset(("торшер", "свеча")): "Торшер и Свеча — оба похожих понятия, но торшер — напольная "
            "лампа на высокой подставке, а свеча — палочка из воска с "
            "фитилём, которая горит и даёт свет.",
        frozenset(("сыр", "кефир")): "Сыр и Кефир — оба похожих понятия, но сыр — продукт из "
            "молока, который делают, сворачивая его и выдерживая; бывает "
            "твёрдым и мягким, а кефир — кисломолочный напиток, полезный "
            "для живота.",
        frozenset(("сыр", "сливки")): "Сыр и Сливки — оба похожих понятия, но сыр — продукт из "
            "молока, который делают, сворачивая его и выдерживая; бывает "
            "твёрдым и мягким, а сливки — жирная часть молока, из которой "
            "делают масло.",
        frozenset(("скворец", "снегирь")): "Скворец и Снегирь — оба похожих понятия, но скворец — птица "
            "с чёрным переливающимся оперением, которая живёт в "
            "скворечнике, а снегирь — птица с красной грудкой, которая "
            "прилетает зимой.",
        frozenset(("стоматолог", "врач")): "Стоматолог и Врач — оба похожих понятия, но стоматолог — "
            "врач, который лечит зубы и полость рта, а врач — специалист, "
            "который ставит диагноз и лечит болезни, опираясь на осмотр, "
            "анализы и медицинские знания.",
        frozenset(("стоматолог", "медсестра")): "Стоматолог и Медсестра — оба похожих понятия, но стоматолог "
            "— врач, который лечит зубы и полость рта, а медсестра — "
            "медицинский работник, который помогает врачу и ухаживает за "
            "больными.",
        frozenset(("стоматолог", "педиатр")): "Стоматолог и Педиатр — оба похожих понятия, но стоматолог — "
            "врач, который лечит зубы и полость рта, а педиатр — врач, "
            "который лечит детей.",
        frozenset(("троллейбус", "такси")): "Троллейбус и Такси — оба похожих понятия, но троллейбус — "
            "городской электрический автобус с проводами сверху, а такси "
            "— машина с водителем, которую вызывают, чтобы доехать "
            "куда-то за плату.",
        frozenset(("ястреб", "сова")): "Ястреб и Сова — оба похожих понятия, но ястреб — хищная "
            "птица с крючковатым клювом, которая ловит мелких животных, а "
            "сова — ночная хищная птица с большими глазами, которая "
            "охотится на мышей.",
        frozenset(("автомобиль", "легковушка")): "Автомобиль и Легковушка — оба похожих понятия, но автомобиль "
            "— самоходная машина на колёсах с двигателем для перевозки "
            "людей и грузов, а легковушка — легковой автомобиль для "
            "перевозки людей.",
        frozenset(("адвокат", "бухгалтер")): "Адвокат и Бухгалтер — оба похожих понятия, но адвокат — "
            "юрист, который защищает интересы человека в суде и помогает "
            "по закону, а бухгалтер — специалист, который ведёт учёт "
            "денег, доходов и расходов фирмы и оформляет документы.",
        frozenset(("аист", "гусь")): "Аист и Гусь — оба похожих понятия, но аист — крупная белая "
            "птица с длинными ногами и красным клювом, а гусь — крупная "
            "домашняя птица с длинной шеей, которая гогочет и щиплется.",
        frozenset(("аист", "индюк")): "Аист и Индюк — оба похожих понятия, но аист — крупная белая "
            "птица с длинными ногами и красным клювом, а индюк — крупная "
            "домашняя птица с веерообразным хвостом и бурым оперением.",
        frozenset(("аист", "курица")): "Аист и Курица — оба похожих понятия, но аист — крупная белая "
            "птица с длинными ногами и красным клювом, а курица — "
            "домашняя птица, которую разводят ради яиц и мяса; клюёт "
            "зёрна и насекомых.",
        frozenset(("аист", "петух")): "Аист и Петух — оба похожих понятия, но аист — крупная белая "
            "птица с длинными ногами и красным клювом, а петух — домашняя "
            "птица-самец курицы с красным гребнем, который кукарекает "
            "утром.",
        frozenset(("аист", "утка")): "Аист и Утка — оба похожих понятия, но аист — крупная белая "
            "птица с длинными ногами и красным клювом, а утка — "
            "водоплавающая птица с перепончатыми лапами и плотным "
            "оперением, которое не пропускает воду.",
        frozenset(("велосипед", "легковушка")): "Велосипед и Легковушка — оба похожих понятия, но велосипед — "
            "двухколёсное транспортное средство, которое человек приводит "
            "в движение, нажимая на педали, а легковушка — легковой "
            "автомобиль для перевозки людей.",
        frozenset(("легковушка", "самосвал")): "Легковушка и Самосвал — оба похожих понятия, но легковушка — "
            "легковой автомобиль для перевозки людей, а самосвал — "
            "грузовик с кузовом, который поднимается и высыпает груз.",
        frozenset(("мотоцикл", "легковушка")): "Мотоцикл и Легковушка — оба похожих понятия, но мотоцикл — "
            "двухколёсный транспорт с двигателем, а легковушка — легковой "
            "автомобиль для перевозки людей.",
        frozenset(("адвокат", "кассир")): "Адвокат и Кассир — оба похожих понятия, но адвокат — юрист, "
            "который защищает интересы человека в суде и помогает по "
            "закону, а кассир — работник магазина или кассы, который "
            "принимает деньги за товар и выдаёт чек.",
        frozenset(("аист", "селезень")): "Аист и Селезень — оба похожих понятия, но аист — крупная "
            "белая птица с длинными ногами и красным клювом, а селезень — "
            "самец утки с ярким оперением.",
        frozenset(("аквариум", "стадион")): "Аквариум и Стадион — оба похожих понятия, но аквариум — "
            "стеклянная ёмкость с водой, в которой держат рыбок и водные "
            "растения, а стадион — место со спортивным полем и трибунами "
            "для соревнований.",
        frozenset(("аккордеон", "пианино")): "Аккордеон и Пианино — оба похожих понятия, но аккордеон — "
            "музыкальный инструмент с клавишами, кнопками и мехом, "
            "который раздувают руками, а пианино — клавишный музыкальный "
            "инструмент с внутриструнными молоточками; его ближайший "
            "родственник — рояль.",
        frozenset(("аккордеон", "скрипка")): "Аккордеон и Скрипка — оба похожих понятия, но аккордеон — "
            "музыкальный инструмент с клавишами, кнопками и мехом, "
            "который раздувают руками, а скрипка — струнный смычковый "
            "музыкальный инструмент, на котором играют, ведя смычком по "
            "струнам.",
        frozenset(("аккордеон", "фортепиано")): "Аккордеон и Фортепиано — оба похожих понятия, но аккордеон — "
            "музыкальный инструмент с клавишами, кнопками и мехом, "
            "который раздувают руками, а фортепиано — клавишный "
            "музыкальный инструмент с молоточками по струнам, на котором "
            "играют в концертах.",
        frozenset(("альбом", "кисть")): "Альбом и Кисть — оба похожих понятия, но альбом — сборник "
            "листов бумаги для рисования или хранения фото, а кисть — "
            "инструмент с щетинками на ручке для рисования и нанесения "
            "краски.",
        frozenset(("альбом", "книга")): "Альбом и Книга — оба похожих понятия, но альбом — сборник "
            "листов бумаги для рисования или хранения фото, а книга — "
            "источник знаний и опыта: упорядоченное собрание текста на "
            "страницах, которое сохраняет идеи и передаёт их читателю.",
        frozenset(("ананас", "апельсин")): "Ананас и Апельсин — оба похожих понятия, но ананас — крупный "
            "тропический фрукт с колючей шершавой кожурой и сладкой "
            "жёлтой мякотью, а апельсин — круглый оранжевый сочный фрукт "
            "с кисло-сладкой мякотью и толстой кожурой.",
        frozenset(("апельсин", "манго")): "Апельсин и Манго — оба похожих понятия, но апельсин — "
            "круглый оранжевый сочный фрукт с кисло-сладкой мякотью и "
            "толстой кожурой, а манго — тропический плод с оранжевой "
            "сладкой мякотью и косточкой внутри.",
        frozenset(("аптека", "киоск")): "Аптека и Киоск — оба похожих понятия, но аптека — магазин, "
            "где продают лекарства, а киоск — маленький магазинчик или "
            "будка для продажи газет и мелочей.",
        frozenset(("аптека", "рынок")): "Аптека и Рынок — оба похожих понятия, но аптека — магазин, "
            "где продают лекарства, а рынок — место, где продавец и "
            "покупатель торгуют, обычно под открытым небом.",
        frozenset(("легковушка", "поезд")): "Легковушка и Поезд — оба похожих понятия, но легковушка — "
            "легковой автомобиль для перевозки людей, а поезд — состав из "
            "локомотива и вагонов, который движется по рельсам.",
        frozenset(("машина", "легковушка")): "Машина и Легковушка — оба похожих понятия, но машина — "
            "транспортное средство с двигателем и четырьмя колёсами, "
            "которое перевозит людей и грузы по дороге, а легковушка — "
            "легковой автомобиль для перевозки людей.",
        frozenset(("трактор", "легковушка")): "Трактор и Легковушка — оба похожих понятия, но трактор — "
            "мощная машина на колёсах или гусеницах, которая таскает "
            "прицепы и работает в поле, а легковушка — легковой "
            "автомобиль для перевозки людей.",
        frozenset(("апельсин", "киви")): "Апельсин и Киви — оба похожих понятия, но апельсин — круглый "
            "оранжевый сочный фрукт с кисло-сладкой мякотью и толстой "
            "кожурой, а киви — зелёный фрукт с пушистой коричневой "
            "кожурой и нежной кисло-сладкой мякотью.",
        frozenset(("аккордеон", "гитара")): "Аккордеон и Гитара — оба похожих понятия, но аккордеон — "
            "музыкальный инструмент с клавишами, кнопками и мехом, "
            "который раздувают руками, а гитара — струнный инструмент с "
            "корпусом-резонатором и грифом с ладами.",
        frozenset(("блокнот", "книга")): "Блокнот и Книга — оба похожих понятия, но блокнот — "
            "небольшая тетрадь для записей заметок и списков дел, а книга "
            "— источник знаний и опыта: упорядоченное собрание текста на "
            "страницах, которое сохраняет идеи и передаёт их читателю.",
        frozenset(("курица", "селезень")): "Курица и Селезень — оба похожих понятия, но курица — "
            "домашняя птица, которую разводят ради яиц и мяса; клюёт "
            "зёрна и насекомых, а селезень — самец утки с ярким "
            "оперением.",
        frozenset(("почта", "киоск")): "Почта и Киоск — оба похожих понятия, но почта — учреждение, "
            "которое отправляет письма, посылки и газеты, а киоск — "
            "маленький магазинчик или будка для продажи газет и мелочей.",
        frozenset(("рынок", "киоск")): "Рынок и Киоск — оба похожих понятия, но рынок — место, где "
            "продавец и покупатель торгуют, обычно под открытым небом, а "
            "киоск — маленький магазинчик или будка для продажи газет и "
            "мелочей.",
        frozenset(("рынок", "почта")): "Рынок и Почта — оба похожих понятия, но рынок — место, где "
            "продавец и покупатель торгуют, обычно под открытым небом, а "
            "почта — учреждение, которое отправляет письма, посылки и "
            "газеты.",
        frozenset(("селезень", "индюк")): "Селезень и Индюк — оба похожих понятия, но селезень — самец "
            "утки с ярким оперением, а индюк — крупная домашняя птица с "
            "веерообразным хвостом и бурым оперением.",
        frozenset(("селезень", "лебедь")): "Селезень и Лебедь — оба похожих понятия, но селезень — самец "
            "утки с ярким оперением, а лебедь — большая белая "
            "водоплавающая птица с длинной шеей.",
        frozenset(("селезень", "петух")): "Селезень и Петух — оба похожих понятия, но селезень — самец "
            "утки с ярким оперением, а петух — домашняя птица-самец "
            "курицы с красным гребнем, который кукарекает утром.",
        frozenset(("скрипка", "балалайка")): "Скрипка и Балалайка — оба похожих понятия, но скрипка — "
            "струнный смычковый музыкальный инструмент, на котором "
            "играют, ведя смычком по струнам, а балалайка — русский "
            "народный струнный инструмент с треугольным корпусом и тремя "
            "струнами.",
        frozenset(("супермаркет", "аптека")): "Супермаркет и Аптека — оба похожих понятия, но супермаркет — "
            "большой магазин, где продают продукты и товары, и покупатель "
            "сам выбирает их с полок, а аптека — магазин, где продают "
            "лекарства.",
        frozenset(("утка", "селезень")): "Утка и Селезень — оба похожих понятия, но утка — "
            "водоплавающая птица с перепончатыми лапами и плотным "
            "оперением, которое не пропускает воду, а селезень — самец "
            "утки с ярким оперением.",
        frozenset(("юрист", "кассир")): "Юрист и Кассир — оба похожих понятия, но юрист — специалист "
            "по праву: толкует законы, готовит документы и защищает "
            "интересы в суде, а кассир — работник магазина или кассы, "
            "который принимает деньги за товар и выдаёт чек.",
        frozenset(("яблоко", "ананас")): "Яблоко и Ананас — оба похожих понятия, но яблоко — круглый "
            "сочный плод с кожурой разных цветов, растущий на яблоне, а "
            "ананас — крупный тропический фрукт с колючей шершавой "
            "кожурой и сладкой жёлтой мякотью.",
        frozenset(("супермаркет", "киоск")): "Супермаркет и Киоск — оба похожих понятия, но супермаркет — "
            "большой магазин, где продают продукты и товары, и покупатель "
            "сам выбирает их с полок, а киоск — маленький магазинчик или "
            "будка для продажи газет и мелочей.",
        frozenset(("супермаркет", "почта")): "Супермаркет и Почта — оба похожих понятия, но супермаркет — "
            "большой магазин, где продают продукты и товары, и покупатель "
            "сам выбирает их с полок, а почта — учреждение, которое "
            "отправляет письма, посылки и газеты.",
        frozenset(("аккордеон", "виолончель")): "Аккордеон и Виолончель — оба похожих понятия, но аккордеон — "
            "музыкальный инструмент с клавишами, кнопками и мехом, "
            "который раздувают руками, а виолончель — струнный смычковый "
            "музыкальный инструмент, на котором играют сидя.",
        frozenset(("арфа", "аккордеон")): "Арфа и Аккордеон — оба похожих понятия, но арфа — струнный "
            "музыкальный инструмент треугольной формы с натянутыми "
            "струнами, а аккордеон — музыкальный инструмент с клавишами, "
            "кнопками и мехом, который раздувают руками.",
        frozenset(("арфа", "балалайка")): "Арфа и Балалайка — оба похожих понятия, но арфа — струнный "
            "музыкальный инструмент треугольной формы с натянутыми "
            "струнами, а балалайка — русский народный струнный инструмент "
            "с треугольным корпусом и тремя струнами.",
        frozenset(("балалайка", "рояль")): "Балалайка и Рояль — оба похожих понятия, но балалайка — "
            "русский народный струнный инструмент с треугольным корпусом "
            "и тремя струнами, а рояль — большой клавишный музыкальный "
            "инструмент с длинными струнами внутри.",
        frozenset(("балалайка", "фортепиано")): "Балалайка и Фортепиано — оба похожих понятия, но балалайка — "
            "русский народный струнный инструмент с треугольным корпусом "
            "и тремя струнами, а фортепиано — клавишный музыкальный "
            "инструмент с молоточками по струнам, на котором играют в "
            "концертах.",
        frozenset(("виолончель", "балалайка")): "Виолончель и Балалайка — оба похожих понятия, но виолончель "
            "— струнный смычковый музыкальный инструмент, на котором "
            "играют сидя, а балалайка — русский народный струнный "
            "инструмент с треугольным корпусом и тремя струнами.",
        frozenset(("гитара", "рояль")): "Гитара и Рояль — оба похожих понятия, но гитара — струнный "
            "инструмент с корпусом-резонатором и грифом с ладами, а рояль "
            "— большой клавишный музыкальный инструмент с длинными "
            "струнами внутри.",
        frozenset(("гитара", "фортепиано")): "Гитара и Фортепиано — оба похожих понятия, но гитара — "
            "струнный инструмент с корпусом-резонатором и грифом с "
            "ладами, а фортепиано — клавишный музыкальный инструмент с "
            "молоточками по струнам, на котором играют в концертах.",
        frozenset(("пианино", "балалайка")): "Пианино и Балалайка — оба похожих понятия, но пианино — "
            "клавишный музыкальный инструмент с внутриструнными "
            "молоточками; его ближайший родственник — рояль, а балалайка "
            "— русский народный струнный инструмент с треугольным "
            "корпусом и тремя струнами.",
        frozenset(("пианино", "гитара")): "Пианино и Гитара — оба похожих понятия, но пианино — "
            "клавишный музыкальный инструмент с внутриструнными "
            "молоточками; его ближайший родственник — рояль, а гитара — "
            "струнный инструмент с корпусом-резонатором и грифом с "
            "ладами.",
        frozenset(("адвокат", "продавец")): "Адвокат и Продавец — оба похожих понятия, но адвокат — "
            "юрист, который защищает интересы человека в суде и помогает "
            "по закону, а продавец — человек, который обслуживает "
            "покупателей в магазине: показывает товар, принимает и выдаёт "
            "его.",
        frozenset(("аквариум", "банка")): "Аквариум и Банка — оба похожих понятия, но аквариум — "
            "стеклянная ёмкость с водой, в которой держат рыбок и водные "
            "растения, а банка — сосуд с широким горлом для хранения "
            "продуктов.",
        frozenset(("аквариум", "вешалка")): "Аквариум и Вешалка — оба похожих понятия, но аквариум — "
            "стеклянная ёмкость с водой, в которой держат рыбок и водные "
            "растения, а вешалка — приспособление, на которое вешают "
            "одежду.",
        frozenset(("аквариум", "парк")): "Аквариум и Парк — оба похожих понятия, но аквариум — "
            "стеклянная ёмкость с водой, в которой держат рыбок и водные "
            "растения, а парк — зелёная территория с деревьями для "
            "прогулок.",
        frozenset(("аквариум", "цирк")): "Аквариум и Цирк — оба похожих понятия, но аквариум — "
            "стеклянная ёмкость с водой, в которой держат рыбок и водные "
            "растения, а цирк — место, где артисты показывают трюки, "
            "жонглируют и выступают с животными.",
        frozenset(("арфа", "фортепиано")): "Арфа и Фортепиано — оба похожих понятия, но арфа — струнный "
            "музыкальный инструмент треугольной формы с натянутыми "
            "струнами, а фортепиано — клавишный музыкальный инструмент с "
            "молоточками по струнам, на котором играют в концертах.",
        frozenset(("пианино", "виолончель")): "Пианино и Виолончель — оба похожих понятия, но пианино — "
            "клавишный музыкальный инструмент с внутриструнными "
            "молоточками; его ближайший родственник — рояль, а виолончель "
            "— струнный смычковый музыкальный инструмент, на котором "
            "играют сидя.",
        frozenset(("рояль", "арфа")): "Рояль и Арфа — оба похожих понятия, но рояль — большой "
            "клавишный музыкальный инструмент с длинными струнами внутри, "
            "а арфа — струнный музыкальный инструмент треугольной формы с "
            "натянутыми струнами.",
        frozenset(("рояль", "виолончель")): "Рояль и Виолончель — оба похожих понятия, но рояль — большой "
            "клавишный музыкальный инструмент с длинными струнами внутри, "
            "а виолончель — струнный смычковый музыкальный инструмент, на "
            "котором играют сидя.",
        frozenset(("фортепиано", "виолончель")): "Фортепиано и Виолончель — оба похожих понятия, но фортепиано "
            "— клавишный музыкальный инструмент с молоточками по струнам, "
            "на котором играют в концертах, а виолончель — струнный "
            "смычковый музыкальный инструмент, на котором играют сидя.",
        frozenset(("банка", "вешалка")): "Банка и Вешалка — оба похожих понятия, но банка — сосуд с "
            "широким горлом для хранения продуктов, а вешалка — "
            "приспособление, на которое вешают одежду.",
        frozenset(("бухгалтер", "продавец")): "Бухгалтер и Продавец — оба похожих понятия, но бухгалтер — "
            "специалист, который ведёт учёт денег, доходов и расходов "
            "фирмы и оформляет документы, а продавец — человек, который "
            "обслуживает покупателей в магазине: показывает товар, "
            "принимает и выдаёт его.",
        frozenset(("парк", "бассейн")): "Парк и Бассейн — оба похожих понятия, но парк — зелёная "
            "территория с деревьями для прогулок, а бассейн — сооружение "
            "с водой для плавания.",
        frozenset(("парк", "цирк")): "Парк и Цирк — оба похожих понятия, но парк — зелёная "
            "территория с деревьями для прогулок, а цирк — место, где "
            "артисты показывают трюки, жонглируют и выступают с "
            "животными.",
        frozenset(("цирк", "бассейн")): "Цирк и Бассейн — оба похожих понятия, но цирк — место, где "
            "артисты показывают трюки, жонглируют и выступают с "
            "животными, а бассейн — сооружение с водой для плавания.",
        frozenset(("юрист", "продавец")): "Юрист и Продавец — оба похожих понятия, но юрист — "
            "специалист по праву: толкует законы, готовит документы и "
            "защищает интересы в суде, а продавец — человек, который "
            "обслуживает покупателей в магазине: показывает товар, "
            "принимает и выдаёт его.",
        frozenset(("автомобиль", "маршрутка")): "Автомобиль и Маршрутка — оба похожих понятия, но автомобиль "
            "— самоходная машина на колёсах с двигателем для перевозки "
            "людей и грузов, а маршрутка — небольшое пассажирское такси, "
            "движущееся по определённому маршруту.",
        frozenset(("автомобиль", "троллейбус")): "Автомобиль и Троллейбус — оба похожих понятия, но автомобиль "
            "— самоходная машина на колёсах с двигателем для перевозки "
            "людей и грузов, а троллейбус — городской электрический "
            "автобус с проводами сверху.",
        frozenset(("аист", "кролик")): "Аист и Кролик — оба похожих понятия, но аист — крупная белая "
            "птица с длинными ногами и красным клювом, а кролик — "
            "пушистый домашний зверёк с длинными ушами, живёт в норе или "
            "клетке.",
        frozenset(("аист", "цыплёнок")): "Аист и Цыплёнок — оба похожих понятия, но аист — крупная "
            "белая птица с длинными ногами и красным клювом, а цыплёнок — "
            "маленький птенец курицы, вылупившийся из яйца.",
        frozenset(("аквариум", "музей")): "Аквариум и Музей — оба похожих понятия, но аквариум — "
            "стеклянная ёмкость с водой, в которой держат рыбок и водные "
            "растения, а музей — место, где хранят и показывают "
            "исторические и ценные предметы.",
        frozenset(("аквариум", "театр")): "Аквариум и Театр — оба похожих понятия, но аквариум — "
            "стеклянная ёмкость с водой, в которой держат рыбок и водные "
            "растения, а театр — вид искусства, где действие показывают "
            "актёры перед зрителями вживую.",
        frozenset(("акула", "карась")): "Акула и Карась — оба похожих понятия, но акула — большая "
            "хищная морская рыба с острыми зубами и обтекаемым телом, а "
            "карась — неприхотливая пресноводная рыба с округлым телом.",
        frozenset(("акула", "карп")): "Акула и Карп — оба похожих понятия, но акула — большая "
            "хищная морская рыба с острыми зубами и обтекаемым телом, а "
            "карп — крупная пресноводная рыба с толстым телом и крупной "
            "чешуёй.",
        frozenset(("акула", "лещ")): "Акула и Лещ — оба похожих понятия, но акула — большая хищная "
            "морская рыба с острыми зубами и обтекаемым телом, а лещ — "
            "пресноводная рыба с плоским высоким телом.",
        frozenset(("акула", "окунь")): "Акула и Окунь — оба похожих понятия, но акула — большая "
            "хищная морская рыба с острыми зубами и обтекаемым телом, а "
            "окунь — пресноводная рыба с колючим плавником и полосами на "
            "боку.",
        frozenset(("акула", "судак")): "Акула и Судак — оба похожих понятия, но акула — большая "
            "хищная морская рыба с острыми зубами и обтекаемым телом, а "
            "судак — хищная речная рыба с острыми зубами и удлинённым "
            "телом.",
        frozenset(("щука", "акула")): "Щука и Акула — оба похожих понятия, но щука — хищная "
            "пресноводная рыба с вытянутой мордой и острыми зубами, а "
            "акула — большая хищная морская рыба с острыми зубами и "
            "обтекаемым телом.",
        frozenset(("белуга", "карась")): "Белуга и Карась — оба похожих понятия, но белуга — очень "
            "крупная рыба семейства осетровых, из которой делают чёрную "
            "икру, а карась — неприхотливая пресноводная рыба с округлым "
            "телом.",
        frozenset(("гусь", "кролик")): "Гусь и Кролик — оба похожих понятия, но гусь — крупная "
            "домашняя птица с длинной шеей, которая гогочет и щиплется, а "
            "кролик — пушистый домашний зверёк с длинными ушами, живёт в "
            "норе или клетке.",
        frozenset(("гусь", "цыплёнок")): "Гусь и Цыплёнок — оба похожих понятия, но гусь — крупная "
            "домашняя птица с длинной шеей, которая гогочет и щиплется, а "
            "цыплёнок — маленький птенец курицы, вылупившийся из яйца.",
        frozenset(("индюк", "кролик")): "Индюк и Кролик — оба похожих понятия, но индюк — крупная "
            "домашняя птица с веерообразным хвостом и бурым оперением, а "
            "кролик — пушистый домашний зверёк с длинными ушами, живёт в "
            "норе или клетке.",
        frozenset(("индюк", "цыплёнок")): "Индюк и Цыплёнок — оба похожих понятия, но индюк — крупная "
            "домашняя птица с веерообразным хвостом и бурым оперением, а "
            "цыплёнок — маленький птенец курицы, вылупившийся из яйца.",
        frozenset(("карп", "белуга")): "Карп и Белуга — оба похожих понятия, но карп — крупная "
            "пресноводная рыба с толстым телом и крупной чешуёй, а белуга "
            "— очень крупная рыба семейства осетровых, из которой делают "
            "чёрную икру.",
        frozenset(("кролик", "лебедь")): "Кролик и Лебедь — оба похожих понятия, но кролик — пушистый "
            "домашний зверёк с длинными ушами, живёт в норе или клетке, а "
            "лебедь — большая белая водоплавающая птица с длинной шеей.",
        frozenset(("курица", "цыплёнок")): "Курица и Цыплёнок — оба похожих понятия, но курица — "
            "домашняя птица, которую разводят ради яиц и мяса; клюёт "
            "зёрна и насекомых, а цыплёнок — маленький птенец курицы, "
            "вылупившийся из яйца.",
        frozenset(("лебедь", "цыплёнок")): "Лебедь и Цыплёнок — оба похожих понятия, но лебедь — большая "
            "белая водоплавающая птица с длинной шеей, а цыплёнок — "
            "маленький птенец курицы, вылупившийся из яйца.",
        frozenset(("музей", "бассейн")): "Музей и Бассейн — оба похожих понятия, но музей — место, где "
            "хранят и показывают исторические и ценные предметы, а "
            "бассейн — сооружение с водой для плавания.",
        frozenset(("музей", "парк")): "Музей и Парк — оба похожих понятия, но музей — место, где "
            "хранят и показывают исторические и ценные предметы, а парк — "
            "зелёная территория с деревьями для прогулок.",
        frozenset(("музей", "стадион")): "Музей и Стадион — оба похожих понятия, но музей — место, где "
            "хранят и показывают исторические и ценные предметы, а "
            "стадион — место со спортивным полем и трибунами для "
            "соревнований.",
        frozenset(("осётр", "карась")): "Осётр и Карась — оба похожих понятия, но осётр — крупная "
            "рыба, из икры которой делают чёрную икру, а карась — "
            "неприхотливая пресноводная рыба с округлым телом.",
        frozenset(("осётр", "карп")): "Осётр и Карп — оба похожих понятия, но осётр — крупная рыба, "
            "из икры которой делают чёрную икру, а карп — крупная "
            "пресноводная рыба с толстым телом и крупной чешуёй.",
        frozenset(("петух", "кролик")): "Петух и Кролик — оба похожих понятия, но петух — домашняя "
            "птица-самец курицы с красным гребнем, который кукарекает "
            "утром, а кролик — пушистый домашний зверёк с длинными ушами, "
            "живёт в норе или клетке.",
        frozenset(("селезень", "кролик")): "Селезень и Кролик — оба похожих понятия, но селезень — самец "
            "утки с ярким оперением, а кролик — пушистый домашний зверёк "
            "с длинными ушами, живёт в норе или клетке.",
        frozenset(("кролик", "утка")): "Кролик и Утка — оба похожих понятия, но кролик — пушистый "
            "домашний зверёк с длинными ушами, живёт в норе или клетке, а "
            "утка — водоплавающая птица с перепончатыми лапами и плотным "
            "оперением, которое не пропускает воду.",
        frozenset(("кролик", "цыплёнок")): "Кролик и Цыплёнок — оба похожих понятия, но кролик — "
            "пушистый домашний зверёк с длинными ушами, живёт в норе или "
            "клетке, а цыплёнок — маленький птенец курицы, вылупившийся "
            "из яйца.",
        frozenset(("селезень", "цыплёнок")): "Селезень и Цыплёнок — оба похожих понятия, но селезень — "
            "самец утки с ярким оперением, а цыплёнок — маленький птенец "
            "курицы, вылупившийся из яйца.",
        frozenset(("утка", "цыплёнок")): "Утка и Цыплёнок — оба похожих понятия, но утка — "
            "водоплавающая птица с перепончатыми лапами и плотным "
            "оперением, которое не пропускает воду, а цыплёнок — "
            "маленький птенец курицы, вылупившийся из яйца.",
        frozenset(("белуга", "лещ")): "Белуга и Лещ — оба похожих понятия, но белуга — очень "
            "крупная рыба семейства осетровых, из которой делают чёрную "
            "икру, а лещ — пресноводная рыба с плоским высоким телом.",
        frozenset(("белуга", "щука")): "Белуга и Щука — оба похожих понятия, но белуга — очень "
            "крупная рыба семейства осетровых, из которой делают чёрную "
            "икру, а щука — хищная пресноводная рыба с вытянутой мордой и "
            "острыми зубами.",
        frozenset(("окунь", "белуга")): "Окунь и Белуга — оба похожих понятия, но окунь — "
            "пресноводная рыба с колючим плавником и полосами на боку, а "
            "белуга — очень крупная рыба семейства осетровых, из которой "
            "делают чёрную икру.",
        frozenset(("окунь", "осётр")): "Окунь и Осётр — оба похожих понятия, но окунь — пресноводная "
            "рыба с колючим плавником и полосами на боку, а осётр — "
            "крупная рыба, из икры которой делают чёрную икру.",
        frozenset(("осётр", "лещ")): "Осётр и Лещ — оба похожих понятия, но осётр — крупная рыба, "
            "из икры которой делают чёрную икру, а лещ — пресноводная "
            "рыба с плоским высоким телом.",
        frozenset(("судак", "белуга")): "Судак и Белуга — оба похожих понятия, но судак — хищная "
            "речная рыба с острыми зубами и удлинённым телом, а белуга — "
            "очень крупная рыба семейства осетровых, из которой делают "
            "чёрную икру.",
        frozenset(("судак", "осётр")): "Судак и Осётр — оба похожих понятия, но судак — хищная "
            "речная рыба с острыми зубами и удлинённым телом, а осётр — "
            "крупная рыба, из икры которой делают чёрную икру.",
        frozenset(("щука", "осётр")): "Щука и Осётр — оба похожих понятия, но щука — хищная "
            "пресноводная рыба с вытянутой мордой и острыми зубами, а "
            "осётр — крупная рыба, из икры которой делают чёрную икру.",
        frozenset(("театр", "бассейн")): "Театр и Бассейн — оба похожих понятия, но театр — вид "
            "искусства, где действие показывают актёры перед зрителями "
            "вживую, а бассейн — сооружение с водой для плавания.",
        frozenset(("театр", "парк")): "Театр и Парк — оба похожих понятия, но театр — вид "
            "искусства, где действие показывают актёры перед зрителями "
            "вживую, а парк — зелёная территория с деревьями для "
            "прогулок.",
        frozenset(("театр", "стадион")): "Театр и Стадион — оба похожих понятия, но театр — вид "
            "искусства, где действие показывают актёры перед зрителями "
            "вживую, а стадион — место со спортивным полем и трибунами "
            "для соревнований.",
        frozenset(("аист", "белка")): "Аист и Белка — оба похожих понятия, но аист — крупная белая "
            "птица с длинными ногами и красным клювом, а белка — "
            "прыгающее по деревьям животное с пушистым хвостом, которое "
            "грызёт орехи.",
        frozenset(("аист", "заяц")): "Аист и Заяц — оба похожих понятия, но аист — крупная белая "
            "птица с длинными ногами и красным клювом, а заяц — "
            "травоядный зверёк с длинными ушами, сильными задними лапами "
            "и быстрым бегом, умеющий прыгать и менять окраску.",
        frozenset(("аист", "корова")): "Аист и Корова — оба похожих понятия, но аист — крупная белая "
            "птица с длинными ногами и красным клювом, а корова — крупное "
            "домашнее животное, которое даёт молоко и мясо, питается "
            "травой и переваривает её в нескольких желудках.",
        frozenset(("аист", "кот")): "Аист и Кот — оба похожих понятия, но аист — крупная белая "
            "птица с длинными ногами и красным клювом, а кот — домашнее "
            "животное с мягкой шерстью, усами и когтями.",
        frozenset(("аист", "волк")): "Аист и Волк — оба похожих понятия, но аист — крупная белая "
            "птица с длинными ногами и красным клювом, а волк — хищное "
            "млекопитающее семейства псовых, живущее стаями и охотящееся "
            "сообща.",
        frozenset(("аист", "крыса")): "Аист и Крыса — оба похожих понятия, но аист — крупная белая "
            "птица с длинными ногами и красным клювом, а крыса — грызун "
            "крупнее мыши, с умными глазами и длинным хвостом.",
        frozenset(("аист", "собака")): "Аист и Собака — оба похожих понятия, но аист — крупная белая "
            "птица с длинными ногами и красным клювом, а собака — "
            "домашнее хищное млекопитающее семейства псовых, одомашненное "
            "человеком одним из первых.",
        frozenset(("кошка", "аист")): "Кошка и Аист — оба похожих понятия, но кошка — домашнее "
            "хищное млекопитающее семейства кошачьих, одомашненное ради "
            "ловли грызунов и как компаньон, а аист — крупная белая птица "
            "с длинными ногами и красным клювом.",
        frozenset(("лев", "аист")): "Лев и Аист — оба похожих понятия, но лев — крупный хищный "
            "кот, живущий прайдом в Африке; самцы отличаются гривой, а "
            "аист — крупная белая птица с длинными ногами и красным "
            "клювом.",
        frozenset(("лиса", "аист")): "Лиса и Аист — оба похожих понятия, но лиса — хищный зверь с "
            "густым рыжим мехом и пушистым хвостом, известный хитростью и "
            "умением охотиться, а аист — крупная белая птица с длинными "
            "ногами и красным клювом.",
        frozenset(("медведь", "аист")): "Медведь и Аист — оба похожих понятия, но медведь — крупное "
            "всеядное млекопитающее семейства медвежьих с мощным телом и "
            "лапами, а аист — крупная белая птица с длинными ногами и "
            "красным клювом.",
        frozenset(("мышь", "аист")): "Мышь и Аист — оба похожих понятия, но мышь — маленький юркий "
            "грызун с острым носом и длинным хвостом, а аист — крупная "
            "белая птица с длинными ногами и красным клювом.",
        frozenset(("обезьяна", "аист")): "Обезьяна и Аист — оба похожих понятия, но обезьяна — "
            "млекопитающее из отряда приматов с цепкими лапами, острым "
            "зрением и развитым мозгом, а аист — крупная белая птица с "
            "длинными ногами и красным клювом.",
        frozenset(("свинья", "аист")): "Свинья и Аист — оба похожих понятия, но свинья — домашнее "
            "животное с толстой кожей и короткими ногами, всеядное, "
            "разводимое для мяса и сала, а аист — крупная белая птица с "
            "длинными ногами и красным клювом.",
        frozenset(("тигр", "аист")): "Тигр и Аист — оба похожих понятия, но тигр — крупный хищный "
            "кот с полосатым окрасом, живущий в Азии и охотящийся в "
            "одиночку, а аист — крупная белая птица с длинными ногами и "
            "красным клювом.",
        frozenset(("хомяк", "аист")): "Хомяк и Аист — оба похожих понятия, но хомяк — маленький "
            "пушистый домашний грызун, который набивает щёки запасами "
            "еды, а аист — крупная белая птица с длинными ногами и "
            "красным клювом.",
        frozenset(("белка", "гусь")): "Белка и Гусь — оба похожих понятия, но белка — прыгающее по "
            "деревьям животное с пушистым хвостом, которое грызёт орехи, "
            "а гусь — крупная домашняя птица с длинной шеей, которая "
            "гогочет и щиплется.",
        frozenset(("белка", "индюк")): "Белка и Индюк — оба похожих понятия, но белка — прыгающее по "
            "деревьям животное с пушистым хвостом, которое грызёт орехи, "
            "а индюк — крупная домашняя птица с веерообразным хвостом и "
            "бурым оперением.",
        frozenset(("белка", "курица")): "Белка и Курица — оба похожих понятия, но белка — прыгающее "
            "по деревьям животное с пушистым хвостом, которое грызёт "
            "орехи, а курица — домашняя птица, которую разводят ради яиц "
            "и мяса; клюёт зёрна и насекомых.",
        frozenset(("белка", "лебедь")): "Белка и Лебедь — оба похожих понятия, но белка — прыгающее "
            "по деревьям животное с пушистым хвостом, которое грызёт "
            "орехи, а лебедь — большая белая водоплавающая птица с "
            "длинной шеей.",
        frozenset(("белка", "петух")): "Белка и Петух — оба похожих понятия, но белка — прыгающее по "
            "деревьям животное с пушистым хвостом, которое грызёт орехи, "
            "а петух — домашняя птица-самец курицы с красным гребнем, "
            "который кукарекает утром.",
        frozenset(("белка", "селезень")): "Белка и Селезень — оба похожих понятия, но белка — прыгающее "
            "по деревьям животное с пушистым хвостом, которое грызёт "
            "орехи, а селезень — самец утки с ярким оперением.",
        frozenset(("белка", "утка")): "Белка и Утка — оба похожих понятия, но белка — прыгающее по "
            "деревьям животное с пушистым хвостом, которое грызёт орехи, "
            "а утка — водоплавающая птица с перепончатыми лапами и "
            "плотным оперением, которое не пропускает воду.",
        frozenset(("белка", "цыплёнок")): "Белка и Цыплёнок — оба похожих понятия, но белка — прыгающее "
            "по деревьям животное с пушистым хвостом, которое грызёт "
            "орехи, а цыплёнок — маленький птенец курицы, вылупившийся из "
            "яйца.",
        frozenset(("волк", "гусь")): "Волк и Гусь — оба похожих понятия, но волк — хищное "
            "млекопитающее семейства псовых, живущее стаями и охотящееся "
            "сообща, а гусь — крупная домашняя птица с длинной шеей, "
            "которая гогочет и щиплется.",
        frozenset(("волк", "индюк")): "Волк и Индюк — оба похожих понятия, но волк — хищное "
            "млекопитающее семейства псовых, живущее стаями и охотящееся "
            "сообща, а индюк — крупная домашняя птица с веерообразным "
            "хвостом и бурым оперением.",
        frozenset(("волк", "лебедь")): "Волк и Лебедь — оба похожих понятия, но волк — хищное "
            "млекопитающее семейства псовых, живущее стаями и охотящееся "
            "сообща, а лебедь — большая белая водоплавающая птица с "
            "длинной шеей.",
        frozenset(("волк", "петух")): "Волк и Петух — оба похожих понятия, но волк — хищное "
            "млекопитающее семейства псовых, живущее стаями и охотящееся "
            "сообща, а петух — домашняя птица-самец курицы с красным "
            "гребнем, который кукарекает утром.",
        frozenset(("волк", "селезень")): "Волк и Селезень — оба похожих понятия, но волк — хищное "
            "млекопитающее семейства псовых, живущее стаями и охотящееся "
            "сообща, а селезень — самец утки с ярким оперением.",
        frozenset(("волк", "утка")): "Волк и Утка — оба похожих понятия, но волк — хищное "
            "млекопитающее семейства псовых, живущее стаями и охотящееся "
            "сообща, а утка — водоплавающая птица с перепончатыми лапами "
            "и плотным оперением, которое не пропускает воду.",
        frozenset(("гусь", "медведь")): "Гусь и Медведь — оба похожих понятия, но гусь — крупная "
            "домашняя птица с длинной шеей, которая гогочет и щиплется, а "
            "медведь — крупное всеядное млекопитающее семейства медвежьих "
            "с мощным телом и лапами.",
        frozenset(("заяц", "гусь")): "Заяц и Гусь — оба похожих понятия, но заяц — травоядный "
            "зверёк с длинными ушами, сильными задними лапами и быстрым "
            "бегом, умеющий прыгать и менять окраску, а гусь — крупная "
            "домашняя птица с длинной шеей, которая гогочет и щиплется.",
        frozenset(("заяц", "индюк")): "Заяц и Индюк — оба похожих понятия, но заяц — травоядный "
            "зверёк с длинными ушами, сильными задними лапами и быстрым "
            "бегом, умеющий прыгать и менять окраску, а индюк — крупная "
            "домашняя птица с веерообразным хвостом и бурым оперением.",
        frozenset(("заяц", "селезень")): "Заяц и Селезень — оба похожих понятия, но заяц — травоядный "
            "зверёк с длинными ушами, сильными задними лапами и быстрым "
            "бегом, умеющий прыгать и менять окраску, а селезень — самец "
            "утки с ярким оперением.",
        frozenset(("корова", "гусь")): "Корова и Гусь — оба похожих понятия, но корова — крупное "
            "домашнее животное, которое даёт молоко и мясо, питается "
            "травой и переваривает её в нескольких желудках, а гусь — "
            "крупная домашняя птица с длинной шеей, которая гогочет и "
            "щиплется.",
        frozenset(("корова", "индюк")): "Корова и Индюк — оба похожих понятия, но корова — крупное "
            "домашнее животное, которое даёт молоко и мясо, питается "
            "травой и переваривает её в нескольких желудках, а индюк — "
            "крупная домашняя птица с веерообразным хвостом и бурым "
            "оперением.",
        frozenset(("корова", "селезень")): "Корова и Селезень — оба похожих понятия, но корова — крупное "
            "домашнее животное, которое даёт молоко и мясо, питается "
            "травой и переваривает её в нескольких желудках, а селезень — "
            "самец утки с ярким оперением.",
        frozenset(("кот", "гусь")): "Кот и Гусь — оба похожих понятия, но кот — домашнее животное "
            "с мягкой шерстью, усами и когтями, а гусь — крупная домашняя "
            "птица с длинной шеей, которая гогочет и щиплется.",
        frozenset(("кот", "индюк")): "Кот и Индюк — оба похожих понятия, но кот — домашнее "
            "животное с мягкой шерстью, усами и когтями, а индюк — "
            "крупная домашняя птица с веерообразным хвостом и бурым "
            "оперением.",
        frozenset(("кот", "курица")): "Кот и Курица — оба похожих понятия, но кот — домашнее "
            "животное с мягкой шерстью, усами и когтями, а курица — "
            "домашняя птица, которую разводят ради яиц и мяса; клюёт "
            "зёрна и насекомых.",
        frozenset(("кот", "лебедь")): "Кот и Лебедь — оба похожих понятия, но кот — домашнее "
            "животное с мягкой шерстью, усами и когтями, а лебедь — "
            "большая белая водоплавающая птица с длинной шеей.",
        frozenset(("кот", "петух")): "Кот и Петух — оба похожих понятия, но кот — домашнее "
            "животное с мягкой шерстью, усами и когтями, а петух — "
            "домашняя птица-самец курицы с красным гребнем, который "
            "кукарекает утром.",
        frozenset(("кот", "селезень")): "Кот и Селезень — оба похожих понятия, но кот — домашнее "
            "животное с мягкой шерстью, усами и когтями, а селезень — "
            "самец утки с ярким оперением.",
        frozenset(("кот", "утка")): "Кот и Утка — оба похожих понятия, но кот — домашнее животное "
            "с мягкой шерстью, усами и когтями, а утка — водоплавающая "
            "птица с перепончатыми лапами и плотным оперением, которое не "
            "пропускает воду.",
        frozenset(("курица", "волк")): "Курица и Волк — оба похожих понятия, но курица — домашняя "
            "птица, которую разводят ради яиц и мяса; клюёт зёрна и "
            "насекомых, а волк — хищное млекопитающее семейства псовых, "
            "живущее стаями и охотящееся сообща.",
        frozenset(("цыплёнок", "волк")): "Цыплёнок и Волк — оба похожих понятия, но цыплёнок — "
            "маленький птенец курицы, вылупившийся из яйца, а волк — "
            "хищное млекопитающее семейства псовых, живущее стаями и "
            "охотящееся сообща.",
        frozenset(("цыплёнок", "кот")): "Цыплёнок и Кот — оба похожих понятия, но цыплёнок — "
            "маленький птенец курицы, вылупившийся из яйца, а кот — "
            "домашнее животное с мягкой шерстью, усами и когтями.",
        frozenset(("гусь", "кошка")): "Гусь и Кошка — оба похожих понятия, но гусь — крупная "
            "домашняя птица с длинной шеей, которая гогочет и щиплется, а "
            "кошка — домашнее хищное млекопитающее семейства кошачьих, "
            "одомашненное ради ловли грызунов и как компаньон.",
        frozenset(("гусь", "крыса")): "Гусь и Крыса — оба похожих понятия, но гусь — крупная "
            "домашняя птица с длинной шеей, которая гогочет и щиплется, а "
            "крыса — грызун крупнее мыши, с умными глазами и длинным "
            "хвостом.",
        frozenset(("гусь", "лиса")): "Гусь и Лиса — оба похожих понятия, но гусь — крупная "
            "домашняя птица с длинной шеей, которая гогочет и щиплется, а "
            "лиса — хищный зверь с густым рыжим мехом и пушистым хвостом, "
            "известный хитростью и умением охотиться.",
        frozenset(("гусь", "собака")): "Гусь и Собака — оба похожих понятия, но гусь — крупная "
            "домашняя птица с длинной шеей, которая гогочет и щиплется, а "
            "собака — домашнее хищное млекопитающее семейства псовых, "
            "одомашненное человеком одним из первых.",
        frozenset(("гусь", "тигр")): "Гусь и Тигр — оба похожих понятия, но гусь — крупная "
            "домашняя птица с длинной шеей, которая гогочет и щиплется, а "
            "тигр — крупный хищный кот с полосатым окрасом, живущий в "
            "Азии и охотящийся в одиночку.",
        frozenset(("индюк", "медведь")): "Индюк и Медведь — оба похожих понятия, но индюк — крупная "
            "домашняя птица с веерообразным хвостом и бурым оперением, а "
            "медведь — крупное всеядное млекопитающее семейства медвежьих "
            "с мощным телом и лапами.",
        frozenset(("корова", "лебедь")): "Корова и Лебедь — оба похожих понятия, но корова — крупное "
            "домашнее животное, которое даёт молоко и мясо, питается "
            "травой и переваривает её в нескольких желудках, а лебедь — "
            "большая белая водоплавающая птица с длинной шеей.",
        frozenset(("корова", "петух")): "Корова и Петух — оба похожих понятия, но корова — крупное "
            "домашнее животное, которое даёт молоко и мясо, питается "
            "травой и переваривает её в нескольких желудках, а петух — "
            "домашняя птица-самец курицы с красным гребнем, который "
            "кукарекает утром.",
        frozenset(("лебедь", "заяц")): "Лебедь и Заяц — оба похожих понятия, но лебедь — большая "
            "белая водоплавающая птица с длинной шеей, а заяц — "
            "травоядный зверёк с длинными ушами, сильными задними лапами "
            "и быстрым бегом, умеющий прыгать и менять окраску.",
        frozenset(("лев", "гусь")): "Лев и Гусь — оба похожих понятия, но лев — крупный хищный "
            "кот, живущий прайдом в Африке; самцы отличаются гривой, а "
            "гусь — крупная домашняя птица с длинной шеей, которая "
            "гогочет и щиплется.",
        frozenset(("медведь", "селезень")): "Медведь и Селезень — оба похожих понятия, но медведь — "
            "крупное всеядное млекопитающее семейства медвежьих с мощным "
            "телом и лапами, а селезень — самец утки с ярким оперением.",
        frozenset(("мышь", "гусь")): "Мышь и Гусь — оба похожих понятия, но мышь — маленький юркий "
            "грызун с острым носом и длинным хвостом, а гусь — крупная "
            "домашняя птица с длинной шеей, которая гогочет и щиплется.",
        frozenset(("обезьяна", "гусь")): "Обезьяна и Гусь — оба похожих понятия, но обезьяна — "
            "млекопитающее из отряда приматов с цепкими лапами, острым "
            "зрением и развитым мозгом, а гусь — крупная домашняя птица с "
            "длинной шеей, которая гогочет и щиплется.",
        frozenset(("петух", "заяц")): "Петух и Заяц — оба похожих понятия, но петух — домашняя "
            "птица-самец курицы с красным гребнем, который кукарекает "
            "утром, а заяц — травоядный зверёк с длинными ушами, сильными "
            "задними лапами и быстрым бегом, умеющий прыгать и менять "
            "окраску.",
        frozenset(("свинья", "гусь")): "Свинья и Гусь — оба похожих понятия, но свинья — домашнее "
            "животное с толстой кожей и короткими ногами, всеядное, "
            "разводимое для мяса и сала, а гусь — крупная домашняя птица "
            "с длинной шеей, которая гогочет и щиплется.",
        frozenset(("хомяк", "гусь")): "Хомяк и Гусь — оба похожих понятия, но хомяк — маленький "
            "пушистый домашний грызун, который набивает щёки запасами "
            "еды, а гусь — крупная домашняя птица с длинной шеей, которая "
            "гогочет и щиплется.",
        frozenset(("заяц", "утка")): "Заяц и Утка — оба похожих понятия, но заяц — травоядный "
            "зверёк с длинными ушами, сильными задними лапами и быстрым "
            "бегом, умеющий прыгать и менять окраску, а утка — "
            "водоплавающая птица с перепончатыми лапами и плотным "
            "оперением, которое не пропускает воду.",
        frozenset(("заяц", "цыплёнок")): "Заяц и Цыплёнок — оба похожих понятия, но заяц — травоядный "
            "зверёк с длинными ушами, сильными задними лапами и быстрым "
            "бегом, умеющий прыгать и менять окраску, а цыплёнок — "
            "маленький птенец курицы, вылупившийся из яйца.",
        frozenset(("корова", "утка")): "Корова и Утка — оба похожих понятия, но корова — крупное "
            "домашнее животное, которое даёт молоко и мясо, питается "
            "травой и переваривает её в нескольких желудках, а утка — "
            "водоплавающая птица с перепончатыми лапами и плотным "
            "оперением, которое не пропускает воду.",
        frozenset(("курица", "заяц")): "Курица и Заяц — оба похожих понятия, но курица — домашняя "
            "птица, которую разводят ради яиц и мяса; клюёт зёрна и "
            "насекомых, а заяц — травоядный зверёк с длинными ушами, "
            "сильными задними лапами и быстрым бегом, умеющий прыгать и "
            "менять окраску.",
        frozenset(("курица", "корова")): "Курица и Корова — оба похожих понятия, но курица — домашняя "
            "птица, которую разводят ради яиц и мяса; клюёт зёрна и "
            "насекомых, а корова — крупное домашнее животное, которое "
            "даёт молоко и мясо, питается травой и переваривает её в "
            "нескольких желудках.",
        frozenset(("лебедь", "медведь")): "Лебедь и Медведь — оба похожих понятия, но лебедь — большая "
            "белая водоплавающая птица с длинной шеей, а медведь — "
            "крупное всеядное млекопитающее семейства медвежьих с мощным "
            "телом и лапами.",
        frozenset(("петух", "медведь")): "Петух и Медведь — оба похожих понятия, но петух — домашняя "
            "птица-самец курицы с красным гребнем, который кукарекает "
            "утром, а медведь — крупное всеядное млекопитающее семейства "
            "медвежьих с мощным телом и лапами.",
        frozenset(("цыплёнок", "корова")): "Цыплёнок и Корова — оба похожих понятия, но цыплёнок — "
            "маленький птенец курицы, вылупившийся из яйца, а корова — "
            "крупное домашнее животное, которое даёт молоко и мясо, "
            "питается травой и переваривает её в нескольких желудках.",
        frozenset(("индюк", "обезьяна")): "Индюк и Обезьяна — оба похожих понятия, но индюк — крупная "
            "домашняя птица с веерообразным хвостом и бурым оперением, а "
            "обезьяна — млекопитающее из отряда приматов с цепкими "
            "лапами, острым зрением и развитым мозгом.",
        frozenset(("индюк", "собака")): "Индюк и Собака — оба похожих понятия, но индюк — крупная "
            "домашняя птица с веерообразным хвостом и бурым оперением, а "
            "собака — домашнее хищное млекопитающее семейства псовых, "
            "одомашненное человеком одним из первых.",
        frozenset(("кошка", "индюк")): "Кошка и Индюк — оба похожих понятия, но кошка — домашнее "
            "хищное млекопитающее семейства кошачьих, одомашненное ради "
            "ловли грызунов и как компаньон, а индюк — крупная домашняя "
            "птица с веерообразным хвостом и бурым оперением.",
        frozenset(("крыса", "индюк")): "Крыса и Индюк — оба похожих понятия, но крыса — грызун "
            "крупнее мыши, с умными глазами и длинным хвостом, а индюк — "
            "крупная домашняя птица с веерообразным хвостом и бурым "
            "оперением.",
        frozenset(("лев", "индюк")): "Лев и Индюк — оба похожих понятия, но лев — крупный хищный "
            "кот, живущий прайдом в Африке; самцы отличаются гривой, а "
            "индюк — крупная домашняя птица с веерообразным хвостом и "
            "бурым оперением.",
        frozenset(("лиса", "индюк")): "Лиса и Индюк — оба похожих понятия, но лиса — хищный зверь с "
            "густым рыжим мехом и пушистым хвостом, известный хитростью и "
            "умением охотиться, а индюк — крупная домашняя птица с "
            "веерообразным хвостом и бурым оперением.",
        frozenset(("мышь", "индюк")): "Мышь и Индюк — оба похожих понятия, но мышь — маленький "
            "юркий грызун с острым носом и длинным хвостом, а индюк — "
            "крупная домашняя птица с веерообразным хвостом и бурым "
            "оперением.",
        frozenset(("свинья", "индюк")): "Свинья и Индюк — оба похожих понятия, но свинья — домашнее "
            "животное с толстой кожей и короткими ногами, всеядное, "
            "разводимое для мяса и сала, а индюк — крупная домашняя птица "
            "с веерообразным хвостом и бурым оперением.",
        frozenset(("селезень", "кошка")): "Селезень и Кошка — оба похожих понятия, но селезень — самец "
            "утки с ярким оперением, а кошка — домашнее хищное "
            "млекопитающее семейства кошачьих, одомашненное ради ловли "
            "грызунов и как компаньон.",
        frozenset(("селезень", "крыса")): "Селезень и Крыса — оба похожих понятия, но селезень — самец "
            "утки с ярким оперением, а крыса — грызун крупнее мыши, с "
            "умными глазами и длинным хвостом.",
        frozenset(("селезень", "лев")): "Селезень и Лев — оба похожих понятия, но селезень — самец "
            "утки с ярким оперением, а лев — крупный хищный кот, живущий "
            "прайдом в Африке; самцы отличаются гривой.",
        frozenset(("селезень", "лиса")): "Селезень и Лиса — оба похожих понятия, но селезень — самец "
            "утки с ярким оперением, а лиса — хищный зверь с густым рыжим "
            "мехом и пушистым хвостом, известный хитростью и умением "
            "охотиться.",
        frozenset(("тигр", "индюк")): "Тигр и Индюк — оба похожих понятия, но тигр — крупный хищный "
            "кот с полосатым окрасом, живущий в Азии и охотящийся в "
            "одиночку, а индюк — крупная домашняя птица с веерообразным "
            "хвостом и бурым оперением.",
        frozenset(("хомяк", "индюк")): "Хомяк и Индюк — оба похожих понятия, но хомяк — маленький "
            "пушистый домашний грызун, который набивает щёки запасами "
            "еды, а индюк — крупная домашняя птица с веерообразным "
            "хвостом и бурым оперением.",
        frozenset(("селезень", "мышь")): "Селезень и Мышь — оба похожих понятия, но селезень — самец "
            "утки с ярким оперением, а мышь — маленький юркий грызун с "
            "острым носом и длинным хвостом.",
        frozenset(("селезень", "обезьяна")): "Селезень и Обезьяна — оба похожих понятия, но селезень — "
            "самец утки с ярким оперением, а обезьяна — млекопитающее из "
            "отряда приматов с цепкими лапами, острым зрением и развитым "
            "мозгом.",
        frozenset(("селезень", "свинья")): "Селезень и Свинья — оба похожих понятия, но селезень — самец "
            "утки с ярким оперением, а свинья — домашнее животное с "
            "толстой кожей и короткими ногами, всеядное, разводимое для "
            "мяса и сала.",
        frozenset(("собака", "селезень")): "Собака и Селезень — оба похожих понятия, но собака — "
            "домашнее хищное млекопитающее семейства псовых, одомашненное "
            "человеком одним из первых, а селезень — самец утки с ярким "
            "оперением.",
        frozenset(("селезень", "тигр")): "Селезень и Тигр — оба похожих понятия, но селезень — самец "
            "утки с ярким оперением, а тигр — крупный хищный кот с "
            "полосатым окрасом, живущий в Азии и охотящийся в одиночку.",
        frozenset(("селезень", "хомяк")): "Селезень и Хомяк — оба похожих понятия, но селезень — самец "
            "утки с ярким оперением, а хомяк — маленький пушистый "
            "домашний грызун, который набивает щёки запасами еды.",
        frozenset(("медведь", "курица")): "Медведь и Курица — оба похожих понятия, но медведь — крупное "
            "всеядное млекопитающее семейства медвежьих с мощным телом и "
            "лапами, а курица — домашняя птица, которую разводят ради яиц "
            "и мяса; клюёт зёрна и насекомых.",
        frozenset(("медведь", "утка")): "Медведь и Утка — оба похожих понятия, но медведь — крупное "
            "всеядное млекопитающее семейства медвежьих с мощным телом и "
            "лапами, а утка — водоплавающая птица с перепончатыми лапами "
            "и плотным оперением, которое не пропускает воду.",
        frozenset(("медведь", "цыплёнок")): "Медведь и Цыплёнок — оба похожих понятия, но медведь — "
            "крупное всеядное млекопитающее семейства медвежьих с мощным "
            "телом и лапами, а цыплёнок — маленький птенец курицы, "
            "вылупившийся из яйца.",
        frozenset(("кошка", "лебедь")): "Кошка и Лебедь — оба похожих понятия, но кошка — домашнее "
            "хищное млекопитающее семейства кошачьих, одомашненное ради "
            "ловли грызунов и как компаньон, а лебедь — большая белая "
            "водоплавающая птица с длинной шеей.",
        frozenset(("крыса", "лебедь")): "Крыса и Лебедь — оба похожих понятия, но крыса — грызун "
            "крупнее мыши, с умными глазами и длинным хвостом, а лебедь — "
            "большая белая водоплавающая птица с длинной шеей.",
        frozenset(("лев", "лебедь")): "Лев и Лебедь — оба похожих понятия, но лев — крупный хищный "
            "кот, живущий прайдом в Африке; самцы отличаются гривой, а "
            "лебедь — большая белая водоплавающая птица с длинной шеей.",
        frozenset(("лиса", "лебедь")): "Лиса и Лебедь — оба похожих понятия, но лиса — хищный зверь "
            "с густым рыжим мехом и пушистым хвостом, известный хитростью "
            "и умением охотиться, а лебедь — большая белая водоплавающая "
            "птица с длинной шеей.",
        frozenset(("лиса", "петух")): "Лиса и Петух — оба похожих понятия, но лиса — хищный зверь с "
            "густым рыжим мехом и пушистым хвостом, известный хитростью и "
            "умением охотиться, а петух — домашняя птица-самец курицы с "
            "красным гребнем, который кукарекает утром.",
        frozenset(("петух", "кошка")): "Петух и Кошка — оба похожих понятия, но петух — домашняя "
            "птица-самец курицы с красным гребнем, который кукарекает "
            "утром, а кошка — домашнее хищное млекопитающее семейства "
            "кошачьих, одомашненное ради ловли грызунов и как компаньон.",
        frozenset(("петух", "крыса")): "Петух и Крыса — оба похожих понятия, но петух — домашняя "
            "птица-самец курицы с красным гребнем, который кукарекает "
            "утром, а крыса — грызун крупнее мыши, с умными глазами и "
            "длинным хвостом.",
        frozenset(("петух", "лев")): "Петух и Лев — оба похожих понятия, но петух — домашняя "
            "птица-самец курицы с красным гребнем, который кукарекает "
            "утром, а лев — крупный хищный кот, живущий прайдом в Африке; "
            "самцы отличаются гривой.",
        frozenset(("кошка", "курица")): "Кошка и Курица — оба похожих понятия, но кошка — домашнее "
            "хищное млекопитающее семейства кошачьих, одомашненное ради "
            "ловли грызунов и как компаньон, а курица — домашняя птица, "
            "которую разводят ради яиц и мяса; клюёт зёрна и насекомых.",
        frozenset(("лебедь", "мышь")): "Лебедь и Мышь — оба похожих понятия, но лебедь — большая "
            "белая водоплавающая птица с длинной шеей, а мышь — маленький "
            "юркий грызун с острым носом и длинным хвостом.",
        frozenset(("лебедь", "обезьяна")): "Лебедь и Обезьяна — оба похожих понятия, но лебедь — большая "
            "белая водоплавающая птица с длинной шеей, а обезьяна — "
            "млекопитающее из отряда приматов с цепкими лапами, острым "
            "зрением и развитым мозгом.",
        frozenset(("лебедь", "свинья")): "Лебедь и Свинья — оба похожих понятия, но лебедь — большая "
            "белая водоплавающая птица с длинной шеей, а свинья — "
            "домашнее животное с толстой кожей и короткими ногами, "
            "всеядное, разводимое для мяса и сала.",
        frozenset(("лебедь", "собака")): "Лебедь и Собака — оба похожих понятия, но лебедь — большая "
            "белая водоплавающая птица с длинной шеей, а собака — "
            "домашнее хищное млекопитающее семейства псовых, одомашненное "
            "человеком одним из первых.",
        frozenset(("лебедь", "хомяк")): "Лебедь и Хомяк — оба похожих понятия, но лебедь — большая "
            "белая водоплавающая птица с длинной шеей, а хомяк — "
            "маленький пушистый домашний грызун, который набивает щёки "
            "запасами еды.",
        frozenset(("петух", "мышь")): "Петух и Мышь — оба похожих понятия, но петух — домашняя "
            "птица-самец курицы с красным гребнем, который кукарекает "
            "утром, а мышь — маленький юркий грызун с острым носом и "
            "длинным хвостом.",
        frozenset(("петух", "обезьяна")): "Петух и Обезьяна — оба похожих понятия, но петух — домашняя "
            "птица-самец курицы с красным гребнем, который кукарекает "
            "утром, а обезьяна — млекопитающее из отряда приматов с "
            "цепкими лапами, острым зрением и развитым мозгом.",
        frozenset(("петух", "свинья")): "Петух и Свинья — оба похожих понятия, но петух — домашняя "
            "птица-самец курицы с красным гребнем, который кукарекает "
            "утром, а свинья — домашнее животное с толстой кожей и "
            "короткими ногами, всеядное, разводимое для мяса и сала.",
        frozenset(("петух", "собака")): "Петух и Собака — оба похожих понятия, но петух — домашняя "
            "птица-самец курицы с красным гребнем, который кукарекает "
            "утром, а собака — домашнее хищное млекопитающее семейства "
            "псовых, одомашненное человеком одним из первых.",
        frozenset(("петух", "тигр")): "Петух и Тигр — оба похожих понятия, но петух — домашняя "
            "птица-самец курицы с красным гребнем, который кукарекает "
            "утром, а тигр — крупный хищный кот с полосатым окрасом, "
            "живущий в Азии и охотящийся в одиночку.",
        frozenset(("петух", "хомяк")): "Петух и Хомяк — оба похожих понятия, но петух — домашняя "
            "птица-самец курицы с красным гребнем, который кукарекает "
            "утром, а хомяк — маленький пушистый домашний грызун, который "
            "набивает щёки запасами еды.",
        frozenset(("тигр", "лебедь")): "Тигр и Лебедь — оба похожих понятия, но тигр — крупный "
            "хищный кот с полосатым окрасом, живущий в Азии и охотящийся "
            "в одиночку, а лебедь — большая белая водоплавающая птица с "
            "длинной шеей.",
        frozenset(("кошка", "утка")): "Кошка и Утка — оба похожих понятия, но кошка — домашнее "
            "хищное млекопитающее семейства кошачьих, одомашненное ради "
            "ловли грызунов и как компаньон, а утка — водоплавающая птица "
            "с перепончатыми лапами и плотным оперением, которое не "
            "пропускает воду.",
        frozenset(("курица", "крыса")): "Курица и Крыса — оба похожих понятия, но курица — домашняя "
            "птица, которую разводят ради яиц и мяса; клюёт зёрна и "
            "насекомых, а крыса — грызун крупнее мыши, с умными глазами и "
            "длинным хвостом.",
        frozenset(("курица", "лев")): "Курица и Лев — оба похожих понятия, но курица — домашняя "
            "птица, которую разводят ради яиц и мяса; клюёт зёрна и "
            "насекомых, а лев — крупный хищный кот, живущий прайдом в "
            "Африке; самцы отличаются гривой.",
        frozenset(("курица", "лиса")): "Курица и Лиса — оба похожих понятия, но курица — домашняя "
            "птица, которую разводят ради яиц и мяса; клюёт зёрна и "
            "насекомых, а лиса — хищный зверь с густым рыжим мехом и "
            "пушистым хвостом, известный хитростью и умением охотиться.",
        frozenset(("цыплёнок", "кошка")): "Цыплёнок и Кошка — оба похожих понятия, но цыплёнок — "
            "маленький птенец курицы, вылупившийся из яйца, а кошка — "
            "домашнее хищное млекопитающее семейства кошачьих, "
            "одомашненное ради ловли грызунов и как компаньон.",
        frozenset(("утка", "крыса")): "Утка и Крыса — оба похожих понятия, но утка — водоплавающая "
            "птица с перепончатыми лапами и плотным оперением, которое не "
            "пропускает воду, а крыса — грызун крупнее мыши, с умными "
            "глазами и длинным хвостом.",
        frozenset(("утка", "лев")): "Утка и Лев — оба похожих понятия, но утка — водоплавающая "
            "птица с перепончатыми лапами и плотным оперением, которое не "
            "пропускает воду, а лев — крупный хищный кот, живущий прайдом "
            "в Африке; самцы отличаются гривой.",
        frozenset(("утка", "лиса")): "Утка и Лиса — оба похожих понятия, но утка — водоплавающая "
            "птица с перепончатыми лапами и плотным оперением, которое не "
            "пропускает воду, а лиса — хищный зверь с густым рыжим мехом "
            "и пушистым хвостом, известный хитростью и умением охотиться.",
        frozenset(("курица", "мышь")): "Курица и Мышь — оба похожих понятия, но курица — домашняя "
            "птица, которую разводят ради яиц и мяса; клюёт зёрна и "
            "насекомых, а мышь — маленький юркий грызун с острым носом и "
            "длинным хвостом.",
        frozenset(("курица", "свинья")): "Курица и Свинья — оба похожих понятия, но курица — домашняя "
            "птица, которую разводят ради яиц и мяса; клюёт зёрна и "
            "насекомых, а свинья — домашнее животное с толстой кожей и "
            "короткими ногами, всеядное, разводимое для мяса и сала.",
        frozenset(("курица", "собака")): "Курица и Собака — оба похожих понятия, но курица — домашняя "
            "птица, которую разводят ради яиц и мяса; клюёт зёрна и "
            "насекомых, а собака — домашнее хищное млекопитающее "
            "семейства псовых, одомашненное человеком одним из первых.",
        frozenset(("курица", "тигр")): "Курица и Тигр — оба похожих понятия, но курица — домашняя "
            "птица, которую разводят ради яиц и мяса; клюёт зёрна и "
            "насекомых, а тигр — крупный хищный кот с полосатым окрасом, "
            "живущий в Азии и охотящийся в одиночку.",
        frozenset(("курица", "хомяк")): "Курица и Хомяк — оба похожих понятия, но курица — домашняя "
            "птица, которую разводят ради яиц и мяса; клюёт зёрна и "
            "насекомых, а хомяк — маленький пушистый домашний грызун, "
            "который набивает щёки запасами еды.",
        frozenset(("мышь", "утка")): "Мышь и Утка — оба похожих понятия, но мышь — маленький юркий "
            "грызун с острым носом и длинным хвостом, а утка — "
            "водоплавающая птица с перепончатыми лапами и плотным "
            "оперением, которое не пропускает воду.",
        frozenset(("обезьяна", "курица")): "Обезьяна и Курица — оба похожих понятия, но обезьяна — "
            "млекопитающее из отряда приматов с цепкими лапами, острым "
            "зрением и развитым мозгом, а курица — домашняя птица, "
            "которую разводят ради яиц и мяса; клюёт зёрна и насекомых.",
        frozenset(("обезьяна", "утка")): "Обезьяна и Утка — оба похожих понятия, но обезьяна — "
            "млекопитающее из отряда приматов с цепкими лапами, острым "
            "зрением и развитым мозгом, а утка — водоплавающая птица с "
            "перепончатыми лапами и плотным оперением, которое не "
            "пропускает воду.",
        frozenset(("свинья", "утка")): "Свинья и Утка — оба похожих понятия, но свинья — домашнее "
            "животное с толстой кожей и короткими ногами, всеядное, "
            "разводимое для мяса и сала, а утка — водоплавающая птица с "
            "перепончатыми лапами и плотным оперением, которое не "
            "пропускает воду.",
        frozenset(("собака", "утка")): "Собака и Утка — оба похожих понятия, но собака — домашнее "
            "хищное млекопитающее семейства псовых, одомашненное "
            "человеком одним из первых, а утка — водоплавающая птица с "
            "перепончатыми лапами и плотным оперением, которое не "
            "пропускает воду.",
        frozenset(("тигр", "утка")): "Тигр и Утка — оба похожих понятия, но тигр — крупный хищный "
            "кот с полосатым окрасом, живущий в Азии и охотящийся в "
            "одиночку, а утка — водоплавающая птица с перепончатыми "
            "лапами и плотным оперением, которое не пропускает воду.",
        frozenset(("утка", "хомяк")): "Утка и Хомяк — оба похожих понятия, но утка — водоплавающая "
            "птица с перепончатыми лапами и плотным оперением, которое не "
            "пропускает воду, а хомяк — маленький пушистый домашний "
            "грызун, который набивает щёки запасами еды.",
        frozenset(("крыса", "цыплёнок")): "Крыса и Цыплёнок — оба похожих понятия, но крыса — грызун "
            "крупнее мыши, с умными глазами и длинным хвостом, а цыплёнок "
            "— маленький птенец курицы, вылупившийся из яйца.",
        frozenset(("лев", "цыплёнок")): "Лев и Цыплёнок — оба похожих понятия, но лев — крупный "
            "хищный кот, живущий прайдом в Африке; самцы отличаются "
            "гривой, а цыплёнок — маленький птенец курицы, вылупившийся "
            "из яйца.",
        frozenset(("лиса", "цыплёнок")): "Лиса и Цыплёнок — оба похожих понятия, но лиса — хищный "
            "зверь с густым рыжим мехом и пушистым хвостом, известный "
            "хитростью и умением охотиться, а цыплёнок — маленький птенец "
            "курицы, вылупившийся из яйца.",
        frozenset(("мышь", "цыплёнок")): "Мышь и Цыплёнок — оба похожих понятия, но мышь — маленький "
            "юркий грызун с острым носом и длинным хвостом, а цыплёнок — "
            "маленький птенец курицы, вылупившийся из яйца.",
        frozenset(("обезьяна", "цыплёнок")): "Обезьяна и Цыплёнок — оба похожих понятия, но обезьяна — "
            "млекопитающее из отряда приматов с цепкими лапами, острым "
            "зрением и развитым мозгом, а цыплёнок — маленький птенец "
            "курицы, вылупившийся из яйца.",
        frozenset(("свинья", "цыплёнок")): "Свинья и Цыплёнок — оба похожих понятия, но свинья — "
            "домашнее животное с толстой кожей и короткими ногами, "
            "всеядное, разводимое для мяса и сала, а цыплёнок — маленький "
            "птенец курицы, вылупившийся из яйца.",
        frozenset(("собака", "цыплёнок")): "Собака и Цыплёнок — оба похожих понятия, но собака — "
            "домашнее хищное млекопитающее семейства псовых, одомашненное "
            "человеком одним из первых, а цыплёнок — маленький птенец "
            "курицы, вылупившийся из яйца.",
        frozenset(("тигр", "цыплёнок")): "Тигр и Цыплёнок — оба похожих понятия, но тигр — крупный "
            "хищный кот с полосатым окрасом, живущий в Азии и охотящийся "
            "в одиночку, а цыплёнок — маленький птенец курицы, "
            "вылупившийся из яйца.",
        frozenset(("хомяк", "цыплёнок")): "Хомяк и Цыплёнок — оба похожих понятия, но хомяк — маленький "
            "пушистый домашний грызун, который набивает щёки запасами "
            "еды, а цыплёнок — маленький птенец курицы, вылупившийся из "
            "яйца.",
        frozenset(("аист", "бык")): "Аист и Бык — оба похожих понятия, но аист — крупная белая "
            "птица с длинными ногами и красным клювом, а бык — крупное "
            "домашнее животное, мужская особь коровы, сильное с рогами.",
        frozenset(("аист", "коза")): "Аист и Коза — оба похожих понятия, но аист — крупная белая "
            "птица с длинными ногами и красным клювом, а коза — домашнее "
            "животное, которое даёт молоко и даёт шерсть, с рожками.",
        frozenset(("аист", "мышка")): "Аист и Мышка — оба похожих понятия, но аист — крупная белая "
            "птица с длинными ногами и красным клювом, а мышка — "
            "небольшое устройство, которым управляют стрелкой на экране "
            "компьютера.",
        frozenset(("аист", "птица")): "Аист и Птица — оба похожих понятия, но аист — крупная белая "
            "птица с длинными ногами и красным клювом, а птица — "
            "позвоночное животное с перьями и клювом, большинство видов "
            "летает и откладывает яйца.",
        frozenset(("аист", "слон")): "Аист и Слон — оба похожих понятия, но аист — крупная белая "
            "птица с длинными ногами и красным клювом, а слон — крупное "
            "травоядное млекопитающее с хоботом и бивнями, которое живёт "
            "стадами в Африке и Азии.",
        frozenset(("аккордеон", "гобой")): "Аккордеон и Гобой — оба похожих понятия, но аккордеон — "
            "музыкальный инструмент с клавишами, кнопками и мехом, "
            "который раздувают руками, а гобой — деревянный духовой "
            "музыкальный инструмент с двойным язычком и нежным звуком.",
        frozenset(("аккордеон", "контрабас")): "Аккордеон и Контрабас — оба похожих понятия, но аккордеон — "
            "музыкальный инструмент с клавишами, кнопками и мехом, "
            "который раздувают руками, а контрабас — самый большой "
            "смычковый струнный инструмент с низким звуком.",
        frozenset(("акула", "угорь")): "Акула и Угорь — оба похожих понятия, но акула — большая "
            "хищная морская рыба с острыми зубами и обтекаемым телом, а "
            "угорь — длинная змееподобная рыба.",
        frozenset(("альбом", "карандаш")): "Альбом и Карандаш — оба похожих понятия, но альбом — сборник "
            "листов бумаги для рисования или хранения фото, а карандаш — "
            "письменная принадлежность в виде тонкого стержня с графитом "
            "внутри, которым рисуют и пишут.",
        frozenset(("альбом", "фломастер")): "Альбом и Фломастер — оба похожих понятия, но альбом — "
            "сборник листов бумаги для рисования или хранения фото, а "
            "фломастер — ручка с яркой краской внутри, которой рисуют на "
            "бумаге.",
        frozenset(("аист", "бегемот")): "Аист и Бегемот — оба похожих понятия, но аист — крупная "
            "белая птица с длинными ногами и красным клювом, а бегемот — "
            "крупное толстокожее животное, которое живёт в реках и любит "
            "воду.",
        frozenset(("альбом", "ручка")): "Альбом и Ручка — оба похожих понятия, но альбом — сборник "
            "листов бумаги для рисования или хранения фото, а ручка — "
            "предмет для письма с чернилами, которые оставляют след на "
            "бумаге.",
        frozenset(("балалайка", "гобой")): "Балалайка и Гобой — оба похожих понятия, но балалайка — "
            "русский народный струнный инструмент с треугольным корпусом "
            "и тремя струнами, а гобой — деревянный духовой музыкальный "
            "инструмент с двойным язычком и нежным звуком.",
        frozenset(("балалайка", "контрабас")): "Балалайка и Контрабас — оба похожих понятия, но балалайка — "
            "русский народный струнный инструмент с треугольным корпусом "
            "и тремя струнами, а контрабас — самый большой смычковый "
            "струнный инструмент с низким звуком.",
        frozenset(("белка", "бык")): "Белка и Бык — оба похожих понятия, но белка — прыгающее по "
            "деревьям животное с пушистым хвостом, которое грызёт орехи, "
            "а бык — крупное домашнее животное, мужская особь коровы, "
            "сильное с рогами.",
        frozenset(("белка", "слон")): "Белка и Слон — оба похожих понятия, но белка — прыгающее по "
            "деревьям животное с пушистым хвостом, которое грызёт орехи, "
            "а слон — крупное травоядное млекопитающее с хоботом и "
            "бивнями, которое живёт стадами в Африке и Азии.",
        frozenset(("белуга", "угорь")): "Белуга и Угорь — оба похожих понятия, но белуга — очень "
            "крупная рыба семейства осетровых, из которой делают чёрную "
            "икру, а угорь — длинная змееподобная рыба.",
        frozenset(("бык", "кот")): "Бык и Кот — оба похожих понятия, но бык — крупное домашнее "
            "животное, мужская особь коровы, сильное с рогами, а кот — "
            "домашнее животное с мягкой шерстью, усами и когтями.",
        frozenset(("бык", "кошка")): "Бык и Кошка — оба похожих понятия, но бык — крупное домашнее "
            "животное, мужская особь коровы, сильное с рогами, а кошка — "
            "домашнее хищное млекопитающее семейства кошачьих, "
            "одомашненное ради ловли грызунов и как компаньон.",
        frozenset(("бык", "крыса")): "Бык и Крыса — оба похожих понятия, но бык — крупное домашнее "
            "животное, мужская особь коровы, сильное с рогами, а крыса — "
            "грызун крупнее мыши, с умными глазами и длинным хвостом.",
        frozenset(("бык", "курица")): "Бык и Курица — оба похожих понятия, но бык — крупное "
            "домашнее животное, мужская особь коровы, сильное с рогами, а "
            "курица — домашняя птица, которую разводят ради яиц и мяса; "
            "клюёт зёрна и насекомых.",
        frozenset(("бык", "лебедь")): "Бык и Лебедь — оба похожих понятия, но бык — крупное "
            "домашнее животное, мужская особь коровы, сильное с рогами, а "
            "лебедь — большая белая водоплавающая птица с длинной шеей.",
        frozenset(("бык", "лев")): "Бык и Лев — оба похожих понятия, но бык — крупное домашнее "
            "животное, мужская особь коровы, сильное с рогами, а лев — "
            "крупный хищный кот, живущий прайдом в Африке; самцы "
            "отличаются гривой.",
        frozenset(("бык", "обезьяна")): "Бык и Обезьяна — оба похожих понятия, но бык — крупное "
            "домашнее животное, мужская особь коровы, сильное с рогами, а "
            "обезьяна — млекопитающее из отряда приматов с цепкими "
            "лапами, острым зрением и развитым мозгом.",
        frozenset(("бык", "селезень")): "Бык и Селезень — оба похожих понятия, но бык — крупное "
            "домашнее животное, мужская особь коровы, сильное с рогами, а "
            "селезень — самец утки с ярким оперением.",
        frozenset(("бык", "слон")): "Бык и Слон — оба похожих понятия, но бык — крупное домашнее "
            "животное, мужская особь коровы, сильное с рогами, а слон — "
            "крупное травоядное млекопитающее с хоботом и бивнями, "
            "которое живёт стадами в Африке и Азии.",
        frozenset(("бык", "утка")): "Бык и Утка — оба похожих понятия, но бык — крупное домашнее "
            "животное, мужская особь коровы, сильное с рогами, а утка — "
            "водоплавающая птица с перепончатыми лапами и плотным "
            "оперением, которое не пропускает воду.",
        frozenset(("бык", "хомяк")): "Бык и Хомяк — оба похожих понятия, но бык — крупное домашнее "
            "животное, мужская особь коровы, сильное с рогами, а хомяк — "
            "маленький пушистый домашний грызун, который набивает щёки "
            "запасами еды.",
        frozenset(("бык", "цыплёнок")): "Бык и Цыплёнок — оба похожих понятия, но бык — крупное "
            "домашнее животное, мужская особь коровы, сильное с рогами, а "
            "цыплёнок — маленький птенец курицы, вылупившийся из яйца.",
        frozenset(("волк", "бык")): "Волк и Бык — оба похожих понятия, но волк — хищное "
            "млекопитающее семейства псовых, живущее стаями и охотящееся "
            "сообща, а бык — крупное домашнее животное, мужская особь "
            "коровы, сильное с рогами.",
        frozenset(("тигр", "бык")): "Тигр и Бык — оба похожих понятия, но тигр — крупный хищный "
            "кот с полосатым окрасом, живущий в Азии и охотящийся в "
            "одиночку, а бык — крупное домашнее животное, мужская особь "
            "коровы, сильное с рогами.",
        frozenset(("бык", "кролик")): "Бык и Кролик — оба похожих понятия, но бык — крупное "
            "домашнее животное, мужская особь коровы, сильное с рогами, а "
            "кролик — пушистый домашний зверёк с длинными ушами, живёт в "
            "норе или клетке.",
        frozenset(("бык", "медведь")): "Бык и Медведь — оба похожих понятия, но бык — крупное "
            "домашнее животное, мужская особь коровы, сильное с рогами, а "
            "медведь — крупное всеядное млекопитающее семейства медвежьих "
            "с мощным телом и лапами.",
        frozenset(("бык", "мышь")): "Бык и Мышь — оба похожих понятия, но бык — крупное домашнее "
            "животное, мужская особь коровы, сильное с рогами, а мышь — "
            "маленький юркий грызун с острым носом и длинным хвостом.",
        frozenset(("гусь", "бык")): "Гусь и Бык — оба похожих понятия, но гусь — крупная домашняя "
            "птица с длинной шеей, которая гогочет и щиплется, а бык — "
            "крупное домашнее животное, мужская особь коровы, сильное с "
            "рогами.",
        frozenset(("заяц", "бык")): "Заяц и Бык — оба похожих понятия, но заяц — травоядный "
            "зверёк с длинными ушами, сильными задними лапами и быстрым "
            "бегом, умеющий прыгать и менять окраску, а бык — крупное "
            "домашнее животное, мужская особь коровы, сильное с рогами.",
        frozenset(("индюк", "бык")): "Индюк и Бык — оба похожих понятия, но индюк — крупная "
            "домашняя птица с веерообразным хвостом и бурым оперением, а "
            "бык — крупное домашнее животное, мужская особь коровы, "
            "сильное с рогами.",
        frozenset(("лиса", "бык")): "Лиса и Бык — оба похожих понятия, но лиса — хищный зверь с "
            "густым рыжим мехом и пушистым хвостом, известный хитростью и "
            "умением охотиться, а бык — крупное домашнее животное, "
            "мужская особь коровы, сильное с рогами.",
        frozenset(("петух", "бык")): "Петух и Бык — оба похожих понятия, но петух — домашняя "
            "птица-самец курицы с красным гребнем, который кукарекает "
            "утром, а бык — крупное домашнее животное, мужская особь "
            "коровы, сильное с рогами.",
        frozenset(("свинья", "бык")): "Свинья и Бык — оба похожих понятия, но свинья — домашнее "
            "животное с толстой кожей и короткими ногами, всеядное, "
            "разводимое для мяса и сала, а бык — крупное домашнее "
            "животное, мужская особь коровы, сильное с рогами.",
        frozenset(("собака", "бык")): "Собака и Бык — оба похожих понятия, но собака — домашнее "
            "хищное млекопитающее семейства псовых, одомашненное "
            "человеком одним из первых, а бык — крупное домашнее "
            "животное, мужская особь коровы, сильное с рогами.",
        frozenset(("волк", "слон")): "Волк и Слон — оба похожих понятия, но волк — хищное "
            "млекопитающее семейства псовых, живущее стаями и охотящееся "
            "сообща, а слон — крупное травоядное млекопитающее с хоботом "
            "и бивнями, которое живёт стадами в Африке и Азии.",
        frozenset(("корова", "слон")): "Корова и Слон — оба похожих понятия, но корова — крупное "
            "домашнее животное, которое даёт молоко и мясо, питается "
            "травой и переваривает её в нескольких желудках, а слон — "
            "крупное травоядное млекопитающее с хоботом и бивнями, "
            "которое живёт стадами в Африке и Азии.",
        frozenset(("кот", "слон")): "Кот и Слон — оба похожих понятия, но кот — домашнее животное "
            "с мягкой шерстью, усами и когтями, а слон — крупное "
            "травоядное млекопитающее с хоботом и бивнями, которое живёт "
            "стадами в Африке и Азии.",
        frozenset(("кошка", "слон")): "Кошка и Слон — оба похожих понятия, но кошка — домашнее "
            "хищное млекопитающее семейства кошачьих, одомашненное ради "
            "ловли грызунов и как компаньон, а слон — крупное травоядное "
            "млекопитающее с хоботом и бивнями, которое живёт стадами в "
            "Африке и Азии.",
        frozenset(("крыса", "слон")): "Крыса и Слон — оба похожих понятия, но крыса — грызун "
            "крупнее мыши, с умными глазами и длинным хвостом, а слон — "
            "крупное травоядное млекопитающее с хоботом и бивнями, "
            "которое живёт стадами в Африке и Азии.",
        frozenset(("курица", "слон")): "Курица и Слон — оба похожих понятия, но курица — домашняя "
            "птица, которую разводят ради яиц и мяса; клюёт зёрна и "
            "насекомых, а слон — крупное травоядное млекопитающее с "
            "хоботом и бивнями, которое живёт стадами в Африке и Азии.",
        frozenset(("лебедь", "слон")): "Лебедь и Слон — оба похожих понятия, но лебедь — большая "
            "белая водоплавающая птица с длинной шеей, а слон — крупное "
            "травоядное млекопитающее с хоботом и бивнями, которое живёт "
            "стадами в Африке и Азии.",
        frozenset(("лев", "слон")): "Лев и Слон — оба похожих понятия, но лев — крупный хищный "
            "кот, живущий прайдом в Африке; самцы отличаются гривой, а "
            "слон — крупное травоядное млекопитающее с хоботом и бивнями, "
            "которое живёт стадами в Африке и Азии.",
        frozenset(("обезьяна", "слон")): "Обезьяна и Слон — оба похожих понятия, но обезьяна — "
            "млекопитающее из отряда приматов с цепкими лапами, острым "
            "зрением и развитым мозгом, а слон — крупное травоядное "
            "млекопитающее с хоботом и бивнями, которое живёт стадами в "
            "Африке и Азии.",
        frozenset(("заяц", "слон")): "Заяц и Слон — оба похожих понятия, но заяц — травоядный "
            "зверёк с длинными ушами, сильными задними лапами и быстрым "
            "бегом, умеющий прыгать и менять окраску, а слон — крупное "
            "травоядное млекопитающее с хоботом и бивнями, которое живёт "
            "стадами в Африке и Азии.",
        frozenset(("медведь", "слон")): "Медведь и Слон — оба похожих понятия, но медведь — крупное "
            "всеядное млекопитающее семейства медвежьих с мощным телом и "
            "лапами, а слон — крупное травоядное млекопитающее с хоботом "
            "и бивнями, которое живёт стадами в Африке и Азии.",
        frozenset(("слон", "гусь")): "Слон и Гусь — оба похожих понятия, но слон — крупное "
            "травоядное млекопитающее с хоботом и бивнями, которое живёт "
            "стадами в Африке и Азии, а гусь — крупная домашняя птица с "
            "длинной шеей, которая гогочет и щиплется.",
        frozenset(("слон", "индюк")): "Слон и Индюк — оба похожих понятия, но слон — крупное "
            "травоядное млекопитающее с хоботом и бивнями, которое живёт "
            "стадами в Африке и Азии, а индюк — крупная домашняя птица с "
            "веерообразным хвостом и бурым оперением.",
        frozenset(("слон", "кролик")): "Слон и Кролик — оба похожих понятия, но слон — крупное "
            "травоядное млекопитающее с хоботом и бивнями, которое живёт "
            "стадами в Африке и Азии, а кролик — пушистый домашний зверёк "
            "с длинными ушами, живёт в норе или клетке.",
        frozenset(("слон", "лиса")): "Слон и Лиса — оба похожих понятия, но слон — крупное "
            "травоядное млекопитающее с хоботом и бивнями, которое живёт "
            "стадами в Африке и Азии, а лиса — хищный зверь с густым "
            "рыжим мехом и пушистым хвостом, известный хитростью и "
            "умением охотиться.",
        frozenset(("слон", "мышь")): "Слон и Мышь — оба похожих понятия, но слон — крупное "
            "травоядное млекопитающее с хоботом и бивнями, которое живёт "
            "стадами в Африке и Азии, а мышь — маленький юркий грызун с "
            "острым носом и длинным хвостом.",
        frozenset(("слон", "петух")): "Слон и Петух — оба похожих понятия, но слон — крупное "
            "травоядное млекопитающее с хоботом и бивнями, которое живёт "
            "стадами в Африке и Азии, а петух — домашняя птица-самец "
            "курицы с красным гребнем, который кукарекает утром.",
        frozenset(("слон", "свинья")): "Слон и Свинья — оба похожих понятия, но слон — крупное "
            "травоядное млекопитающее с хоботом и бивнями, которое живёт "
            "стадами в Африке и Азии, а свинья — домашнее животное с "
            "толстой кожей и короткими ногами, всеядное, разводимое для "
            "мяса и сала.",
        frozenset(("слон", "селезень")): "Слон и Селезень — оба похожих понятия, но слон — крупное "
            "травоядное млекопитающее с хоботом и бивнями, которое живёт "
            "стадами в Африке и Азии, а селезень — самец утки с ярким "
            "оперением.",
        frozenset(("слон", "собака")): "Слон и Собака — оба похожих понятия, но слон — крупное "
            "травоядное млекопитающее с хоботом и бивнями, которое живёт "
            "стадами в Африке и Азии, а собака — домашнее хищное "
            "млекопитающее семейства псовых, одомашненное человеком одним "
            "из первых.",
        frozenset(("слон", "утка")): "Слон и Утка — оба похожих понятия, но слон — крупное "
            "травоядное млекопитающее с хоботом и бивнями, которое живёт "
            "стадами в Африке и Азии, а утка — водоплавающая птица с "
            "перепончатыми лапами и плотным оперением, которое не "
            "пропускает воду.",
        frozenset(("хомяк", "слон")): "Хомяк и Слон — оба похожих понятия, но хомяк — маленький "
            "пушистый домашний грызун, который набивает щёки запасами "
            "еды, а слон — крупное травоядное млекопитающее с хоботом и "
            "бивнями, которое живёт стадами в Африке и Азии.",
        frozenset(("цыплёнок", "слон")): "Цыплёнок и Слон — оба похожих понятия, но цыплёнок — "
            "маленький птенец курицы, вылупившийся из яйца, а слон — "
            "крупное травоядное млекопитающее с хоботом и бивнями, "
            "которое живёт стадами в Африке и Азии.",
        frozenset(("арфа", "гобой")): "Арфа и Гобой — оба похожих понятия, но арфа — струнный "
            "музыкальный инструмент треугольной формы с натянутыми "
            "струнами, а гобой — деревянный духовой музыкальный "
            "инструмент с двойным язычком и нежным звуком.",
        frozenset(("арфа", "контрабас")): "Арфа и Контрабас — оба похожих понятия, но арфа — струнный "
            "музыкальный инструмент треугольной формы с натянутыми "
            "струнами, а контрабас — самый большой смычковый струнный "
            "инструмент с низким звуком.",
        frozenset(("бегемот", "курица")): "Бегемот и Курица — оба похожих понятия, но бегемот — крупное "
            "толстокожее животное, которое живёт в реках и любит воду, а "
            "курица — домашняя птица, которую разводят ради яиц и мяса; "
            "клюёт зёрна и насекомых.",
        frozenset(("белка", "бегемот")): "Белка и Бегемот — оба похожих понятия, но белка — прыгающее "
            "по деревьям животное с пушистым хвостом, которое грызёт "
            "орехи, а бегемот — крупное толстокожее животное, которое "
            "живёт в реках и любит воду.",
        frozenset(("виолончель", "гобой")): "Виолончель и Гобой — оба похожих понятия, но виолончель — "
            "струнный смычковый музыкальный инструмент, на котором играют "
            "сидя, а гобой — деревянный духовой музыкальный инструмент с "
            "двойным язычком и нежным звуком.",
        frozenset(("бегемот", "волк")): "Бегемот и Волк — оба похожих понятия, но бегемот — крупное "
            "толстокожее животное, которое живёт в реках и любит воду, а "
            "волк — хищное млекопитающее семейства псовых, живущее стаями "
            "и охотящееся сообща.",
        frozenset(("бегемот", "гусь")): "Бегемот и Гусь — оба похожих понятия, но бегемот — крупное "
            "толстокожее животное, которое живёт в реках и любит воду, а "
            "гусь — крупная домашняя птица с длинной шеей, которая "
            "гогочет и щиплется.",
        frozenset(("бегемот", "заяц")): "Бегемот и Заяц — оба похожих понятия, но бегемот — крупное "
            "толстокожее животное, которое живёт в реках и любит воду, а "
            "заяц — травоядный зверёк с длинными ушами, сильными задними "
            "лапами и быстрым бегом, умеющий прыгать и менять окраску.",
        frozenset(("бегемот", "индюк")): "Бегемот и Индюк — оба похожих понятия, но бегемот — крупное "
            "толстокожее животное, которое живёт в реках и любит воду, а "
            "индюк — крупная домашняя птица с веерообразным хвостом и "
            "бурым оперением.",
        frozenset(("бегемот", "корова")): "Бегемот и Корова — оба похожих понятия, но бегемот — крупное "
            "толстокожее животное, которое живёт в реках и любит воду, а "
            "корова — крупное домашнее животное, которое даёт молоко и "
            "мясо, питается травой и переваривает её в нескольких "
            "желудках.",
        frozenset(("бегемот", "кот")): "Бегемот и Кот — оба похожих понятия, но бегемот — крупное "
            "толстокожее животное, которое живёт в реках и любит воду, а "
            "кот — домашнее животное с мягкой шерстью, усами и когтями.",
        frozenset(("бегемот", "кошка")): "Бегемот и Кошка — оба похожих понятия, но бегемот — крупное "
            "толстокожее животное, которое живёт в реках и любит воду, а "
            "кошка — домашнее хищное млекопитающее семейства кошачьих, "
            "одомашненное ради ловли грызунов и как компаньон.",
        frozenset(("бегемот", "кролик")): "Бегемот и Кролик — оба похожих понятия, но бегемот — крупное "
            "толстокожее животное, которое живёт в реках и любит воду, а "
            "кролик — пушистый домашний зверёк с длинными ушами, живёт в "
            "норе или клетке.",
        frozenset(("бегемот", "крыса")): "Бегемот и Крыса — оба похожих понятия, но бегемот — крупное "
            "толстокожее животное, которое живёт в реках и любит воду, а "
            "крыса — грызун крупнее мыши, с умными глазами и длинным "
            "хвостом.",
        frozenset(("бегемот", "лебедь")): "Бегемот и Лебедь — оба похожих понятия, но бегемот — крупное "
            "толстокожее животное, которое живёт в реках и любит воду, а "
            "лебедь — большая белая водоплавающая птица с длинной шеей.",
        frozenset(("бегемот", "лев")): "Бегемот и Лев — оба похожих понятия, но бегемот — крупное "
            "толстокожее животное, которое живёт в реках и любит воду, а "
            "лев — крупный хищный кот, живущий прайдом в Африке; самцы "
            "отличаются гривой.",
        frozenset(("бегемот", "лиса")): "Бегемот и Лиса — оба похожих понятия, но бегемот — крупное "
            "толстокожее животное, которое живёт в реках и любит воду, а "
            "лиса — хищный зверь с густым рыжим мехом и пушистым хвостом, "
            "известный хитростью и умением охотиться.",
        frozenset(("бегемот", "медведь")): "Бегемот и Медведь — оба похожих понятия, но бегемот — "
            "крупное толстокожее животное, которое живёт в реках и любит "
            "воду, а медведь — крупное всеядное млекопитающее семейства "
            "медвежьих с мощным телом и лапами.",
        frozenset(("бегемот", "мышь")): "Бегемот и Мышь — оба похожих понятия, но бегемот — крупное "
            "толстокожее животное, которое живёт в реках и любит воду, а "
            "мышь — маленький юркий грызун с острым носом и длинным "
            "хвостом.",
        frozenset(("бегемот", "обезьяна")): "Бегемот и Обезьяна — оба похожих понятия, но бегемот — "
            "крупное толстокожее животное, которое живёт в реках и любит "
            "воду, а обезьяна — млекопитающее из отряда приматов с "
            "цепкими лапами, острым зрением и развитым мозгом.",
        frozenset(("бегемот", "петух")): "Бегемот и Петух — оба похожих понятия, но бегемот — крупное "
            "толстокожее животное, которое живёт в реках и любит воду, а "
            "петух — домашняя птица-самец курицы с красным гребнем, "
            "который кукарекает утром.",
        frozenset(("бегемот", "свинья")): "Бегемот и Свинья — оба похожих понятия, но бегемот — крупное "
            "толстокожее животное, которое живёт в реках и любит воду, а "
            "свинья — домашнее животное с толстой кожей и короткими "
            "ногами, всеядное, разводимое для мяса и сала.",
        frozenset(("бегемот", "селезень")): "Бегемот и Селезень — оба похожих понятия, но бегемот — "
            "крупное толстокожее животное, которое живёт в реках и любит "
            "воду, а селезень — самец утки с ярким оперением.",
        frozenset(("бегемот", "собака")): "Бегемот и Собака — оба похожих понятия, но бегемот — крупное "
            "толстокожее животное, которое живёт в реках и любит воду, а "
            "собака — домашнее хищное млекопитающее семейства псовых, "
            "одомашненное человеком одним из первых.",
        frozenset(("бегемот", "тигр")): "Бегемот и Тигр — оба похожих понятия, но бегемот — крупное "
            "толстокожее животное, которое живёт в реках и любит воду, а "
            "тигр — крупный хищный кот с полосатым окрасом, живущий в "
            "Азии и охотящийся в одиночку.",
        frozenset(("утка", "бегемот")): "Утка и Бегемот — оба похожих понятия, но утка — "
            "водоплавающая птица с перепончатыми лапами и плотным "
            "оперением, которое не пропускает воду, а бегемот — крупное "
            "толстокожее животное, которое живёт в реках и любит воду.",
        frozenset(("хомяк", "бегемот")): "Хомяк и Бегемот — оба похожих понятия, но хомяк — маленький "
            "пушистый домашний грызун, который набивает щёки запасами "
            "еды, а бегемот — крупное толстокожее животное, которое живёт "
            "в реках и любит воду.",
        frozenset(("цыплёнок", "бегемот")): "Цыплёнок и Бегемот — оба похожих понятия, но цыплёнок — "
            "маленький птенец курицы, вылупившийся из яйца, а бегемот — "
            "крупное толстокожее животное, которое живёт в реках и любит "
            "воду.",
        frozenset(("гитара", "гобой")): "Гитара и Гобой — оба похожих понятия, но гитара — струнный "
            "инструмент с корпусом-резонатором и грифом с ладами, а гобой "
            "— деревянный духовой музыкальный инструмент с двойным "
            "язычком и нежным звуком.",
        frozenset(("гобой", "рояль")): "Гобой и Рояль — оба похожих понятия, но гобой — деревянный "
            "духовой музыкальный инструмент с двойным язычком и нежным "
            "звуком, а рояль — большой клавишный музыкальный инструмент с "
            "длинными струнами внутри.",
        frozenset(("гобой", "фортепиано")): "Гобой и Фортепиано — оба похожих понятия, но гобой — "
            "деревянный духовой музыкальный инструмент с двойным язычком "
            "и нежным звуком, а фортепиано — клавишный музыкальный "
            "инструмент с молоточками по струнам, на котором играют в "
            "концертах.",
        frozenset(("гитара", "контрабас")): "Гитара и Контрабас — оба похожих понятия, но гитара — "
            "струнный инструмент с корпусом-резонатором и грифом с "
            "ладами, а контрабас — самый большой смычковый струнный "
            "инструмент с низким звуком.",
        frozenset(("гобой", "контрабас")): "Гобой и Контрабас — оба похожих понятия, но гобой — "
            "деревянный духовой музыкальный инструмент с двойным язычком "
            "и нежным звуком, а контрабас — самый большой смычковый "
            "струнный инструмент с низким звуком.",
        frozenset(("контрабас", "рояль")): "Контрабас и Рояль — оба похожих понятия, но контрабас — "
            "самый большой смычковый струнный инструмент с низким звуком, "
            "а рояль — большой клавишный музыкальный инструмент с "
            "длинными струнами внутри.",
        frozenset(("контрабас", "скрипка")): "Контрабас и Скрипка — оба похожих понятия, но контрабас — "
            "самый большой смычковый струнный инструмент с низким звуком, "
            "а скрипка — струнный смычковый музыкальный инструмент, на "
            "котором играют, ведя смычком по струнам.",
        frozenset(("фортепиано", "контрабас")): "Фортепиано и Контрабас — оба похожих понятия, но фортепиано "
            "— клавишный музыкальный инструмент с молоточками по струнам, "
            "на котором играют в концертах, а контрабас — самый большой "
            "смычковый струнный инструмент с низким звуком.",
        frozenset(("карась", "угорь")): "Карась и Угорь — оба похожих понятия, но карась — "
            "неприхотливая пресноводная рыба с округлым телом, а угорь — "
            "длинная змееподобная рыба.",
        frozenset(("карп", "угорь")): "Карп и Угорь — оба похожих понятия, но карп — крупная "
            "пресноводная рыба с толстым телом и крупной чешуёй, а угорь "
            "— длинная змееподобная рыба.",
        frozenset(("контрабас", "пианино")): "Контрабас и Пианино — оба похожих понятия, но контрабас — "
            "самый большой смычковый струнный инструмент с низким звуком, "
            "а пианино — клавишный музыкальный инструмент с "
            "внутриструнными молоточками; его ближайший родственник — "
            "рояль.",
        frozenset(("лещ", "угорь")): "Лещ и Угорь — оба похожих понятия, но лещ — пресноводная "
            "рыба с плоским высоким телом, а угорь — длинная змееподобная "
            "рыба.",
        frozenset(("окунь", "угорь")): "Окунь и Угорь — оба похожих понятия, но окунь — пресноводная "
            "рыба с колючим плавником и полосами на боку, а угорь — "
            "длинная змееподобная рыба.",
        frozenset(("судак", "угорь")): "Судак и Угорь — оба похожих понятия, но судак — хищная "
            "речная рыба с острыми зубами и удлинённым телом, а угорь — "
            "длинная змееподобная рыба.",
        frozenset(("угорь", "осётр")): "Угорь и Осётр — оба похожих понятия, но угорь — длинная "
            "змееподобная рыба, а осётр — крупная рыба, из икры которой "
            "делают чёрную икру.",
        frozenset(("угорь", "щука")): "Угорь и Щука — оба похожих понятия, но угорь — длинная "
            "змееподобная рыба, а щука — хищная пресноводная рыба с "
            "вытянутой мордой и острыми зубами.",
        frozenset(("аист", "жираф")): "Аист и Жираф — оба похожих понятия, но аист — крупная белая "
            "птица с длинными ногами и красным клювом, а жираф — самое "
            "высокое животное на земле с очень длинной шеей и пятнистой "
            "шкурой.",
        frozenset(("альбом", "ластик")): "Альбом и Ластик — оба похожих понятия, но альбом — сборник "
            "листов бумаги для рисования или хранения фото, а ластик — "
            "мягкий предмет, которым стирают карандашные надписи.",
        frozenset(("альбом", "линейка")): "Альбом и Линейка — оба похожих понятия, но альбом — сборник "
            "листов бумаги для рисования или хранения фото, а линейка — "
            "прямая планка с делениями для измерения длины и черчения "
            "прямых линий.",
        frozenset(("альбом", "циркуль")): "Альбом и Циркуль — оба похожих понятия, но альбом — сборник "
            "листов бумаги для рисования или хранения фото, а циркуль — "
            "инструмент с двумя ножками для черчения окружностей.",
        frozenset(("белка", "жираф")): "Белка и Жираф — оба похожих понятия, но белка — прыгающее по "
            "деревьям животное с пушистым хвостом, которое грызёт орехи, "
            "а жираф — самое высокое животное на земле с очень длинной "
            "шеей и пятнистой шкурой.",
        frozenset(("белка", "коза")): "Белка и Коза — оба похожих понятия, но белка — прыгающее по "
            "деревьям животное с пушистым хвостом, которое грызёт орехи, "
            "а коза — домашнее животное, которое даёт молоко и даёт "
            "шерсть, с рожками.",
        frozenset(("белка", "мышка")): "Белка и Мышка — оба похожих понятия, но белка — прыгающее по "
            "деревьям животное с пушистым хвостом, которое грызёт орехи, "
            "а мышка — небольшое устройство, которым управляют стрелкой "
            "на экране компьютера.",
        frozenset(("белка", "носорог")): "Белка и Носорог — оба похожих понятия, но белка — прыгающее "
            "по деревьям животное с пушистым хвостом, которое грызёт "
            "орехи, а носорог — крупное животное с толстой кожей и рогом "
            "на носу.",
        frozenset(("белка", "птица")): "Белка и Птица — оба похожих понятия, но белка — прыгающее по "
            "деревьям животное с пушистым хвостом, которое грызёт орехи, "
            "а птица — позвоночное животное с перьями и клювом, "
            "большинство видов летает и откладывает яйца.",
        frozenset(("бык", "жираф")): "Бык и Жираф — оба похожих понятия, но бык — крупное домашнее "
            "животное, мужская особь коровы, сильное с рогами, а жираф — "
            "самое высокое животное на земле с очень длинной шеей и "
            "пятнистой шкурой.",
        frozenset(("бык", "коза")): "Бык и Коза — оба похожих понятия, но бык — крупное домашнее "
            "животное, мужская особь коровы, сильное с рогами, а коза — "
            "домашнее животное, которое даёт молоко и даёт шерсть, с "
            "рожками.",
        frozenset(("бык", "мышка")): "Бык и Мышка — оба похожих понятия, но бык — крупное домашнее "
            "животное, мужская особь коровы, сильное с рогами, а мышка — "
            "небольшое устройство, которым управляют стрелкой на экране "
            "компьютера.",
        frozenset(("бык", "носорог")): "Бык и Носорог — оба похожих понятия, но бык — крупное "
            "домашнее животное, мужская особь коровы, сильное с рогами, а "
            "носорог — крупное животное с толстой кожей и рогом на носу.",
        frozenset(("бык", "птица")): "Бык и Птица — оба похожих понятия, но бык — крупное домашнее "
            "животное, мужская особь коровы, сильное с рогами, а птица — "
            "позвоночное животное с перьями и клювом, большинство видов "
            "летает и откладывает яйца.",
        frozenset(("волк", "жираф")): "Волк и Жираф — оба похожих понятия, но волк — хищное "
            "млекопитающее семейства псовых, живущее стаями и охотящееся "
            "сообща, а жираф — самое высокое животное на земле с очень "
            "длинной шеей и пятнистой шкурой.",
        frozenset(("волк", "коза")): "Волк и Коза — оба похожих понятия, но волк — хищное "
            "млекопитающее семейства псовых, живущее стаями и охотящееся "
            "сообща, а коза — домашнее животное, которое даёт молоко и "
            "даёт шерсть, с рожками.",
        frozenset(("волк", "мышка")): "Волк и Мышка — оба похожих понятия, но волк — хищное "
            "млекопитающее семейства псовых, живущее стаями и охотящееся "
            "сообща, а мышка — небольшое устройство, которым управляют "
            "стрелкой на экране компьютера.",
        frozenset(("волк", "носорог")): "Волк и Носорог — оба похожих понятия, но волк — хищное "
            "млекопитающее семейства псовых, живущее стаями и охотящееся "
            "сообща, а носорог — крупное животное с толстой кожей и рогом "
            "на носу.",
        frozenset(("аист", "носорог")): "Аист и Носорог — оба похожих понятия, но аист — крупная "
            "белая птица с длинными ногами и красным клювом, а носорог — "
            "крупное животное с толстой кожей и рогом на носу.",
        frozenset(("жираф", "гусь")): "Жираф и Гусь — оба похожих понятия, но жираф — самое высокое "
            "животное на земле с очень длинной шеей и пятнистой шкурой, а "
            "гусь — крупная домашняя птица с длинной шеей, которая "
            "гогочет и щиплется.",
        frozenset(("жираф", "мышь")): "Жираф и Мышь — оба похожих понятия, но жираф — самое высокое "
            "животное на земле с очень длинной шеей и пятнистой шкурой, а "
            "мышь — маленький юркий грызун с острым носом и длинным "
            "хвостом.",
        frozenset(("жираф", "свинья")): "Жираф и Свинья — оба похожих понятия, но жираф — самое "
            "высокое животное на земле с очень длинной шеей и пятнистой "
            "шкурой, а свинья — домашнее животное с толстой кожей и "
            "короткими ногами, всеядное, разводимое для мяса и сала.",
        frozenset(("жираф", "селезень")): "Жираф и Селезень — оба похожих понятия, но жираф — самое "
            "высокое животное на земле с очень длинной шеей и пятнистой "
            "шкурой, а селезень — самец утки с ярким оперением.",
        frozenset(("жираф", "собака")): "Жираф и Собака — оба похожих понятия, но жираф — самое "
            "высокое животное на земле с очень длинной шеей и пятнистой "
            "шкурой, а собака — домашнее хищное млекопитающее семейства "
            "псовых, одомашненное человеком одним из первых.",
        frozenset(("жираф", "утка")): "Жираф и Утка — оба похожих понятия, но жираф — самое высокое "
            "животное на земле с очень длинной шеей и пятнистой шкурой, а "
            "утка — водоплавающая птица с перепончатыми лапами и плотным "
            "оперением, которое не пропускает воду.",
        frozenset(("жираф", "хомяк")): "Жираф и Хомяк — оба похожих понятия, но жираф — самое "
            "высокое животное на земле с очень длинной шеей и пятнистой "
            "шкурой, а хомяк — маленький пушистый домашний грызун, "
            "который набивает щёки запасами еды.",
        frozenset(("заяц", "жираф")): "Заяц и Жираф — оба похожих понятия, но заяц — травоядный "
            "зверёк с длинными ушами, сильными задними лапами и быстрым "
            "бегом, умеющий прыгать и менять окраску, а жираф — самое "
            "высокое животное на земле с очень длинной шеей и пятнистой "
            "шкурой.",
        frozenset(("индюк", "жираф")): "Индюк и Жираф — оба похожих понятия, но индюк — крупная "
            "домашняя птица с веерообразным хвостом и бурым оперением, а "
            "жираф — самое высокое животное на земле с очень длинной шеей "
            "и пятнистой шкурой.",
        frozenset(("корова", "жираф")): "Корова и Жираф — оба похожих понятия, но корова — крупное "
            "домашнее животное, которое даёт молоко и мясо, питается "
            "травой и переваривает её в нескольких желудках, а жираф — "
            "самое высокое животное на земле с очень длинной шеей и "
            "пятнистой шкурой.",
        frozenset(("кот", "жираф")): "Кот и Жираф — оба похожих понятия, но кот — домашнее "
            "животное с мягкой шерстью, усами и когтями, а жираф — самое "
            "высокое животное на земле с очень длинной шеей и пятнистой "
            "шкурой.",
        frozenset(("кошка", "жираф")): "Кошка и Жираф — оба похожих понятия, но кошка — домашнее "
            "хищное млекопитающее семейства кошачьих, одомашненное ради "
            "ловли грызунов и как компаньон, а жираф — самое высокое "
            "животное на земле с очень длинной шеей и пятнистой шкурой.",
        frozenset(("кролик", "жираф")): "Кролик и Жираф — оба похожих понятия, но кролик — пушистый "
            "домашний зверёк с длинными ушами, живёт в норе или клетке, а "
            "жираф — самое высокое животное на земле с очень длинной шеей "
            "и пятнистой шкурой.",
        frozenset(("крыса", "жираф")): "Крыса и Жираф — оба похожих понятия, но крыса — грызун "
            "крупнее мыши, с умными глазами и длинным хвостом, а жираф — "
            "самое высокое животное на земле с очень длинной шеей и "
            "пятнистой шкурой.",
        frozenset(("курица", "жираф")): "Курица и Жираф — оба похожих понятия, но курица — домашняя "
            "птица, которую разводят ради яиц и мяса; клюёт зёрна и "
            "насекомых, а жираф — самое высокое животное на земле с очень "
            "длинной шеей и пятнистой шкурой.",
        frozenset(("лебедь", "жираф")): "Лебедь и Жираф — оба похожих понятия, но лебедь — большая "
            "белая водоплавающая птица с длинной шеей, а жираф — самое "
            "высокое животное на земле с очень длинной шеей и пятнистой "
            "шкурой.",
        frozenset(("лев", "жираф")): "Лев и Жираф — оба похожих понятия, но лев — крупный хищный "
            "кот, живущий прайдом в Африке; самцы отличаются гривой, а "
            "жираф — самое высокое животное на земле с очень длинной шеей "
            "и пятнистой шкурой.",
        frozenset(("лиса", "жираф")): "Лиса и Жираф — оба похожих понятия, но лиса — хищный зверь с "
            "густым рыжим мехом и пушистым хвостом, известный хитростью и "
            "умением охотиться, а жираф — самое высокое животное на земле "
            "с очень длинной шеей и пятнистой шкурой.",
        frozenset(("медведь", "жираф")): "Медведь и Жираф — оба похожих понятия, но медведь — крупное "
            "всеядное млекопитающее семейства медвежьих с мощным телом и "
            "лапами, а жираф — самое высокое животное на земле с очень "
            "длинной шеей и пятнистой шкурой.",
        frozenset(("жираф", "обезьяна")): "Жираф и Обезьяна — оба похожих понятия, но жираф — самое "
            "высокое животное на земле с очень длинной шеей и пятнистой "
            "шкурой, а обезьяна — млекопитающее из отряда приматов с "
            "цепкими лапами, острым зрением и развитым мозгом.",
        frozenset(("жираф", "петух")): "Жираф и Петух — оба похожих понятия, но жираф — самое "
            "высокое животное на земле с очень длинной шеей и пятнистой "
            "шкурой, а петух — домашняя птица-самец курицы с красным "
            "гребнем, который кукарекает утром.",
        frozenset(("жираф", "цыплёнок")): "Жираф и Цыплёнок — оба похожих понятия, но жираф — самое "
            "высокое животное на земле с очень длинной шеей и пятнистой "
            "шкурой, а цыплёнок — маленький птенец курицы, вылупившийся "
            "из яйца.",
        frozenset(("тигр", "жираф")): "Тигр и Жираф — оба похожих понятия, но тигр — крупный хищный "
            "кот с полосатым окрасом, живущий в Азии и охотящийся в "
            "одиночку, а жираф — самое высокое животное на земле с очень "
            "длинной шеей и пятнистой шкурой.",
        frozenset(("гусь", "носорог")): "Гусь и Носорог — оба похожих понятия, но гусь — крупная "
            "домашняя птица с длинной шеей, которая гогочет и щиплется, а "
            "носорог — крупное животное с толстой кожей и рогом на носу.",
        frozenset(("лебедь", "носорог")): "Лебедь и Носорог — оба похожих понятия, но лебедь — большая "
            "белая водоплавающая птица с длинной шеей, а носорог — "
            "крупное животное с толстой кожей и рогом на носу.",
        frozenset(("лев", "носорог")): "Лев и Носорог — оба похожих понятия, но лев — крупный хищный "
            "кот, живущий прайдом в Африке; самцы отличаются гривой, а "
            "носорог — крупное животное с толстой кожей и рогом на носу.",
        frozenset(("лиса", "носорог")): "Лиса и Носорог — оба похожих понятия, но лиса — хищный зверь "
            "с густым рыжим мехом и пушистым хвостом, известный хитростью "
            "и умением охотиться, а носорог — крупное животное с толстой "
            "кожей и рогом на носу.",
        frozenset(("медведь", "носорог")): "Медведь и Носорог — оба похожих понятия, но медведь — "
            "крупное всеядное млекопитающее семейства медвежьих с мощным "
            "телом и лапами, а носорог — крупное животное с толстой кожей "
            "и рогом на носу.",
        frozenset(("носорог", "заяц")): "Носорог и Заяц — оба похожих понятия, но носорог — крупное "
            "животное с толстой кожей и рогом на носу, а заяц — "
            "травоядный зверёк с длинными ушами, сильными задними лапами "
            "и быстрым бегом, умеющий прыгать и менять окраску.",
        frozenset(("носорог", "индюк")): "Носорог и Индюк — оба похожих понятия, но носорог — крупное "
            "животное с толстой кожей и рогом на носу, а индюк — крупная "
            "домашняя птица с веерообразным хвостом и бурым оперением.",
        frozenset(("носорог", "корова")): "Носорог и Корова — оба похожих понятия, но носорог — крупное "
            "животное с толстой кожей и рогом на носу, а корова — крупное "
            "домашнее животное, которое даёт молоко и мясо, питается "
            "травой и переваривает её в нескольких желудках.",
        frozenset(("носорог", "кот")): "Носорог и Кот — оба похожих понятия, но носорог — крупное "
            "животное с толстой кожей и рогом на носу, а кот — домашнее "
            "животное с мягкой шерстью, усами и когтями.",
        frozenset(("носорог", "кошка")): "Носорог и Кошка — оба похожих понятия, но носорог — крупное "
            "животное с толстой кожей и рогом на носу, а кошка — домашнее "
            "хищное млекопитающее семейства кошачьих, одомашненное ради "
            "ловли грызунов и как компаньон.",
        frozenset(("носорог", "кролик")): "Носорог и Кролик — оба похожих понятия, но носорог — крупное "
            "животное с толстой кожей и рогом на носу, а кролик — "
            "пушистый домашний зверёк с длинными ушами, живёт в норе или "
            "клетке.",
        frozenset(("носорог", "крыса")): "Носорог и Крыса — оба похожих понятия, но носорог — крупное "
            "животное с толстой кожей и рогом на носу, а крыса — грызун "
            "крупнее мыши, с умными глазами и длинным хвостом.",
        frozenset(("носорог", "курица")): "Носорог и Курица — оба похожих понятия, но носорог — крупное "
            "животное с толстой кожей и рогом на носу, а курица — "
            "домашняя птица, которую разводят ради яиц и мяса; клюёт "
            "зёрна и насекомых.",
        frozenset(("носорог", "мышь")): "Носорог и Мышь — оба похожих понятия, но носорог — крупное "
            "животное с толстой кожей и рогом на носу, а мышь — маленький "
            "юркий грызун с острым носом и длинным хвостом.",
        frozenset(("носорог", "свинья")): "Носорог и Свинья — оба похожих понятия, но носорог — крупное "
            "животное с толстой кожей и рогом на носу, а свинья — "
            "домашнее животное с толстой кожей и короткими ногами, "
            "всеядное, разводимое для мяса и сала.",
        frozenset(("носорог", "селезень")): "Носорог и Селезень — оба похожих понятия, но носорог — "
            "крупное животное с толстой кожей и рогом на носу, а селезень "
            "— самец утки с ярким оперением.",
        frozenset(("носорог", "петух")): "Носорог и Петух — оба похожих понятия, но носорог — крупное "
            "животное с толстой кожей и рогом на носу, а петух — домашняя "
            "птица-самец курицы с красным гребнем, который кукарекает "
            "утром.",
        frozenset(("носорог", "утка")): "Носорог и Утка — оба похожих понятия, но носорог — крупное "
            "животное с толстой кожей и рогом на носу, а утка — "
            "водоплавающая птица с перепончатыми лапами и плотным "
            "оперением, которое не пропускает воду.",
        frozenset(("обезьяна", "носорог")): "Обезьяна и Носорог — оба похожих понятия, но обезьяна — "
            "млекопитающее из отряда приматов с цепкими лапами, острым "
            "зрением и развитым мозгом, а носорог — крупное животное с "
            "толстой кожей и рогом на носу.",
        frozenset(("собака", "носорог")): "Собака и Носорог — оба похожих понятия, но собака — домашнее "
            "хищное млекопитающее семейства псовых, одомашненное "
            "человеком одним из первых, а носорог — крупное животное с "
            "толстой кожей и рогом на носу.",
        frozenset(("тигр", "носорог")): "Тигр и Носорог — оба похожих понятия, но тигр — крупный "
            "хищный кот с полосатым окрасом, живущий в Азии и охотящийся "
            "в одиночку, а носорог — крупное животное с толстой кожей и "
            "рогом на носу.",
        frozenset(("хомяк", "носорог")): "Хомяк и Носорог — оба похожих понятия, но хомяк — маленький "
            "пушистый домашний грызун, который набивает щёки запасами "
            "еды, а носорог — крупное животное с толстой кожей и рогом на "
            "носу.",
        frozenset(("цыплёнок", "носорог")): "Цыплёнок и Носорог — оба похожих понятия, но цыплёнок — "
            "маленький птенец курицы, вылупившийся из яйца, а носорог — "
            "крупное животное с толстой кожей и рогом на носу.",
        frozenset(("бегемот", "коза")): "Бегемот и Коза — оба похожих понятия, но бегемот — крупное "
            "толстокожее животное, которое живёт в реках и любит воду, а "
            "коза — домашнее животное, которое даёт молоко и даёт шерсть, "
            "с рожками.",
        frozenset(("бегемот", "мышка")): "Бегемот и Мышка — оба похожих понятия, но бегемот — крупное "
            "толстокожее животное, которое живёт в реках и любит воду, а "
            "мышка — небольшое устройство, которым управляют стрелкой на "
            "экране компьютера.",
        frozenset(("гусь", "коза")): "Гусь и Коза — оба похожих понятия, но гусь — крупная "
            "домашняя птица с длинной шеей, которая гогочет и щиплется, а "
            "коза — домашнее животное, которое даёт молоко и даёт шерсть, "
            "с рожками.",
        frozenset(("гусь", "мышка")): "Гусь и Мышка — оба похожих понятия, но гусь — крупная "
            "домашняя птица с длинной шеей, которая гогочет и щиплется, а "
            "мышка — небольшое устройство, которым управляют стрелкой на "
            "экране компьютера.",
        frozenset(("жираф", "коза")): "Жираф и Коза — оба похожих понятия, но жираф — самое высокое "
            "животное на земле с очень длинной шеей и пятнистой шкурой, а "
            "коза — домашнее животное, которое даёт молоко и даёт шерсть, "
            "с рожками.",
        frozenset(("жираф", "мышка")): "Жираф и Мышка — оба похожих понятия, но жираф — самое "
            "высокое животное на земле с очень длинной шеей и пятнистой "
            "шкурой, а мышка — небольшое устройство, которым управляют "
            "стрелкой на экране компьютера.",
        frozenset(("коза", "заяц")): "Коза и Заяц — оба похожих понятия, но коза — домашнее "
            "животное, которое даёт молоко и даёт шерсть, с рожками, а "
            "заяц — травоядный зверёк с длинными ушами, сильными задними "
            "лапами и быстрым бегом, умеющий прыгать и менять окраску.",
        frozenset(("коза", "индюк")): "Коза и Индюк — оба похожих понятия, но коза — домашнее "
            "животное, которое даёт молоко и даёт шерсть, с рожками, а "
            "индюк — крупная домашняя птица с веерообразным хвостом и "
            "бурым оперением.",
        frozenset(("коза", "кот")): "Коза и Кот — оба похожих понятия, но коза — домашнее "
            "животное, которое даёт молоко и даёт шерсть, с рожками, а "
            "кот — домашнее животное с мягкой шерстью, усами и когтями.",
        frozenset(("коза", "кролик")): "Коза и Кролик — оба похожих понятия, но коза — домашнее "
            "животное, которое даёт молоко и даёт шерсть, с рожками, а "
            "кролик — пушистый домашний зверёк с длинными ушами, живёт в "
            "норе или клетке.",
        frozenset(("коза", "курица")): "Коза и Курица — оба похожих понятия, но коза — домашнее "
            "животное, которое даёт молоко и даёт шерсть, с рожками, а "
            "курица — домашняя птица, которую разводят ради яиц и мяса; "
            "клюёт зёрна и насекомых.",
        frozenset(("коза", "лев")): "Коза и Лев — оба похожих понятия, но коза — домашнее "
            "животное, которое даёт молоко и даёт шерсть, с рожками, а "
            "лев — крупный хищный кот, живущий прайдом в Африке; самцы "
            "отличаются гривой.",
        frozenset(("коза", "лиса")): "Коза и Лиса — оба похожих понятия, но коза — домашнее "
            "животное, которое даёт молоко и даёт шерсть, с рожками, а "
            "лиса — хищный зверь с густым рыжим мехом и пушистым хвостом, "
            "известный хитростью и умением охотиться.",
        frozenset(("коза", "мышь")): "Коза и Мышь — оба похожих понятия, но коза — домашнее "
            "животное, которое даёт молоко и даёт шерсть, с рожками, а "
            "мышь — маленький юркий грызун с острым носом и длинным "
            "хвостом.",
        frozenset(("коза", "носорог")): "Коза и Носорог — оба похожих понятия, но коза — домашнее "
            "животное, которое даёт молоко и даёт шерсть, с рожками, а "
            "носорог — крупное животное с толстой кожей и рогом на носу.",
        frozenset(("коза", "обезьяна")): "Коза и Обезьяна — оба похожих понятия, но коза — домашнее "
            "животное, которое даёт молоко и даёт шерсть, с рожками, а "
            "обезьяна — млекопитающее из отряда приматов с цепкими "
            "лапами, острым зрением и развитым мозгом.",
        frozenset(("коза", "петух")): "Коза и Петух — оба похожих понятия, но коза — домашнее "
            "животное, которое даёт молоко и даёт шерсть, с рожками, а "
            "петух — домашняя птица-самец курицы с красным гребнем, "
            "который кукарекает утром.",
        frozenset(("коза", "свинья")): "Коза и Свинья — оба похожих понятия, но коза — домашнее "
            "животное, которое даёт молоко и даёт шерсть, с рожками, а "
            "свинья — домашнее животное с толстой кожей и короткими "
            "ногами, всеядное, разводимое для мяса и сала.",
        frozenset(("коза", "селезень")): "Коза и Селезень — оба похожих понятия, но коза — домашнее "
            "животное, которое даёт молоко и даёт шерсть, с рожками, а "
            "селезень — самец утки с ярким оперением.",
        frozenset(("коза", "слон")): "Коза и Слон — оба похожих понятия, но коза — домашнее "
            "животное, которое даёт молоко и даёт шерсть, с рожками, а "
            "слон — крупное травоядное млекопитающее с хоботом и бивнями, "
            "которое живёт стадами в Африке и Азии.",
        frozenset(("коза", "утка")): "Коза и Утка — оба похожих понятия, но коза — домашнее "
            "животное, которое даёт молоко и даёт шерсть, с рожками, а "
            "утка — водоплавающая птица с перепончатыми лапами и плотным "
            "оперением, которое не пропускает воду.",
        frozenset(("корова", "мышка")): "Корова и Мышка — оба похожих понятия, но корова — крупное "
            "домашнее животное, которое даёт молоко и мясо, питается "
            "травой и переваривает её в нескольких желудках, а мышка — "
            "небольшое устройство, которым управляют стрелкой на экране "
            "компьютера.",
        frozenset(("кошка", "коза")): "Кошка и Коза — оба похожих понятия, но кошка — домашнее "
            "хищное млекопитающее семейства кошачьих, одомашненное ради "
            "ловли грызунов и как компаньон, а коза — домашнее животное, "
            "которое даёт молоко и даёт шерсть, с рожками.",
        frozenset(("кошка", "мышка")): "Кошка и Мышка — оба похожих понятия, но кошка — домашнее "
            "хищное млекопитающее семейства кошачьих, одомашненное ради "
            "ловли грызунов и как компаньон, а мышка — небольшое "
            "устройство, которым управляют стрелкой на экране компьютера.",
        frozenset(("крыса", "коза")): "Крыса и Коза — оба похожих понятия, но крыса — грызун "
            "крупнее мыши, с умными глазами и длинным хвостом, а коза — "
            "домашнее животное, которое даёт молоко и даёт шерсть, с "
            "рожками.",
        frozenset(("лебедь", "коза")): "Лебедь и Коза — оба похожих понятия, но лебедь — большая "
            "белая водоплавающая птица с длинной шеей, а коза — домашнее "
            "животное, которое даёт молоко и даёт шерсть, с рожками.",
        frozenset(("лебедь", "мышка")): "Лебедь и Мышка — оба похожих понятия, но лебедь — большая "
            "белая водоплавающая птица с длинной шеей, а мышка — "
            "небольшое устройство, которым управляют стрелкой на экране "
            "компьютера.",
        frozenset(("медведь", "коза")): "Медведь и Коза — оба похожих понятия, но медведь — крупное "
            "всеядное млекопитающее семейства медвежьих с мощным телом и "
            "лапами, а коза — домашнее животное, которое даёт молоко и "
            "даёт шерсть, с рожками.",
        frozenset(("медведь", "мышка")): "Медведь и Мышка — оба похожих понятия, но медведь — крупное "
            "всеядное млекопитающее семейства медвежьих с мощным телом и "
            "лапами, а мышка — небольшое устройство, которым управляют "
            "стрелкой на экране компьютера.",
        frozenset(("мышка", "заяц")): "Мышка и Заяц — оба похожих понятия, но мышка — небольшое "
            "устройство, которым управляют стрелкой на экране компьютера, "
            "а заяц — травоядный зверёк с длинными ушами, сильными "
            "задними лапами и быстрым бегом, умеющий прыгать и менять "
            "окраску.",
        frozenset(("мышка", "индюк")): "Мышка и Индюк — оба похожих понятия, но мышка — небольшое "
            "устройство, которым управляют стрелкой на экране компьютера, "
            "а индюк — крупная домашняя птица с веерообразным хвостом и "
            "бурым оперением.",
        frozenset(("мышка", "кот")): "Мышка и Кот — оба похожих понятия, но мышка — небольшое "
            "устройство, которым управляют стрелкой на экране компьютера, "
            "а кот — домашнее животное с мягкой шерстью, усами и когтями.",
        frozenset(("коза", "собака")): "Коза и Собака — оба похожих понятия, но коза — домашнее "
            "животное, которое даёт молоко и даёт шерсть, с рожками, а "
            "собака — домашнее хищное млекопитающее семейства псовых, "
            "одомашненное человеком одним из первых.",
        frozenset(("коза", "тигр")): "Коза и Тигр — оба похожих понятия, но коза — домашнее "
            "животное, которое даёт молоко и даёт шерсть, с рожками, а "
            "тигр — крупный хищный кот с полосатым окрасом, живущий в "
            "Азии и охотящийся в одиночку.",
        frozenset(("коза", "хомяк")): "Коза и Хомяк — оба похожих понятия, но коза — домашнее "
            "животное, которое даёт молоко и даёт шерсть, с рожками, а "
            "хомяк — маленький пушистый домашний грызун, который набивает "
            "щёки запасами еды.",
        frozenset(("коза", "цыплёнок")): "Коза и Цыплёнок — оба похожих понятия, но коза — домашнее "
            "животное, которое даёт молоко и даёт шерсть, с рожками, а "
            "цыплёнок — маленький птенец курицы, вылупившийся из яйца.",
        frozenset(("коза", "мышка")): "Коза и Мышка — оба похожих понятия, но коза — домашнее "
            "животное, которое даёт молоко и даёт шерсть, с рожками, а "
            "мышка — небольшое устройство, которым управляют стрелкой на "
            "экране компьютера.",
        frozenset(("курица", "мышка")): "Курица и Мышка — оба похожих понятия, но курица — домашняя "
            "птица, которую разводят ради яиц и мяса; клюёт зёрна и "
            "насекомых, а мышка — небольшое устройство, которым управляют "
            "стрелкой на экране компьютера.",
        frozenset(("лев", "мышка")): "Лев и Мышка — оба похожих понятия, но лев — крупный хищный "
            "кот, живущий прайдом в Африке; самцы отличаются гривой, а "
            "мышка — небольшое устройство, которым управляют стрелкой на "
            "экране компьютера.",
        frozenset(("лиса", "мышка")): "Лиса и Мышка — оба похожих понятия, но лиса — хищный зверь с "
            "густым рыжим мехом и пушистым хвостом, известный хитростью и "
            "умением охотиться, а мышка — небольшое устройство, которым "
            "управляют стрелкой на экране компьютера.",
        frozenset(("мышка", "кролик")): "Мышка и Кролик — оба похожих понятия, но мышка — небольшое "
            "устройство, которым управляют стрелкой на экране компьютера, "
            "а кролик — пушистый домашний зверёк с длинными ушами, живёт "
            "в норе или клетке.",
        frozenset(("мышка", "мышь")): "Мышка и Мышь — оба похожих понятия, но мышка — небольшое "
            "устройство, которым управляют стрелкой на экране компьютера, "
            "а мышь — маленький юркий грызун с острым носом и длинным "
            "хвостом.",
        frozenset(("мышка", "петух")): "Мышка и Петух — оба похожих понятия, но мышка — небольшое "
            "устройство, которым управляют стрелкой на экране компьютера, "
            "а петух — домашняя птица-самец курицы с красным гребнем, "
            "который кукарекает утром.",
        frozenset(("мышка", "собака")): "Мышка и Собака — оба похожих понятия, но мышка — небольшое "
            "устройство, которым управляют стрелкой на экране компьютера, "
            "а собака — домашнее хищное млекопитающее семейства псовых, "
            "одомашненное человеком одним из первых.",
        frozenset(("мышка", "утка")): "Мышка и Утка — оба похожих понятия, но мышка — небольшое "
            "устройство, которым управляют стрелкой на экране компьютера, "
            "а утка — водоплавающая птица с перепончатыми лапами и "
            "плотным оперением, которое не пропускает воду.",
        frozenset(("носорог", "мышка")): "Носорог и Мышка — оба похожих понятия, но носорог — крупное "
            "животное с толстой кожей и рогом на носу, а мышка — "
            "небольшое устройство, которым управляют стрелкой на экране "
            "компьютера.",
        frozenset(("обезьяна", "мышка")): "Обезьяна и Мышка — оба похожих понятия, но обезьяна — "
            "млекопитающее из отряда приматов с цепкими лапами, острым "
            "зрением и развитым мозгом, а мышка — небольшое устройство, "
            "которым управляют стрелкой на экране компьютера.",
        frozenset(("свинья", "мышка")): "Свинья и Мышка — оба похожих понятия, но свинья — домашнее "
            "животное с толстой кожей и короткими ногами, всеядное, "
            "разводимое для мяса и сала, а мышка — небольшое устройство, "
            "которым управляют стрелкой на экране компьютера.",
        frozenset(("селезень", "мышка")): "Селезень и Мышка — оба похожих понятия, но селезень — самец "
            "утки с ярким оперением, а мышка — небольшое устройство, "
            "которым управляют стрелкой на экране компьютера.",
        frozenset(("слон", "мышка")): "Слон и Мышка — оба похожих понятия, но слон — крупное "
            "травоядное млекопитающее с хоботом и бивнями, которое живёт "
            "стадами в Африке и Азии, а мышка — небольшое устройство, "
            "которым управляют стрелкой на экране компьютера.",
        frozenset(("тигр", "мышка")): "Тигр и Мышка — оба похожих понятия, но тигр — крупный хищный "
            "кот с полосатым окрасом, живущий в Азии и охотящийся в "
            "одиночку, а мышка — небольшое устройство, которым управляют "
            "стрелкой на экране компьютера.",
        frozenset(("хомяк", "мышка")): "Хомяк и Мышка — оба похожих понятия, но хомяк — маленький "
            "пушистый домашний грызун, который набивает щёки запасами "
            "еды, а мышка — небольшое устройство, которым управляют "
            "стрелкой на экране компьютера.",
        frozenset(("мышка", "цыплёнок")): "Мышка и Цыплёнок — оба похожих понятия, но мышка — небольшое "
            "устройство, которым управляют стрелкой на экране компьютера, "
            "а цыплёнок — маленький птенец курицы, вылупившийся из яйца.",
        frozenset(("птица", "бегемот")): "Птица и Бегемот — оба похожих понятия, но птица — "
            "позвоночное животное с перьями и клювом, большинство видов "
            "летает и откладывает яйца, а бегемот — крупное толстокожее "
            "животное, которое живёт в реках и любит воду.",
        frozenset(("птица", "волк")): "Птица и Волк — оба похожих понятия, но птица — позвоночное "
            "животное с перьями и клювом, большинство видов летает и "
            "откладывает яйца, а волк — хищное млекопитающее семейства "
            "псовых, живущее стаями и охотящееся сообща.",
        frozenset(("птица", "гусь")): "Птица и Гусь — оба похожих понятия, но птица — позвоночное "
            "животное с перьями и клювом, большинство видов летает и "
            "откладывает яйца, а гусь — крупная домашняя птица с длинной "
            "шеей, которая гогочет и щиплется.",
        frozenset(("птица", "жираф")): "Птица и Жираф — оба похожих понятия, но птица — позвоночное "
            "животное с перьями и клювом, большинство видов летает и "
            "откладывает яйца, а жираф — самое высокое животное на земле "
            "с очень длинной шеей и пятнистой шкурой.",
        frozenset(("птица", "заяц")): "Птица и Заяц — оба похожих понятия, но птица — позвоночное "
            "животное с перьями и клювом, большинство видов летает и "
            "откладывает яйца, а заяц — травоядный зверёк с длинными "
            "ушами, сильными задними лапами и быстрым бегом, умеющий "
            "прыгать и менять окраску.",
        frozenset(("птица", "индюк")): "Птица и Индюк — оба похожих понятия, но птица — позвоночное "
            "животное с перьями и клювом, большинство видов летает и "
            "откладывает яйца, а индюк — крупная домашняя птица с "
            "веерообразным хвостом и бурым оперением.",
        frozenset(("птица", "коза")): "Птица и Коза — оба похожих понятия, но птица — позвоночное "
            "животное с перьями и клювом, большинство видов летает и "
            "откладывает яйца, а коза — домашнее животное, которое даёт "
            "молоко и даёт шерсть, с рожками.",
        frozenset(("птица", "корова")): "Птица и Корова — оба похожих понятия, но птица — позвоночное "
            "животное с перьями и клювом, большинство видов летает и "
            "откладывает яйца, а корова — крупное домашнее животное, "
            "которое даёт молоко и мясо, питается травой и переваривает "
            "её в нескольких желудках.",
        frozenset(("птица", "кот")): "Птица и Кот — оба похожих понятия, но птица — позвоночное "
            "животное с перьями и клювом, большинство видов летает и "
            "откладывает яйца, а кот — домашнее животное с мягкой "
            "шерстью, усами и когтями.",
        frozenset(("птица", "кошка")): "Птица и Кошка — оба похожих понятия, но птица — позвоночное "
            "животное с перьями и клювом, большинство видов летает и "
            "откладывает яйца, а кошка — домашнее хищное млекопитающее "
            "семейства кошачьих, одомашненное ради ловли грызунов и как "
            "компаньон.",
        frozenset(("птица", "кролик")): "Птица и Кролик — оба похожих понятия, но птица — позвоночное "
            "животное с перьями и клювом, большинство видов летает и "
            "откладывает яйца, а кролик — пушистый домашний зверёк с "
            "длинными ушами, живёт в норе или клетке.",
        frozenset(("птица", "крыса")): "Птица и Крыса — оба похожих понятия, но птица — позвоночное "
            "животное с перьями и клювом, большинство видов летает и "
            "откладывает яйца, а крыса — грызун крупнее мыши, с умными "
            "глазами и длинным хвостом.",
        frozenset(("птица", "курица")): "Птица и Курица — оба похожих понятия, но птица — позвоночное "
            "животное с перьями и клювом, большинство видов летает и "
            "откладывает яйца, а курица — домашняя птица, которую "
            "разводят ради яиц и мяса; клюёт зёрна и насекомых.",
        frozenset(("птица", "лебедь")): "Птица и Лебедь — оба похожих понятия, но птица — позвоночное "
            "животное с перьями и клювом, большинство видов летает и "
            "откладывает яйца, а лебедь — большая белая водоплавающая "
            "птица с длинной шеей.",
        frozenset(("птица", "лев")): "Птица и Лев — оба похожих понятия, но птица — позвоночное "
            "животное с перьями и клювом, большинство видов летает и "
            "откладывает яйца, а лев — крупный хищный кот, живущий "
            "прайдом в Африке; самцы отличаются гривой.",
        frozenset(("птица", "лиса")): "Птица и Лиса — оба похожих понятия, но птица — позвоночное "
            "животное с перьями и клювом, большинство видов летает и "
            "откладывает яйца, а лиса — хищный зверь с густым рыжим мехом "
            "и пушистым хвостом, известный хитростью и умением охотиться.",
        frozenset(("обезьяна", "птица")): "Обезьяна и Птица — оба похожих понятия, но обезьяна — "
            "млекопитающее из отряда приматов с цепкими лапами, острым "
            "зрением и развитым мозгом, а птица — позвоночное животное с "
            "перьями и клювом, большинство видов летает и откладывает "
            "яйца.",
        frozenset(("птица", "медведь")): "Птица и Медведь — оба похожих понятия, но птица — "
            "позвоночное животное с перьями и клювом, большинство видов "
            "летает и откладывает яйца, а медведь — крупное всеядное "
            "млекопитающее семейства медвежьих с мощным телом и лапами.",
        frozenset(("птица", "мышка")): "Птица и Мышка — оба похожих понятия, но птица — позвоночное "
            "животное с перьями и клювом, большинство видов летает и "
            "откладывает яйца, а мышка — небольшое устройство, которым "
            "управляют стрелкой на экране компьютера.",
        frozenset(("птица", "носорог")): "Птица и Носорог — оба похожих понятия, но птица — "
            "позвоночное животное с перьями и клювом, большинство видов "
            "летает и откладывает яйца, а носорог — крупное животное с "
            "толстой кожей и рогом на носу.",
        frozenset(("птица", "петух")): "Птица и Петух — оба похожих понятия, но птица — позвоночное "
            "животное с перьями и клювом, большинство видов летает и "
            "откладывает яйца, а петух — домашняя птица-самец курицы с "
            "красным гребнем, который кукарекает утром.",
        frozenset(("птица", "свинья")): "Птица и Свинья — оба похожих понятия, но птица — позвоночное "
            "животное с перьями и клювом, большинство видов летает и "
            "откладывает яйца, а свинья — домашнее животное с толстой "
            "кожей и короткими ногами, всеядное, разводимое для мяса и "
            "сала.",
        frozenset(("птица", "селезень")): "Птица и Селезень — оба похожих понятия, но птица — "
            "позвоночное животное с перьями и клювом, большинство видов "
            "летает и откладывает яйца, а селезень — самец утки с ярким "
            "оперением.",
        frozenset(("птица", "слон")): "Птица и Слон — оба похожих понятия, но птица — позвоночное "
            "животное с перьями и клювом, большинство видов летает и "
            "откладывает яйца, а слон — крупное травоядное млекопитающее "
            "с хоботом и бивнями, которое живёт стадами в Африке и Азии.",
        frozenset(("птица", "собака")): "Птица и Собака — оба похожих понятия, но птица — позвоночное "
            "животное с перьями и клювом, большинство видов летает и "
            "откладывает яйца, а собака — домашнее хищное млекопитающее "
            "семейства псовых, одомашненное человеком одним из первых.",
        frozenset(("птица", "тигр")): "Птица и Тигр — оба похожих понятия, но птица — позвоночное "
            "животное с перьями и клювом, большинство видов летает и "
            "откладывает яйца, а тигр — крупный хищный кот с полосатым "
            "окрасом, живущий в Азии и охотящийся в одиночку.",
        frozenset(("птица", "утка")): "Птица и Утка — оба похожих понятия, но птица — позвоночное "
            "животное с перьями и клювом, большинство видов летает и "
            "откладывает яйца, а утка — водоплавающая птица с "
            "перепончатыми лапами и плотным оперением, которое не "
            "пропускает воду.",
        frozenset(("птица", "цыплёнок")): "Птица и Цыплёнок — оба похожих понятия, но птица — "
            "позвоночное животное с перьями и клювом, большинство видов "
            "летает и откладывает яйца, а цыплёнок — маленький птенец "
            "курицы, вылупившийся из яйца.",
        frozenset(("хомяк", "птица")): "Хомяк и Птица — оба похожих понятия, но хомяк — маленький "
            "пушистый домашний грызун, который набивает щёки запасами "
            "еды, а птица — позвоночное животное с перьями и клювом, "
            "большинство видов летает и откладывает яйца.",
        frozenset(("жираф", "лошадь")): "Жираф и Лошадь — оба похожих понятия, но жираф — самое "
            "высокое животное на земле с очень длинной шеей и пятнистой "
            "шкурой, а лошадь — крупное травоядное копытное животное, "
            "которое используют для езды, перевозки грузов и в спорте.",
        frozenset(("корова", "зебра")): "Корова и Зебра — оба похожих понятия, но корова — крупное "
            "домашнее животное, которое даёт молоко и мясо, питается "
            "травой и переваривает её в нескольких желудках, а зебра — "
            "африканское животное с чёрно-белыми полосами на шкуре.",
        frozenset(("краски", "карандаш")): "Краски и Карандаш — оба похожих понятия, но краски — цветные "
            "вещества для окрашивания и рисования, а карандаш — "
            "письменная принадлежность в виде тонкого стержня с графитом "
            "внутри, которым рисуют и пишут.",
        frozenset(("краски", "ручка")): "Краски и Ручка — оба похожих понятия, но краски — цветные "
            "вещества для окрашивания и рисования, а ручка — предмет для "
            "письма с чернилами, которые оставляют след на бумаге.",
        frozenset(("ластик", "кисть")): "Ластик и Кисть — оба похожих понятия, но ластик — мягкий "
            "предмет, которым стирают карандашные надписи, а кисть — "
            "инструмент с щетинками на ручке для рисования и нанесения "
            "краски.",
        frozenset(("линейка", "кисть")): "Линейка и Кисть — оба похожих понятия, но линейка — прямая "
            "планка с делениями для измерения длины и черчения прямых "
            "линий, а кисть — инструмент с щетинками на ручке для "
            "рисования и нанесения краски.",
        frozenset(("кисть", "ручка")): "Кисть и Ручка — оба похожих понятия, но кисть — инструмент с "
            "щетинками на ручке для рисования и нанесения краски, а ручка "
            "— предмет для письма с чернилами, которые оставляют след на "
            "бумаге.",
        frozenset(("кисть", "циркуль")): "Кисть и Циркуль — оба похожих понятия, но кисть — инструмент "
            "с щетинками на ручке для рисования и нанесения краски, а "
            "циркуль — инструмент с двумя ножками для черчения "
            "окружностей.",
        frozenset(("краски", "ластик")): "Краски и Ластик — оба похожих понятия, но краски — цветные "
            "вещества для окрашивания и рисования, а ластик — мягкий "
            "предмет, которым стирают карандашные надписи.",
        frozenset(("краски", "линейка")): "Краски и Линейка — оба похожих понятия, но краски — цветные "
            "вещества для окрашивания и рисования, а линейка — прямая "
            "планка с делениями для измерения длины и черчения прямых "
            "линий.",
        frozenset(("карандаш", "фломастер")): "Карандаш и Фломастер — оба похожих понятия, но карандаш — "
            "письменная принадлежность в виде тонкого стержня с графитом "
            "внутри, которым рисуют и пишут, а фломастер — ручка с яркой "
            "краской внутри, которой рисуют на бумаге.",
        frozenset(("краски", "циркуль")): "Краски и Циркуль — оба похожих понятия, но краски — цветные "
            "вещества для окрашивания и рисования, а циркуль — инструмент "
            "с двумя ножками для черчения окружностей.",
        frozenset(("аист", "зебра")): "Аист и Зебра — оба похожих понятия, но аист — крупная белая "
            "птица с длинными ногами и красным клювом, а зебра — "
            "африканское животное с чёрно-белыми полосами на шкуре.",
        frozenset(("аист", "лошадь")): "Аист и Лошадь — оба похожих понятия, но аист — крупная белая "
            "птица с длинными ногами и красным клювом, а лошадь — крупное "
            "травоядное копытное животное, которое используют для езды, "
            "перевозки грузов и в спорте.",
        frozenset(("бегемот", "зебра")): "Бегемот и Зебра — оба похожих понятия, но бегемот — крупное "
            "толстокожее животное, которое живёт в реках и любит воду, а "
            "зебра — африканское животное с чёрно-белыми полосами на "
            "шкуре.",
        frozenset(("бегемот", "лошадь")): "Бегемот и Лошадь — оба похожих понятия, но бегемот — крупное "
            "толстокожее животное, которое живёт в реках и любит воду, а "
            "лошадь — крупное травоядное копытное животное, которое "
            "используют для езды, перевозки грузов и в спорте.",
        frozenset(("белка", "зебра")): "Белка и Зебра — оба похожих понятия, но белка — прыгающее по "
            "деревьям животное с пушистым хвостом, которое грызёт орехи, "
            "а зебра — африканское животное с чёрно-белыми полосами на "
            "шкуре.",
        frozenset(("белка", "лошадь")): "Белка и Лошадь — оба похожих понятия, но белка — прыгающее "
            "по деревьям животное с пушистым хвостом, которое грызёт "
            "орехи, а лошадь — крупное травоядное копытное животное, "
            "которое используют для езды, перевозки грузов и в спорте.",
        frozenset(("бык", "зебра")): "Бык и Зебра — оба похожих понятия, но бык — крупное домашнее "
            "животное, мужская особь коровы, сильное с рогами, а зебра — "
            "африканское животное с чёрно-белыми полосами на шкуре.",
        frozenset(("бык", "лошадь")): "Бык и Лошадь — оба похожих понятия, но бык — крупное "
            "домашнее животное, мужская особь коровы, сильное с рогами, а "
            "лошадь — крупное травоядное копытное животное, которое "
            "используют для езды, перевозки грузов и в спорте.",
        frozenset(("волк", "зебра")): "Волк и Зебра — оба похожих понятия, но волк — хищное "
            "млекопитающее семейства псовых, живущее стаями и охотящееся "
            "сообща, а зебра — африканское животное с чёрно-белыми "
            "полосами на шкуре.",
        frozenset(("волк", "лошадь")): "Волк и Лошадь — оба похожих понятия, но волк — хищное "
            "млекопитающее семейства псовых, живущее стаями и охотящееся "
            "сообща, а лошадь — крупное травоядное копытное животное, "
            "которое используют для езды, перевозки грузов и в спорте.",
        frozenset(("гусь", "зебра")): "Гусь и Зебра — оба похожих понятия, но гусь — крупная "
            "домашняя птица с длинной шеей, которая гогочет и щиплется, а "
            "зебра — африканское животное с чёрно-белыми полосами на "
            "шкуре.",
        frozenset(("гусь", "лошадь")): "Гусь и Лошадь — оба похожих понятия, но гусь — крупная "
            "домашняя птица с длинной шеей, которая гогочет и щиплется, а "
            "лошадь — крупное травоядное копытное животное, которое "
            "используют для езды, перевозки грузов и в спорте.",
        frozenset(("заяц", "зебра")): "Заяц и Зебра — оба похожих понятия, но заяц — травоядный "
            "зверёк с длинными ушами, сильными задними лапами и быстрым "
            "бегом, умеющий прыгать и менять окраску, а зебра — "
            "африканское животное с чёрно-белыми полосами на шкуре.",
        frozenset(("заяц", "лошадь")): "Заяц и Лошадь — оба похожих понятия, но заяц — травоядный "
            "зверёк с длинными ушами, сильными задними лапами и быстрым "
            "бегом, умеющий прыгать и менять окраску, а лошадь — крупное "
            "травоядное копытное животное, которое используют для езды, "
            "перевозки грузов и в спорте.",
        frozenset(("зебра", "коза")): "Зебра и Коза — оба похожих понятия, но зебра — африканское "
            "животное с чёрно-белыми полосами на шкуре, а коза — домашнее "
            "животное, которое даёт молоко и даёт шерсть, с рожками.",
        frozenset(("зебра", "крыса")): "Зебра и Крыса — оба похожих понятия, но зебра — африканское "
            "животное с чёрно-белыми полосами на шкуре, а крыса — грызун "
            "крупнее мыши, с умными глазами и длинным хвостом.",
        frozenset(("зебра", "обезьяна")): "Зебра и Обезьяна — оба похожих понятия, но зебра — "
            "африканское животное с чёрно-белыми полосами на шкуре, а "
            "обезьяна — млекопитающее из отряда приматов с цепкими "
            "лапами, острым зрением и развитым мозгом.",
        frozenset(("зебра", "цыплёнок")): "Зебра и Цыплёнок — оба похожих понятия, но зебра — "
            "африканское животное с чёрно-белыми полосами на шкуре, а "
            "цыплёнок — маленький птенец курицы, вылупившийся из яйца.",
        frozenset(("индюк", "зебра")): "Индюк и Зебра — оба похожих понятия, но индюк — крупная "
            "домашняя птица с веерообразным хвостом и бурым оперением, а "
            "зебра — африканское животное с чёрно-белыми полосами на "
            "шкуре.",
        frozenset(("кот", "зебра")): "Кот и Зебра — оба похожих понятия, но кот — домашнее "
            "животное с мягкой шерстью, усами и когтями, а зебра — "
            "африканское животное с чёрно-белыми полосами на шкуре.",
        frozenset(("кошка", "зебра")): "Кошка и Зебра — оба похожих понятия, но кошка — домашнее "
            "хищное млекопитающее семейства кошачьих, одомашненное ради "
            "ловли грызунов и как компаньон, а зебра — африканское "
            "животное с чёрно-белыми полосами на шкуре.",
        frozenset(("кошка", "лошадь")): "Кошка и Лошадь — оба похожих понятия, но кошка — домашнее "
            "хищное млекопитающее семейства кошачьих, одомашненное ради "
            "ловли грызунов и как компаньон, а лошадь — крупное "
            "травоядное копытное животное, которое используют для езды, "
            "перевозки грузов и в спорте.",
        frozenset(("кролик", "зебра")): "Кролик и Зебра — оба похожих понятия, но кролик — пушистый "
            "домашний зверёк с длинными ушами, живёт в норе или клетке, а "
            "зебра — африканское животное с чёрно-белыми полосами на "
            "шкуре.",
        frozenset(("кролик", "лошадь")): "Кролик и Лошадь — оба похожих понятия, но кролик — пушистый "
            "домашний зверёк с длинными ушами, живёт в норе или клетке, а "
            "лошадь — крупное травоядное копытное животное, которое "
            "используют для езды, перевозки грузов и в спорте.",
        frozenset(("курица", "зебра")): "Курица и Зебра — оба похожих понятия, но курица — домашняя "
            "птица, которую разводят ради яиц и мяса; клюёт зёрна и "
            "насекомых, а зебра — африканское животное с чёрно-белыми "
            "полосами на шкуре.",
        frozenset(("курица", "лошадь")): "Курица и Лошадь — оба похожих понятия, но курица — домашняя "
            "птица, которую разводят ради яиц и мяса; клюёт зёрна и "
            "насекомых, а лошадь — крупное травоядное копытное животное, "
            "которое используют для езды, перевозки грузов и в спорте.",
        frozenset(("лебедь", "зебра")): "Лебедь и Зебра — оба похожих понятия, но лебедь — большая "
            "белая водоплавающая птица с длинной шеей, а зебра — "
            "африканское животное с чёрно-белыми полосами на шкуре.",
        frozenset(("лев", "зебра")): "Лев и Зебра — оба похожих понятия, но лев — крупный хищный "
            "кот, живущий прайдом в Африке; самцы отличаются гривой, а "
            "зебра — африканское животное с чёрно-белыми полосами на "
            "шкуре.",
        frozenset(("лиса", "зебра")): "Лиса и Зебра — оба похожих понятия, но лиса — хищный зверь с "
            "густым рыжим мехом и пушистым хвостом, известный хитростью и "
            "умением охотиться, а зебра — африканское животное с "
            "чёрно-белыми полосами на шкуре.",
        frozenset(("лошадь", "индюк")): "Лошадь и Индюк — оба похожих понятия, но лошадь — крупное "
            "травоядное копытное животное, которое используют для езды, "
            "перевозки грузов и в спорте, а индюк — крупная домашняя "
            "птица с веерообразным хвостом и бурым оперением.",
        frozenset(("лошадь", "коза")): "Лошадь и Коза — оба похожих понятия, но лошадь — крупное "
            "травоядное копытное животное, которое используют для езды, "
            "перевозки грузов и в спорте, а коза — домашнее животное, "
            "которое даёт молоко и даёт шерсть, с рожками.",
        frozenset(("лошадь", "кот")): "Лошадь и Кот — оба похожих понятия, но лошадь — крупное "
            "травоядное копытное животное, которое используют для езды, "
            "перевозки грузов и в спорте, а кот — домашнее животное с "
            "мягкой шерстью, усами и когтями.",
        frozenset(("лошадь", "крыса")): "Лошадь и Крыса — оба похожих понятия, но лошадь — крупное "
            "травоядное копытное животное, которое используют для езды, "
            "перевозки грузов и в спорте, а крыса — грызун крупнее мыши, "
            "с умными глазами и длинным хвостом.",
        frozenset(("лошадь", "лебедь")): "Лошадь и Лебедь — оба похожих понятия, но лошадь — крупное "
            "травоядное копытное животное, которое используют для езды, "
            "перевозки грузов и в спорте, а лебедь — большая белая "
            "водоплавающая птица с длинной шеей.",
        frozenset(("зебра", "хомяк")): "Зебра и Хомяк — оба похожих понятия, но зебра — африканское "
            "животное с чёрно-белыми полосами на шкуре, а хомяк — "
            "маленький пушистый домашний грызун, который набивает щёки "
            "запасами еды.",
        frozenset(("медведь", "зебра")): "Медведь и Зебра — оба похожих понятия, но медведь — крупное "
            "всеядное млекопитающее семейства медвежьих с мощным телом и "
            "лапами, а зебра — африканское животное с чёрно-белыми "
            "полосами на шкуре.",
        frozenset(("мышка", "зебра")): "Мышка и Зебра — оба похожих понятия, но мышка — небольшое "
            "устройство, которым управляют стрелкой на экране компьютера, "
            "а зебра — африканское животное с чёрно-белыми полосами на "
            "шкуре.",
        frozenset(("мышь", "зебра")): "Мышь и Зебра — оба похожих понятия, но мышь — маленький "
            "юркий грызун с острым носом и длинным хвостом, а зебра — "
            "африканское животное с чёрно-белыми полосами на шкуре.",
        frozenset(("носорог", "зебра")): "Носорог и Зебра — оба похожих понятия, но носорог — крупное "
            "животное с толстой кожей и рогом на носу, а зебра — "
            "африканское животное с чёрно-белыми полосами на шкуре.",
        frozenset(("петух", "зебра")): "Петух и Зебра — оба похожих понятия, но петух — домашняя "
            "птица-самец курицы с красным гребнем, который кукарекает "
            "утром, а зебра — африканское животное с чёрно-белыми "
            "полосами на шкуре.",
        frozenset(("птица", "зебра")): "Птица и Зебра — оба похожих понятия, но птица — позвоночное "
            "животное с перьями и клювом, большинство видов летает и "
            "откладывает яйца, а зебра — африканское животное с "
            "чёрно-белыми полосами на шкуре.",
        frozenset(("свинья", "зебра")): "Свинья и Зебра — оба похожих понятия, но свинья — домашнее "
            "животное с толстой кожей и короткими ногами, всеядное, "
            "разводимое для мяса и сала, а зебра — африканское животное с "
            "чёрно-белыми полосами на шкуре.",
        frozenset(("селезень", "зебра")): "Селезень и Зебра — оба похожих понятия, но селезень — самец "
            "утки с ярким оперением, а зебра — африканское животное с "
            "чёрно-белыми полосами на шкуре.",
        frozenset(("слон", "зебра")): "Слон и Зебра — оба похожих понятия, но слон — крупное "
            "травоядное млекопитающее с хоботом и бивнями, которое живёт "
            "стадами в Африке и Азии, а зебра — африканское животное с "
            "чёрно-белыми полосами на шкуре.",
        frozenset(("собака", "зебра")): "Собака и Зебра — оба похожих понятия, но собака — домашнее "
            "хищное млекопитающее семейства псовых, одомашненное "
            "человеком одним из первых, а зебра — африканское животное с "
            "чёрно-белыми полосами на шкуре.",
        frozenset(("тигр", "зебра")): "Тигр и Зебра — оба похожих понятия, но тигр — крупный хищный "
            "кот с полосатым окрасом, живущий в Азии и охотящийся в "
            "одиночку, а зебра — африканское животное с чёрно-белыми "
            "полосами на шкуре.",
        frozenset(("утка", "зебра")): "Утка и Зебра — оба похожих понятия, но утка — водоплавающая "
            "птица с перепончатыми лапами и плотным оперением, которое не "
            "пропускает воду, а зебра — африканское животное с "
            "чёрно-белыми полосами на шкуре.",
        frozenset(("лошадь", "лев")): "Лошадь и Лев — оба похожих понятия, но лошадь — крупное "
            "травоядное копытное животное, которое используют для езды, "
            "перевозки грузов и в спорте, а лев — крупный хищный кот, "
            "живущий прайдом в Африке; самцы отличаются гривой.",
        frozenset(("лошадь", "лиса")): "Лошадь и Лиса — оба похожих понятия, но лошадь — крупное "
            "травоядное копытное животное, которое используют для езды, "
            "перевозки грузов и в спорте, а лиса — хищный зверь с густым "
            "рыжим мехом и пушистым хвостом, известный хитростью и "
            "умением охотиться.",
        frozenset(("лошадь", "обезьяна")): "Лошадь и Обезьяна — оба похожих понятия, но лошадь — крупное "
            "травоядное копытное животное, которое используют для езды, "
            "перевозки грузов и в спорте, а обезьяна — млекопитающее из "
            "отряда приматов с цепкими лапами, острым зрением и развитым "
            "мозгом.",
        frozenset(("лошадь", "цыплёнок")): "Лошадь и Цыплёнок — оба похожих понятия, но лошадь — крупное "
            "травоядное копытное животное, которое используют для езды, "
            "перевозки грузов и в спорте, а цыплёнок — маленький птенец "
            "курицы, вылупившийся из яйца.",
        frozenset(("лошадь", "медведь")): "Лошадь и Медведь — оба похожих понятия, но лошадь — крупное "
            "травоядное копытное животное, которое используют для езды, "
            "перевозки грузов и в спорте, а медведь — крупное всеядное "
            "млекопитающее семейства медвежьих с мощным телом и лапами.",
        frozenset(("лошадь", "мышка")): "Лошадь и Мышка — оба похожих понятия, но лошадь — крупное "
            "травоядное копытное животное, которое используют для езды, "
            "перевозки грузов и в спорте, а мышка — небольшое устройство, "
            "которым управляют стрелкой на экране компьютера.",
        frozenset(("лошадь", "мышь")): "Лошадь и Мышь — оба похожих понятия, но лошадь — крупное "
            "травоядное копытное животное, которое используют для езды, "
            "перевозки грузов и в спорте, а мышь — маленький юркий грызун "
            "с острым носом и длинным хвостом.",
        frozenset(("лошадь", "петух")): "Лошадь и Петух — оба похожих понятия, но лошадь — крупное "
            "травоядное копытное животное, которое используют для езды, "
            "перевозки грузов и в спорте, а петух — домашняя птица-самец "
            "курицы с красным гребнем, который кукарекает утром.",
        frozenset(("лошадь", "птица")): "Лошадь и Птица — оба похожих понятия, но лошадь — крупное "
            "травоядное копытное животное, которое используют для езды, "
            "перевозки грузов и в спорте, а птица — позвоночное животное "
            "с перьями и клювом, большинство видов летает и откладывает "
            "яйца.",
        frozenset(("лошадь", "свинья")): "Лошадь и Свинья — оба похожих понятия, но лошадь — крупное "
            "травоядное копытное животное, которое используют для езды, "
            "перевозки грузов и в спорте, а свинья — домашнее животное с "
            "толстой кожей и короткими ногами, всеядное, разводимое для "
            "мяса и сала.",
        frozenset(("лошадь", "селезень")): "Лошадь и Селезень — оба похожих понятия, но лошадь — крупное "
            "травоядное копытное животное, которое используют для езды, "
            "перевозки грузов и в спорте, а селезень — самец утки с ярким "
            "оперением.",
        frozenset(("носорог", "лошадь")): "Носорог и Лошадь — оба похожих понятия, но носорог — крупное "
            "животное с толстой кожей и рогом на носу, а лошадь — крупное "
            "травоядное копытное животное, которое используют для езды, "
            "перевозки грузов и в спорте.",
        frozenset(("слон", "лошадь")): "Слон и Лошадь — оба похожих понятия, но слон — крупное "
            "травоядное млекопитающее с хоботом и бивнями, которое живёт "
            "стадами в Африке и Азии, а лошадь — крупное травоядное "
            "копытное животное, которое используют для езды, перевозки "
            "грузов и в спорте.",
        frozenset(("собака", "лошадь")): "Собака и Лошадь — оба похожих понятия, но собака — домашнее "
            "хищное млекопитающее семейства псовых, одомашненное "
            "человеком одним из первых, а лошадь — крупное травоядное "
            "копытное животное, которое используют для езды, перевозки "
            "грузов и в спорте.",
        frozenset(("тигр", "лошадь")): "Тигр и Лошадь — оба похожих понятия, но тигр — крупный "
            "хищный кот с полосатым окрасом, живущий в Азии и охотящийся "
            "в одиночку, а лошадь — крупное травоядное копытное животное, "
            "которое используют для езды, перевозки грузов и в спорте.",
        frozenset(("утка", "лошадь")): "Утка и Лошадь — оба похожих понятия, но утка — водоплавающая "
            "птица с перепончатыми лапами и плотным оперением, которое не "
            "пропускает воду, а лошадь — крупное травоядное копытное "
            "животное, которое используют для езды, перевозки грузов и в "
            "спорте.",
        frozenset(("хомяк", "лошадь")): "Хомяк и Лошадь — оба похожих понятия, но хомяк — маленький "
            "пушистый домашний грызун, который набивает щёки запасами "
            "еды, а лошадь — крупное травоядное копытное животное, "
            "которое используют для езды, перевозки грузов и в спорте.",
        frozenset(("кисть", "фломастер")): "Кисть и Фломастер — оба похожих понятия, но кисть — "
            "инструмент с щетинками на ручке для рисования и нанесения "
            "краски, а фломастер — ручка с яркой краской внутри, которой "
            "рисуют на бумаге.",
        frozenset(("ластик", "фломастер")): "Ластик и Фломастер — оба похожих понятия, но ластик — мягкий "
            "предмет, которым стирают карандашные надписи, а фломастер — "
            "ручка с яркой краской внутри, которой рисуют на бумаге.",
        frozenset(("линейка", "фломастер")): "Линейка и Фломастер — оба похожих понятия, но линейка — "
            "прямая планка с делениями для измерения длины и черчения "
            "прямых линий, а фломастер — ручка с яркой краской внутри, "
            "которой рисуют на бумаге.",
        frozenset(("фломастер", "циркуль")): "Фломастер и Циркуль — оба похожих понятия, но фломастер — "
            "ручка с яркой краской внутри, которой рисуют на бумаге, а "
            "циркуль — инструмент с двумя ножками для черчения "
            "окружностей.",
        frozenset(("аист", "овца")): "Аист и Овца — оба похожих понятия, но аист — крупная белая "
            "птица с длинными ногами и красным клювом, а овца — домашнее "
            "животное, покрытое густой шерстью, из которой делают пряжу.",
        frozenset(("аквариум", "банк")): "Аквариум и Банк — оба похожих понятия, но аквариум — "
            "стеклянная ёмкость с водой, в которой держат рыбок и водные "
            "растения, а банк — организация, которая принимает вклады, "
            "выдаёт кредиты и проводит платежи."
    }
    return table.get(key) or table.get(raw_key)


def _relation_answer(pair, query):
    """Связный ответ для пары понятий (прямая связь, определений, вывод пути,
    общие соседи). Один return: str|None."""
    a, b = pair
    if not a or not b:
        return None
    out = None
    # 0) готовая пара — содержательное сравнение вместо двух определений
    cp = _compare_known_pair((a, b))
    if cp:
        return cp
    # 1) сравнение определений из словаря понятий — самое осмысленное
    #    («чем отличается стек от очереди» → оба определены, показываем суть)
    try:
        from algos.module_knowledge import fk
        def_ab = _lookup_concept(fk, a)
        def_ab = {k.lower(): v for k, v in def_ab.items()}
        def_ba = _lookup_concept(fk, b)
        def_ba = {k.lower(): v for k, v in def_ba.items()}
    except Exception:
        def_ab, def_ba = {}, {}
    if def_ab and def_ba:
        lines = []
        wa = def_ab.get("what") or ""
        wb = def_ba.get("what") or ""
        if wa:
            lines.append(f"{_display_concept(a).capitalize()} — это {wa}.")
        if wb:
            lines.append(f"{_display_concept(b).capitalize()} — это {wb}.")
        if lines:
            out = " ".join(lines)
            return out
    # 1) прямая связь через граф (осмысленный предикат)
    rels = [r for r in kg.relation(a, b) if not _is_noisy_predicate(r[0])]
    if rels:
        phr = ", ".join(f"«{a}» {p} «{b}»" for p, _w in rels[:3])
        if len(rels) > 3:
            phr += " и ещё связями"
        out = f"{a.capitalize()} и {b} связаны: {phr}."
        return out
    # 2) путь через граф (только осмысленные шаги)
    path = kg.path(a, b)
    if path:
        preds = [step[1] for step in path if len(step) > 1]
        chain = [line[0] for line in path if line[0] and len(line[0]) > 2]
        if any(p and not _is_noisy_predicate(p) for p in preds) and len(chain) >= 2:
            # убираем падежные дубликаты из цепочки («обучение→память→памятью»)
            seen = []
            for c in chain:
                if not any(_relation_stem2(c) == _relation_stem2(s) for s in seen):
                    seen.append(c)
            out = "Выводится: " + " → ".join(seen) + "."
            return out
    # 3) общие соседи (сходство окрестностей) — только осмысленные, не однобуквенные
    shared = [n for n in kg.mutual_neighbors(a, b)
              if len(n) > 2
              and n.split()[0] not in _RELATION_JUNK
              and not _is_noisy_node(n)]
    if shared:
        top = shared[:3]
        names = ", ".join(_display_concept(n) for n in top)
        out = f"У {a.capitalize()} и {b.capitalize()} есть общие связи: {names}."
        return out
    return out


def _stem_match(a, b):
    """Совпадают ли понятия по стему (равный стем или длинный общий префикс
    ≥4, покрывающий русские падежные расхождения: «список»/«списком»,
    «массив»/«массивом»). Один return: bool."""
    sa = _relation_stem2(a)
    sb = _relation_stem2(b)
    if not sa or not sb:
        return False
    if sa == sb:
        return True
    n = min(len(sa), len(sb))
    if n < 4:
        return False
    i = 0
    while i < n and sa[i] == sb[i]:
        i += 1
    return i >= 4


def _lookup_concept(fk, name):
    """Ищет понятие в базе по имени/стему (префиксный матч по стему),
    возвращая его данные. Предпочитает понятие, чьё первое слово по стему
    совпадает точнее и короче (общая тема раньше специфичной: «список»
    вместо «список перестановок»). Один return: dict."""
    w = (name or "").strip().lower()
    if not w:
        return {}
    best = {}
    best_score = -1
    for key, info in (fk._by_name or {}).items():
        if not isinstance(info, dict):
            continue
        topic = str(info.get("topic", "") or "").lower()
        first = topic.split()[0] if topic else ""
        if topic == w:
            return info
        if not first:
            continue
        if _stem_match(first, w) or any(_stem_match(str(t), w) for t in (info.get("tags") or [])):
            # точное совпадение первого слова по стему ценим выше; при равном
            # совпадении — короче тема (общее понятие: «алгоритм» перед
            # «алгоритм дейкстры», «список» перед «список перестановок»)
            score = 100 if _stem_match(first, w) else 50
            # лёгкий штраф за длину темы: специфичные фразы оцениваются ниже
            score -= len(topic.split())
            score -= (first == w) * 0
            if score > best_score:
                best_score = score
                best = info
    return best


def _how_works_topic(query):
    """Извлекает (подпись, текст) из вопроса «как работает/устроен X».
    Подпись — канонический ключ из _HOW_WORKS, текст — его объяснение.
    Один return: tuple[str, str]|None."""
    q = (query or "").lower()
    if not any(m in q for m in ("как работает", "как устроен", "как устроена",
                                "как устроено", "так работает", "как действует",
                                "как летает", "как дышит", "как плывёт",
                                "как плавает", "как ползает", "как ходит",
                                "как прыгает", "как делает", "как появляется",
                                "как образуется", "как возникает", "как растёт")):
        if not q.startswith("как "):
            return None
    cands = _relation_candidates(query)
    for c in cands:
        for k in _HOW_WORKS:
            kw = k.split()[0]
            if c == kw or _stem_match(kw, c):
                return (k, _HOW_WORKS[k])
    return None


def try_relation(query):
    """Связный ответ на вопрос о связи/сравнении двух понятий по графу,
    вместо сырого «тройственного рассуждения». Один return: str|None."""
    hw = _how_works_topic(query)
    if hw:
        label, text = hw
        return f"{label.capitalize()}: {text}"
    if not _is_relation_query(query):
        return None
    cands = _relation_candidates(query)
    pair = ()
    # для «разница/отличие» исключаем служебный второй член маркера «между … и …»
    if len(cands) >= 2:
        markers = _relation_markers(query)
        keep = [c for c in cands if c.split()[0] not in markers]
        if len(keep) >= 2:
            pair = (keep[0], keep[1])
        else:
            pair = (cands[0], cands[1])
    elif len(cands) == 1:
        pair = (cands[0], None)
    ans = None
    if pair:
        ans = _relation_answer(pair, query)
    # если извлечённая пара дала только общие дефиниции (сравнение-содержание
    # уточняет), а среди кандидатов есть готовая пара из _compare_known_pair —
    # предпочесть содержательное сравнение с конкретными различиями
    if len(cands) >= 2:
        found_pair = None
        for i in range(len(cands)):
            for j in range(i + 1, len(cands)):
                if _compare_known_pair((cands[i], cands[j])):
                    found_pair = (cands[i], cands[j])
                    break
            if found_pair:
                break
        if found_pair:
            ans = _compare_known_pair(found_pair)
    if not ans and len(cands) == 1:
        # одного понятия хватает для ассоциаций: что рядом с X
        from algos.module_knowledge import try_definition
        ans = try_definition("что такое " + cands[0])
    return ans


# Причинно-следственные объяснения для вопросов «почему/зачем»:
# {тема: (причина почему, польза зачем)} — осмысленный ответ вместо
# случайного фрагмента базы или сырого вывода графа.
_WHY_REASONS = {
    "граф": ("граф — это универсальная модель связей: им описывают дороги, сети, "
             "социальные связи и зависимости, поэтому почти любая задача о связях "
             "сводится к алгоритмам на графах",
             "с его помощью решают поиск пути, обход, поиск кратчайших расстояний и "
             "декомпозицию систем на компоненты"),
    "алгоритм": ("алгоритм — это точный многократный способ решения задачи без "
                 "перебирания всех вариантов вслепую",
                 "он превращает хаос в предсказуемый шаг за шагом процесс, экономит "
                 "время и память на больших данных"),
    "сортировка": ("без упорядочивания найти элемент в неотсортированном списке — это "
                   "полный перебор, а отсортированный список позволяет искать быстро",
                   "сортировка нужна для поиска, слияния, группировки и вывода данных "
                   "в понятном порядке"),
    "память": ("обучение невозможно без сохранения: если не запоминать, каждый урок "
               "начинается с нуля",
               "память накапливает опыт, из которого строятся навыки и знания"),
    "рекурсия": ("многие задачи естественно делятся на такие же, но меньшие — "
                 "тогда одно и то же правило применяется к себе",
                 "рекурсия делает программу короткой и понятной для обхода деревьев, "
                 "поиска и разбиения задач"),
    "база данных": ("чем больше данных, тем нужнее порядок: без структуры информацию "
                    "невозможно быстро находить и согласовывать",
                    "базы данных дают надёжное хранение, быстрый поиск и согласованный "
                    "доступ многих пользователей"),
    "бинарный поиск": ("отсортированный массив можно делить пополам, отбрасывая "
                       "половину на каждом шаге",
                       "это даёт логарифмическую скорость — находить элемент среди "
                       "миллионов за считанные шаги"),
    "сон": ("во сне тело восстанавливает силы, а мозг упорядочивает впечатления "
            "и закрепляет память",
            "регулярный сон нужен для здоровья, учёбы и хорошего самочувствия"),
    "нейросеть": ("закономерности в данных слишком сложны, чтобы записать их списком "
                  "правил, но их можно выучить по примерам",
                  "нейросети распознают образы, понимают речь и прогнозируют то, что "
                  "трудно формализовать вручную"),
    "интернет": ("сеть соединяет компьютеры по всему миру в единую среду обмена "
                 "информацией",
                 "интернет даёт мгновенный доступ к информации, общению и сервисам "
                 "из любого места"),
    "данные": ("сами по себе разрозненные факты бесполезны, пока они не организованы "
               "и не хранятся упорядоченно",
               "данные нужны, чтобы принимать решения: анализировать, прогнозировать "
               "и извлекать знания"),
    "читать": ("чтение переносит накопленный опыт и знания других людей прямо в голову "
               "без собственных ошибок",
               "оно развивает речь, воображение, словарный запас и способность "
               "сосредоточиваться"),
    "чтение": ("книга хранит мысли и знания автора и передаёт их читателю через текст",
               "чтение расширяет кругозор, тренирует память и внимание и развивает "
               "фантазию"),
    "книга": ("книга — носитель готового знания: в ней опыт многих людей собран и "
              "упорядочен",
              "по книгам учатся, погружаются в истории и развивают мышление"),
    "спорт": ("движение разгоняет кровь, тренирует сердце и мышцы и укрепляет тело",
              "занятия спортом повышают выносливость, настроение и здоровье"),
    "физкультура": ("регулярное движение нужно телу, как топливо машине: без него "
                    "мышцы и сердце слабеют",
                    "физкультура поддерживает форму, осанку и бодрость"),
    "вода": ("организм состоит в основном из воды, и без неё клетки не могут работать",
             "вода нужна для пищеварения, терморегуляции и вывода вредных веществ"),
    "пить": ("тело постоянно теряет влагу, и её нужно восполнять",
             "достаточное питьё поддерживает энергию, ясность ума и здоровье"),
    "учёба": ("знания не появляются сами — их накапливают, учась и тренируясь",
              "учёба развивает ум, даёт навыки и открывает возможности в будущем"),
    "учеба": ("новые навыки приобретаются только через обучение и практику",
              "учёба помогает понимать мир и добиваться целей"),
    "дружба": ("человеку нужны близкие люди, чтобы делиться радостью и поддержкой",
               "дружба даёт опору, снижает тревогу и делает жизнь полнее"),
    "отдых": ("без пауз тело и мозг устают, и работа становится хуже",
              "отдых восстанавливает силы, помогает думать ясно и жить бодро"),
    "завтрак": ("после ночного сна запасы энергии пусты, и телу нужна пища",
                "завтрак даёт силы на день и помогает лучше учиться и работать"),
    "прогулка": ("свежий воздух насыщает кровь кислородом и даёт нагрузку мышцам",
                 "прогулка поднимает настроение, улучшает сон и помогает думать"),
    "гигиена": ("на коже и руках скапливаются микробы, которые могут вызвать болезни",
                "гигиена защищает от инфекций и помогает чувствовать себя чисто"),
    "мыть руки": ("на руках скапливаются микробы, которые попадают в рот и глаза",
                  "мытьё рук с мылом смывает большинство вредных микробов"),
    "чистить зубы": ("на зубах остаётся налёт, который разрушает эмаль и вызывает кариес",
                     "чистка удаляет налёт и микробы и защищает зубы и дёсны"),
    "свет": ("растениям и фотосинтезу нужен свет, а людям — чтобы видеть мир",
             "свет даёт тепло, энергию и помогает ориентироваться"),
    "тепло": ("при комфортной температуре организму проще поддерживать равновесие",
              "тепло делает жизнь удобной, а в холодной среде тело тратит силы на обогрев"),
    "математика": ("математика даёт точный язык для счёта, мер, форм и закономерностей",
                   "она нужна в науке, технике и любом деле, где считают и измеряют"),
    "терпение": ("многие цели достигаются не сразу, а постепенно, шаг за шагом",
                 "терпение помогает доводить начатое до конца и не бросать при трудностях"),
    "закаливание": ("постепенное привыкание к холоду тренирует защитные силы организма",
                    "закаливание делает тело устойчивее к простудам"),
    "учиться": ("знания не появляются сами — их накапливают, учась и тренируясь",
                "учёба развивает ум, даёт навыки и открывает возможности в будущем"),
    "гулять": ("свежий воздух насыщает кровь кислородом и даёт нагрузку мышцам",
               "прогулка поднимает настроение, улучшает сон и помогает думать"),
    "заниматься": ("систематические занятия развивают навык и закрепляют результат",
                   "практика превращает способность в устойчивое умение"),
    "умываться": ("за ночь на коже накапливаются жир и пыль, которые забивают поры",
                  "умывание очищает кожу и помогает сохранять её здоровой"),
    "мыться": ("на коже скапливаются пот, грязь и микробы, вызывающие неприятный запах",
               "мытьё смывает загрязнения, освежает и защищает от болезней"),
    "сладкое": ("избыток сахара даёт быстрый, но краткий подъём сил и вредит зубам и фигуре",
                "сладкое лучше есть умеренно, чтобы не перегружать поджелудочную и не "
                "портит зубы"),
    "спать": ("во сне мозг и тело восстанавливаются и закрепляют выученное",
              "достаточный сон нужен для здоровья, роста и хорошего самочувствия"),
    "дождь": ("капли воды в облаках соединяются и становятся тяжёлыми, и они "
              "падают на землю дождём",
              "дождь наполняет реки и озёра и нужен растениям для роста"),
    "ветер": ("воздух в одном месте нагревается и поднимается, а холодный "
              "воздух с других мест устремляется на его место — так дует ветер",
              "ветер разносит облака, приносит дождь и помогает работе мельниц"),
    "ночь": ("ночью Земля повёрнута от солнца, поэтому на её стороне темно",
             "ночь нужна людям и животным для отдыха и сна"),
"снег": ("каждая снежинка сделана из мелких кристалликов льда, которые "
              "отражают и рассеивают свет почти целиком",
              "снег укрывает землю, и весной из растаявшего снега земля получает влагу"),
    "небо": ("солнечный свет рассеивается в воздухе, и синий цвет "
              "рассеивается сильнее остальных",
              "понимать, почему небо голубое, помогает изучать свет и природу"),
    "листья": ("в листьях есть хлорофилл — вещество, которое улавливает свет "
               "солнца и отражает зелёный цвет",
               "листья вырабатывают питание для растения на свету"),
    "кошка": ("кошки мяукают, чтобы общаться с людьми и обращать на себя внимание",
              "понимание кошки помогает ухаживать за ней и жить с ней дружно"),
    "вода мокрая": ("молекулы воды легко притягиваются к другим поверхностям "
              "и прилипают к ним тонким слоем",
              "это и есть свойство воды прилипать и смачивать — оно помогает "
              "мыть и увлажнять"),
    "солнце светит": ("внутри солнца идут термоядерные реакции, которые "
              "выделяют огромную энергию в виде света и тепла",
              "свет и тепло солнца дают жизнь растениям, животным и людям"),
    "зима": ("зимой земная ось наклонена так, что солнце греет слабее и день "
              "короткий, поэтому становится холодно",
              "зимний отдых и снег нужны природе, чтобы переждать холодное время"),
    "лето": ("летом земная ось наклонена к солнцу, солнце стоит высоко и греет "
              "сильнее, а день длинный, поэтому тепло и жарко",
              "летнее тепло и свет нужны растениям для роста и созревания плодов"),
    "огонь": ("при горении выделяется много тепла и света из топлива",
              "тепло огня греет, готовит еду и освещает"),
    "лёд": ("его поверхность под давлением подтаивает и покрывается тонкой "
              "плёнкой воды",
              "свойство льда скользить нужно при катании на коньках и санках"),
    "трава": ("в ней есть хлорофилл, который улавливает "
              "свет и отражает зелёный цвет",
              "трава вырабатывает себе питание на свету и кормит животных"),
    "море": ("реки веками приносят в море соль "
              "из горных пород, а вода испаряется, оставляя соль",
              "солёная вода помогает живому в море держаться на плаву и сохраняет "
              "его биологическое равновесие"),
    "грязные руки": ("на грязных руках живут микробы, которые могут попасть в рот "
              "вместе с едой и вызвать болезнь",
              "мытьё рук перед едой защищает от заражения и болезней"),
    "грязными руками": ("на грязных руках живут микробы, которые могут попасть "
              "в рот вместе с едой и вызвать болезнь",
              "мытьё рук перед едой защищает от заражения и болезней"),
    "спасибо": ("говорить «спасибо» нужно, чтобы благодарить за доброе дело и "
              "показывать уважение и внимание к другому человеку",
              "благодарность укрепляет дружбу и добрые отношения между людьми"),
    "доброта": ("быть добрым и помогать другим нужно, потому что людям приятна "
              "забота и помощь, и они отвечают тем же",
              "доброта делает жизнь вокруг радостнее и создаёт дружелюбное "
              "сообщество"),
    "небо голубое": ("небо кажется голубым, потому что лучи солнца рассеиваются "
                    "в воздухе, и синий свет рассеивается сильнее всех",
                    "голубое небо радует глаз и помогает узнавать погоду днём"),
    "небо синее": ("небо кажется синим, потому что солнечный свет рассеивается "
                  "в атмосфере, и синие лучи разлетаются сильнее остальных",
                  "синее небо подсказывает, что день ясный"),
    "трава зелёная": ("трава зелёная, потому что в листьях есть хлорофилл, "
                      "который ловит солнечный свет для питания растения",
                      "зелёный цвет помогает растению расти на солнце"),
    "листья зелёные": ("листья зелёные, потому что в них есть хлорофилл, "
                      "который использует свет для питания, а затем осенью "
                      "пигмент распадается и листья желтеют",
                      "зелёный цвет даёт растению энергию для роста"),
    "соль солёная": ("соль имеет солёный вкус, потому что в ней есть минералы "
                     "натрия и хлора",
                     "соль придаёт еде вкус и помогает нашему телу работать"),
    "сахар сладкий": ("сахар сладкий, потому что в нём есть частицы, которые "
                      "распознаются языком как сладкие",
                      "сладкий вкус даёт организму быструю энергию"),
    "лимон кислый": ("лимон кислый, потому что в нём много лимонной кислоты, "
                     "которая действует на язык",
                     "кислый вкус освежает и помогает пищеварению"),
    "воздух невидимый": ("мы не видим воздух, потому что он прозрачный и не "
                         "отражает свет",
                         "хотя воздуха не видно, без него нельзя дышать"),
    "мыло пенится": ("мыло пенится, потому что его частицы обволакивают пузырьки "
                     "воздуха и покрывают грязь",
                     "пена помогает смывать грязь с рук и вещей"),
    "мороженое холодное": ("мороженое холодное, потому что его замораживают в "
                           "специальном аппарате и держат при низкой температуре",
                           "холодное мороженое освежает в жаркий день"),
    "лёд скользкий": ("лёд скользкий, потому что его верхний слой тает и "
                      "образует тонкую плёнку воды, по которой легко скользить",
                      "по льду катаются на коньках, но нужно быть осторожным"),
    "холодно зимой": ("зимой холодно, потому что солнце поднимается низко над "
                      "горизонтом и почти не греет, а дни становятся короткими",
                      "холод зимой заставляет природу отдыхать, а людям нужно "
                      "тепло одеваться"),
    "жарко летом": ("летом жарко, потому что солнце поднимается высоко и его "
                    "лучи падают прямо и сильно нагревают землю, а дни длинные",
                    "тепло лета помогает растениям и животным расти и плодоносить"),
    "наступает ночь": ("ночь наступает, потому что Земля медленно вращается, и "
                       "та часть, где мы живём, отворачивается от солнца",
                       "ночью небо темнеет, и свет звёзд и луны хорошо виден"),
    "наступает день": ("день наступает, потому что Земля вращается вокруг своей "
                       "оси, и наша сторона снова поворачивается к солнцу",
                       "днём светло и тепло, и можно видеть всё вокруг"),
    "дует ветер": ("ветер дует, потому что солнечный свет нагревает воздух "
                   "неодинаково: тёплый воздух поднимается, а холодный двигается "
                   "на его место",
                   "ветер разносит облака, семена растений и помогает проветривать"),
    "появляются облака": ("облака появляются, когда тёплый воздух с водяным "
                          "паром поднимается вверх и охлаждается, а пар "
                          "превращается в крошечные капельки воды",
                          "из облаков идёт дождь и снег, которые нужны растениям"),
    "видна радуга": ("радуга видна, когда солнечный свет проходит сквозь "
                     "капельки дождя и разбивается на цветные лучи",
                     "радуга красит небо и радует глаз после дождя"),
    "гремит гром": ("гром гремит, потому что молния сильно нагревает воздух, "
                    "и он быстро расширяется, создавая грохот",
                    "гром и молния предупреждают о сильном дожде"),
    "нужна вода": ("вода нужна, потому что из неё состоит большая часть нашего "
                   "тела, она помогает пищеварению и работе органов",
                   "без воды человек и все живые существа не могут жить"),
    "каша полезна": ("каша полезна, потому что крупа даёт организму энергию, "
                     "витамины и силы на весь день",
                     "каша на завтрак помогает хорошо учиться и играть"),
    "глаза видят": ("глаза видят, потому что они ловят лучи света и посылают "
                    "картинку в мозг, который её понимает",
                    "зрение помогает нам замечать мир, учиться и не натыкаться "
                    "на препятствия"),
    "уши слышат": ("уши слышат, потому что они ловят звуковые волны и "
                   "превращают их в сигналы для мозга",
                   "слух помогает общаться с людьми и слышать опасность"),
    "помогать": ("помогать другим нужно, потому что каждый сам может "
                 "оказаться в трудной ситуации и будет рад поддержке",
                 "помощь другим делает мир добрее и дружелюбнее, и тебе тоже "
                 "помогут, когда понадобится"),
    "извиняться": ("извиняться нужно, когда обидел кого-то, потому что это "
                   "показывает, что ты понял свою ошибку",
                   "извинение мирит людей и помогает снова дружить"),
    "говорить правду": ("говорить правду нужно, потому что правда делает "
                        "отношения честными, а обман рано или поздно "
                        "раскрывается",
                        "правда помогает доверять друг другу и не запутывать "
                        "ситуацию"),
    "нельзя драться": ("драться нельзя, потому что драка причиняет боль и "
                       "не решает спор, а только делает его хуже",
                       "любые разногласия можно решить словами и миром"),
    "беречь природу": ("беречь природу нужно, потому что лес, вода и воздух "
                       "дают нам всё необходимое для жизни",
                       "забота о природе сохраняет её чистой для нас и для "
                       "будущих поколений"),
    "идёт дождь": ("дождь идёт, потому что капли воды в облаках тяжелеют и "
                   "падают вниз на землю",
                   "дождь наполняет реки и поливает растения, чтобы они росли"),
    "падает снег": ("снег падает, потому что в холодном облаке водяной пар "
                    "замерзает и превращается в снежинки, которые опускаются "
                    "на землю",
                    "снег укрывает землю тёплым одеялом и даёт влагу весной"),
    "цветы пахнут": ("цветы пахнут, потому что выделяют пахучие вещества, "
                     "чтобы привлечь пчёл и бабочек для опыления",
                     "приятный запах цветов радует нас и помогает растениям "
                     "давать плоды"),
    "море солёное": ("море солёное, потому что реки веками приносят в него "
                     "соль из горных пород, а вода испаряется, оставляя соль",
                     "солёная вода помогает морским животным и не замерзает "
                     "так быстро"),
    "трава растёт": ("трава растёт, потому что корни берут из земли воду и "
                     "питательные вещества, а листья ловят солнечный свет",
                     "трава зеленеет весной и летом, кормит животных и "
                     "украшает луга"),
    "поют птицы": ("птицы поют, потому что так они общаются, зовут друг "
                   "друга и метят свою территорию",
                   "птичье пение радует нас и оживляет лес и сад"),
    "кошка мурлычет": ("кошка мурлычет, когда ей хорошо и спокойно, этот "
                       "звук она издаёт горлом при выдохе",
                       "мурлыканье успокаивает и кошку, и человека рядом с ней"),
    "собака лает": ("собака лает, чтобы предупредить о чём-то, позвать "
                    "хозяина или отпугнуть чужих",
                    "лай помогает собаке защищать дом и сообщать о гостях"),
    "пчела жужжит": ("пчела жужжит, потому что очень быстро машет "
                     "маленькими крылышками, и воздух от этого гудит",
                     "жужжание слышно, когда пчела летит собирать нектар"),
}


_HOW_WORKS = {
    "компилятор": ("компилятор работает так: читает исходный код, проверяет его, "
                   "переводит в машинные команды и собирает исполняемый файл, "
                   "поэтому программа потом работает без переводчика"),
    "браузер": ("браузер работает так: по адресу запрашивает страницу у сервера, "
                "получает HTML и файлы, строит из них страницу и рисует её на экране"),
    "операционная": ("операционная система работает как диспетчер: распределяет "
                     "процессор и память между программами, хранит файлы и не даёт "
                     "программам мешать друг другу"),
    "сердце": ("сердце работает как насос: оно ритмично сжимается и выталкивает "
               "кровь по сосудам ко всем органам, а мышца сердца отдыхает между "
               "ударами"),
    "мозг": ("мозг работает как командный центр: он получает сигналы от органов "
             "чувств, обрабатывает их и отдаёт команды телу, а спит и "
             "восстанавливается во время сна"),
    "магнит": ("магнит работает за счёт особого расположения мельчайших частиц "
               "металла внутри: они выстроены в одном направлении и притягивают "
               "железо и другие магниты"),
    "лампа": ("лампа работает потому, что по нити внутри проходит ток, она "
              "накаляется и начинает светить, а светодиодные лампы светят с "
              "помощью полупроводников"),
    "компьютер": ("компьютер работает так: процессор выполняет команды, память "
                  "хранит данные, а жёсткий диск и система позволяют запускать "
                  "программы и обрабатывать информацию"),
    "интернет": ("интернет работает через сеть соединённых компьютеров: данные "
                 "разбиваются на пакеты и передаются по кабелям и беспроводным "
                 "связям к другим компьютерам по всему миру"),
    "двигатель": ("двигатель превращает топливо или электричество в движение: "
                  "внутри поршни или мотор вращают колёса и заставляют машину "
                  "ехать"),
    "лампочка": ("лампочка работает потому, что по нити или полупроводнику внутри "
                 "проходит ток: нить накаляется и светит, а светодиод светит без "
                 "перегрева"),
    "чай": ("чайник работает так: нагреватель внутри пропускает ток, греет воду "
            "до кипения, и пар выключает его, когда вода закипает"),
    "машина": ("машина работает от двигателя: топливо или электричество "
               "превращаются в крутящее усилие, которое через колёса приводит "
               "автомобиль в движение"),
    "самолёт": ("самолёт летит так: двигатели создают тягу вперёд, а крылья "
                "создают подъёмную силу, которая держит самолёт в воздухе"),
    "автомобиль": ("автомобиль работает от двигателя, который превращает "
                   "топливо в движение: поршни вращают колёса, а руль и тормоза "
                   "управляют ездой"),
    "велосипед": ("велосипед едет так: человек крутит педали, цепь передаёт "
                  "усилие на заднее колесо, и велосипед катится вперёд"),
    "часы": "часы работают по механизму: пружина или батарейка заводят механизм, а стрелки двигаются по циферблату ровными шагами, отсчитывая время",
    "телевизор": "телевизор показывает картинку так: приёмник ловит сигнал, внутри экран зажигает цветные точки, и из них складывается изображение и звук",
    "телефон": "телефон работает так: голос превращается в электрический сигнал, сигнал передаётся по сети, а на другом конце снова становится голосом",
    "холодильник": "холодильник охлаждает так: специальная жидкость отбирает тепло у продуктов и отдаёт его наружу, поэтому внутри становится холодно",
    "стиральная машина": "стиральная машина стирает так: барабан крутится, смешивает бельё с водой и мылом, а отжим выжимает грязную воду",
    "пылесос": "пылесос убирает так: вентилятор внутри создаёт сильный поток воздуха, который втягивает пыль и мусор в мешок",
    "микроволновка": "микроволновка греет так: внутри излучаются микроволны, которые заставляют молекулы воды в еде быстро дрожать и нагреваться",
    "лифт": "лифт поднимает так: трос тянет кабину вверх по шахте, а противовес с другой стороны помогает двигаться плавно",
    "светофор": "светофор работает так: он по очереди зажигает красный, жёлтый и зелёный свет, подсказывая, когда можно идти, а когда нужно стоять",
    "зеркало": "зеркало работает так: гладкая блестящая поверхность отражает лучи света обратно, и мы видим своё отражение",
    "термометр": "термометр измеряет так: от тепла жидкость или столбик внутри расширяется и поднимается по шкале, показывая температуру",
    "утюг": "утюг работает так: нагревательный элемент внутри раскаляется, и горячая подошва разглаживает складки на ткани",
    "фен": "фен сушит так: внутри работает мотор с вентилятором, а нагреватель греет воздух, который быстро высушивает волосы",
    "блендер": "блендер работает так: острые ножи на дне быстро вращаются и перемалывают продукты в однородную массу",
    "ключ": "ключ работает так: его зубчики толкают штифты внутри замка, и когда все они встают ровно, замок поворачивается и открывается",
    "замок": "замок работает так: внутри есть штифты, которые держат механизм, и только правильный ключ поднимает все штифты на нужную высоту",
    "очки": "очки работают так: специальные стёкла преломляют лучи света, чтобы они собирались точно на сетчатке и картинка была чёткой",
    "птица": "птица летает так: сильно взмахивает крыльями, которые создают поток воздуха, поднимающий её, а хвост помогает поворачивать",
    "рыба": "рыба дышит так: пропускает воду через жабры, которые забирают из неё кислород, а плавники и хвост помогают плыть",
    "пчела": "пчела делает мёд так: собирает нектар из цветов, несёт его в улей и складывает в соты, где влага испаряется и получается мёд",
    "радуга": "радуга появляется так: солнце светит сквозь капельки дождя, каждая капля преломляет свет и разбивает его на цветные лучи",
    "тень": "тень появляется так: непрозрачный предмет загораживает свет, и позади него на земле остаётся тёмное пятно без света",
    "эхо": "эхо появляется так: звук отражается от стены или горы и возвращается назад, поэтому мы слышим голос дважды",
    "ветер": "ветер образуется так: солнце нагревает воздух неравномерно, тёплый воздух поднимается, а холодный приходит на его место, и так возникает движение воздуха",
    "карандаш": "карандаш пишет так: грифель внутри стирается о бумагу, оставляя тёмный след, и его можно легко стереть ластиком",
    "ластик": "ластик стирает так: мягкая резинка снимает с бумаги частички грифеля, и написанное карандашом исчезает",
    "клей": "клей склеивает так: он наносится на поверхность тонким слоем, подсохнув, прочно соединяет части вместе",
    "бабочка": "бабочка появляется так: из гусеницы образуется куколка, а из куколки выходит взрослая бабочка с крыльями",
    "лягушка": "лягушка растёт так: из икринки выходит головастик, который живёт в воде, а потом отращивает лапки и становится лягушкой",
    "дерево": "дерево растёт так: из семечка появляется росток, он тянется к свету, и из него вырастают ствол, ветви и листья",
    "цветок": "цветок распускается так: из бутона раскрываются лепестки, а внутри созревают семена для новых растений",
    "котёнок": "котёнок растёт так: рождается слепым и беспомощным, пьёт молоко матери, а потом открывает глаза и становится котом",
    "щенок": "щенок растёт так: рождается маленьким и беспомощным, растёт на молоке матери и постепенно становится взрослой собакой",
    "цыплёнок": "цыплёнок появляется так: из яйца под наседкой вылупляется птенчик, который растёт и становится курицей или петухом",
    "дверь": "дверь работает так: она закреплена на петлях, вращается вокруг края и открывает или закрывает проход в комнату",
    "окно": "окно работает так: стекло пропускает свет, а рама держит его и открывается, чтобы впустить свежий воздух",
    "лестница": "лестница работает так: ступеньки расположены одна над другой, и по ним поднимаются или спускаются на другой этаж",
    "мост": "мост работает так: он перекинут через реку или дорогу и держится на опорах, по нему переходят или переезжают на другую сторону",
    "колодец": "колодец работает так: он уходит глубоко в землю до подземной воды, и воду достают ведром на верёвке или насосом",
    "кран": "кран работает так: внутри есть клапан, который открывается при повороте ручки и пропускает воду из трубы",
    "лыжи": "лыжи скользят так: длинные полозья распределяют вес на снегу и скользят по нему, а палки помогают отталкиваться",
    "коньки": "коньки скользят так: под ними тонкое лезвие, которое тает лёд и скользит по тонкой плёнке воды, а ботинки держат ногу",
    "печка": "печка греет так: в ней сжигают дрова, огонь нагревает кирпичи, которые долго отдают тепло в дом",
    "парусник": "парусник плывёт так: ветер надувает паруса, сила ветра толкает судно вперёд по воде",
    "гром": "гром возникает так: молния сильно нагревает воздух, он быстро расширяется и издаёт раскатистый звук",
    "молния": "молния появляется так: в грозовом облаке накапливается электрический заряд, и он разряжается вспышкой к земле",
    "дождь": "дождь образуется так: в облаках капли воды соединяются, тяжелеют и падают на землю",
    "ливень": "ливень идёт так: сильный дождь, когда сгустки водяного пара охлаждаются и обрушиваются потоками воды",
    "снег": "снег образуется так: в холодном облаке пар замерзает в снежинки, которые опускаются на землю",
    "туман": "туман появляется так: тёплый влажный воздух встречает холодный, и пар превращается в мелкие капельки у земли",
    "землетрясение": "землетрясение происходит так: под землёй плиты сдвигаются и толкают друг друга, и эти толчки сотрясают поверхность",
    "извержение вулкана": "вулкан извергается так: из горячих недр поднимается расплавленная лава, газы и пепел и выходят через кратер",
    "наводнение": "наводнение происходит так: после сильных дождей река выходит из берегов и заливает землю вокруг",
    "свисток": "свисток свистит так: воздух проходит через узкое отверстие и заставляет его свистеть на высокой ноте",
    "барабан": "барабан звучит так: палочки или ладони ударяют по натянутой коже, она дрожит и издаёт глухой грохот",
    "гитара": "гитара звучит так: струны натянуты на корпус, их щипают пальцами, и они дрожат, а деревянный корпус усиливает звук",
    "скрипка": "скрипка звучит так: смычок трётся о струны, они дрожат, и корпус скрипки усиливает тонкий певучий звук",
    "пианино": "пианино звучит так: при нажатии на клавишу молоточек ударяет по струне, и она дрожит, издавая звук",
    "флейта": "флейта играет так: музыкант дует в отверстие, воздух раскачивается внутри трубки и рождает светлый свистящий тон",
    "саксофон": "саксофон звучит так: музыкант дует в мундштук с тростью, она вибрирует, и металлический корпус усиливает звук",
    "труба": "труба звучит так: музыкант дует в мундштук, губы вибрируют, и звук усиливается по металлической трубке",
    "прилив": "прилив и отлив происходят так: луна своим притяжением поднимает воду в океане, образуя высокую волну к берегу",
}


def _extract_why_concept(query):
    """Извлекает понятие из вопроса «почему/зачем про X». Через словарь понятий
    и узлы графа (по стему). Один return: str|None."""
    q0 = (query or "").lower()
    q_words = [w for w in _clean_q(query).split() if len(w) > 3 and w not in (
        "почему", "зачем", "нужен", "нужна", "нужно", "важен", "важна", "важно",
        "важны") and w not in _RELATION_JUNK]
    # 1) ключ базы объяснений — по точному вхождению или первому стему
    #    («базы данных»/«база данных» → база данных, «нужен сон» → сон)
    #    сначала составные ключи (точное вхождение всей фразы), чтобы
    #    «вода мокрая» не съедался одиночным «вода» (подстрока)
    for topic in _WHY_REASONS:
        if " " in topic and topic in q0:
            return topic
    for topic in _WHY_REASONS:
        if " " in topic:
            continue
        tfirst = topic.split()[0]
        if topic in q0 or any(_stem_match(tfirst, qw) for qw in q_words):
            return topic
    # 2) понятия из словаря
    try:
        from algos.module_knowledge import fk
        for t, name in _concept_terms():
            if _stem_match(t, q_words[0]) if q_words else False:
                return t
    except Exception:
        pass
    # 3) узлы графа по точному слову
    if q_words:
        for n in kg.nodes:
            w = n.split()[0]
            if w in q_words and w not in _RELATION_JUNK:
                return w
    return None


def try_why(query):
    """Связный ответ на «почему/зачем нужен X» по базе причинно-следственных
    объяснений; иначе None (не вопрос-причина или за пределами базы).
    Один return: str|None."""
    q = (query or "").lower()
    if not any(m in q for m in ("почему", "зачем")):
        return None
    topic = _extract_why_concept(query)
    ans = None
    if topic and topic in _WHY_REASONS:
        reason, benefit = _WHY_REASONS[topic]
        ans = (f"{topic.capitalize()}: потому что {reason}. "
               f"Зачем это нужно: {benefit}.")
    if ans is None and topic:
        from algos import nlg
        ans = nlg.compose(topic, "почему")
    return ans


if __name__ == "__main__":
    kg.from_triples([
        ("Нейрон", "принадлежит", "мозг"),
        ("Нейрон", "передаёт", "сигнал"),
        ("Сигнал", "формирует", "мысль"),
        ("Мысль", "порождает", "понимание"),
    ])
    print(kg.summary())
    print("связывает нейрон и мысль?", kg.relation("нейрон", "мысль"))
    print("путь нейрон->понимание:", kg.path("нейрон", "понимание"))
    print(kg.explain("нейрон"))
    print("--- обогащение ---")
    print(try_enrich("расскажи про нейрон"))
    print("--- связи ---")
    print(try_what_links("что связано с память?"))
    print("--- подобие ---")
    print(try_similar("что общего у нейрона и сигнала?"))
    print("--- отношения ---")
    print(try_relation("как связаны нейрон и мысль?"))
    print(try_relation("в чём разница между сигналом и мыслью?"))