# -*- coding: utf-8 -*-
"""Тихий сторож: ждёт до 08:00, не даёт компьютеру уснуть и дописывает
утреннюю сводку в отчёт. Если машина всё же спала и проснулась (например,
по задаче MirroMorningWake в 07:45), сторож доделывает сводку, если её ещё
нет; повторную сводку за тот же день не делает (night_guard).
"""
import datetime
import os
import subprocess
import sys
import time

ROOT = r"D:\Mirro"
PY = sys.executable or "python"
TARGET_HOUR = 8

sys.path.insert(0, os.path.join(ROOT, "tools"))
from night_guard import (acquire_summary_lock, keep_awake, log_line,
                         release_summary_lock, summary_today_exists)


def _run_summary():
    """Запустить night_status.py, если сводки за сегодня ещё нет. Один return: str."""
    result = "пропуск"
    if summary_today_exists():
        result = "сводка за сегодня уже есть — пропуск"
        log_line(result)
    elif acquire_summary_lock(wait_sec=2):
        try:
            done = subprocess.run([PY, "-X", "utf8", os.path.join(ROOT, "tools", "night_status.py")],
                                  cwd=ROOT, capture_output=True, timeout=3600)
            text = (done.stdout or b"").decode("utf-8", "replace")
            log_line("сводка выполнена, код %s: %s" % (done.returncode, text.strip()[:200]))
            result = text.strip()[:200]
        except Exception as exc:
            log_line("сводка не выполнилась: %s" % exc)
            result = "ошибка: %s" % exc
        finally:
            release_summary_lock()
    else:
        result = "сводку уже делает другой процесс"
        log_line(result)
    return result


log_line("сторож запущен, ждёт %02d:00" % TARGET_HOUR)
log_line("держу систему бодрой (SetThreadExecutionState): %s" % keep_awake())

while True:
    now = datetime.datetime.now()
    target = now.replace(hour=TARGET_HOUR, minute=0, second=0, microsecond=0)
    if target <= now:
        target += datetime.timedelta(days=1)
    wait = (target - now).total_seconds()
    log_line("следующая сводка %s, ждать %.0f с" % (target.strftime("%d.%m %H:%M"), wait))
    time.sleep(min(wait, 600))
    keep_awake()
    if datetime.datetime.now() >= target:
        break

_run_summary()
