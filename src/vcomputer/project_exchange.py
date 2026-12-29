"""Локальное портфолио и безопасный переносимый формат .vcproject."""

import base64
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import stat
import time
import unicodedata
import zipfile
import zlib
from pathlib import Path, PurePosixPath
from importlib import resources

from ._version import __version__
from .config import tomllib
from .file_lock import atomic_write_text, file_lock
from .lab import DEVICES, LabError, validate_circuit


FORMAT = "virtual-computer-project"
SCHEMA_VERSION = 1
EXTENDED_SCHEMA_VERSION = 2
# Один публичный выпуск объединяет все три набора команд и профиль стенда.
_FORMAT_2_MINIMUM = "0.1.2"
_ISA_RELEASES = dict.fromkeys((1, 2, 3), _FORMAT_2_MINIMUM)
MAX_PACKAGE_BYTES = 15 * 1024 * 1024
MAX_UNPACKED_BYTES = 20 * 1024 * 1024
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_FILES = 300
MAX_PREVIEW_BYTES = 1024 * 1024
_ENTRY_ID = re.compile(r"^[A-Za-z0-9_-]{8,40}$")
_ASSET_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".wav", ".ogg", ".mp3",
                     ".ttf", ".otf", ".json", ".txt", ".dat", ".bin"}
_ROOT_FILES = {"main.py", "README.md", "LICENSE", "LICENSE.txt", "project.md", "project.json", "vcomputer.toml", "preview.png"}
_REQUIRED_FOR_EXPORT = {"project.json", "vcomputer.toml", "LICENSE", "LICENSE.txt"}
_SKIP_DIRS = {".git", ".vcomputer", ".venv", "venv", "env", "__pycache__", "disk", "screenshots"}
_SAMPLE_PROJECTS = {
    "snake": {
        "title": "Змейка",
        "description": "Текстовая игра: состояние, клавиатура и звук.",
        "skills": ["игровое состояние", "клавиатура", "текстовая видеопамять"],
    },
    "ball": {
        "title": "Мяч с отскоком",
        "description": "Графика, движение по кадрам и двойная буферизация.",
        "skills": ["координаты", "анимация", "двойная буферизация", "звук"],
    },
    "paint": {
        "title": "Рисовалка мышью",
        "description": "Мышь, цветовая палитра и графические примитивы.",
        "skills": ["мышь", "палитра", "графика"],
    },
}


class ProjectError(ValueError):
    """Ошибка локального проекта или пакета переноса."""


def _safe_title(title):
    title = " ".join(str(title or "").split()).strip()
    if not title or len(title) > 80 or any(ord(char) < 32 for char in title):
        raise ProjectError("Название проекта должно содержать от 1 до 80 печатных символов.")
    return title


def _safe_metadata(title, description="", skills=None):
    title = _safe_title(title)
    description = str(description or "").strip()
    if len(description) > 2000:
        raise ProjectError("Описание проекта не должно быть длиннее 2000 символов.")
    if skills is None:
        skills = []
    if not isinstance(skills, (list, tuple)):
        raise ProjectError("Список навыков должен быть списком коротких подписей.")
    clean_skills = []
    for skill in skills[:30]:
        text = " ".join(str(skill).split()).strip()
        if text and len(text) <= 60 and not any(ord(char) < 32 for char in text):
            if text not in clean_skills:
                clean_skills.append(text)
    return {"title": title, "description": description, "skills": clean_skills,
            "entry": "main.py", "minimum_vcomputer": __version__}


def _slug(title):
    normalized = unicodedata.normalize("NFKC", title).lower()
    normalized = re.sub(r"[^\w]+", "-", normalized, flags=re.UNICODE).strip("-_")
    return normalized[:48] or "project"


def _folder_under(root, folder):
    root = Path(root).resolve()
    folder = Path(folder).resolve()
    try:
        folder.relative_to(root)
    except ValueError:
        raise ProjectError("Проект должен находиться внутри учебной папки.") from None
    if not folder.is_dir():
        raise ProjectError("Папка проекта не найдена.")
    return folder


def _relative_file_name(value):
    if not isinstance(value, str) or "\\" in value or "\0" in value:
        raise ProjectError("В архиве найден неверный путь.")
    path = PurePosixPath(value)
    if value != path.as_posix() or path.is_absolute() or not path.parts or any(part in ("", ".", "..") for part in path.parts):
        raise ProjectError("Путь архива должен оставаться внутри папки проекта.")
    reserved = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                *(f"LPT{i}" for i in range(1, 10))}
    if any(re.search(r"[<>:\"|?*]", part) or part.endswith((".", " ")) or
           part.split(".", 1)[0].upper() in reserved for part in path.parts):
        raise ProjectError("Путь содержит имя, которое нельзя безопасно создать в Windows.")
    if any(part.startswith(".") for part in path.parts) or any(part.lower() in _SKIP_DIRS for part in path.parts):
        raise ProjectError("Архив содержит скрытую или служебную папку.")
    if len(path.as_posix()) > 240:
        raise ProjectError("Слишком длинный путь в архиве.")
    return path


