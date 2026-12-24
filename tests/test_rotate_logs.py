# -*- coding: utf-8 -*-
"""Тесты tools/rotate_logs.py: ротация по размеру, keep, dry-run, занятый файл,
сжатие gzip для logs/*.bak."""
import gzip
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (str(ROOT), str(ROOT / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import rotate_logs  # noqa: E402


def _rl_test_write(path, data):
    """Записать байты в тестовый лог. Один return: Path."""
    path.write_bytes(data)
    return path


def test_rotate_moves_large_log_to_one(tmp_path):
    path = _rl_test_write(tmp_path / "calls.jsonl", b"a" * 100)
    events = rotate_logs.rotate_logs(tmp_path, max_bytes=50, keep=2)
    assert len(events) == 1
    assert events[0]["status"] == "rotated"
    assert events[0]["size"] == 100
    assert not path.exists()
    assert (tmp_path / "calls.jsonl.1").read_bytes() == b"a" * 100
    assert not list(tmp_path.glob("*.rotating.*"))


def test_small_file_is_not_rotated(tmp_path):
    path = _rl_test_write(tmp_path / "daemon.log", b"short")
    events = rotate_logs.rotate_logs(tmp_path, max_bytes=50, keep=2)
    assert len(events) == 1
    assert events[0]["status"] == "skipped"
    assert path.read_bytes() == b"short"
    assert not (tmp_path / "daemon.log.1").exists()


def test_keep_shifts_and_drops_oldest(tmp_path):
    path = tmp_path / "dev_executor.log"
    for marker in (b"A", b"B", b"C"):
        _rl_test_write(path, marker)
        rotate_logs.rotate_logs(tmp_path, max_bytes=1, keep=2)
    assert (tmp_path / "dev_executor.log.1").read_bytes() == b"C"
    assert (tmp_path / "dev_executor.log.2").read_bytes() == b"B"
    assert not (tmp_path / "dev_executor.log.3").exists()
    assert not path.exists()


def test_dry_run_changes_nothing(tmp_path):
    path = _rl_test_write(tmp_path / "auto_kg.log", b"new-content-big")
    old = _rl_test_write(tmp_path / "auto_kg.log.1", b"old")
    events = rotate_logs.rotate_logs(tmp_path, max_bytes=5, keep=2, dry_run=True)
    assert events[0]["status"] == "dry-run"
    assert path.read_bytes() == b"new-content-big"
    assert old.read_bytes() == b"old"
    assert not (tmp_path / "auto_kg.log.2").exists()


def test_locked_file_is_skipped_without_raising(tmp_path, monkeypatch):
    path = _rl_test_write(tmp_path / "calls.jsonl", b"x" * 100)

    def _deny_move(src, dst):
        raise PermissionError("файл занят")

    monkeypatch.setattr(rotate_logs, "_rl_move", _deny_move)
    events = rotate_logs.rotate_logs(tmp_path, max_bytes=50, keep=2)
    assert events[0]["status"] == "locked"
    assert "занят" in events[0]["detail"]
    assert path.read_bytes() == b"x" * 100
    assert not (tmp_path / "calls.jsonl.1").exists()
    assert not list(tmp_path.glob("*.rotating.*"))


def test_failed_last_move_restores_current_file(tmp_path, monkeypatch):
    path = _rl_test_write(tmp_path / "calls.jsonl", b"keep-me")
    real_move = rotate_logs._rl_move
    state = {"calls": 0}

    def _fake_move_fail_second(src, dst):
        state["calls"] += 1
        if state["calls"] == 2:
            raise PermissionError("архив занят")
        return real_move(src, dst)

    monkeypatch.setattr(rotate_logs, "_rl_move", _fake_move_fail_second)
    events = rotate_logs.rotate_logs(tmp_path, max_bytes=1, keep=1)
    assert events[0]["status"] == "locked"
    assert path.read_bytes() == b"keep-me"
    assert not (tmp_path / "calls.jsonl.1").exists()
    assert not list(tmp_path.glob("*.rotating.*"))


def test_rotation_ignores_bak_and_txt(tmp_path):
    _rl_test_write(tmp_path / "mindstream.jsonl.bak", b"b" * 100)
    _rl_test_write(tmp_path / "chat_trace.txt", b"t" * 100)
    app = _rl_test_write(tmp_path / "daemon.log", b"l" * 100)
    events = rotate_logs.rotate_logs(tmp_path, max_bytes=50, keep=2)
    assert len(events) == 1
    assert events[0]["name"] == "daemon.log"
    assert not app.exists()
    assert (tmp_path / "daemon.log.1").exists()
    assert (tmp_path / "mindstream.jsonl.bak").read_bytes() == b"b" * 100
    assert (tmp_path / "chat_trace.txt").read_bytes() == b"t" * 100
    assert not (tmp_path / "mindstream.jsonl.bak.1").exists()


def test_gzip_bak_compresses_and_verifies(tmp_path):
    data = ("строка лога\n" * 500).encode("utf-8")
    bak = _rl_test_write(tmp_path / "mindstream.jsonl.bak", data)
    events = rotate_logs.compress_backups(tmp_path)
    assert events[0]["status"] == "compressed"
    archive = tmp_path / "mindstream.jsonl.bak.gz"
    assert archive.exists()
    assert not bak.exists()
    assert gzip.decompress(archive.read_bytes()) == data
    assert not list(tmp_path.glob("*.tmp.*"))


def test_gzip_bak_dry_run_keeps_original(tmp_path):
    data = b"backup-data" * 100
    bak = _rl_test_write(tmp_path / "mindstream.jsonl.bak", data)
    events = rotate_logs.compress_backups(tmp_path, dry_run=True)
    assert events[0]["status"] == "dry-run"
    assert bak.exists()
    assert not (tmp_path / "mindstream.jsonl.bak.gz").exists()


def test_gzip_bak_existing_archive_skipped(tmp_path):
    bak = _rl_test_write(tmp_path / "mindstream.jsonl.bak", b"data")
    _rl_test_write(tmp_path / "mindstream.jsonl.bak.gz", b"old")
    events = rotate_logs.compress_backups(tmp_path)
    assert events[0]["status"] == "skipped"
    assert "уже есть" in events[0]["detail"]
    assert bak.exists()


def test_cli_dry_run_reports_without_changes(tmp_path, capsys):
    path = _rl_test_write(tmp_path / "dialog_daemon.log", b"z" * 200)
    code = rotate_logs.main(["--dir", str(tmp_path), "--max-mb", "0.000001",
                             "--keep", "2", "--dry-run"])
    out = capsys.readouterr().out
    assert code == 0
    assert "будет повёрнут" in out
    assert path.exists()
    assert not (tmp_path / "dialog_daemon.log.1").exists()


def test_cli_gzip_bak_flag(tmp_path):
    data = b"backup" * 200
    bak = _rl_test_write(tmp_path / "mindstream.jsonl.bak", data)
    code = rotate_logs.main(["--dir", str(tmp_path), "--gzip-bak"])
    assert code == 0
    assert not bak.exists()
    assert gzip.decompress((tmp_path / "mindstream.jsonl.bak.gz").read_bytes()) == data


def test_night_status_runs_rotation():
    source = (ROOT / "tools" / "night_status.py").read_text("utf-8")
    assert "tools/rotate_logs.py" in source
