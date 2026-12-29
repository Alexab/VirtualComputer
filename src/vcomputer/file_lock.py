"""Межпроцессная блокировка и атомарная запись файлов состояния с fsync."""

from __future__ import annotations

import os
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

if os.name == "nt":
    import msvcrt
else:
    import fcntl


_THREAD_LOCKS_GUARD = threading.Lock()
_THREAD_LOCKS: dict[str, threading.RLock] = {}
_THREAD_STATE = threading.local()


def _thread_lock_for(key: str) -> threading.RLock:
    with _THREAD_LOCKS_GUARD:
        lock = _THREAD_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _THREAD_LOCKS[key] = lock
        return lock


def _depth_map() -> dict[str, int]:
    depths = getattr(_THREAD_STATE, "depths", None)
    if depths is None:
        depths = {}
        _THREAD_STATE.depths = depths
    return depths


@contextmanager
def file_lock(path: Path | str, timeout: float = 10.0):
    """Реентерабельная (внутри потока) потоковая и межпроцессная блокировка для файла path."""
    target = Path(path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    lock_path = target.with_name(target.name + ".lock")
    key = str(lock_path)
    tlock = _thread_lock_for(key)

    with tlock:
        depths = _depth_map()
        depth = depths.get(key, 0)
        if depth > 0:
            depths[key] = depth + 1
            try:
                yield
            finally:
                depths[key] -= 1
            return

        stream = lock_path.open("a+b")
        locked = False
        deadline = time.monotonic() + max(0.1, timeout)
        try:
            if os.name == "nt":
                stream.seek(0, os.SEEK_END)
                if stream.tell() == 0:
                    stream.write(b"0")
                    stream.flush()
                while True:
                    try:
                        stream.seek(0)
                        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                        locked = True
                        break
                    except OSError:
                        if time.monotonic() >= deadline:
                            raise TimeoutError(f"Не удалось получить блокировку файла {target.name}") from None
                        time.sleep(0.02)
            else:
                while True:
                    try:
                        fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                        locked = True
                        break
                    except OSError:
                        if time.monotonic() >= deadline:
                            raise TimeoutError(f"Не удалось получить блокировку файла {target.name}") from None
                        time.sleep(0.02)
            depths[key] = 1
            try:
                yield
            finally:
                depths.pop(key, None)
        finally:
            if locked:
                try:
                    if os.name == "nt":
                        stream.seek(0)
                        msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
                except OSError:
                    pass
            try:
                stream.close()
            except OSError:
                pass


def atomic_write_bytes(path: Path | str, data: bytes, *, backup_suffix: str | None = None) -> None:
    """Атомарно записать байты через уникальный временный файл, fsync и os.replace."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if backup_suffix and target.exists():
        # Не обнуляем прежнюю копию при сбое записи. При нехватке места
        # исходный файл останется на месте, а вызывающий код сообщит об ошибке.
        atomic_write_bytes(target.with_suffix(backup_suffix), target.read_bytes())

    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=target.parent,
            # Имя архива снимка уже содержит 64 символа хеша. Повторять его
            # во временном имени нельзя: итоговый путь может помещаться в
            # ограничение Windows, а промежуточный оказаться длиннее.
            prefix=".vc-",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temp_path = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        last_err: OSError | None = None
        for attempt in range(5):
            try:
                os.replace(temp_path, target)
                temp_path = None
                return
            except PermissionError as exc:
                last_err = exc
                time.sleep(0.02 * (attempt + 1))
        if last_err is not None:
            raise last_err
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass


def atomic_write_text(path: Path | str, text: str, *, backup_suffix: str | None = None) -> None:
    """Атомарно записать UTF-8 текст через уникальный временный файл и fsync."""
    atomic_write_bytes(path, text.encode("utf-8"), backup_suffix=backup_suffix)