def _allowed_project_file(relative, *, circuit=None):
    name = relative.as_posix()
    if name in _ROOT_FILES or name == circuit == "circuit.json":
        return True
    if relative.suffix.lower() in {".py", ".asm"}:
        return True
    return relative.parts[0] == "assets" and relative.suffix.lower() in _ASSET_EXTENSIONS


def _devices(raw):
    if raw is None:
        raise ProjectError("В проекте отсутствует схема circuit.json.")
    if len(raw) > 256 * 1024:
        raise ProjectError("Размер схемы circuit.json должен быть не больше 256 КиБ.")
    try:
        circuit = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeError, ValueError, RecursionError):
        raise ProjectError("Не удалось прочитать схему circuit.json.") from None
    if (not isinstance(circuit, dict) or type(circuit.get("version")) is not int
            or circuit["version"] != 1 or not isinstance(circuit.get("modules"), list)
            or not isinstance(circuit.get("wires"), list)):
        raise ProjectError("Нужна схема circuit.json версии 1 со списками modules и wires.")
    if len(circuit["modules"]) > 64 or len(circuit["wires"]) > 256:
        raise ProjectError("В проекте допустимо до 64 модулей и 256 проводов.")
    devices, missing = set(), set()
    for module in circuit["modules"]:
        kind = module.get("type") if isinstance(module, dict) else None
        if not isinstance(kind, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,47}", kind):
            raise ProjectError("Тип устройства должен быть коротким идентификатором.")
        if type(module.get("version")) is not int or module["version"] < 1:
            raise ProjectError(f"Для устройства {kind} укажите положительный номер версии.")
        if kind not in DEVICES or module["version"] != 1:
            missing.add(f"{kind} (версия {module['version']})")
        devices.add(kind)
    if not missing:
        try:
            validate_circuit(circuit)
        except LabError as error:
            raise ProjectError(str(error)) from None
    return sorted(devices), sorted(missing)


def _runtime(read, minimum, *, allow_preview=False):
    """Определить требования по самим настройкам и схеме, без исполнения программы."""
    data = read("vcomputer.toml")
    try:
        config = tomllib.loads(data.decode("utf-8-sig")) if data is not None else {}
    except (UnicodeError, tomllib.TOMLDecodeError, RecursionError):
        raise ProjectError("Не удалось прочитать настройки vcomputer.toml.") from None
    run = config.get("run", {})
    if not isinstance(run, dict):
        raise ProjectError("В vcomputer.toml нужна таблица [run].")
    entry = _relative_file_name(run.get("main", "main.py"))
    language = {".py": "python", ".asm": "asm"}.get(entry.suffix.lower())
    if not language:
        raise ProjectError("В [run].main укажите файл Python (.py) или ассемблера (.asm).")
    result = {"entry": entry.as_posix(), "language": language, "device_profile": 2, "required_devices": []}
    requirements = [minimum] if minimum is not None else []
    missing = []
    if language == "asm":
        isa = run.get("isa", 1)
        if type(isa) is not int or isa not in _ISA_RELEASES:
            raise ProjectError("В [run].isa укажите версию набора команд 1, 2 или 3.")
        result["isa_version"] = isa
        requirements.append(_ISA_RELEASES[isa])
    elif "isa" in run:
        raise ProjectError("Версия [run].isa задаётся только для точки входа .asm.")
    if entry.as_posix() != "main.py":
        requirements.append(_FORMAT_2_MINIMUM)
    if "lab" in config:
        lab = config["lab"]
        if not isinstance(lab, dict) or type(lab.get("profile")) is not int or lab["profile"] != 3:
            raise ProjectError("Для схемы нужен профиль устройств 3 в разделе [lab].")
        if lab.get("circuit") != "circuit.json":
            raise ProjectError("В [lab].circuit укажите файл circuit.json в корне проекта.")
        types, missing = _devices(read("circuit.json"))
        result.update(circuit="circuit.json", device_profile=3, required_devices=types)
        requirements.append(_FORMAT_2_MINIMUM)
    required = max(requirements or [__version__], key=_version_tuple)
    if missing:
        message = (f"Тип устройства или его версия недоступны — {', '.join(missing)}. "
                   f"Для запуска нужен Virtual Computer {required} или новее с поддержкой этих модулей.")
        if not allow_preview:
            raise ProjectError(message)
        result.update(compatibility_error=message, minimum_vcomputer=required)
    else:
        result["minimum_vcomputer"] = _compatible_version(required)
    return result


def _local_file(folder, name):
    path = folder
    for part in _relative_file_name(name).parts:
        path /= part
        if not os.path.lexists(path):
            return None
        if _linked_path(path):
            raise ProjectError(f"Файл {name!r} или его родительская папка является ссылкой.")
    if not path.is_file():
        raise ProjectError(f"Для {name!r} нужен обычный файл.")
    return path


def _folder_runtime(folder, minimum):
    def read(name):
        path = _local_file(folder, name)
        if path is None:
            return None
        with path.open("rb") as stream:
            data = stream.read(MAX_FILE_BYTES + 1)
        if len(data) > MAX_FILE_BYTES:
            raise ProjectError(f"Файл {name!r} больше 8 МиБ.")
        return data

    runtime = _runtime(read, minimum)
    if _local_file(folder, runtime["entry"]) is None:
        raise ProjectError(f"В папке проекта не найден {runtime['entry']}.")
    return runtime


