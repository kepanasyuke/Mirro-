# -*- coding: utf-8 -*-
"""Ротация логов Mirro по размеру.

Просматривает logs/*.log и logs/*.jsonl, файлы больше порога (по умолчанию
10 МБ) переименовывает в .1, старые копии сдвигает (.1 -> .2, ...), лишние
удаляет (--keep). Занятый файл (Windows PermissionError) пропускается с
сообщением, работа не падает. Бэкапы logs/*.bak ротация не трогает; их можно
отдельно сжать gzip флагом --gzip-bak (оригинал удаляется только после
проверки архива).

Запуск:
  python tools/rotate_logs.py            # порог 10 МБ, хранить 3 копии
  python tools/rotate_logs.py --dry-run  # только показать, что было бы
  python tools/rotate_logs.py --max-mb 5 --keep 5
  python tools/rotate_logs.py --gzip-bak # сжать logs/*.bak в .gz
"""
import argparse
import gzip
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGS_DIR = ROOT / "logs"
DEFAULT_MAX_MB = 10.0
DEFAULT_MAX_BYTES = int(DEFAULT_MAX_MB * 1024 * 1024)
DEFAULT_KEEP = 3
DEFAULT_EXTENSIONS = (".log", ".jsonl")
CHUNK = 1024 * 1024
_STATUS_RU = {
    "rotated": "повёрнут",
    "dry-run": "будет повёрнут",
    "locked": "пропущен (файл занят)",
    "error": "ошибка",
    "skipped": "не требуется",
    "compressed": "сжат gzip",
}


def _rl_extensions(extensions):
    """Нормализовать расширения в нижнем регистре. Один return: tuple."""
    items = extensions if isinstance(extensions, (list, tuple)) else str(extensions).split(",")
    return tuple("." + str(item).strip().lstrip(".").lower()
                 for item in items if str(item).strip())


def _rl_find_logs(logs_dir, extensions):
    """Файлы логов верхнего уровня с нужными расширениями, по имени.
    Один return: list[Path]."""
    exts = _rl_extensions(extensions)
    try:
        files = [item for item in Path(logs_dir).iterdir()
                 if item.is_file() and item.suffix.lower() in exts]
    except OSError:
        files = []
    return sorted(files, key=lambda item: item.name.lower())


def _rl_archive(path, index):
    """Путь архивной копии path с номером index. Один return: Path."""
    return path.with_name("%s.%d" % (path.name, index))


def _rl_move(src, dst):
    """Переместить/переименовать файл (os.replace). Один return: None."""
    os.replace(str(src), str(dst))
    return None


def _rl_unlink_quiet(path):
    """Удалить файл, не падая на ошибке. Один return: None."""
    try:
        if path.exists():
            path.unlink()
    except OSError:
        pass
    return None


def _rl_shift(path, keep):
    """Сдвинуть текущий файл в .1, освободив место под keep копий.

    Сначала текущий файл уносится во временное имя: если он занят другим
    процессом, PermissionError случится до изменения архивов. Один return:
    list[str] — что сделано."""
    actions = []
    pending = path.with_name("%s.rotating.%d" % (path.name, os.getpid()))
    _rl_move(path, pending)
    try:
        oldest = _rl_archive(path, keep)
        if oldest.exists():
            oldest.unlink()
            actions.append("удалён %s" % oldest.name)
        for index in range(keep - 1, 0, -1):
            source = _rl_archive(path, index)
            if source.exists():
                target = _rl_archive(path, index + 1)
                _rl_move(source, target)
                actions.append("%s -> %s" % (source.name, target.name))
        first = _rl_archive(path, 1)
        _rl_move(pending, first)
        actions.append("%s -> %s" % (path.name, first.name))
    except Exception:
        if pending.exists() and not path.exists():
            try:
                _rl_move(pending, path)
            except OSError:
                pass
        raise
    return actions


def rotate_file(path, max_bytes=DEFAULT_MAX_BYTES, keep=DEFAULT_KEEP, dry_run=False):
    """Ротировать один файл, если достиг порога. Один return: dict."""
    path = Path(path)
    event = {"name": path.name, "path": str(path), "size": 0,
             "status": "skipped", "detail": ""}
    try:
        size = path.stat().st_size
    except OSError as exc:
        event["status"] = "error"
        event["detail"] = str(exc)
    else:
        event["size"] = size
        if size >= max_bytes:
            first = _rl_archive(path, 1)
            if dry_run:
                event["status"] = "dry-run"
                event["detail"] = "будет %s -> %s" % (path.name, first.name)
            else:
                try:
                    actions = _rl_shift(path, max(1, int(keep)))
                    event["status"] = "rotated"
                    event["detail"] = "; ".join(actions)
                except PermissionError as exc:
                    event["status"] = "locked"
                    event["detail"] = "файл занят: %s" % exc
                except OSError as exc:
                    event["status"] = "error"
                    event["detail"] = str(exc)
    return event


def rotate_logs(logs_dir=None, max_bytes=DEFAULT_MAX_BYTES, keep=DEFAULT_KEEP,
                dry_run=False, extensions=DEFAULT_EXTENSIONS):
    """Ротация логов в каталоге. Один return: list[dict]."""
    directory = Path(logs_dir) if logs_dir is not None else LOGS_DIR
    events = []
    if directory.is_dir():
        for path in _rl_find_logs(directory, extensions):
            events.append(rotate_file(path, max_bytes=max_bytes, keep=keep,
                                      dry_run=dry_run))
    return events


