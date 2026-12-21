# -*- coding: utf-8 -*-
"""Mirro Algorithms — 25 · Граф-ассоциативный вывод (Graph Associative Reasoning)

Инновация: рассуждение ЧЕРЕЗ СВЯЗИ, а не через память.
Если прямого ответа нет, алгоритм идёт по рёбрам знаниевого графа:
  X --связь--> Y --связь--> Z  =>  про X можно вывести про Z.
Это ближе к человеческому «если A связано с B, а B с C, то A даёт C».

Работает поверх knowledge_graph (21) и наполняется через ttl_extract (24).
"""
import re as _re
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from knowledge_graph import KnowledgeGraph

# Индекс «первое слово узла → узлы» (ленивый): _graph_topics и
# _graph_topics_for_unknown раньше обходили все 63k узлов на каждый неизвестный
# вопрос. С индексом проверяем только узлы, чьё первое слово есть в запросе.
_FIRST_WORD_INDEX = {"key": None, "map": {}}


def _first_word_index(graph):
    """Словарь первое-слово-узла → список узлов (в порядке graph.nodes).
    Пересобирается при смене графа. Один return: dict."""
    nodes = graph.nodes if isinstance(getattr(graph, "nodes", None), dict) else {}
    key = (id(nodes), len(nodes))
    if _FIRST_WORD_INDEX["key"] != key:
        mapping = {}
        for n in nodes:
            if isinstance(n, str) and len(n) >= 4:
                first = n.split()[0] if " " in n else n
                mapping.setdefault(first, []).append(n)
        _FIRST_WORD_INDEX["map"] = mapping
        _FIRST_WORD_INDEX["key"] = key
    return _FIRST_WORD_INDEX["map"]


def infer_from_graph(kg: KnowledgeGraph, query, topic="", max_depth=2):
    """Пытается вывести цепочки от 'topic' или слов запроса по рёбрам графа.
    Не-строка query/None-граф → [] ; max_depth<=0 → 2. Возвращает список
    строк-выводов, либо [].
    """
    try:
        max_depth = int(max_depth)
        if max_depth <= 0:
            max_depth = 2
    except Exception:
        max_depth = 2
    q = (query or "").lower() if isinstance(query, str) else ""
    topic_s = topic if isinstance(topic, str) else ""
    found = []
    if kg is not None and hasattr(kg, "nodes"):
        # стартовые узлы: тема (если указана) + узлы графа, что встречаются в вопросе
        starts = []
        if topic_s:
            starts.append(topic_s)
        kg_nodes = kg.nodes if isinstance(kg.nodes, dict) else {}
        q_s = q if isinstance(q, str) else ""
        for name in kg_nodes:
            if isinstance(name, str) and name and len(name) > 3 and name in q_s:
                starts.append(name)
        # дедуп
        seen = set()
        uniq = []
        for s in starts:
            if s not in seen:
                seen.add(s)
                uniq.append(s)

        for s in uniq[:5]:
            # поиск вглубь от s — все цепочки до max_depth
            _recurse(kg, s, [], max_depth, found, seen_prefix=set())
            if len(found) >= 8:
                break
    # обрезать до внятных
    return found[:8]


def _recurse(kg, node, trail, max_depth, results, seen_prefix, cap=8):
    """Обход в глубину с фиксацией путей (не ходим в циклы повторно).
    Емкость results ограничена cap — защита от неограниченного роста."""
    if len(results) < cap:
        if len(trail) >= max_depth:
            trail_with = trail + [node]
            if len(trail_with) >= 2:
                results.append(trail_with)
        else:
            try:
                neighbors = kg.neighbors(node) if kg is not None and isinstance(node, str) else []
            except Exception:
                neighbors = []
            for nb in (neighbors or []):
                if isinstance(nb, (tuple, list)) and len(nb) >= 2:
                    pred, other = nb[0], nb[1]
                    if other not in trail:  # не зацикливаемся на уже посещённых узлах
                        key = (node, pred, other)
                        if key not in seen_prefix:
                            seen_prefix.add(key)
                            _recurse(kg, other, trail + [node], max_depth, results, seen_prefix)
                            seen_prefix.discard(key)