def _schema(runtime, files):
    if (runtime["entry"] != "main.py" or runtime.get("circuit")
            or any(name.lower().endswith(".asm") for name in files)):
        return EXTENDED_SCHEMA_VERSION
    return SCHEMA_VERSION


def _update_metadata(item, metadata):
    for key in ("isa_version", "circuit"):
        item.pop(key, None)
    item.update(metadata)


def _safe_preview(path):
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    if not _is_preview(data):
        return None
    return data


def _is_preview(data):
    signature = b"\x89PNG\r\n\x1a\n"
    if len(data) < 45 or len(data) > MAX_PREVIEW_BYTES or not data.startswith(signature):
        return False
    width = height = 0
    offset = len(signature)
    saw_header = saw_data = False
    while offset + 12 <= len(data):
        length = int.from_bytes(data[offset:offset + 4], "big")
        kind = data[offset + 4:offset + 8]
        end = offset + 12 + length
        if length > MAX_PREVIEW_BYTES or end > len(data):
            return False
        content = data[offset + 8:offset + 8 + length]
        expected_crc = int.from_bytes(data[offset + 8 + length:end], "big")
        if zlib.crc32(kind + content) & 0xFFFFFFFF != expected_crc:
            return False
        if not saw_header:
            if kind != b"IHDR" or length != 13:
                return False
            width = int.from_bytes(content[:4], "big")
            height = int.from_bytes(content[4:8], "big")
            if not (0 < width <= 4096 and 0 < height <= 4096 and width * height <= 4_000_000):
                return False
            saw_header = True
        elif kind == b"IHDR":
            return False
        if kind == b"IDAT":
            saw_data = True
        offset = end
        if kind == b"IEND":
            return length == 0 and offset == len(data) and saw_header and saw_data
    return False


