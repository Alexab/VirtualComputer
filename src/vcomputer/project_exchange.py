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
from .file_lock import atomic_write_text, file_lock


FORMAT = "virtual-computer-project"
SCHEMA_VERSION = 1
MAX_PACKAGE_BYTES = 15 * 1024 * 1024
MAX_UNPACKED_BYTES = 20 * 1024 * 1024
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_FILES = 300
MAX_PREVIEW_BYTES = 1024 * 1024
_ENTRY_ID = re.compile(r"^[A-Za-z0-9_-]{8,40}$")
_ASSET_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".wav", ".ogg", ".mp3",
                     ".ttf", ".otf", ".json", ".txt", ".dat", ".bin"}
_ROOT_FILES = {"main.py", "README.md", "LICENSE", "LICENSE.txt", "project.md", "project.json", "vcomputer.toml", "preview.png"}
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
    if not folder.is_dir() or not (folder / "main.py").is_file():
        raise ProjectError("В папке проекта не найден main.py.")
    return folder


def _relative_file_name(value):
    if not isinstance(value, str) or "\\" in value or "\0" in value:
        raise ProjectError("В архиве найден неверный путь.")
    path = PurePosixPath(value)
    if path.is_absolute() or not path.parts or any(part in ("", ".", "..") for part in path.parts):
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