def format_path(path):
    """path = ['a','b','c'] — соединяет узлы стрелками. Один return: str."""
    text = ""
    if path:
        text = " → ".join(str(x) for x in path)
    return text


def _chain_to_str(kg, chain):
    """Цепочка узлов -> строка вида «a —p→ b». Пустая цепочка → «».
    Один return: str."""
    text = ""
    if chain:
        parts = []
        for i in range(len(chain) - 1):
            a = str(chain[i])
            b = str(chain[i + 1])
            rels = kg.relation(a, b) if kg is not None else None
            pred = "связан"
            if isinstance(rels, (list, tuple)) and rels and isinstance(rels[0], (list, tuple)) \
                    and len(rels[0]) >= 1 and rels[0][0]:
                pred = str(rels[0][0])
            parts.append(f"{a} —{pred}→ {b}")
        text = " ; ".join(parts)
    return text


def _join_chains(kg, chains):
    """Собирает человекочитаемый ответ из первых цепочек. Один return: str."""
    lines = []
    for ch in chains[:4]:
        part = _chain_to_str(kg, ch)
        if part:
            lines.append(part)
    return "Из своих связей вывожу: " + " | ".join(lines) + "."


_INFER_WORDS = ("как", "почему", "объясни", "что такое", "выведи", "связано",
                "связи", "отношение", "вывод", "из чего следует", "следует",
                "вытекает", "значит", "из чего", "следствие", "вследствие")


def _looks_like_reasoning(q):
    """Похож ли запрос на вопрос-вывод. Не-строка → False. Один return: bool."""
    is_reasoning = False
    if isinstance(q, str):
        is_reasoning = any(w in q for w in _INFER_WORDS)
    return is_reasoning


def try_graph_infer(query):
    """Точка входа для try_*: отвечает, если граф непуст и вопрос про связи.
    Один return: str или None."""
    from knowledge_graph import kg
    answer = None
    q = (query if isinstance(query, str) else "").lower()
    if hasattr(kg, "edges") and hasattr(kg, "nodes") \
            and kg.edges and len(kg.nodes) >= 3 and _looks_like_reasoning(q):
        chains = infer_from_graph(kg, q, max_depth=2)
        if chains:
            answer = _join_chains(kg, chains)
    return answer


_TOPIC_STOP = {"что", "такое", "объясни", "расскажи", "про", "значит", "поясни",
               "это", "как", "почему", "если", "который", "работает", "напиши",
               "покажи", "есть", "быть", "сделать", "можно", "нужно", "ещё",
               "можно сказать", "можно попробовать", "связано с", "про понятие",
               "если говорить", "мачу-пикчу", "переустановить ide",
               "искусство возможного", "давай", "иначе", "вообще", "просто",
               "смотря", "пока что", "так сказать", "связано", "связан",
               "связь", "связан с", "какая", "какой", "какие", "каких", "каким",
               "сколько", "когда", "где", "зачем", "кто", "чем", "чему",
               "эти", "этот", "эта", "это", "те", "тот", "там", "тут", "все",
               "всё", "мне", "меня", "тебе", "вам", "нас", "вас", "они", "она",
               "его", "её", "их", "я", "ты"}

_JUNK_TOPIC_MARKERS = ("можно сказать", "попробовать", "переустановить",
                       "про понятие", "если говорить о", "связано с",
                       "мачу-пикчу", "насколько", "хочешь", "поиграть",
                       "обида", "дай тебе", "смотри намека")


_JUNK_CACHE = {}  # узел -> bool: понятия графа одни и те же, а их 63k, и на
# каждый неизвестный вопрос мы проверяли их заново (125k оборотов строки)


