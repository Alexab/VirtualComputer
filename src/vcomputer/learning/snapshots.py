"""Фиксация исходных файлов опыта до исполнения в отдельном процессе."""

from __future__ import annotations

import hashlib
import io
import json
import stat
import zipfile
from dataclasses import dataclass
from pathlib import Path

from ..file_lock import atomic_write_bytes
from .catalog import _MAX_CODE_BYTES, LearningError

_EXCLUDED = {".git", ".venv", "venv", ".vcomputer", "__pycache__", "screenshots", "disk"}
_MAX_TOTAL = 20 * 1024 * 1024
_MAX_FILES = 300


def _read(path, limit):
    with path.open("rb") as stream:
        content = stream.read(limit + 1)
    if len(content) > limit:
        raise LearningError("Слишком большой файл опыта. Проверьте размер кода и ресурсов.")
    return content


def _entries(folder):
    for path in sorted(folder.iterdir()):
        if path.name.casefold() in _EXCLUDED or path.suffix.casefold() in (".pyc", ".pyo"):
            continue
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise LearningError("В папке опыта нельзя использовать ссылки на другие файлы или папки.")
        if stat.S_ISDIR(info.st_mode):
            yield from _entries(path)
        elif stat.S_ISREG(info.st_mode):
            yield path
        else:
            raise LearningError("В папке опыта есть объект, который нельзя скопировать.")


@dataclass(frozen=True)
class SourceSnapshot:
    files: dict[str, bytes]
    digest: str

    @classmethod
    def capture(cls, folder: Path, task_id: str, version: int):
        """Отпечаток и содержимое получены одним чтением. Диск каждого опыта пуст."""
        files = {}
        remaining = _MAX_TOTAL
        for path in _entries(folder):
            if len(files) >= _MAX_FILES:
                raise LearningError("В папке опыта больше 300 файлов.")
            name = path.relative_to(folder).as_posix()
            raw = _read(path, min(remaining, _MAX_CODE_BYTES) if name == "main.py" else remaining)
            remaining -= len(raw)
            files[name] = raw
        if "main.py" not in files:
            raise LearningError("В папке опыта отсутствует main.py. Создайте новую попытку.")
        hashes = {name: hashlib.sha256(raw).hexdigest() for name, raw in files.items()}
        key = json.dumps([task_id, version, hashes], sort_keys=True).encode("utf-8")
        return cls(files, hashlib.sha256(key).hexdigest())

    @property
    def script_sha256(self):
        return hashlib.sha256(self.files["main.py"]).hexdigest()

    def validate_replacement(self, raw):
        size = len(raw) + sum(len(data) for name, data in self.files.items() if name != "main.py")
        if size > _MAX_TOTAL:
            raise LearningError("Папка опыта превысит 20 МиБ. Сохранённый файл не изменён.")

    def extract(self, target: Path):
        target.mkdir()
        for name, raw in self.files.items():
            path = target / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        (target / "disk").mkdir()

    def archive(self, root: Path):
        """Одинаковый набор файлов хранится на диске только один раз."""
        path = root / (self.digest + ".zip")
        if not path.exists():
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for name, raw in self.files.items():
                    archive.writestr(name, raw)
            atomic_write_bytes(path, buffer.getvalue())