def _allowed_project_file(relative):
    name = relative.as_posix()
    if name in _ROOT_FILES:
        return True
    if relative.suffix.lower() == ".py":
        return True
    return relative.parts[0] == "assets" and relative.suffix.lower() in _ASSET_EXTENSIONS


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
            if not self.path.is_file():
                return {"schema_version": 1, "projects": []}
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if data.get("schema_version") != 1 or not isinstance(data.get("projects"), list):
                    raise ValueError("неизвестная версия данных")
                return data
            except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError, AttributeError) as error:
                backup = self.path.with_suffix(".json.bak")
                try:
                    data = json.loads(backup.read_text(encoding="utf-8"))
                    if data.get("schema_version") == 1 and isinstance(data.get("projects"), list):
                        return data
                except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError, AttributeError):
                    pass
                raise ProjectError(f"Не удалось прочитать портфолио: {error}") from None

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

    def add(self, folder, title, description="", skills=None):
        folder = _folder_under(self.root, folder)
        metadata = _safe_metadata(title, description, skills)
        with file_lock(self.path):
            data = self._load()
            relative = folder.relative_to(self.root).as_posix()
            for item in data["projects"]:
                if item.get("path") == relative:
                    item.update(metadata)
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
        parent = self.root / "projects"
        parent.mkdir(parents=True, exist_ok=True)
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
            config = template.replace("{name}", metadata["title"]).replace("{mode}", "text")
            config = config.replace("{width}", "320").replace("{height}", "240")
            (folder / "vcomputer.toml").write_text(config, encoding="utf-8")
            return self.add(folder, metadata["title"], metadata["description"], metadata["skills"])
        except Exception:
            shutil.rmtree(folder, ignore_errors=True)
            raise

    def update(self, project_id, title, description="", skills=None):
        item, folder = self._entry(project_id)
        metadata = _safe_metadata(title, description, skills)
        item.update(metadata)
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
            value = {key: item.get(key) for key in ("id", "title", "description", "skills", "entry", "minimum_vcomputer", "created_at")}
            value["path"] = str(folder)
            value["files"] = [relative.as_posix() for relative, _ in _iter_files(folder)]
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

    def set_preview(self, project_id, data):
        _, folder = self._entry(project_id)
        if not isinstance(data, (bytes, bytearray)) or not _is_preview(data):
            raise ProjectError("Снимок должен быть PNG не больше 1 МиБ и 4 мегапикселей.")
        try:
            (folder / "preview.png").write_bytes(data)
        except OSError as error:
            raise ProjectError(f"Не удалось сохранить снимок проекта: {error}") from None

    def export(self, project_id):
        item, folder = self._entry(project_id)
        metadata = _safe_metadata(item.get("title"), item.get("description"), item.get("skills"))
        file_data = {}
        for relative, path in _iter_files(folder):
            if relative.as_posix() == "project.json":
                continue
            data = path.read_bytes()
            if len(data) > MAX_FILE_BYTES:
                raise ProjectError(f"Файл {relative.as_posix()} больше 8 МиБ.")
            if relative.as_posix() == "preview.png" and not _is_preview(data):
                raise ProjectError("preview.png должен быть изображением PNG не больше 1 МиБ и 4 мегапикселей.")
            file_data[relative.as_posix()] = data
        file_data["project.json"] = (json.dumps(metadata, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        if len(file_data) > MAX_FILES or sum(map(len, file_data.values())) > MAX_UNPACKED_BYTES:
            raise ProjectError("Суммарный размер файлов проекта превышает 20 МиБ или лимит файлов.")
        files = {name: {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                 for name, data in file_data.items()}
        if "main.py" not in files:
            raise ProjectError("Для обмена нужен проект с файлом main.py.")
        manifest = {"format": FORMAT, "schema_version": SCHEMA_VERSION, **metadata,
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

    def import_archive(self, package):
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
            except (UnicodeDecodeError, json.JSONDecodeError, OSError):
                raise ProjectError("Не удалось прочитать описание .vcproject.") from None
            if not isinstance(manifest, dict) or manifest.get("format") != FORMAT or manifest.get("schema_version") != SCHEMA_VERSION:
                raise ProjectError("Формат проекта не поддерживается.")
            required = str(manifest.get("minimum_vcomputer", "0.1.0"))
            if _version_tuple(required) > _version_tuple(__version__):
                raise ProjectError(f"Этот проект требует Virtual Computer {required} или новее.")
            metadata = _safe_metadata(manifest.get("title"), manifest.get("description"), manifest.get("skills"))
            declared = manifest.get("files")
            if not isinstance(declared, dict) or not 1 <= len(declared) <= MAX_FILES or "main.py" not in declared:
                raise ProjectError("В описании пакета нет списка исходников или main.py.")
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
                if not _allowed_project_file(relative):
                    raise ProjectError(f"Тип файла {name!r} не разрешён для обмена.")
                if name in members or name not in declared:
                    raise ProjectError("Состав архива не совпадает с манифестом.")
                if info.file_size < 0 or info.file_size > MAX_FILE_BYTES:
                    raise ProjectError(f"Файл {name!r} превышает ограничение 8 МиБ.")
                total += info.file_size
                if total > MAX_UNPACKED_BYTES:
                    raise ProjectError("Распакованный проект превышает 20 МиБ.")
                path = _relative_file_name(name)
                if not _allowed_project_file(path):
                    raise ProjectError(f"Тип файла {name!r} не разрешён для обмена.")
                try:
                    data = archive.read(info)
                except (OSError, RuntimeError, zipfile.BadZipFile, zlib.error):
                    raise ProjectError(f"Не удалось распаковать файл {name!r}.") from None
                expected = declared[name]
                if (not isinstance(expected, dict) or expected.get("size") != len(data) or
                        expected.get("sha256") != hashlib.sha256(data).hexdigest()):
                    raise ProjectError(f"Контрольная сумма файла {name!r} не совпала.")
                if name == "preview.png" and not _is_preview(data):
                    raise ProjectError("preview.png должен быть изображением PNG не больше 1 МиБ и 4 мегапикселей.")
                members[name] = data
            if set(members) != set(declared) or "main.py" not in members:
                raise ProjectError("В архиве отсутствует один из заявленных файлов проекта.")

        parent = self.root / "projects" / "imported"
        parent.mkdir(parents=True, exist_ok=True)
        folder = parent / f"{_slug(metadata['title'])}-{secrets.token_hex(4)}"
        folder.mkdir(parents=False, exist_ok=False)
        try:
            for name, data in members.items():
                relative = _relative_file_name(name)
                destination = folder.joinpath(*relative.parts)
                destination.parent.mkdir(parents=True, exist_ok=True)
                resolved = destination.resolve()
                resolved.relative_to(folder.resolve())
                resolved.write_bytes(data)
            self._write_project_metadata(folder, metadata)
            self.add(folder, metadata["title"], metadata["description"], metadata["skills"])
            return self.list()[-1]
        except Exception:
            try:
                folder.resolve().relative_to(self.root.resolve())
            except ValueError:
                raise ProjectError("Папка импорта вышла за пределы учебной папки.") from None
            shutil.rmtree(folder, ignore_errors=True)
            raise


def _iter_files(folder):
    folder = Path(folder).resolve()
    for base, directories, filenames in os.walk(folder, followlinks=False):
        base_path = Path(base)
        directories[:] = [name for name in directories
                          if name not in _SKIP_DIRS and not name.startswith(".")
                          and not (base_path / name).is_symlink()]
        directories.sort()
        filenames.sort()
        for filename in filenames:
            path = base_path / filename
            if path.is_symlink() or filename.startswith("."):
                continue
            relative = path.relative_to(folder)
            if _allowed_project_file(relative) and path.is_file():
                yield relative, path


def _version_tuple(version):
    pieces = str(version).split(".")
    try:
        return tuple(int(re.match(r"\d+", piece).group(0)) for piece in pieces[:3])
    except (AttributeError, ValueError):
        raise ProjectError(f"Неверная версия Virtual Computer: {version!r}.") from None