def _is_junk_topic(n):
    """Мусорное ли понятие-фраза (личные обращения, «вода» из корпуса).
    Не-строка → True. Результат мемоизируется по узлу: статус узла не меняется
    между запросами. Один return: bool."""
    is_junk = _JUNK_CACHE.get(n)
    if is_junk is None:
        is_junk = True
        if isinstance(n, str):
            nlow = n.lower()
            is_junk = any(m in nlow for m in _JUNK_TOPIC_MARKERS) or nlow in _TOPIC_STOP
        _JUNK_CACHE[n] = is_junk
    return is_junk


_WQ_PATTERNS = {}


def _is_word_in_q(core, q):
    """Есть ли основа понятия в запросе ЦЕЛЫМ СЛОВОМ (по границе слова),
    а не как подстрока: «столица» не должна матчиться через внутренние «стол»/«лица».
    Быстрая отсечка по подстроке: если основы нет в запросе вовсе, regex не
    нужен вовсе (равенство на 60 тыс. узлов было 45 с против 1.5 с).
    Один return: bool."""
    import re as _re
    found = False
    core = (core or "").lower()
    q = (q or "").lower()
    if core and q and core in q:
        pat = _WQ_PATTERNS.get(core)
        if pat is None:
            pat = _re.compile(r"(?<![а-яёa-z])" + _re.escape(core) + r"(?![а-яёa-z])")
            if len(_WQ_PATTERNS) < 200000:
                _WQ_PATTERNS[core] = pat
        found = bool(pat.search(q))
    return found


def _graph_topics(graph, query, limit=12):
    """Узлы графа, встреченные в запросе целым словом (фраза — целиком).
    Кандидаты берутся по индексу первого слова узла (O(слов запроса) вместо
    обхода 63k узлов). graph — KnowledgeGraph. Один return: list."""
    try:
        limit = max(0, min(50, int(limit)))
    except Exception:
        limit = 12
    graph = graph or kg
    q = (query if isinstance(query, str) else "").lower()
    found = []
    nodes = getattr(graph, "nodes", None) or {}
    if isinstance(nodes, dict):
        index = _first_word_index(graph)
        tokens = set(_re.findall(r"[а-яёa-z0-9]+", q))
        tokens |= set(_re.findall(r"[а-яёa-z0-9]+(?:[-_][а-яёa-z0-9]+)*", q))
        for word in tokens:
            if len(word) >= 4:
                for n in index.get(word, ()):
                    if n in nodes and not _is_junk_topic(n):
                        if " " in n:
                            # понятие-фраза: совпадение нужно по всей фразе
                            if n in q:
                                found.append(n)
                        elif word not in _TOPIC_STOP and _is_word_in_q(word, q):
                            found.append(n)
    seen = set()
    uniq = []
    for n in sorted(found, key=len, reverse=True)[:limit]:
        if n not in seen:
            seen.add(n)
            uniq.append(n)
    return uniq


def _infer_paragraph(kg_obj, start, max_depth=2):
    """Строит связное рассуждение от start по самым сильным рёбрам графа:
    собрать 2-шаговые цепочки и склеить в один абзац «вывода».
    Один return: str или None."""
    text = None
    is_known = isinstance(kg_obj, object) and kg_obj is not None and start in (kg_obj.nodes or {})
    if is_known:
        try:
            nbrs = [n for n in (kg_obj.neighbors(start) or []) if isinstance(n, (tuple, list)) and len(n) >= 3]
        except Exception:
            nbrs = None
        if nbrs is not None:
            ranked = sorted(nbrs, key=lambda r: -r[2])
            parts = []
            for p, other, w in ranked[:3]:
                try:
                    nxt = [n for n in (kg_obj.neighbors(other) or [])
                           if isinstance(n, (tuple, list)) and len(n) >= 3]
                except Exception:
                    nxt = None
                for p2, other2, w2 in sorted(nxt or [], key=lambda r: -r[2])[:2]:
                    if not (other2 == start or other2 == other):
                        parts.append(f"{start} {p} {other}, а это {p2} {other2}")
            if parts:
                text = ("Если говорить о «" + start + "», в моих связях выходит так: "
                        + "; ".join(dict.fromkeys(parts[:4])) + ".")
    return text


