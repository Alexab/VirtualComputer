"""Атомарная запись снимка в длинном пути учебной папки."""

import os

import pytest

from vcomputer.file_lock import atomic_write_bytes


def test_snapshot_temp_path_fits_when_destination_fits(tmp_path, monkeypatch):
    filename = "a" * 64 + ".zip"
    # Такой путь доступен и в Windows без поддержки длинных имён. Ещё
    # 14 символов от старого префикса временного файла уже не помещаются.
    padding = max(1, 254 - len(str(tmp_path / filename)) - 1)
    target = tmp_path / ("я" + "x" * (padding - 1)) / filename
    atomic_write_bytes(target, b"old")
    replace = os.replace
    seen = []

    def watch(source, destination):
        assert source.parent == target.parent
        assert len(str(source)) <= len(str(destination))
        assert source.read_bytes() == b"new"
        assert target.read_bytes() == b"old"
        seen.append(source)
        return replace(source, destination)

    monkeypatch.setattr(os, "replace", watch)
    atomic_write_bytes(target, b"new")
    assert len(seen) == 1 and not seen[0].exists()
    assert target.read_bytes() == b"new"


def test_snapshot_error_preserves_old_copy_and_removes_temp(tmp_path, monkeypatch):
    target = tmp_path / ("a" * 64 + ".zip")
    target.write_bytes(b"old")

    def fail(source, destination):
        raise OSError("write failed")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError, match="write failed"):
        atomic_write_bytes(target, b"new")
    assert target.read_bytes() == b"old"
    assert list(tmp_path.iterdir()) == [target]
