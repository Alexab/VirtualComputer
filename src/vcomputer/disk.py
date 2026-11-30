"""Диск компьютера: папка disk/ и функции vc.disk.*.

Песочница ограничивает только эти функции (и дисковый контроллер): имена —
только «имя» или «подпапка/имя», без «..», абсолютных путей и букв дисков.
Это учебная модель, а не защита: обычный open() в Python видит весь компьютер.
"""

import re
import wave
from pathlib import Path

from .memmap import PCM_BUF, PCM_BUF_SIZE

_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
             *(f"LPT{i}" for i in range(1, 10))}
_PART = re.compile(r"^[\w\-. ]+$")
MAX_NAME = 64

# Коды DISK_STATUS
OK, NO_FILE, BAD_NAME, TOO_BIG, IO_ERROR, NO_SPACE = range(6)


class DiskError(Exception):
    """Ошибка диска с понятным сообщением; status — код как в DISK_STATUS."""

    def __init__(self, message, status=IO_ERROR):
        super().__init__(message)
        self.status = status


class Disk:
    def __init__(self, root, max_file_kib=1024, max_total_kib=16384, max_files=256):
        self.root = Path(root)
        self.max_file = max_file_kib * 1024
        self.max_total = max_total_kib * 1024
        self.max_files = max_files

    # --- имена и пути -------------------------------------------------------

    def path(self, name):
        if not isinstance(name, str):
            raise DiskError(f"Имя файла должно быть строкой, а получено: {name!r}", BAD_NAME)
        if not name or len(name) > MAX_NAME:
            raise DiskError(f"Имя файла должно быть от 1 до {MAX_NAME} символов", BAD_NAME)
        if "\\" in name or ":" in name or name.startswith("/"):
            raise DiskError(f"Недопустимое имя {name!r}: только «имя» или «папка/имя»", BAD_NAME)
        parts = name.split("/")
        for part in parts:
            if part in ("", ".", "..") or not _PART.match(part) or part.endswith((" ", ".")):
                raise DiskError(f"Недопустимое имя {name!r}: буквы, цифры, «_ - .», без «..»", BAD_NAME)
            if part.split(".")[0].upper() in _RESERVED:
                raise DiskError(f"Имя {part!r} зарезервировано в Windows", BAD_NAME)
        self.root.mkdir(parents=True, exist_ok=True)
        root = self.root.resolve()
        path = (root / Path(*parts)).resolve()
        if not path.is_relative_to(root) or path == root:
            raise DiskError(f"Файл {name!r} вне диска компьютера", BAD_NAME)
        return path

    def _usage(self):
        root = self.root.resolve()
        files = [p for p in root.rglob("*") if p.is_file()] if root.exists() else []
        return len(files), sum(p.stat().st_size for p in files)

    def _check_write(self, path, new_size):
        if new_size > self.max_file:
            raise DiskError(f"Файл больше {self.max_file // 1024} КиБ", TOO_BIG)
        count, total = self._usage()
        old = path.stat().st_size if path.exists() else 0
        if not path.exists() and count >= self.max_files:
            raise DiskError(f"На диске уже {self.max_files} файлов — больше нельзя", NO_SPACE)
        if total - old + new_size > self.max_total:
            raise DiskError(f"Диск заполнен: всего можно {self.max_total // 1024} КиБ", NO_SPACE)

    # --- операции -----------------------------------------------------------

    def files(self):
        root = self.root.resolve()
        if not root.exists():
            return []
        return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())

    def exists(self, name):
        return self.path(name).is_file()

    def size(self, name):
        p = self.path(name)
        if not p.is_file():
            raise DiskError(f"Нет файла {name!r}", NO_FILE)
        return p.stat().st_size

    def delete(self, name):
        p = self.path(name)
        if not p.is_file():
            raise DiskError(f"Нет файла {name!r}", NO_FILE)
        p.unlink()

    def load_bytes(self, name, offset=0, length=None):
        p = self.path(name)
        if not p.is_file():
            raise DiskError(f"Нет файла {name!r}", NO_FILE)
        try:
            with p.open("rb") as f:
                f.seek(offset)
                return f.read() if length is None else f.read(length)
        except OSError as e:
            raise DiskError(f"Ошибка чтения {name!r}: {e}", IO_ERROR) from None

    def save_bytes(self, name, data, offset=None, append=False):
        p = self.path(name)
        data = bytes(data)
        old = p.stat().st_size if p.exists() else 0
        if append:
            new_size = old + len(data)
        elif offset is None:
            new_size = len(data)
        else:
            new_size = max(old, offset + len(data))
        self._check_write(p, new_size)
        p.parent.mkdir(parents=True, exist_ok=True)
        try:
            if append:
                with p.open("ab") as f:
                    f.write(data)
            elif offset is None:
                p.write_bytes(data)
            else:
                with p.open("r+b" if p.exists() else "w+b") as f:
                    f.seek(offset)
                    f.write(data)
        except OSError as e:
            raise DiskError(f"Ошибка записи {name!r}: {e}", IO_ERROR) from None
        return len(data)

    def load_text(self, name):
        try:
            return self.load_bytes(name).decode("utf-8")
        except UnicodeDecodeError:
            raise DiskError(f"Файл {name!r} — не текст в UTF-8", IO_ERROR) from None

    def save_text(self, name, text):
        self.save_bytes(name, str(text).encode("utf-8"))

    def load_wav(self, name, mem, offset=0):
        """WAV (PCM 8/16 бит, моно/стерео) -> 8 бит без знака моно в PCM_BUF.
        Возвращает (число сэмплов, частота)."""
        p = self.path(name)
        if not p.is_file():
            raise DiskError(f"Нет файла {name!r}", NO_FILE)
        try:
            with wave.open(str(p), "rb") as w:
                ch, width, rate = w.getnchannels(), w.getsampwidth(), w.getframerate()
                raw = w.readframes(w.getnframes())
        except (wave.Error, EOFError, OSError) as e:
            raise DiskError(f"Не удалось прочитать WAV {name!r}: {e}", IO_ERROR) from None
        if width not in (1, 2):
            raise DiskError("Поддерживаются WAV 8 и 16 бит", IO_ERROR)
        frame = ch * width
        out = bytearray()
        for i in range(0, len(raw) - frame + 1, frame):
            acc = 0
            for c in range(ch):
                o = i + c * width
                if width == 1:
                    acc += raw[o] - 128
                else:
                    acc += int.from_bytes(raw[o:o + 2], "little", signed=True) >> 8
            out.append(max(0, min(255, acc // ch + 128)))
        room = PCM_BUF_SIZE - offset
        if room <= 0:
            raise DiskError("Смещение за пределами PCM-буфера", TOO_BIG)
        out = out[:room]
        mem[PCM_BUF + offset:PCM_BUF + offset + len(out)] = out
        return len(out), rate


# --- функции для программы: vc.disk.* ---------------------------------------------------

def _disk():
    from . import api
    return api._m().disk


def files():
    """Список файлов на диске."""
    return _disk().files()


def exists(name):
    return _disk().exists(name)


def delete(name):
    _disk().delete(name)


def load_text(name):
    return _disk().load_text(name)


def save_text(name, text):
    _disk().save_text(name, text)


def load_bytes(name):
    return _disk().load_bytes(name)


def save_bytes(name, data):
    _disk().save_bytes(name, data)


def load_wav(name, offset=0):
    """Загрузить WAV в PCM_BUF (с переводом в 8 бит моно). Возвращает число сэмплов;
    частота файла записывается в PCM_RATE."""
    from . import api
    from .memmap import PCM_RATE
    from .memory import wr16
    m = api._m()
    count, rate = m.disk.load_wav(name, m.data, offset)
    wr16(m.data, PCM_RATE, min(rate, 0xFFFF))
    return count
