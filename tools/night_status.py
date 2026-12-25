# -*- coding: utf-8 -*-
"""Утренняя сводка по Mirro: прогоняет оценку, тесты, покрытие и качество
знаний и дописывает статус в NIGHT-RUN-REPORT.md. Запускается Планировщиком
Windows или night_watch.py, руками — тоже можно.

Один проход: собрать статус, дописать блок в конец файла отчёта.
"""
import datetime
import io
import os
import subprocess
import sys

ROOT = r"D:\Mirro"
REPORT = os.path.join(ROOT, "NIGHT-RUN-REPORT.md")
PY = sys.executable or "python"


def run(args, timeout=1800):
    """Выполнить команду в корне проекта, вернуть (код, вывод). Один return: tuple."""
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        done = subprocess.run(args, cwd=ROOT, capture_output=True, timeout=timeout, env=env)
        text = (done.stdout or b"").decode("utf-8", "replace")
        text += (done.stderr or b"").decode("utf-8", "replace")
        result = done.returncode, text
    except Exception as exc:
        result = -1, "ошибка запуска: %s" % exc
    return result


def tail(text, lines=8, width=120):
    """Последние строки вывода, обрезанные по ширине. Один return: str."""
    rows = [row[:width] for row in text.strip().splitlines() if row.strip()]
    return "\n".join(rows[-lines:]) or "(пусто)"


def _ns_build_report(stamp, res):
    """Текст блока утренней сводки. Один return: str."""
    head = str(res.get("out_head") or "").strip()
    origin = str(res.get("out_origin") or "").strip()
    block = [
        "",
        "## Проверка %s" % stamp,
        "",
        "**Оценка набора** (код %s):" % res.get("code_eval"),
        "```",
        tail(str(res.get("out_eval") or ""), 6),
        "```",
        "",
        "**Тесты** (код %s):" % res.get("code_tests"),
        "```",
        tail(str(res.get("out_tests") or ""), 4),
        "```",
        "",
        "**Покрытие:**",
        "```",
        tail(str(res.get("out_cov") or ""), 6),
        "```",
        "",
        "**Качество знаний:**",
        "```",
        tail(str(res.get("out_kq") or ""), 14),
        "```",
        "",
        "**Ротация логов:**",
        "```",
        tail(str(res.get("out_rot") or "(нет данных)"), 6),
        "```",
        "",
        "**Git:** локально `%s`, на сервере `%s`%s"
        % (head, origin, "" if head == origin else " — РАСХОЖДЕНИЕ"),
        "",
        "**Последние коммиты:**",
        "```",
        str(res.get("out_log") or "").strip() or "(нет)",
        "```",
        "",
    ]
    return "\n".join(block)


def main():
    """Собрать статус и дописать блок в отчёт. Один return: int."""
    stamp = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
    code_eval, out_eval = run([PY, "tools/ru_eval.py"])
    code_tests, out_tests = run([PY, "-m", "pytest",
                                 "tests/test_ru_bridge.py",
                                 "tests/test_ru_eval.py",
                                 "tests/test_core_helpers.py",
                                 "-q", "-p", "no:cacheprovider", "--tb=line"])
    _code_head, out_head = run(["git", "rev-parse", "--short", "HEAD"])
    _code_origin, out_origin = run(["git", "rev-parse", "--short", "origin/main"])
    _code_log, out_log = run(["git", "log", "--oneline", "-8"])
    _code_cov, out_cov = run([PY, "tools/ru_coverage.py"])
    _code_kq, out_kq = run([PY, "tools/knowledge_quality.py", "--no-debt-scan",
                            "--save"], timeout=600)
    _code_rot, out_rot = run([PY, "tools/rotate_logs.py"], timeout=300)
    res = {"code_eval": code_eval, "out_eval": out_eval,
           "code_tests": code_tests, "out_tests": out_tests,
           "out_head": out_head, "out_origin": out_origin, "out_log": out_log,
           "out_cov": out_cov, "out_kq": out_kq, "out_rot": out_rot}
    with io.open(REPORT, "a", encoding="utf-8") as handle:
        handle.write(_ns_build_report(stamp, res))
    print("дописано в %s" % REPORT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