def _rl_write_gzip(src_path, dst_path):
    """Потоково сжать src_path в dst_path. Один return: None."""
    with open(src_path, "rb") as src, gzip.open(str(dst_path), "wb", compresslevel=9) as dst:
        while True:
            chunk = src.read(CHUNK)
            if not chunk:
                break
            dst.write(chunk)
    return None


def _rl_gzip_size_ok(gz_path, expected_size):
    """Архив читается целиком и даёт expected_size байт. Один return: bool."""
    total = 0
    ok = False
    try:
        with gzip.open(str(gz_path), "rb") as handle:
            while True:
                chunk = handle.read(CHUNK)
                if not chunk:
                    break
                total += len(chunk)
        ok = total == expected_size
    except (OSError, EOFError):
        ok = False
    return ok


def _rl_compress_run(path, target, size):
    """Сжать .bak в .gz, проверить и только потом убрать оригинал.
    Один return: dict."""
    event = {"name": path.name, "path": str(path), "size": size,
             "status": "error", "detail": ""}
    tmp = target.with_name(target.name + ".tmp.%d" % os.getpid())
    try:
        _rl_write_gzip(path, tmp)
    except PermissionError as exc:
        _rl_unlink_quiet(tmp)
        event["status"] = "locked"
        event["detail"] = "файл занят: %s" % exc
    except OSError as exc:
        _rl_unlink_quiet(tmp)
        event["detail"] = str(exc)
    else:
        if _rl_gzip_size_ok(tmp, size):
            moved = False
            try:
                _rl_move(tmp, target)
                moved = True
            except PermissionError as exc:
                event["status"] = "locked"
                event["detail"] = "архив занят: %s" % exc
            except OSError as exc:
                event["detail"] = str(exc)
            if moved:
                try:
                    path.unlink()
                except OSError as exc:
                    event["status"] = "compressed"
                    event["detail"] = "%s создан, оригинал не удалён: %s" % (target.name, exc)
                else:
                    event["status"] = "compressed"
                    event["detail"] = "%s (было %d байт)" % (target.name, size)
            else:
                _rl_unlink_quiet(tmp)
        else:
            _rl_unlink_quiet(tmp)
            event["detail"] = "проверка архива не прошла"
    return event


def _rl_compress_one(path, dry_run=False):
    """Сжать один файл .bak. Один return: dict."""
    path = Path(path)
    target = path.with_name(path.name + ".gz")
    event = {"name": path.name, "path": str(path), "size": 0,
             "status": "skipped", "detail": ""}
    try:
        size = path.stat().st_size
    except OSError as exc:
        event["status"] = "error"
        event["detail"] = str(exc)
    else:
        event["size"] = size
        if target.exists():
            event["detail"] = "архив уже есть: %s" % target.name
        elif dry_run:
            event["status"] = "dry-run"
            event["detail"] = "будет сжат в %s" % target.name
        else:
            event = _rl_compress_run(path, target, size)
    return event


def compress_backups(logs_dir=None, dry_run=False):
    """Сжать все *.bak верхнего уровня в каталоге логов. Один return: list[dict]."""
    directory = Path(logs_dir) if logs_dir is not None else LOGS_DIR
    events = []
    if directory.is_dir():
        files = [item for item in directory.iterdir()
                 if item.is_file() and item.suffix.lower() == ".bak"]
        for path in sorted(files, key=lambda item: item.name.lower()):
            events.append(_rl_compress_one(path, dry_run=dry_run))
    return events


def format_events(events):
    """Текст для консоли по событиям ротации. Один return: str."""
    lines = []
    active = [event for event in events if event.get("status") != "skipped"]
    if not active:
        lines.append("ротация не требуется (проверено файлов: %d)" % len(events))
    else:
        for event in active:
            status = _STATUS_RU.get(event.get("status", ""), str(event.get("status", "")))
            detail = event.get("detail") or ""
            suffix = (" — " + detail) if detail else ""
            lines.append("%s: %s, %d байт%s"
                         % (event.get("name", ""), status, int(event.get("size", 0)), suffix))
    return "\n".join(lines)


def main(argv=None):
    """CLI ротации логов. Один return: int (код выхода)."""
    parser = argparse.ArgumentParser(description="Ротация логов Mirro по размеру")
    parser.add_argument("--dir", default=str(LOGS_DIR), help="каталог логов (по умолчанию logs/)")
    parser.add_argument("--max-mb", type=float, default=DEFAULT_MAX_MB,
                        help="порог в МБ (по умолчанию 10)")
    parser.add_argument("--keep", type=int, default=DEFAULT_KEEP,
                        help="сколько копий .1/.2/... хранить (по умолчанию 3)")
    parser.add_argument("--dry-run", action="store_true", help="только показать действия")
    parser.add_argument("--gzip-bak", action="store_true", help="сжать logs/*.bak в .gz")
    parser.add_argument("--ext", default=",".join(DEFAULT_EXTENSIONS),
                        help="расширения логов через запятую (по умолчанию .log,.jsonl)")
    args = parser.parse_args(argv)
    if args.max_mb <= 0:
        parser.error("--max-mb должен быть больше 0")
    if args.keep < 1:
        parser.error("--keep должен быть >= 1")
    max_bytes = max(1, int(args.max_mb * 1024 * 1024))
    directory = Path(args.dir)
    events = rotate_logs(directory, max_bytes=max_bytes, keep=args.keep,
                         dry_run=args.dry_run, extensions=args.ext)
    if args.gzip_bak:
        events.extend(compress_backups(directory, dry_run=args.dry_run))
    print(format_events(events))
    code = 1 if any(event.get("status") == "error" for event in events) else 0
    return code


if __name__ == "__main__":
    sys.exit(main())