class ProjectPortfolio:
    """Явный список проектов ученика, сохранённый в его локальной учебной папке."""

    def __init__(self, root, state_dir):
        self.root = Path(root).resolve()
        self.state_dir = Path(state_dir).resolve()
        self.path = self.state_dir / "portfolio.json"
        self.lock_path = self.state_dir / "portfolio.json.tmp"
        self.state_dir.mkdir(parents=True, exist_ok=True)

    def _load(self):
        with file_lock(self.path):
            backup = self.path.with_suffix(".json.bak")
            if not self.path.exists() and not backup.exists():
                return {"schema_version": 1, "projects": []}
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and type(data.get("schema_version")) is int and data["schema_version"] != 1:
                    raise ProjectError("Версия портфолио не поддерживается. Откройте его в подходящей версии программы.")
                if data.get("schema_version") != 1 or not isinstance(data.get("projects"), list):
                    raise ValueError("повреждена структура портфолио")
                return data
            except ProjectError:
                raise
            except (FileNotFoundError, ValueError, AttributeError) as error:
                try:
                    data = json.loads(backup.read_text(encoding="utf-8"))
                    if data.get("schema_version") == 1 and isinstance(data.get("projects"), list):
                        atomic_write_text(self.path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
                        return data
                except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError, AttributeError):
                    pass
                raise ProjectError(f"Не удалось прочитать портфолио: {error}") from None
            except OSError as error:
                raise ProjectError(f"Не удалось открыть портфолио: {error}") from None

    def _save(self, data):
        with file_lock(self.path):
            try:
                payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
                atomic_write_text(self.path, payload, backup_suffix=".json.bak")
            except OSError as error:
                raise ProjectError(f"Не удалось сохранить портфолио: {error}") from None

    def _write_project_metadata(self, folder, metadata):
        try:
            atomic_write_text(folder / "project.json", json.dumps(metadata, ensure_ascii=False, indent=2) + "\n")
        except OSError as error:
            raise ProjectError(f"Не удалось сохранить описание проекта: {error}") from None

    def add(self, folder, title, description="", skills=None, *, minimum_vcomputer=None):
        folder = _folder_under(self.root, folder)
        metadata = _safe_metadata(title, description, skills)
        if minimum_vcomputer is None:
            minimum_vcomputer = _folder_metadata(folder)["minimum_vcomputer"]
        metadata.update(_folder_runtime(folder, minimum_vcomputer))
        with file_lock(self.path):
            data = self._load()
            relative = folder.relative_to(self.root).as_posix()
            for item in data["projects"]:
                if item.get("path") == relative:
                    _update_metadata(item, metadata)
                    item["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                    self._write_project_metadata(folder, metadata)
                    self._save(data)
                    return item
            item = {"id": secrets.token_urlsafe(10), "path": relative, **metadata,
                    "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            self._write_project_metadata(folder, metadata)
            data["projects"].append(item)
            self._save(data)
            return item

    def create(self, title, description="", skills=None):
        metadata = _safe_metadata(title, description, skills)
        parent = _projects_directory(self.root)
        folder = parent / f"{_slug(metadata['title'])}-{secrets.token_hex(3)}"
        folder.mkdir(parents=False, exist_ok=False)
        try:
            starter = resources.files("vcomputer").joinpath("templates", "main.py").read_text(encoding="utf-8")
            (folder / "main.py").write_text(starter, encoding="utf-8")
            (folder / "README.md").write_text(
                f"# {metadata['title']}\n\n{metadata['description']}\n\n"
                "Запуск: откройте main.py в Virtual Computer или запустите проект из учебного помощника.\n",
                encoding="utf-8")
            (folder / "disk").mkdir()
            template = resources.files("vcomputer").joinpath("templates", "vcomputer.toml").read_text(encoding="utf-8")
            config = template.replace("{mode}", "text")
            config = config.replace("{width}", "320").replace("{height}", "240")
            config = config.replace('"{name}"', json.dumps(metadata["title"], ensure_ascii=False))
            (folder / "vcomputer.toml").write_text(config, encoding="utf-8")
            return self.add(folder, metadata["title"], metadata["description"], metadata["skills"])
        except Exception:
            shutil.rmtree(folder, ignore_errors=True)
            raise

    def update(self, project_id, title, description="", skills=None):
        item, folder = self._entry(project_id)
        metadata = _safe_metadata(title, description, skills)
        metadata.update(self._runtime(item, folder))
        _update_metadata(item, metadata)
        item["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        self._write_project_metadata(folder, metadata)
        data = self._load()
        for index, current in enumerate(data["projects"]):
            if current.get("id") == project_id:
                data["projects"][index] = item
                break
        self._save(data)
        return item

    def _entry(self, project_id):
        if not isinstance(project_id, str) or not _ENTRY_ID.fullmatch(project_id):
            raise ProjectError("Неверный идентификатор проекта.")
        data = self._load()
        for item in data["projects"]:
            if item.get("id") != project_id:
                continue
            folder = _folder_under(self.root, self.root / item.get("path", ""))
            return item, folder
        raise ProjectError("Проект не найден в портфолио.")

    def list(self):
        data = self._load()
        result = []
        for item in data["projects"]:
            try:
                folder = _folder_under(self.root, self.root / item.get("path", ""))
            except ProjectError:
                continue
            value = {key: item.get(key) for key in ("id", "title", "description", "skills", "entry", "minimum_vcomputer",
                                                      "language", "isa_version", "device_profile", "required_devices",
                                                      "circuit", "created_at")}
            try:
                _update_metadata(value, self._runtime(item, folder))
            except (ProjectError, OSError) as error:
                value["compatibility_error"] = str(error)
            value["path"] = str(folder)
            value["files"] = sorted({"project.json", *(relative.as_posix() for relative, _ in
                                                       _iter_files(folder, circuit=value.get("circuit")))})
            value["file_count"] = len(value["files"])
            preview = _safe_preview(folder / "preview.png")
            value["preview"] = base64.b64encode(preview).decode("ascii") if preview else None
            result.append(value)
        return result

    @staticmethod
    def samples():
        return [{"id": ident, **item} for ident, item in _SAMPLE_PROJECTS.items()]

    def import_sample(self, sample_id):
        if not isinstance(sample_id, str) or sample_id not in _SAMPLE_PROJECTS:
            raise ProjectError("Готовый образец проекта не найден.")
        sample = _SAMPLE_PROJECTS[sample_id]
        source = resources.files("vcomputer").joinpath("examples", "projects", sample_id)
        metadata = _safe_metadata(sample["title"], sample["description"], sample["skills"])
        file_data = {}
        for name in ("main.py", "README.md", "LICENSE", "vcomputer.toml"):
            try:
                data = source.joinpath(name).read_bytes()
            except OSError as error:
                raise ProjectError(f"Не удалось загрузить готовый образец {sample_id!r}: {error}") from None
            if len(data) > MAX_FILE_BYTES:
                raise ProjectError(f"Файл образца {name!r} больше 8 МиБ.")
            file_data[name] = data
        file_index = {name: {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                      for name, data in file_data.items()}
        manifest = {"format": FORMAT, "schema_version": SCHEMA_VERSION, **metadata, "files": file_index}
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            for name, data in file_data.items():
                archive.writestr(f"project/{name}", data)
        return self.import_archive(stream.getvalue())

    def folder(self, project_id):
        return self._entry(project_id)[1]

    @staticmethod
    def _runtime(item, folder):
        stored = _compatible_version(item.get("minimum_vcomputer", "0.1.0"))
        minimum = max(stored, _folder_metadata(folder)["minimum_vcomputer"] or stored, key=_version_tuple)
        return _folder_runtime(folder, minimum)

    def entry_path(self, project_id):
        """Перепроверить файлы на диске непосредственно перед явным запуском."""
        item, folder = self._entry(project_id)
        return folder / self._runtime(item, folder)["entry"]

    def lab_example(self, project_id):
        """Передать текущий основной файл и проверенную схему без запуска проекта."""
        item, folder = self._entry(project_id)
        runtime = self._runtime(item, folder)
        if runtime.get("circuit") != "circuit.json":
            raise ProjectError("В проекте нет схемы для лаборатории.")
        raw = self.source(project_id, "circuit.json")
        types, missing = _devices(raw.encode("utf-8"))
        if missing or types != runtime["required_devices"]:
            raise ProjectError("Состав схемы изменился. Обновите список проектов.")
        return {"code": self.source(project_id, runtime["entry"]),
                "circuit": json.loads(raw), "language": runtime["language"]}

    def assess(self, project_id, skill_id, where, why):
        """Ответы хранятся только в локальном индексе, отдельно от project.json."""
        for value in (where, why):
            if not isinstance(value, str) or not value.strip() or len(value) > 600:
                raise ProjectError("Ответьте на оба вопроса. В каждом ответе может быть до 600 символов.")
        with file_lock(self.path):
            _, folder = self._entry(project_id)
            data = self._load()
            reviews = data.setdefault("self_assessments", {}).setdefault(project_id, {})
            reviews[skill_id] = {
                "where": where.strip(), "why": why.strip(),
                "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "source": _work_digest(folder),
            }
            self._save(data)

    def unassess(self, project_id, skill_id):
        with file_lock(self.path):
            self._entry(project_id)
            data = self._load()
            reviews = data.get("self_assessments", {}).get(project_id, {})
            if skill_id not in reviews:
                raise ProjectError("В этом проекте нет самооценки по выбранному навыку.")
            del reviews[skill_id]
            if not reviews:
                del data["self_assessments"][project_id]
            self._save(data)

    def assessments(self, *, skill_id=None, answers=False):
        """В карту навыков передаём только связь с проектом и актуальность оценки."""
        try:
            data = self._load()
        except ProjectError:
            if answers:
                raise
            return []  # Недоступное портфолио не должно препятствовать занятиям.
        index = data.get("self_assessments", {})
        result = []
        if not index:
            return result
        for item in data["projects"]:
            reviews = index.get(item["id"], {})
            if not reviews or (skill_id and skill_id not in reviews):
                continue
            try:
                folder = _folder_under(self.root, self.root / item["path"])
                source = _work_digest(folder)
            except (OSError, ProjectError):
                source = None
            for key, review in reviews.items():
                if skill_id and skill_id != key:
                    continue
                row = {"project_id": item["id"], "title": item["title"], "skill_id": key,
                       "changed": source is None or review["source"] != source}
                if answers:
                    row.update({name: review[name] for name in ("where", "why", "updated_at")})
                result.append(row)
        return result

    def set_preview(self, project_id, data):
        _, folder = self._entry(project_id)
        if not isinstance(data, (bytes, bytearray)) or not _is_preview(data):
            raise ProjectError("Снимок должен быть PNG не больше 1 МиБ и 4 мегапикселей.")
        try:
            (folder / "preview.png").write_bytes(data)
        except OSError as error:
            raise ProjectError(f"Не удалось сохранить снимок проекта: {error}") from None

    def _export_files(self, project_id):
        item, folder = self._entry(project_id)
        metadata = _safe_metadata(item.get("title"), item.get("description"), item.get("skills"))
        metadata.update(self._runtime(item, folder))
        return _collect(folder, metadata)

    def source(self, project_id, name):
        """Прочитать текст файла из карточки без запуска или импорта Python."""
        item, folder = self._entry(project_id)
        relative = _relative_file_name(name)
        circuit = item.get("circuit")
        if name == "circuit.json" and not circuit:
            circuit = self._runtime(item, folder).get("circuit")
        if relative.suffix.lower() not in {".py", ".asm", ".md", ".toml"} and name != circuit:
            raise ProjectError("Выберите исходный файл, инструкцию или настройки.")
        for project_path, path in _iter_files(folder, circuit=circuit):
            if project_path.as_posix() != name:
                continue
            with path.open("rb") as stream:
                raw = stream.read(512 * 1024 + 1)
            if len(raw) > 512 * 1024:
                raise ProjectError("Файл больше 512 КиБ. Используйте внешний редактор.")
            try:
                return raw.decode("utf-8-sig")
            except UnicodeError:
                raise ProjectError("Для просмотра в помощнике сохраните текст в UTF-8.") from None
        raise ProjectError("Файла нет в списке проекта. Обновите список проектов.")

    def export_preview(self, project_id):
        return _preview(self._export_files(project_id))

    def export(self, project_id, *, fingerprint=None, exclude=()):
        return _pack(self._export_files(project_id), fingerprint, exclude)

    def import_archive(self, package):
        metadata, members = _decode_package(package, allow_preview=True)
        if "compatibility_error" in metadata:
            # Не создаём ни папку, ни идентификатор, пригодный для запроса на запуск.
            sources = {}
            for name, data in members.items():
                if name != metadata["circuit"] and not name.lower().endswith((".asm", ".py", ".md", ".toml")):
                    continue
                if len(data) > 512 * 1024:
                    sources[name] = "Для просмотра нужен файл до 512 КиБ."
                    continue
                try:
                    sources[name] = data.decode("utf-8-sig")
                except UnicodeError:
                    sources[name] = "Для просмотра сохраните текст в UTF-8."
            return {**metadata, "read_only": True, "sources": sources, "files": sorted(members),
                    "file_count": len(members)}
        parent = _projects_directory(self.root, imported=True)
        folder = parent / f"{_slug(metadata['title'])}-{secrets.token_hex(4)}"
        _unpack_new(folder, metadata, members)
        try:
            created = self.add(folder, metadata["title"], metadata["description"], metadata["skills"],
                               minimum_vcomputer=metadata["minimum_vcomputer"])
        except Exception:
            _discard_new_folder(folder)
            raise
        return next(project for project in self.list() if project["id"] == created["id"])


def _projects_directory(root, *, imported=False):
    parent = root / "projects"
    if imported:
        parent /= "imported"
    if parent.resolve() != parent:
        raise ProjectError("Папка проектов не должна быть ссылкой на другую папку.")
    parent.mkdir(parents=True, exist_ok=True)
    return parent


def _folder_metadata(folder):
    if not folder.is_dir():
        raise ProjectError("Папка проекта не найдена.")
    meta = _local_file(folder, "project.json")
    if meta is None:
        return {**_safe_metadata(folder.name), "minimum_vcomputer": None}
    if meta.stat().st_size > 512 * 1024:
        raise ProjectError("Для описания проекта нужен обычный файл project.json до 512 КиБ.")
    try:
        data = json.loads(meta.read_text(encoding="utf-8-sig"))
    except (UnicodeError, json.JSONDecodeError):
        raise ProjectError("Не удалось прочитать описание project.json.") from None
    if not isinstance(data, dict):
        raise ProjectError("В project.json ожидается объект с описанием проекта.")
    metadata = _safe_metadata(data.get("title", folder.name), data.get("description"), data.get("skills"))
    metadata["minimum_vcomputer"] = (_compatible_version(data["minimum_vcomputer"])
                                     if "minimum_vcomputer" in data else None)
    return metadata


def preview_folder(folder):
    """Перечислить передаваемые файлы без регистрации проекта и записи на диск."""
    folder = Path(folder).resolve()
    return _preview(_collect(folder, _folder_metadata(folder)))


def pack_folder(folder, *, fingerprint, exclude=()):
    """Сформировать архив по просмотренному составу папки."""
    folder = Path(folder).resolve()
    if not fingerprint:
        raise ProjectError("Сначала просмотрите состав проекта.")
    return _pack(_collect(folder, _folder_metadata(folder)), fingerprint, exclude)[1]


def unpack_folder(package, destination):
    """Проверить совместимость и распаковать в новый каталог без запуска кода."""
    metadata, members = _decode_package(package)
    _unpack_new(Path(destination), metadata, members)
    return {**metadata, "files": sorted(set(members) | {"project.json"})}


def _discard_new_folder(folder):
    if folder.is_dir() and not _linked_path(folder) and folder.resolve() == folder:
        shutil.rmtree(folder, ignore_errors=True)


def _unpack_new(destination, metadata, members):
    # Целевая папка должна быть новой. Даже пустую папку пользователя не трогаем.
    folder = destination.parent.resolve() / destination.name
    try:
        folder.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        raise ProjectError("Папка назначения уже существует. Выберите новое имя.") from None
    try:
        for name, data in members.items():
            if name == "project.json":
                continue
            path = folder.joinpath(*_relative_file_name(name).parts)
            if path.resolve() != path:
                raise ProjectError("Путь файла не должен содержать ссылок.")
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(data)
        with (folder / "project.json").open("x", encoding="utf-8", newline="") as stream:
            stream.write(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n")
    except Exception:
        _discard_new_folder(folder)
        raise


def _collect(folder, metadata):
    metadata.update(_folder_runtime(folder, metadata["minimum_vcomputer"]))
    file_data = {}
    total = 0
    seen = set()
    for relative, path in _iter_files(folder, circuit=metadata.get("circuit")):
        name = _relative_file_name(relative.as_posix()).as_posix().casefold()
        if name in seen:
            raise ProjectError("Имена файлов проекта различаются только регистром.")
        seen.add(name)
        if relative.as_posix() == "project.json":
            continue
        with path.open("rb") as stream:
            data = stream.read(MAX_FILE_BYTES + 1)
        if len(data) > MAX_FILE_BYTES:
            raise ProjectError(f"Файл {relative.as_posix()} больше 8 МиБ.")
        total += len(data)
        if len(file_data) >= MAX_FILES - 1 or total > MAX_UNPACKED_BYTES:
            raise ProjectError("Суммарный размер файлов проекта превышает 20 МиБ или лимит файлов.")
        if relative.as_posix() == "preview.png" and not _is_preview(data):
            raise ProjectError("preview.png должен быть изображением PNG не больше 1 МиБ и 4 мегапикселей.")
        file_data[relative.as_posix()] = data
    if _schema(metadata, file_data) == EXTENDED_SCHEMA_VERSION:
        metadata["minimum_vcomputer"] = _compatible_version(
            max(metadata["minimum_vcomputer"], _FORMAT_2_MINIMUM, key=_version_tuple)
        )
    file_data["project.json"] = (json.dumps(metadata, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if total + len(file_data["project.json"]) > MAX_UNPACKED_BYTES:
        raise ProjectError("Суммарный размер файлов проекта превышает 20 МиБ.")
    files = {name: {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
             for name, data in file_data.items()}
    runtime = _runtime(file_data.get, metadata["minimum_vcomputer"])
    if runtime["entry"] not in files or any(metadata.get(k) != v for k, v in runtime.items()):
        raise ProjectError("Настройки проекта изменились. Проверьте состав заново.")
    fingerprint = hashlib.sha256(json.dumps(files, sort_keys=True).encode("utf-8")).hexdigest()
    return metadata, file_data, files, fingerprint


def _preview(prepared):
    metadata, _, files, fingerprint = prepared
    required = _REQUIRED_FOR_EXPORT | {metadata["entry"], metadata.get("circuit")}
    return {
        **metadata, "fingerprint": fingerprint,
        "files": [{"path": name, "size": row["size"], "required": name in required}
                  for name, row in sorted(files.items())],
    }


def _pack(prepared, fingerprint, exclude):
    metadata, file_data, files, current = prepared
    # Упаковываем именно проверенные байты, не открывая исходные файлы повторно.
    if fingerprint is not None and current != fingerprint:
        raise ProjectError("Проект изменился после просмотра. Закройте окно и проверьте состав заново.")
    required = _REQUIRED_FOR_EXPORT | {metadata["entry"], metadata.get("circuit")}
    if (not isinstance(exclude, (list, tuple))
            or any(not isinstance(name, str) or name not in files or name in required
                   for name in exclude)):
        raise ProjectError("Можно снять отметки только с дополнительных файлов проекта.")
    for name in set(exclude):
        del files[name]
        del file_data[name]
    manifest = {"format": FORMAT, "schema_version": _schema(metadata, files), **metadata,
                "files": files}
    stream = io.BytesIO()
    try:
        with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            for relative, data in file_data.items():
                archive.writestr(f"project/{relative}", data)
    except (OSError, zipfile.BadZipFile) as error:
        raise ProjectError(f"Не удалось собрать пакет проекта: {error}") from None
    package = stream.getvalue()
    if len(package) > MAX_PACKAGE_BYTES:
        raise ProjectError("Архив проекта больше 15 МиБ.")
    return metadata["title"], package


def _decode_package(package, *, allow_preview=False):
    if not isinstance(package, (bytes, bytearray)) or not package or len(package) > MAX_PACKAGE_BYTES:
        raise ProjectError("Пакет должен быть непустым архивом размером не более 15 МиБ.")
    try:
        archive = zipfile.ZipFile(io.BytesIO(package), "r")
    except (OSError, zipfile.BadZipFile):
        raise ProjectError("Файл не является корректным .vcproject архивом.") from None
    with archive:
        infos = archive.infolist()
        if len(infos) < 2 or len(infos) > MAX_FILES + 1:
            raise ProjectError("В архиве неверное количество файлов.")
        names = [info.filename for info in infos]
        if len(set(name.casefold() for name in names)) != len(names):
            raise ProjectError("В архиве повторяются пути или имена, несовместимые с Windows.")
        manifest_info = next((info for info in infos if info.filename == "manifest.json"), None)
        if manifest_info is None or manifest_info.file_size > 512 * 1024:
            raise ProjectError("В архиве отсутствует небольшой manifest.json.")
        try:
            manifest = json.loads(archive.read(manifest_info).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, OSError, RuntimeError, zipfile.BadZipFile, zlib.error):
            raise ProjectError("Не удалось прочитать описание .vcproject.") from None
        schema = manifest.get("schema_version") if isinstance(manifest, dict) else None
        if (type(schema) is not int or schema not in (SCHEMA_VERSION, EXTENDED_SCHEMA_VERSION)
                or manifest.get("format") != FORMAT):
            raise ProjectError("Формат проекта не поддерживается.")
        if schema == EXTENDED_SCHEMA_VERSION and "minimum_vcomputer" not in manifest:
            raise ProjectError("В описании пакета не указана минимальная версия Virtual Computer.")
        required = manifest.get("minimum_vcomputer", "0.1.0")
        # У пакета версии 2 проверим совместимость после сверки схемы и контрольных сумм.
        if schema == SCHEMA_VERSION:
            required = _compatible_version(required)
        else:
            _version_tuple(required)
            required = _preview_minimum(required)
        metadata = _safe_metadata(manifest.get("title"), manifest.get("description"), manifest.get("skills"))
        entry = _relative_file_name(manifest.get("entry", "main.py")).as_posix()
        if schema == SCHEMA_VERSION and entry != "main.py":
            raise ProjectError("Для пакета версии 1 точкой входа должен быть main.py.")
        declared = manifest.get("files")
        if not isinstance(declared, dict) or not 1 <= len(declared) <= MAX_FILES or entry not in declared:
            raise ProjectError(f"В описании пакета нет списка исходников или {entry}.")
        members = {}
        total = 0
        for info in infos:
            if info.filename == "manifest.json":
                continue
            if info.is_dir() or info.flag_bits & 0x1 or stat.S_ISLNK(info.external_attr >> 16):
                raise ProjectError("Архив содержит каталог, зашифрованный файл или ссылку.")
            if not info.filename.startswith("project/"):
                raise ProjectError("Файлы проекта должны находиться внутри project/.")
            relative = _relative_file_name(info.filename[len("project/"):])
            name = relative.as_posix()
            if not _allowed_project_file(relative, circuit="circuit.json" if schema == EXTENDED_SCHEMA_VERSION else None):
                raise ProjectError(f"Тип файла {name!r} не разрешён для обмена.")
            if name in members or name not in declared:
                raise ProjectError("Состав архива не совпадает с манифестом.")
            if info.file_size < 0 or info.file_size > MAX_FILE_BYTES:
                raise ProjectError(f"Файл {name!r} превышает ограничение 8 МиБ.")
            total += info.file_size
            if total > MAX_UNPACKED_BYTES:
                raise ProjectError("Распакованный проект превышает 20 МиБ.")
            try:
                data = archive.read(info)
            except (OSError, RuntimeError, zipfile.BadZipFile, zlib.error):
                raise ProjectError(f"Не удалось распаковать файл {name!r}.") from None
            expected = declared[name]
            if (not isinstance(expected, dict) or type(expected.get("size")) is not int or expected["size"] != len(data) or
                    expected.get("sha256") != hashlib.sha256(data).hexdigest()):
                raise ProjectError(f"Контрольная сумма файла {name!r} не совпала.")
            if name == "preview.png" and not _is_preview(data):
                raise ProjectError("preview.png должен быть изображением PNG не больше 1 МиБ и 4 мегапикселей.")
            members[name] = data
        if set(members) != set(declared) or entry not in members:
            raise ProjectError("В архиве отсутствует один из заявленных файлов проекта.")
        runtime = _runtime(members.get, required, allow_preview=allow_preview and schema == EXTENDED_SCHEMA_VERSION)
        if schema == SCHEMA_VERSION and _schema(runtime, members) != schema:
            raise ProjectError("Пакет версии 1 должен содержать программу Python с точкой входа main.py.")
        if schema == EXTENDED_SCHEMA_VERSION:
            if "circuit.json" in members and "circuit" not in runtime:
                raise ProjectError("Схема circuit.json не указана в настройках проекта.")
            if _version_tuple(required) < _version_tuple(_FORMAT_2_MINIMUM):
                raise ProjectError(f"Для формата 2 нужен Virtual Computer {_FORMAT_2_MINIMUM} или новее.")
            for key in ("entry", "language", "isa_version", "device_profile", "circuit",
                        "required_devices", "minimum_vcomputer"):
                expected = runtime.get(key)
                actual = required if key == "minimum_vcomputer" else manifest.get(key)
                if type(actual) is not type(expected) or actual != expected:
                    raise ProjectError(f"Поле {key} в описании не соответствует настройкам проекта.")
        metadata.update(runtime)
    return metadata, members


def _iter_files(folder, *, circuit=None):
    folder = Path(folder).resolve()
    for base, directories, filenames in os.walk(folder, followlinks=False):
        base_path = Path(base)
        directories[:] = [name for name in directories
                          if name.casefold() not in _SKIP_DIRS and not name.startswith(".")
                          and not _linked_path(base_path / name)]
        directories.sort()
        filenames.sort()
        for filename in filenames:
            path = base_path / filename
            if _linked_path(path) or filename.startswith("."):
                continue
            relative = path.relative_to(folder)
            if _allowed_project_file(relative, circuit=circuit) and path.is_file():
                yield relative, path


def _linked_path(path):
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _work_digest(folder):
    """Версия кода и ресурсов для самооценки. Обложку и описание можно менять отдельно."""
    hashes = {}
    total = 0
    runtime = _folder_runtime(folder, __version__)
    for relative, path in _iter_files(folder, circuit=runtime.get("circuit")):
        name = relative.as_posix()
        if name in {"project.json", "preview.png", "README.md", "LICENSE", "LICENSE.txt", "project.md"}:
            continue
        with path.open("rb") as stream:
            raw = stream.read(MAX_FILE_BYTES + 1)
        total += len(raw)
        if len(raw) > MAX_FILE_BYTES or total > MAX_UNPACKED_BYTES or len(hashes) >= MAX_FILES:
            raise ProjectError("Для самооценки используйте проект, который помещается в пакет обмена.")
        hashes[name] = hashlib.sha256(raw).hexdigest()
    if runtime["entry"] not in hashes:
        raise ProjectError(f"Для самооценки нужен исходный файл {runtime['entry']}.")
    return hashlib.sha256(json.dumps(hashes, sort_keys=True).encode("utf-8")).hexdigest()


def _version_tuple(version):
    pattern = r"([0-9]{1,9})\.([0-9]{1,9})\.([0-9]{1,9})(?:\.dev([0-9]{1,9}))?"
    match = re.fullmatch(pattern, version) if isinstance(version, str) else None
    if not match:
        raise ProjectError("Неверная версия Virtual Computer в описании проекта.")
    major, minor, patch, dev = match.groups()
    return int(major), int(minor), int(patch), dev is None, int(dev or 0)


def _preview_minimum(version):
    # 0.1.3–0.1.14 были номерами внутренних сборок. Будущие выпуски могут
    # получить те же номера, поэтому преобразование требует явного выбора.
    if isinstance(version, str) and __version__.startswith("0.1."):
        if re.fullmatch(r"0\.2\.0\.dev[1-5]", version):
            return _FORMAT_2_MINIMUM
        if (os.environ.get("VCOMPUTER_PREVIEW_PROJECTS") == "1"
                and re.fullmatch(r"0\.1\.(?:[3-9]|1[0-4])", version)):
            return _FORMAT_2_MINIMUM
    return version


def _compatible_version(version):
    version = _preview_minimum(version)
    if _version_tuple(version) > _version_tuple(__version__):
        raise ProjectError(f"Этот проект требует Virtual Computer {version} или новее.")
    return version
