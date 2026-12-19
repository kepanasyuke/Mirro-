# -*- coding: utf-8 -*-
"""Тесты отчёта о качестве знаний и пополнения проверенными фактами."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (str(ROOT), str(ROOT / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import knowledge_quality as kq  # noqa: E402
from algos import verified_facts  # noqa: E402
from algos.knowledge_graph import KnowledgeGraph  # noqa: E402


class TestGraphQuality(unittest.TestCase):
    def test_metrics_on_tiny_graph(self):
        graph = KnowledgeGraph()
        graph.add_edge("Вода", "кипит при", "100 градусов", weight=1.0)
        graph.add_edge("Вода", "связано_с", "река", weight=0.1)
        graph.add_edge("Лёд", "связано_с", "вода", weight=0.5)
        graph.add_node("Алмаз")
        graph.edges[("лёд", "самопетля", "лёд")] = 1.0
        metrics = kq._graph_quality(graph)
        self.assertTrue(metrics["available"])
        self.assertEqual(metrics["nodes"], graph.count_nodes())
        self.assertGreaterEqual(metrics["weak_edges"], 1)
        self.assertGreaterEqual(metrics["self_loops"], 1)
        self.assertGreaterEqual(metrics["isolated"], 1)
        self.assertGreaterEqual(metrics["noise_edges"], 1)

    def test_duplicate_node_groups(self):
        graph = KnowledgeGraph()
        for name in ("Неопределенность", "Неопределённость", "b-дерево", "b дерево"):
            graph.add_node(name)
        metrics = kq._graph_quality(graph)
        self.assertGreaterEqual(metrics["dup_groups"], 2)

    def test_graph_quality_none(self):
        self.assertFalse(kq._graph_quality(None)["available"])


class TestBaseQuality(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mirro_kq_base_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_duplicates_empty_short_and_bad_lines(self):
        rows = [
            {"instruction": "Что такое чёрная дыра?",
             "output": "Чёрная дыра — область пространства, где даже свет не может выйти."},
            {"instruction": "что такое чёрный дыра",
             "output": "Чёрная дыра — область пространства, где даже свет не может выйти."},
            {"instruction": "что такое нейрон", "output": "коротко"},
            {"instruction": "", "output": "пусто"},
        ]
        text = "\n".join(json.dumps(r, ensure_ascii=False) for r in rows)
        (self.tmp / "facts.jsonl").write_text(text + "\n{битая строка\n", encoding="utf-8")
        metrics = kq._base_quality(self.tmp)
        self.assertTrue(metrics["available"])
        self.assertEqual(metrics["records"], 4)
        self.assertEqual(metrics["bad_lines"], 1)
        self.assertEqual(metrics["empty_fields"], 1)
        self.assertEqual(metrics["short_answers"], 1)
        self.assertGreaterEqual(metrics["near_duplicates"], 1)
        self.assertEqual(metrics["facts_records"], 4)

    def test_exact_duplicates(self):
        row = {"instruction": "Что такое атом?",
               "output": "Атом — мельчайшая частица вещества, состоящая из ядра и электронов."}
        second = {"instruction": "что такое  атом", "output": row["output"]}
        (self.tmp / "facts.jsonl").write_text(
            json.dumps(row, ensure_ascii=False) + "\n" + json.dumps(second, ensure_ascii=False),
            encoding="utf-8")
        metrics = kq._base_quality(self.tmp)
        self.assertEqual(metrics["duplicates"], 1)
        self.assertEqual(metrics["near_duplicates"], 0)

    def test_stem_key_merges_word_forms(self):
        self.assertEqual(kq._kq_stem_key("что такое чёрная дыра"),
                         kq._kq_stem_key("что такое чёрный дыра"))


class TestDialogueQuality(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mirro_kq_dlg_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_unknown_share_and_problem_queries(self):
        rows = [
            {"query": "что такое вода", "response": "Вода — жидкость.", "strategy": "router"},
            {"query": "сколько весит луна",
             "response": "Не нашла это ни в базе, ни в интернете.", "strategy": "unknown"},
            {"query": "сколько весит луна",
             "response": "Не нашла это ни в базе, ни в интернете.", "strategy": "unknown"},
        ]
        path = self.tmp / "dialogue_log.jsonl"
        path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
        metrics = kq._dialogue_quality(path)
        self.assertTrue(metrics["available"])
        self.assertEqual(metrics["total"], 3)
        self.assertEqual(metrics["unknown"], 2)
        self.assertIn("сколько весит луна", metrics["problem_queries"])
        self.assertTrue(any("×2" in item for item in metrics["repeated"]))


class TestCodeDebt(unittest.TestCase):
    def test_baseline_counts_without_scan(self):
        tmp = Path(tempfile.mkdtemp(prefix="mirro_kq_debt_"))
        try:
            (tmp / "duplicates_baseline.json").write_text(
                json.dumps(["a|x", "b|y"]), encoding="utf-8")
            (tmp / "single_return_baseline.json").write_text(
                json.dumps({"k1": 2, "k2": 3}), encoding="utf-8")
            debt = kq._code_debt(compute=False, tools_dir=tmp)
            self.assertEqual(debt["dup_baseline"], 2)
            self.assertEqual(debt["sr_baseline"], 5)
            self.assertIsNone(debt["dup_total"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_real_baselines_loaded(self):
        debt = kq._code_debt(compute=False)
        self.assertGreater(debt["dup_baseline"], 0)
        self.assertGreater(debt["sr_baseline"], 0)


class TestVerifiedFacts(unittest.TestCase):
    def test_all_triples_well_formed(self):
        triples = verified_facts.verified_triples()
        self.assertGreaterEqual(len(triples), 20)
        for src, pred, dst in triples:
            self.assertTrue(src.strip())
            self.assertTrue(pred.strip())
            self.assertTrue(dst.strip())
            self.assertLessEqual(len(pred), 120)

    def test_apply_is_idempotent(self):
        graph = KnowledgeGraph()
        first = verified_facts.apply_verified_facts(graph)
        second = verified_facts.apply_verified_facts(graph)
        self.assertGreater(first, 0)
        self.assertEqual(second, 0)
        self.assertEqual(verified_facts.missing_verified_triples(graph), [])

    def test_feed_adds_facts_and_triples(self):
        tmp = Path(tempfile.mkdtemp(prefix="mirro_kq_feed_"))
        try:
            (tmp / "scripts").mkdir()
            shutil.copy(ROOT / "scripts" / "corpus_facts.py", tmp / "scripts" / "corpus_facts.py")
            (tmp / "data" / "self_learned").mkdir(parents=True)
            (tmp / "models").mkdir()
            graph = KnowledgeGraph()
            fed = kq.feed_verified(root=tmp, graph=graph)
            self.assertGreater(fed["facts_added"], 0)
            self.assertGreater(fed["triples_added"], 0)
            again = kq.feed_verified(root=tmp, graph=graph)
            self.assertEqual(again["facts_added"], 0)
            self.assertEqual(again["triples_added"], 0)
            lines = (tmp / "data" / "self_learned" / "facts.jsonl").read_text("utf-8").splitlines()
            self.assertEqual(len(lines), fed["facts_added"])
        finally:
            sys.modules.pop("corpus_facts", None)
            shutil.rmtree(tmp, ignore_errors=True)


class TestTidyBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mirro_kq_tidy_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_dry_run_and_apply(self):
        valid = {"instruction": "что такое атом",
                 "output": "Атом — мельчайшая частица вещества, состоящая из ядра и электронов."}
        rows = [
            json.dumps(valid, ensure_ascii=False),
            json.dumps(valid, ensure_ascii=False),
            json.dumps({"instruction": "что такое сон", "output": "коротко"}, ensure_ascii=False),
            json.dumps({"instruction": "привет",
                        "output": "Очень длинный ответ на приветствие, который не является знанием."},
                       ensure_ascii=False),
            json.dumps({"instruction": "", "output": "пустой вопрос без текста"}, ensure_ascii=False),
            "{битая строка",
        ]
        path = self.tmp / "mindstream.jsonl"
        original = "\n".join(rows) + "\n"
        path.write_text(original, encoding="utf-8")
        dry = kq.tidy_base(self.tmp)
        self.assertTrue(dry["available"])
        self.assertFalse(dry["applied"])
        self.assertEqual(dry["kept"], 1)
        self.assertEqual(dry["dropped_bad"], 1)
        self.assertEqual(dry["dropped_empty"], 1)
        self.assertEqual(dry["dropped_junk"], 2)
        self.assertEqual(dry["dropped_dup"], 1)
        self.assertEqual(path.read_text("utf-8"), original)
        backup = self.tmp / "logs"
        res = kq.tidy_base(self.tmp, apply=True, backup_dir=backup)
        self.assertTrue(res["applied"])
        self.assertEqual(res["kept"], 1)
        lines = path.read_text("utf-8").splitlines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(json.loads(lines[0])["instruction"], "что такое атом")
        self.assertTrue((backup / "mindstream.jsonl.bak").exists())
        again = kq.tidy_base(self.tmp, apply=True)
        self.assertEqual(again["dropped_bad"] + again["dropped_junk"]
                         + again["dropped_dup"] + again["dropped_empty"], 0)

    def test_tidy_record_ok(self):
        self.assertTrue(kq._tidy_record_ok(
            "что такое атом",
            "Атом — мельчайшая частица вещества, состоящая из ядра и электронов."))
        self.assertFalse(kq._tidy_record_ok(
            "привет", "Очень длинный ответ на приветствие, который не является знанием."))
        self.assertFalse(kq._tidy_record_ok("вопрос", "Очень длинный ответ бота, но это заглушка."))
        self.assertFalse(kq._tidy_record_ok("вопрос", "коротко"))


class TestReport(unittest.TestCase):
    def test_collect_and_format(self):
        tmp = Path(tempfile.mkdtemp(prefix="mirro_kq_rep_"))
        try:
            (tmp / "data" / "self_learned").mkdir(parents=True)
            fact = {"instruction": "что такое вода",
                    "output": "Вода — прозрачная жидкость без вкуса и запаха."}
            (tmp / "data" / "self_learned" / "facts.jsonl").write_text(
                json.dumps(fact, ensure_ascii=False) + "\n", encoding="utf-8")
            (tmp / "data" / "dialogue_log.jsonl").write_text(
                json.dumps({"query": "что такое вода", "response": "Вода — жидкость.",
                            "strategy": "router"}, ensure_ascii=False) + "\n",
                encoding="utf-8")
            graph = KnowledgeGraph()
            graph.add_edge("Вода", "кипит при", "100 градусов")
            report = kq.collect_report(root=tmp, graph=graph, compute_debt=False)
            text = kq.format_report(report)
            self.assertIn("Качество знаний", text)
            self.assertIn("Граф знаний", text)
            self.assertIn("База знаний", text)
            self.assertIn("Лог диалогов", text)
            self.assertIn("Технический долг", text)
            self.assertTrue(report["graph"]["available"])
            self.assertTrue(report["base"]["available"])
            self.assertTrue(report["dialogue"]["available"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
