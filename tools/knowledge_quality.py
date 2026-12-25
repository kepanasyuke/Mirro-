# -*- coding: utf-8 -*-
"""Качество знаний Mirro: регулярный отчёт и пополнение проверенными фактами.

Собирает метрики по четырём слоям:
  * граф знаний (models/knowledge_graph.pkl): размер, теги, дубли узлов,
    самопетли, слабые/шумные рёбра, изолированные узлы;
  * база знаний (data/self_learned/*.jsonl): записи, битые строки, пустые
    поля, короткие ответы, дубли и похожие вопросы;
  * лог диалогов (data/dialogue_log.jsonl): отказы и проблемные вопросы;
  * технический долг: baseline дублей функций и single-return.

Проверенные факты:
  * QA-факты «вопрос → объяснение» берутся из scripts/corpus_facts.py (FACTS);
  * тройки «субъект — связь — объект» — из algos/verified_facts.py.

Запуск:
  python tools/knowledge_quality.py            # текстовый отчёт
  python tools/knowledge_quality.py --json     # JSON-отчёт
  python tools/knowledge_quality.py --save     # ещё и снимок в logs/knowledge_quality.jsonl
  python tools/knowledge_quality.py --feed     # пополнить базу и граф проверенными фактами
"""
import argparse
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = Path(__file__).resolve().parent
for _p in (str(ROOT), str(TOOLS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

WEAK_WEIGHT = 0.3
MIN_ANSWER_LEN = 20
_MAX_DUP_SCAN_BYTES = 2_000_000
SNAPSHOT = ROOT / "logs" / "knowledge_quality.jsonl"

_QUESTION_STOP = {
    "что", "такое", "такой", "такая", "какие", "какой", "кто", "как",
    "почему", "зачем", "это", "про", "для", "или", "и", "в", "на", "с",
    "из", "по", "а", "же", "ли", "бы", "расскажи", "объясни", "значит",
}


_JUNK_OUTPUT_MARKERS = (
    "ответ бота", "обычный ответ", "быстрый обычный ответ",
    "первая строка\nвторая строка", "нормальный длинный ответ",
    "не нашла ответа", "не удалось связаться", "traceback", "[mirro]",
)
_JUNK_INSTRUCTIONS = {"привет", "здравствуй", "здравствуйте",
                      "длинный вопрос номер два"}


def _tidy_record_ok(inst, out):
    """Запись пригодна для базы: непустая, не короткая и не заглушка.
    Один return: bool."""
    low = out.lower()
    ok = bool(inst) and len(out) >= 20
    if ok:
        ok = not any(marker in low for marker in _JUNK_OUTPUT_MARKERS)
    if ok:
        ok = inst.lower() not in _JUNK_INSTRUCTIONS
    return ok


def tidy_base(self_dir, apply=False, backup_dir=None):
    """Чистит jsonl-файлы базы знаний: битые строки, пустые/короткие записи,
    служебные заглушки и точные дубли (question+answer). Без apply только
    считает; apply=True перезаписывает файлы атомарно с бэкапом.
    Один return: dict."""
    base = Path(self_dir) if self_dir else ROOT / "data" / "self_learned"
    result = {"available": False, "applied": bool(apply)}
    if base.exists():
        stats = {"files": 0, "kept": 0, "dropped_bad": 0, "dropped_empty": 0,
                 "dropped_junk": 0, "dropped_dup": 0, "before_bytes": 0,
                 "after_bytes": 0}
        for path in sorted(base.glob("*.jsonl")):
            stats["files"] += 1
            try:
                raw_bytes = path.stat().st_size
            except OSError:
                raw_bytes = 0
            stats["before_bytes"] += raw_bytes
            try:
                lines = path.read_text("utf-8", errors="replace").splitlines()
            except OSError:
                lines = []
            kept = []
            seen = set()
            seen_q = set()
            nonempty = 0
            for raw in lines:
                line = raw.strip()
                if line:
                    nonempty += 1
                    try:
                        rec = json.loads(line)
                    except Exception:
                        rec = None
                    if not isinstance(rec, dict):
                        stats["dropped_bad"] += 1
                    else:
                        inst = str(rec.get("instruction") or "").strip()
                        out = str(rec.get("output") or "").strip()
                        if not inst or not out:
                            stats["dropped_empty"] += 1
                        elif not _tidy_record_ok(inst, out):
                            stats["dropped_junk"] += 1
                        else:
                            pair = (inst.lower(), out.lower())
                            qkey = _kq_fact_key(inst)
                            if pair in seen or (qkey and qkey in seen_q):
                                stats["dropped_dup"] += 1
                            else:
                                seen.add(pair)
                                if qkey:
                                    seen_q.add(qkey)
                                kept.append(line)
            stats["kept"] += len(kept)
            stats["after_bytes"] += sum(len(x.encode("utf-8")) + 1 for x in kept)
            if apply and len(kept) != nonempty:
                if backup_dir:
                    try:
                        bdir = Path(backup_dir)
                        bdir.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(path, bdir / (path.name + ".bak"))
                    except Exception:
                        pass
                tmp_path = path.with_name(path.name + ".tmp")
                tmp_path.write_text("\n".join(kept) + ("\n" if kept else ""),
                                    encoding="utf-8", newline="\n")
                os.replace(tmp_path, path)
        result = dict(stats, available=True, applied=bool(apply))
    return result


def _kq_fact_key(text):
    """Ключ вопроса без служебных слов для поиска дублей. Один return: str."""
    words = re.sub(r"[^а-яёa-z0-9]+", " ", str(text or "").lower()).split()
    return " ".join(w for w in words if w not in _QUESTION_STOP)


def _kq_stem_key(text):
    """Ключ похожих вопросов: укороченные основы слов. Один return: str."""
    words = _kq_fact_key(text).split()
    stems = []
    for word in words:
        stems.append(word[:4] if len(word) > 4 else word)
    return " ".join(sorted(set(stems)))


def _kq_norm_node(name):
    """Ключ сравнения узлов графа: регистр, ё→е, дефисы и пробелы. Один return: str."""
    return re.sub(r"[\s\-_]+", " ", str(name or "").lower().strip()).replace("ё", "е")


def _graph_quality(graph):
    """Метрики качества графа знаний. Один return: dict."""
    result = {"available": False}
    if graph is not None:
        try:
            nodes = dict(getattr(graph, "nodes", {}) or {})
            edges = dict(getattr(graph, "edges", {}) or {})
            tags = {}
            for node in nodes.values():
                tag = getattr(node, "tag", "понятие") or "понятие"
                tags[tag] = tags.get(tag, 0) + 1
            groups = {}
            for name in nodes:
                groups.setdefault(_kq_norm_node(name), []).append(name)
            dup_groups = [sorted(v) for v in groups.values() if len(v) > 1]
            weak = 0
            self_loops = 0
            noise = 0
            for (src, pred, dst), weight in edges.items():
                if src == dst:
                    self_loops += 1
                try:
                    value = abs(float(weight))
                except Exception:
                    value = 1.0
                if value < WEAK_WEIGHT:
                    weak += 1
                if pred == "связано_с":
                    noise += 1
            adj = getattr(graph, "_adj", {}) or {}
            isolated = sum(1 for name in nodes if not adj.get(name))
            short_nodes = sum(1 for name in nodes if len(str(name)) < 3)
            numeric_nodes = sum(1 for name in nodes if re.fullmatch(r"[\d.,]+", str(name)))
            total_edges = max(1, len(edges))
            result = {
                "available": True,
                "nodes": len(nodes),
                "edges": len(edges),
                "tags": tags,
                "fact_nodes": int(tags.get("факт", 0)),
                "dup_groups": len(dup_groups),
                "dup_examples": [" / ".join(g) for g in dup_groups[:5]],
                "self_loops": self_loops,
                "weak_edges": weak,
                "weak_share": round(weak / total_edges, 4),
                "noise_edges": noise,
                "noise_share": round(noise / total_edges, 4),
                "isolated": isolated,
                "short_nodes": short_nodes,
                "numeric_nodes": numeric_nodes,
            }
        except Exception as exc:
            result = {"available": False, "error": str(exc)[:200]}
    return result


def _base_quality(self_dir):
    """Метрики качества базы знаний (jsonl-файлы self_learned). Один return: dict."""
    base = Path(self_dir) if self_dir else ROOT / "data" / "self_learned"
    result = {"available": False}
    if base.exists():
        files = sorted(base.glob("*.jsonl"))
        records = 0
        bad = 0
        empty = 0
        short = 0
        exact_seen = {}
        near_seen = {}
        exact_dups = 0
        near_hits = 0
        dup_examples = []
        sources = {}
        facts_records = 0
        for path in files:
            try:
                size = path.stat().st_size
            except OSError:
                size = 0
            scan_dups = size <= _MAX_DUP_SCAN_BYTES
            try:
                fh = open(path, encoding="utf-8", errors="replace")
            except OSError:
                fh = None
            if fh is not None:
                with fh:
                    for raw in fh:
                        line = raw.strip()
                        if line:
                            try:
                                rec = json.loads(line)
                            except Exception:
                                rec = None
                            if not isinstance(rec, dict):
                                bad += 1
                            else:
                                records += 1
                                inst = str(rec.get("instruction") or "").strip()
                                out = str(rec.get("output") or "").strip()
                                src = str(rec.get("source") or path.stem).strip() or path.stem
                                sources[src] = sources.get(src, 0) + 1
                                if path.name == "facts.jsonl":
                                    facts_records += 1
                                if not inst or not out:
                                    empty += 1
                                elif len(out) < MIN_ANSWER_LEN:
                                    short += 1
                                if scan_dups and inst:
                                    ekey = _kq_fact_key(inst)
                                    nkey = _kq_stem_key(inst)
                                    if ekey and ekey in exact_seen:
                                        exact_dups += 1
                                        if len(dup_examples) < 5 and inst[:80] not in dup_examples:
                                            dup_examples.append(inst[:80])
                                    elif ekey:
                                        exact_seen[ekey] = inst
                                    if nkey:
                                        if nkey in near_seen and near_seen[nkey] != ekey:
                                            near_hits += 1
                                            if len(dup_examples) < 5:
                                                label = (near_seen[nkey] + " ≈ " + inst)[:110]
                                                if label not in dup_examples:
                                                    dup_examples.append(label)
                                        elif nkey not in near_seen:
                                            near_seen[nkey] = ekey
        result = {
            "available": True,
            "files": len(files),
            "records": records,
            "bad_lines": bad,
            "empty_fields": empty,
            "short_answers": short,
            "duplicates": exact_dups,
            "near_duplicates": max(0, near_hits - exact_dups),
            "dup_examples": dup_examples[:5],
            "sources": dict(sorted(sources.items(), key=lambda kv: -kv[1])[:8]),
            "facts_records": facts_records,
        }
    return result


def _dialogue_quality(log_path):
    """Метрики лога диалогов: отказы и проблемные запросы. Один return: dict."""
    path = Path(log_path) if log_path else ROOT / "data" / "dialogue_log.jsonl"
    result = {"available": False, "total": 0, "unknown": 0, "unknown_share": 0.0,
              "strategies": {}, "problem_queries": [], "repeated": [],
              "learn_candidates": []}
    if path.exists():
        total = 0
        unknown = 0
        strategies = {}
        problems = {}
        queries = {}
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                for raw in fh:
                    line = raw.strip()
                    if line:
                        try:
                            rec = json.loads(line)
                        except Exception:
                            rec = None
                        if isinstance(rec, dict):
                            total += 1
                            strategy = str(rec.get("strategy") or "")
                            strategies[strategy] = strategies.get(strategy, 0) + 1
                            query = str(rec.get("query") or "").strip()
                            response = str(rec.get("response") or "")
                            failed = (strategy in ("unknown", "error")
                                      or "не нашла это" in response.lower())
                            if failed:
                                unknown += 1
                                if query:
                                    problems[query] = problems.get(query, 0) + 1
                            if query:
                                queries[query] = queries.get(query, 0) + 1
        except OSError:
            total = total
        top_strategies = dict(sorted(strategies.items(), key=lambda kv: -kv[1])[:6])
        problem_list = [q[:100] for q, _n in
                        sorted(problems.items(), key=lambda kv: -kv[1])[:5]]
        repeated = [f"{q[:60]} ×{n}" for q, n in
                    sorted(queries.items(), key=lambda kv: -kv[1])[:5] if n > 1]
        learn_candidates = [{"query": q[:120], "count": n} for q, n in
                            sorted(problems.items(), key=lambda kv: -kv[1])[:10]
                            if len(q) >= 4]
        result = {"available": True, "total": total, "unknown": unknown,
                  "unknown_share": round(unknown / max(1, total), 4),
                  "strategies": top_strategies, "problem_queries": problem_list,
                  "repeated": repeated, "learn_candidates": learn_candidates}
    return result


def _code_debt(compute=True, root=ROOT, tools_dir=None):
    """Технический долг: baseline дублей и single-return (+ новые, если compute).
    Один return: dict."""
    tdir = Path(tools_dir) if tools_dir else TOOLS
    dup_baseline = 0
    dup_total = None
    dup_new = None
    sr_baseline = 0
    sr_total = None
    sr_new = None
    try:
        raw = json.loads((tdir / "duplicates_baseline.json").read_text("utf-8"))
        dup_baseline = len(raw) if isinstance(raw, list) else 0
    except Exception:
        dup_baseline = 0
    try:
        raw = json.loads((tdir / "single_return_baseline.json").read_text("utf-8"))
        if isinstance(raw, dict):
            sr_baseline = sum(int(v) for v in raw.values())
    except Exception:
        sr_baseline = 0
    if compute:
        try:
            import check_duplicates as _cd
            index = _cd._load_defs(str(root))
            dups = _cd._duplicates(index)
            keys = [_cd._dup_key(name, files) for name, files in dups]
            baseline = _cd._load_baseline()
            dup_total = len(dups)
            dup_new = len([k for k in keys if k not in baseline])
        except Exception:
            dup_total = None
            dup_new = None
        try:
            import check_single_return as _csr
            all_violations = []
            for dname in _csr.DIRS:
                base = Path(root) / dname
                if base.exists():
                    _csr._scan_tree(base, all_violations)
            counts = _csr._baseline_counts(all_violations)
            baseline = _csr._load_baseline()
            new = _csr._new_violations(counts, baseline)
            sr_total = len(all_violations)
            sr_new = len(new)
        except Exception:
            sr_total = None
            sr_new = None
    return {"dup_baseline": dup_baseline, "dup_total": dup_total, "dup_new": dup_new,
            "sr_baseline": sr_baseline, "sr_total": sr_total, "sr_new": sr_new}


def _verified_quality(graph, self_dir=None, root=ROOT):
    """Покрытие проверенных фактов: тройки в графе и QA-факты в базе.
    Один return: dict."""
    root = Path(root)
    base = Path(self_dir) if self_dir else root / "data" / "self_learned"
    triples_total = 0
    triples_missing = 0
    facts_total = 0
    facts_in_base = 0
    facts_missing = []
    try:
        from algos.verified_facts import VERIFIED_TRIPLES, missing_verified_triples
        triples_total = len(VERIFIED_TRIPLES)
        if graph is not None:
            triples_missing = len(missing_verified_triples(graph))
        else:
            triples_missing = triples_total
    except Exception:
        triples_total = 0
    try:
        scripts = str(root / "scripts")
        if scripts not in sys.path:
            sys.path.insert(0, scripts)
        import corpus_facts as _cf
        curated = [q for q, _a in _cf.FACTS]
        facts_total = len(curated)
        keys = set()
        facts_path = base / "facts.jsonl"
        if facts_path.exists():
            for raw in facts_path.read_text("utf-8", errors="replace").splitlines():
                line = raw.strip()
                if line:
                    try:
                        rec = json.loads(line)
                    except Exception:
                        rec = None
                    if isinstance(rec, dict):
                        key = _kq_fact_key(rec.get("instruction", ""))
                        if key:
                            keys.add(key)
        for question in curated:
            if _kq_fact_key(question) in keys:
                facts_in_base += 1
            else:
                facts_missing.append(question)
    except Exception:
        facts_total = facts_total
    return {"triples_total": triples_total, "triples_missing": triples_missing,
            "facts_total": facts_total, "facts_in_base": facts_in_base,
            "facts_missing": facts_missing[:10]}


def _load_default_graph(root=ROOT):
    """Загружает граф знаний из models/knowledge_graph.pkl. Один return: kg|None."""
    graph = None
    try:
        from algos.knowledge_graph import kg as _kg
        gpath = Path(root) / "models" / "knowledge_graph.pkl"
        if gpath.exists():
            _kg.load(gpath)
        graph = _kg
    except Exception:
        graph = None
    return graph


def collect_report(root=ROOT, graph=None, dialogue_path=None, self_dir=None,
                   compute_debt=True):
    """Собирает полный отчёт о качестве знаний. Один return: dict."""
    root = Path(root)
    kg = graph
    if kg is None:
        kg = _load_default_graph(root)
    if self_dir is None:
        base_dir = root / "data" / "self_learned"
    else:
        base_dir = Path(self_dir)
    if dialogue_path is None:
        dpath = root / "data" / "dialogue_log.jsonl"
    else:
        dpath = Path(dialogue_path)
    report = {
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "graph": _graph_quality(kg),
        "base": _base_quality(base_dir),
        "dialogue": _dialogue_quality(dpath),
        "code_debt": _code_debt(compute=compute_debt, root=root),
        "verified": _verified_quality(kg, base_dir, root=root),
    }
    return report


def format_report(report):
    """Текстовый отчёт по собранным метрикам. Один return: str."""
    report = report or {}
    lines = ["# Качество знаний Mirro (" + str(report.get("ts") or "") + ")", ""]
    graph = report.get("graph") or {}
    if graph.get("available"):
        tags = ", ".join(f"{k}={v}" for k, v in sorted((graph.get("tags") or {}).items()))
        weak_pct = 100.0 * float(graph.get("weak_share") or 0.0)
        noise_pct = 100.0 * float(graph.get("noise_share") or 0.0)
        lines.append(f"Граф знаний: узлов {graph.get('nodes')}, связей {graph.get('edges')}")
        lines.append(f"  теги: {tags}")
        lines.append(f"  дублей узлов: {graph.get('dup_groups')} групп")
        if graph.get("dup_examples"):
            lines.append("    примеры: " + "; ".join(graph["dup_examples"]))
        lines.append(f"  шум: слабых рёбер (<{WEAK_WEIGHT}) {graph.get('weak_edges')} "
                     f"({weak_pct:.1f}%), «связано_с» {graph.get('noise_edges')} ({noise_pct:.1f}%)")
        lines.append(f"  коротких узлов: {graph.get('short_nodes')}, "
                     f"числовых: {graph.get('numeric_nodes')}, "
                     f"самопетель: {graph.get('self_loops')}, "
                     f"изолированных: {graph.get('isolated')}")
    else:
        lines.append("Граф знаний: нет данных")
    verified = report.get("verified") or {}
    lines.append(f"Проверенных фактов: троек в графе "
                 f"{int(verified.get('triples_total') or 0) - int(verified.get('triples_missing') or 0)}"
                 f" из {verified.get('triples_total')}; "
                 f"QA-фактов в базе {verified.get('facts_in_base')} из {verified.get('facts_total')}")
    base = report.get("base") or {}
    if base.get("available"):
        lines.append("")
        lines.append(f"База знаний (self_learned): файлов {base.get('files')}, "
                     f"записей {base.get('records')}")
        lines.append(f"  битых строк: {base.get('bad_lines')}, пустых полей: {base.get('empty_fields')}, "
                     f"коротких ответов: {base.get('short_answers')}")
        lines.append(f"  дублей вопросов: {base.get('duplicates')}, "
                     f"похожих: {base.get('near_duplicates')}, "
                     f"фактов в facts.jsonl: {base.get('facts_records')}")
        if base.get("dup_examples"):
            lines.append("    примеры дублей: " + "; ".join(base["dup_examples"]))
        src = ", ".join(f"{k}={v}" for k, v in (base.get("sources") or {}).items())
        if src:
            lines.append("  источники: " + src)
    else:
        lines.append("")
        lines.append("База знаний: каталог не найден")
    dialogue = report.get("dialogue") or {}
    if dialogue.get("available"):
        share = 100.0 * float(dialogue.get("unknown_share") or 0.0)
        lines.append("")
        lines.append(f"Лог диалогов: всего {dialogue.get('total')}, "
                     f"без ответа {dialogue.get('unknown')} ({share:.1f}%)")
        if dialogue.get("strategies"):
            lines.append("  стратегии: " + ", ".join(
                f"{k or '—'}={v}" for k, v in dialogue["strategies"].items()))
        if dialogue.get("problem_queries"):
            lines.append("  проблемные вопросы: " + " | ".join(dialogue["problem_queries"]))
        if dialogue.get("repeated"):
            lines.append("  частые повторы: " + " | ".join(dialogue["repeated"]))
    tidy = report.get("tidy") or {}
    if tidy.get("available"):
        mode = "применено" if tidy.get("applied") else "сухой прогон"
        lines.append("")
        lines.append(f"Чистка базы ({mode}): файлов {tidy.get('files')}, "
                     f"оставлено {tidy.get('kept')}; удалено: битых {tidy.get('dropped_bad')}, "
                     f"пустых {tidy.get('dropped_empty')}, мусорных {tidy.get('dropped_junk')}, "
                     f"дублей {tidy.get('dropped_dup')}")
    debt = report.get("code_debt") or {}
    lines.append("")
    dup_info = f"дубли: baseline {debt.get('dup_baseline')}"
    if debt.get("dup_total") is not None:
        dup_info += f", сейчас {debt.get('dup_total')}, новых {debt.get('dup_new')}"
    sr_info = f"single-return: baseline {debt.get('sr_baseline')}"
    if debt.get("sr_total") is not None:
        sr_info += f", сейчас {debt.get('sr_total')}, новых {debt.get('sr_new')}"
    lines.append("Технический долг (baselines): " + dup_info + "; " + sr_info)
    return "\n".join(lines)


def feed_verified(root=ROOT, graph=None):
    """Пополняет базу проверенными QA-фактами, а граф — проверенными тройками.
    Идемпотентно: добавляет только отсутствующее. Один return: dict."""
    root = Path(root)
    facts_added = 0
    triples_added = 0
    try:
        scripts = str(root / "scripts")
        if scripts not in sys.path:
            sys.path.insert(0, scripts)
        import corpus_facts as _cf
        old_target = _cf.TARGET
        _cf.TARGET = root / "data" / "self_learned" / "facts.jsonl"
        try:
            facts_added = int(_cf.run() or 0)
        finally:
            _cf.TARGET = old_target
    except Exception:
        facts_added = 0
    kg = graph
    save_path = None
    if kg is None:
        try:
            from algos.knowledge_graph import kg as _kg
            gpath = root / "models" / "knowledge_graph.pkl"
            if gpath.exists():
                _kg.load(gpath)
            kg = _kg
            save_path = gpath
        except Exception:
            kg = None
    if kg is not None:
        try:
            from algos.verified_facts import apply_verified_facts
            triples_added = int(apply_verified_facts(kg) or 0)
            if save_path is not None and triples_added:
                kg.save(save_path)
        except Exception:
            triples_added = 0
    return {"facts_added": facts_added, "triples_added": triples_added}


def main():
    """Точка входа CLI. Один return: int (код выхода)."""
    parser = argparse.ArgumentParser(description="Отчёт о качестве знаний Mirro")
    parser.add_argument("--json", action="store_true", help="вывести JSON")
    parser.add_argument("--save", action="store_true", help="дописать снимок в logs/knowledge_quality.jsonl")
    parser.add_argument("--feed", action="store_true", help="пополнить базу и граф проверенными фактами")
    parser.add_argument("--tidy", action="store_true",
                        help="найти в self_learned битые строки, заглушки и дубли (с --apply — удалить)")
    parser.add_argument("--apply", action="store_true",
                        help="применить --tidy (с бэкапом в logs/)")
    parser.add_argument("--root", default=str(ROOT), help="корень проекта")
    parser.add_argument("--no-debt-scan", action="store_true",
                        help="не пересчитывать дубли/single-return (только baseline)")
    args = parser.parse_args()
    root = Path(args.root)
    fed = None
    tidied = None
    if args.feed:
        fed = feed_verified(root=root)
    if args.tidy:
        base_dir = root / "data" / "self_learned"
        backup = (root / "logs") if args.apply else None
        tidied = tidy_base(base_dir, apply=args.apply, backup_dir=backup)
    report = collect_report(root=root, compute_debt=not args.no_debt_scan)
    if fed is not None:
        report["fed"] = fed
    if tidied is not None:
        report["tidy"] = tidied
    if args.save:
        try:
            SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
            with open(SNAPSHOT, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(report, ensure_ascii=False) + "\n")
        except Exception:
            pass
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        if fed is not None:
            print(f"Пополнено: QA-фактов в базу {fed['facts_added']}, "
                  f"проверенных троек в граф {fed['triples_added']}")
        print(format_report(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
