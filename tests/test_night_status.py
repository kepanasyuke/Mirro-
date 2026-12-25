# -*- coding: utf-8 -*-
"""Тесты утренней сводки night_status: блок «Качество знаний» и git-статус."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (str(ROOT), str(ROOT / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import night_status  # noqa: E402


class TestNightStatusReport(unittest.TestCase):
    def _sample(self, **over):
        res = {
            "code_eval": 0, "out_eval": "Оценка: 155/155",
            "code_tests": 0, "out_tests": "10 passed",
            "out_head": "abc1234", "out_origin": "abc1234",
            "out_log": "abc1234 test commit",
            "out_cov": "понятий всего: 5576",
            "out_kq": "Граф знаний: узлов 60600\nПроверенных фактов: троек в графе 29 из 29",
        }
        res.update(over)
        return res

    def test_build_report_includes_quality_block(self):
        text = night_status._ns_build_report("19.12.2026 08:00", self._sample())
        self.assertIn("## Проверка 19.12.2026 08:00", text)
        self.assertIn("**Оценка набора** (код 0):", text)
        self.assertIn("**Тесты** (код 0):", text)
        self.assertIn("**Покрытие:**", text)
        self.assertIn("**Качество знаний:**", text)
        self.assertIn("Проверенных фактов", text)
        self.assertIn("**Git:** локально `abc1234`, на сервере `abc1234`", text)
        self.assertNotIn("РАСХОЖДЕНИЕ", text)

    def test_git_mismatch_marker(self):
        text = night_status._ns_build_report("19.12.2026 08:00",
                                             self._sample(out_origin="fff9999"))
        self.assertIn("РАСХОЖДЕНИЕ", text)

    def test_report_runs_knowledge_quality(self):
        src = Path(night_status.__file__).read_text("utf-8")
        self.assertIn("tools/knowledge_quality.py", src)
        self.assertIn("--no-debt-scan", src)

    def test_report_saves_quality_snapshot(self):
        src = Path(night_status.__file__).read_text("utf-8")
        self.assertIn("--save", src)

    def test_run_child_prints_utf8(self):
        code, text = night_status.run(
            [night_status.PY, "-c", "print('кодировка \\u2248 ok')"], timeout=60)
        self.assertEqual(code, 0)
        self.assertIn("кодировка ≈ ok", text)


if __name__ == "__main__":
    unittest.main()
