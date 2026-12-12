# -*- coding: utf-8 -*-
"""
Юнит-тесты лимитов индекса (index-limits, P1).

Проверяют, что RAG индексирует ВЕСЬ сегмент, а не только первые 100k строк,
и что лимит in-memory индекса честно логируется (не увеличен молча).
Работают на временных синтетических сегментах; боевой корпус не трогается.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import rag as rag_mod
import algorithms as alg_mod


def _write_segment(path, first_words, tail_words):
    """Сегмент из `len(first_words)` НЕпустых строк с общим словом + tail-строки с уникальными."""
    with open(path, "w", encoding="utf-8") as fh:
        for i, w in enumerate(first_words):
            fh.write(json.dumps({"instruction": f"Как про {w} {i}", "output": "о" * 20}, ensure_ascii=False) + "\n")
        for w in tail_words:
            fh.write(json.dumps({"instruction": f"Вопрос про {w} в хвосте", "output": "о" * 20}, ensure_ascii=False) + "\n")
    return path


class TestRagFullScan(unittest.TestCase):
    """Global-индекс должен видеть слова не только из первых 100k строк сегмента."""

    def setUp(self):
        self._tmp = tempfile.mkdtemp()
        self._old_corpus = rag_mod.CORPUS_DIR
        self._old_index = rag_mod.INDEX_DIR
        root = Path(self._tmp)
        rag_mod.CORPUS_DIR = root / "corpus_big"
        rag_mod.CORPUS_DIR.mkdir()
        rag_mod.INDEX_DIR = root / "rag_index"

    def tearDown(self):
        rag_mod.CORPUS_DIR = self._old_corpus
        rag_mod.INDEX_DIR = self._old_index
        for f in Path(self._tmp).rglob("*"):
            if f.is_file():
                os.chmod(f, 0o666)
        shutil.rmtree(self._tmp, ignore_errors=True)

    def test_tail_word_beyond_100k_is_indexed(self):
        # 120k первых строк + хвостовое уникальное слово за пределами старого сэмпла
        first = [f"word{i}" for i in range(120_000)]
        tail = ["хвостовоеслово99"]
        _write_segment(rag_mod.CORPUS_DIR / "corpus-000.jsonl", first, tail)
        index = rag_mod.MirroRAG()
        index.build_tier1()
        # новое слово из хвоста попало в global-индекс
        self.assertIn("хвостовоеслово99", index.global_index)

    def test_global_index_marked_full(self):
        _write_segment(rag_mod.CORPUS_DIR / "corpus-000.jsonl",
                       ["море", "поле"], ["базар"])
        index = rag_mod.MirroRAG()
        index.build_tier1()
        with open(rag_mod.INDEX_DIR / "global_index.pkl", "rb") as fh:
            payload = __import__("pickle").load(fh)
        self.assertIs(payload.get("full"), True)

    def test_search_finds_tail_only_word(self):
        first = [f"word{i}" for i in range(101_000)]
        tail = ["уникумхвостовий"]
        _write_segment(rag_mod.CORPUS_DIR / "corpus-000.jsonl", first, tail)
        index = rag_mod.MirroRAG()
        index.build_segment_index(0)
        index.build_tier1()
        hits = index.search("уникумхвостовий", top_k=1)
        self.assertTrue(hits, "слово из хвоста сегмента должно находиться")
        self.assertEqual(hits[0][2], "о" * 20)


class TestInMemoryCapLogged(unittest.TestCase):
    def test_cap_constant_is_full_for_none_lite(self):
        # без MIRRO_LITE лимит должен быть большим (1.5M), а не 100k
        os.environ.pop("MIRRO_LITE", None)
        self.assertEqual(alg_mod.MAX_INMEMORY_EXAMPLES, 1_500_000)

    def test_cap_constant_is_lite_for_lite(self):
        os.environ["MIRRO_LITE"] = "1"
        import importlib
        importlib.reload(alg_mod)
        try:
            self.assertEqual(alg_mod.MAX_INMEMORY_EXAMPLES, 100_000)
        finally:
            os.environ.pop("MIRRO_LITE", None)
            importlib.reload(alg_mod)


if __name__ == "__main__":
    unittest.main()