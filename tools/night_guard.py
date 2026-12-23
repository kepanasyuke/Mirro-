# -*- coding: utf-8 -*-
"""Общий замок утренней сводки: night_watch и morning_wake не должны
запускать night_status.py одновременно (после пробуждения из сна могут
стартовать оба). Один return у каждой функции."""
import ctypes
import datetime
import io
import os
import time

ROOT = r"D:\Mirro"
REPORT = os.path.join(ROOT, "NIGHT-RUN-REPORT.md")
MARK = os.path.join(ROOT, "NIGHT-RUN-REPORT.log")
LOCK = os.path.join(ROOT, "tools", ".night_status.lock")


def keep_awake():
    """Не давать Windows уснуть по простою (ES_CONTINUOUS|ES_SYSTEM_REQUIRED).
    Один return: bool."""
    ok = False
    try:
        ok = bool(ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001))
    except Exception:
        ok = False
    return ok


def log_line(text, source=""):
    """Дописать строку в NIGHT-RUN-REPORT.log. Один return: None."""
    try:
        with io.open(MARK, "a", encoding="utf-8") as handle:
            stamp = datetime.datetime.now().strftime("%d.%m.%Y %H:%M:%S")
            prefix = (source + ": ") if source else ""
            handle.write("%s %s%s\n" % (stamp, prefix, text))
    except Exception:
        pass
    return None


def summary_today_exists(now=None):
    """Есть ли уже блок «Проверка dd.mm.yyyy» за сегодня в отчёте.
    Один return: bool."""
    day = (now or datetime.datetime.now()).strftime("%d.%m.%Y")
    try:
        with open(REPORT, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        text = ""
    return ("Проверка " + day) in text


def acquire_summary_lock(wait_sec=0):
    """Создаёт lock-файл; если занят — ждёт до wait_sec секунд.
    Устаревший (старше 30 мин) lock удаляется. Один return: bool."""
    got = False
    deadline = time.time() + max(0, int(wait_sec))
    while not got and time.time() <= deadline:
        try:
            fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode("ascii"))
            os.close(fd)
            got = True
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(LOCK) > 1800:
                    os.remove(LOCK)
            except OSError:
                pass
            if not got and time.time() < deadline:
                time.sleep(1)
        except OSError:
            deadline = 0
    return got


def release_summary_lock():
    """Снимает lock-файл (если он наш). Один return: None."""
    try:
        os.remove(LOCK)
    except OSError:
        pass
    return None