def try_infer_unknown(graph, query):
    """Вывод знаний для неизвестных вопросов: когда прямого ответа нет, берём
    узлы графа из вопроса и строим цепочку рассуждений по сильным связям.
    graph — GRAPH объект (KnowledgeGraph), НЕ модуль kg.
    Пустой граф или запрос → None. Один return: str или None."""
    answer = None
    if graph is not None and isinstance(query, str) and query.strip():
        tokens = _graph_topics(graph, query)
        # если узлов в вопросе нет — используем понятия, схожие по основе словам запроса
        if not tokens and len(graph.nodes) >= 3 and graph.edges:
            tokens = _graph_topics_for_unknown(graph, query)
        for start in tokens:
            block = _infer_paragraph(graph, start, max_depth=2)
            if block:
                answer = block
                break
    return answer


def _graph_topics_for_unknown(graph, query):
    """Когда в вопросе нет точных узлов графа, возвращает понятия, чьё первое
    слово целиком встречается в запросе. Кандидаты — по индексу первого слова
    (O(слов запроса) вместо обхода 63k узлов). graph — KnowledgeGraph.
    Не-граф/None → []. Один return: list."""
    topics = []
    is_graph = graph is not None and hasattr(graph, "nodes")
    if is_graph:
        graph = graph or kg
        q = (query if isinstance(query, str) else "").lower()
        words = set(_re.findall(r"[а-яёa-z]{4,}", q))
        words |= set(_re.findall(r"[а-яёa-z0-9]+(?:-[а-яёa-z0-9]+)*", q))
        words = [w for w in words if len(w) >= 4 and w not in _TOPIC_STOP]
        scores = []
        nodes = graph.nodes if isinstance(graph.nodes, dict) else {}
        index = _first_word_index(graph)
        for w in words:
            for n in index.get(w, ()):
                if n in nodes and not _is_junk_topic(n):
                    core = n.split()[0] if " " in n else n
                    # цельнословное совпадение основы понятия в запросе: «франции» не должно
                    # «цепляться» за узел «французский король» через слабое совпадение 4-префикса
                    if _is_word_in_q(core, q):
                        scores.append((len(core), n))
        scores.sort(key=lambda kv: -kv[0])
        topics = [n for _, n in scores[:5]]
    return topics


# ============================================================
#  Интеграция опыта и динамический вывод (на реальном KnowledgeGraph:
#  edges[(src,pred,dst)] -> weight). Опыт — список латентных паттернов
#  (векторов активных весов), накопленных успешными эпохами.
# ============================================================
def _edge_pattern(graph):
    """Латентный паттерн графа: вектор активных весов рёбер. Не-граф → [].
    Один return: list."""
    out = []
    if graph is not None and isinstance(getattr(graph, "edges", None), dict):
        for w in graph.edges.values():
            try:
                out.append(float(w))
            except Exception:
                out.append(0.0)
    return out


def try_get_memory_experience(graph, active_pattern, experience=None):
    """Ищет наиболее схожий прошлый опыт косинусным сходством. Один return: list.
    Если опыта нет — возвращает нулевой паттерн той же длины."""
    if experience is None:
        experience = getattr(graph, "experience", [])
    if not isinstance(experience, (list, tuple)):
        experience = []
    try:
        len_active = len(active_pattern)
    except Exception:
        len_active = 0
    best_match = [0.0] * len_active
    if experience and len_active:
        try:
            exp0 = list(experience[0])
        except Exception:
            exp0 = []
        best_match = exp0 or best_match
        best_score = -1.0
        for exp in experience:
            try:
                item = list(exp)
            except Exception:
                item = None
            if item is not None:
                dot = sum(a * e for a, e in zip(active_pattern, item))
                norm_a = (sum(a * a for a in active_pattern) ** 0.5) or 1.0
                norm_e = (sum(e * e for e in item) ** 0.5) or 1.0
                denom = norm_a * norm_e
                score = dot / denom if denom else 0.0
                if score > best_score:
                    best_score = score
                    best_match = item
    return best_match


