# -*- coding: utf-8 -*-
"""Утренний будильник: задача Планировщика с WakeToRun ~07:45 будит машину,
держит её бодрой и дописывает утреннюю сводку, если night_watch её ещё не сделал.
Один return у каждой функции.
"""
import os
import subprocess
import sys

ROOT = r"D:\Mirro"
PY = sys.executable or "python"

sys.path.insert(0, os.path.join(ROOT, "tools"))
from night_guard import (acquire_summary_lock, keep_awake, log_line,
                         release_summary_lock, summary_today_exists)


def main():
    """Проверить сводку за сегодня и при отсутствии — сделать. Один return: int."""
    keep_awake()
    code = 0
    if summary_today_exists():
        log_line("будильник: сводка за сегодня уже есть — пропуск")
    elif acquire_summary_lock(wait_sec=5):
        try:
            done = subprocess.run([PY, "-X", "utf8", os.path.join(ROOT, "tools", "night_status.py")],
                                  cwd=ROOT, capture_output=True, timeout=1800)
            text = (done.stdout or b"").decode("utf-8", "replace")
            log_line("будильник: сводка выполнена, код %s: %s"
                     % (done.returncode, text.strip()[:200]))
            code = done.returncode
        except Exception as exc:
            log_line("будильник: ошибка: %s" % exc)
            code = 1
        finally:
            release_summary_lock()
    else:
        log_line("будильник: сводку уже делает другой процесс — пропуск")
    return code


if __name__ == "__main__":
    sys.exit(main())