def generate_dynamic_inference(graph, W_decoder, blend=0.25):
    """Смешивает текущий паттерн активных весов с прошлым опытом (памятью)
    и пропускает через перцептрон-декодер. Один return: (signal, integrated)."""
    try:
        blend = max(0.0, min(1.0, float(blend)))
    except Exception:
        blend = 0.25
    current = _edge_pattern(graph)
    past = try_get_memory_experience(graph, current)
    n = max(len(current), len(past))
    current = list(current) + [0.0] * (n - len(current))
    past = list(past) + [0.0] * (n - len(past))
    integrated = [(1 - blend) * c + blend * p for c, p in zip(current, past)]
    try:
        W = list(W_decoder)
    except Exception:
        W = []
    signal = sum(i * w for i, w in zip(integrated, W))
    return signal, integrated


def remember_pattern(graph, pattern, max_experience=50):
    """Записывает успешный латентный паттерн в память графа. Один return: int."""
    size = 0
    if graph is not None:
        try:
            max_experience = int(max_experience)
            max_experience = max(1, min(1000, max_experience))
        except Exception:
            max_experience = 50
        if not hasattr(graph, "experience") or not isinstance(graph.experience, list):
            graph.experience = []
        if len(graph.experience) >= max_experience:
            graph.experience.pop(0)
        graph.experience.append(list(pattern))
        size = len(graph.experience)
    return size


def _edge_rows(kg, node):
    """Рёбра узла (pred, other, weight) по индексу графа. Один return: list."""
    rows = []
    try:
        raw = kg.neighbors(node) if kg is not None and isinstance(node, str) else []
        for row in raw or []:
            if isinstance(row, (tuple, list)) and len(row) >= 2:
                weight = row[2] if len(row) >= 3 else 1.0
                try:
                    weight = abs(float(weight))
                except Exception:
                    weight = 1.0
                rows.append((row[0], row[1], weight))
    except Exception:
        rows = []
    return rows


def infer_two_hop(topic, graph=None, limit=3):
    """Двухшаговый вывод по графу: topic → Y → Z по рёбрам с весами.

    Возвращает до limit строк «topic связано с Z через Y», отсортированных по
    силе цепочки (произведение весов). Узлы Z, напрямую связанные с topic,
    пропускаются: прямой факт не подменяется двухшаговым выводом.
    Один return: list[str]."""
    result = []
    try:
        kg = graph
        if kg is None:
            from knowledge_graph import kg as _default_kg
            kg = _default_kg
        t = topic.strip() if isinstance(topic, str) else ""
        if kg is not None and t:
            direct = {other for _p, other, _w in _edge_rows(kg, t)}
            candidates = []
            for _p1, y, w1 in _edge_rows(kg, t):
                if isinstance(y, str) and y != t:
                    for _p2, z, w2 in _edge_rows(kg, y):
                        if (isinstance(z, str) and z != t and z != y
                                and z not in direct):
                            candidates.append((w1 * w2, z, y))
            candidates.sort(key=lambda item: -item[0])
            try:
                cap = int(limit)
            except Exception:
                cap = 3
            seen = set()
            for _score, z, y in candidates:
                if len(result) >= cap:
                    break
                if z not in seen:
                    seen.add(z)
                    result.append(f"{t} связано с {z} через {y}")
    except Exception:
        result = []
    return result


if __name__ == "__main__":
    from knowledge_graph import KnowledgeGraph
    g = KnowledgeGraph()
    g.from_triples([
        ("Внимание", "влияет на", "память"),
        ("Память", "зависит от", "внимания"),
        ("Память", "укрепляет", "понимание"),
        ("Понимание", "рождает", "знание"),
    ])
    print("вывод от 'внимание':")
    for ch in infer_from_graph(g, "внимание", max_depth=2):
        print("  ", format_path(ch))
    print()
    print("попытка try_graph_infer:", try_graph_infer("как внимание связано с пониманием?"))