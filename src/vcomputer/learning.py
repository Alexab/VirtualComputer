"""Локальный учебный помощник для обычных программ Python."""

import base64
import json
import hashlib
from html.parser import HTMLParser
import os
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import markdown
from .activity import ActivityJournal
from .project_exchange import ProjectError, ProjectPortfolio
from .util import say


_ID = re.compile(r"^[a-z0-9_]+$")
_ACTIVITY_EVENTS = {
    "session_start": {"track"},
    "route_changed": {"track"},
    "screen_opened": {"screen", "unit_id", "track"},
    "active_time": {"screen", "unit_id", "track", "seconds"},
    "first_edit_detected": {"unit_id", "track"},
    "run_result": {"screen", "unit_id", "track", "outcome"},
    "hint_used": {"unit_id", "track", "hint_index"},
    "check_result": {"unit_id", "track", "task_id", "level", "passed"},
    "achievement_earned": {"unit_id", "track", "achievement_id"},
}
_MAX_BODY = 64 * 1024
_MAX_CODE_BODY = 3 * 1024 * 1024
_MAX_CODE_BYTES = 512 * 1024
_MAX_PREVIEW_BODY = 2 * 1024 * 1024
_MAX_PACKAGE_BODY = 22 * 1024 * 1024
_MAX_OUTPUT = 1024 * 1024
ACHIEVEMENTS = [
    {"id": "first_edit", "title": "Первая правка", "about": "Изменил и запустил обычный файл Python."},
    {"id": "first_byte", "title": "Первый байт", "about": "Записал данные в память компьютера."},
    {"id": "frame_builder", "title": "Строитель рамок", "about": "Собрал фигуру из клеток и циклов."},
    {"id": "first_function", "title": "Своя функция", "about": "Создал повторно используемый инструмент."},
    {"id": "pixel_artist", "title": "Пиксельный художник", "about": "Записал цвет в видеопамять."},
    {"id": "palette_explorer", "title": "Исследователь палитры", "about": "Изменил цветовую палитру."},
    {"id": "animator", "title": "Аниматор", "about": "Создал меняющееся изображение."},
    {"id": "page_flipper", "title": "Две страницы", "about": "Использовал двойную буферизацию."},
    {"id": "input_handler", "title": "Управление работает", "about": "Обработал клавиатуру или мышь."},
    {"id": "sound_maker", "title": "Звукорежиссёр", "about": "Создал звук или мелодию."},
    {"id": "data_saver", "title": "Сохранил данные", "about": "Записал и загрузил данные проекта."},
    {"id": "game_maker", "title": "Своя игра", "about": "Завершил и описал собственную игру."},
]


class LearningError(Exception):
    """Ошибка курса или учебной папки, пригодная для показа ученику."""


def _course_resource(relative):
    """Прочитать файл курса, запрещая выход за пределы пакета."""
    path = Path(relative)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
        raise LearningError("В курсе указан недопустимый путь к файлу.")
    if path.parts[0] not in {"courses", "lessons"}:
        raise LearningError("Файл курса должен находиться в courses/ или lessons/.")
    item = resources.files("vcomputer").joinpath(*path.parts)
    if not item.is_file():
        raise LearningError(f"В комплекте не найден файл курса: {relative}")
    return item.read_text(encoding="utf-8")


def _split_hints(source):
    body, hints, in_hints = [], [], False
    for line in source.splitlines():
        heading = re.match(r"^#{1,6}\s+(.+?)\s*#*\s*$", line)
        if heading and heading.group(1).strip().casefold() == "подсказки":
            in_hints = True
            continue
        if in_hints and heading:
            in_hints = False
        if in_hints:
            item = re.match(r"^\s*(?:\d+[.)]|[-*])\s+(.+?)\s*$", line)
            if item:
                hints.append(item.group(1))
        else:
            body.append(line)
    return "\n".join(body).strip() + "\n", hints


def _assignment_prompt(source):
    lines = source.splitlines()
    capture = False
    result = []
    for line in lines:
        heading = re.match(r"^#{1,6}\s+(.+?)\s*#*\s*$", line)
        if heading:
            if capture:
                break
            capture = heading.group(1).strip().casefold() == "задание"
            continue
        if capture:
            result.append(line)
    rendered = markdown.markdown("\n".join(result), extensions=["fenced_code", "tables"])

    class PromptText(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.parts = []

        def handle_data(self, data):
            self.parts.append(data)

        def handle_starttag(self, tag, attrs):
            if tag in {"br", "p", "li", "pre", "div"}:
                self.parts.append(" ")

        def handle_endtag(self, tag):
            if tag in {"p", "li", "pre", "div"}:
                self.parts.append(" ")

    parser = PromptText()
    parser.feed(rendered)
    parser.close()
    return re.sub(r"\s+", " ", " ".join(parser.parts)).strip()[:700]


def _catalog():
    raw = tomllib.loads(_course_resource("courses/catalog.toml"))
    labs = tomllib.loads(_course_resource("courses/labs.toml"))
    raw.setdefault("units", []).extend(labs.get("units", []))
    raw.setdefault("skill_names", {}).update(labs.get("skill_names", {}))
    units = {}
    for item in raw.get("units", []):
        ident = item.get("id", "")
        if not _ID.fullmatch(ident) or ident in units:
            raise LearningError(f"В каталоге курса повторяется или неверно записан id {ident!r}.")
        if item.get("tracks") != ["junior", "adult"]:
            raise LearningError(f"У блока {ident} должны быть заданы оба учебных маршрута.")
        if "source" not in item or "starter" not in item:
            raise LearningError(f"У блока {ident} отсутствует текст или стартовый файл.")
        if not isinstance(item.get("version", 1), int) or item.get("version", 1) < 1:
            raise LearningError(f"Неверная версия материалов блока {ident}.")
        item.setdefault("version", 1)
        units[ident] = item
    return raw, units


class LearningWorkspace:
    """Работы, настройки и прогресс одного ученика."""

    def __init__(self, root):
        self.root = Path(root).expanduser().resolve()
        self.state_dir = self.root / ".vcomputer"
        self.progress_path = self.state_dir / "progress.json"
        self.activity_journal = ActivityJournal(self.state_dir / "activity.jsonl")
        self.activity_session_id = secrets.token_urlsafe(12)
        self.activity_source_baselines = {}
        self._catalog_data, self.units = _catalog()
        self.lock = threading.RLock()
        self.root.mkdir(parents=True, exist_ok=True)
        self.state_dir.mkdir(exist_ok=True)
        self.portfolio = ProjectPortfolio(self.root, self.state_dir)
        self._ensure_progress()
        if self.load_progress().get("activity_enabled", False):
            self._capture_activity_source_baselines()

    def _ensure_progress(self):
        if self.progress_path.exists():
            self.load_progress()
            return
        self.save_progress({
            "schema_version": 1,
            "track": "junior",
            "completed": [],
            "viewed": [],
            "mastered": [],
            "practiced_skills": [],
            "mastered_skills": [],
            "hints_used": {},
            "achievements": [],
            "verified_files": {},
            "projects": {},
            "current_unit": None,
            "activity_enabled": False,
            "updated_at": None,
        })

    def load_progress(self):
        try:
            data = json.loads(self.progress_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            backup = self.progress_path.with_suffix(".json.bak")
            try:
                data = json.loads(backup.read_text(encoding="utf-8"))
                self.save_progress(data, backup=False)
            except (OSError, json.JSONDecodeError):
                raise LearningError(
                    f"Не удалось прочитать прогресс ({e}). Резервная копия тоже недоступна. "
                    "Работы сохранены; файл прогресса находится в .vcomputer/progress.json."
                ) from None
        if not isinstance(data, dict) or data.get("schema_version") != 1:
            raise LearningError("Формат файла прогресса не поддерживается этой версией.")
        data.setdefault("completed", [])
        data.setdefault("viewed", [])
        data.setdefault("mastered", [])
        data.setdefault("practiced_skills", [])
        data.setdefault("mastered_skills", [])
        data.setdefault("hints_used", {})
        data.setdefault("achievements", [])
        data.setdefault("verified_files", {})
        data.setdefault("projects", {})
        data.setdefault("track", "junior")
        data.setdefault("current_unit", None)
        data.setdefault("activity_enabled", False)
        return data

    def save_progress(self, data, backup=True):
        with self.lock:
            self.state_dir.mkdir(parents=True, exist_ok=True)
            payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
            temp = self.progress_path.with_suffix(".json.tmp")
            if backup and self.progress_path.exists():
                try:
                    shutil.copy2(self.progress_path, self.progress_path.with_suffix(".json.bak"))
                except OSError:
                    pass
            temp.write_text(payload, encoding="utf-8")
            os.replace(temp, self.progress_path)

    def _capture_activity_source_baselines(self):
        """Keep only in-memory file hashes so resumed work is not reported as a fresh edit."""
        data = self.load_progress()
        projects = data.get("projects", {})
        if not isinstance(projects, dict):
            return
        for key in projects:
            if not isinstance(key, str):
                continue
            track, separator, ident = key.partition(":")
            if not separator or track not in ("junior", "adult"):
                continue
            try:
                if track not in self.get_unit(ident)["tracks"]:
                    continue
                folder = self.project_dir(ident, track)
            except LearningError:
                continue
            script = folder / "main.py" if folder else None
            if script is not None and script.is_file():
                try:
                    self.activity_source_baselines[key] = _file_digest(script)
                except OSError:
                    continue

    def set_track(self, track):
        if track not in ("junior", "adult"):
            raise LearningError("Маршрут должен быть junior или adult.")
        with self.lock:
            data = self.load_progress()
            data["track"] = track
            self.save_progress(data)
            self.record_activity("route_changed", track=track)
            return data

    def set_activity_enabled(self, enabled):
        if type(enabled) is not bool:
            raise LearningError("Состояние локальной статистики должно быть да или нет.")
        with self.lock:
            data = self.load_progress()
            changed = data.get("activity_enabled", False) != enabled
            data["activity_enabled"] = enabled
            self.save_progress(data)
            if enabled and changed:
                self.activity_session_id = secrets.token_urlsafe(12)
                self._capture_activity_source_baselines()
                self.record_activity("session_start", track=data["track"])
            elif not enabled and changed:
                self.activity_source_baselines.clear()
            return {"enabled": enabled, "event_count": self.activity_journal.count(),
                    "summary": self.activity_journal.summary()}

    def record_activity(self, event, **fields):
        """Record an allowlisted, opt-in event without code, path, output, or identity."""
        if event not in _ACTIVITY_EVENTS or set(fields) - _ACTIVITY_EVENTS[event]:
            raise LearningError("Неизвестный тип локального события.")
        if not self.load_progress().get("activity_enabled", False):
            return False
        track = fields.get("track")
        if track is not None and track not in ("junior", "adult"):
            raise LearningError("Маршрут события должен быть junior или adult.")
        unit_id = fields.get("unit_id")
        if unit_id is not None and (not isinstance(unit_id, str) or not _ID.fullmatch(unit_id) or unit_id not in self.units):
            raise LearningError("Неверно записан учебный блок события.")
        if event in ("screen_opened", "active_time", "run_result"):
            if fields.get("screen") not in ("lesson", "portfolio"):
                raise LearningError("Неизвестный экран помощника.")
            if (fields["screen"] == "lesson") != (unit_id is not None):
                raise LearningError("Учебный блок должен соответствовать выбранному экрану.")
        if event == "active_time" and (type(fields.get("seconds")) is not int or not 1 <= fields["seconds"] <= 120):
            raise LearningError("Для времени экрана допустимо от 1 до 120 секунд.")
        if event == "hint_used" and (type(fields.get("hint_index")) is not int or not 1 <= fields["hint_index"] <= 3):
            raise LearningError("Неверный номер использованной подсказки.")
        if event == "check_result":
            if (not isinstance(fields.get("task_id"), str) or not _ID.fullmatch(fields["task_id"]) or
                    fields.get("level") not in ("practice", "transfer") or type(fields.get("passed")) is not bool):
                raise LearningError("Неверно записан результат проверки.")
        if event == "run_result" and fields.get("outcome") not in ("success", "error", "stopped"):
            raise LearningError("Неизвестный итог запуска программы.")
        if event == "achievement_earned" and fields.get("achievement_id") not in {item["id"] for item in ACHIEVEMENTS}:
            raise LearningError("Неизвестное достижение.")
        row = {"timestamp": time.time(), "session_id": self.activity_session_id, "event": event}
        row.update(fields)
        try:
            self.activity_journal.append(row)
        except (OSError, ValueError) as error:
            raise LearningError(f"Не удалось записать локальную статистику: {error}") from None
        return True

    def set_current_unit(self, ident, track):
        unit = self.get_unit(ident)
        if track not in unit["tracks"]:
            raise LearningError("Этот блок не входит в выбранный маршрут.")
        with self.lock:
            data = self.load_progress()
            data["track"] = track
            data["current_unit"] = ident
            if ident not in data["viewed"]:
                data["viewed"].append(ident)
            data["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            self.save_progress(data)
            return data

    def list_units(self, track=None):
        data = self.load_progress()
        track = track or data["track"]
        if track not in ("junior", "adult"):
            raise LearningError("Маршрут должен быть junior или adult.")
        completed = set(data["completed"])
        mastered = set(data["mastered"])
        practiced_skills = set(data["practiced_skills"])
        mastered_skills = set(data["mastered_skills"])
        result = []
        for unit in self.units.values():
            if track not in unit["tracks"]:
                continue
            result.append({
                "id": unit["id"],
                "title": unit["title"],
                "category": unit.get("category", "hardware"),
                "duration_minutes": unit.get("duration_minutes", 20),
                "objective": unit["objective"],
                "intro": unit.get(track + "_intro", ""),
                "task": unit.get("task"),
                "check_prompt": unit.get("check_prompt", ""),
                "completed": unit["id"] in completed,
                "mastered": unit["id"] in mastered,
                "viewed": unit["id"] in set(data["viewed"]),
                "changed_after_check": self._changed_after_check(unit["id"], track, data),
                "skills": unit.get("skills", []),
                "practiced_skills": [skill for skill in unit.get("skills", []) if skill in practiced_skills],
                "mastered_skills": [skill for skill in unit.get("skills", []) if skill in mastered_skills],
            })
        return result

    def get_unit(self, ident):
        if not isinstance(ident, str) or not _ID.fullmatch(ident):
            raise LearningError("Неверно записан номер учебного блока.")
        try:
            return self.units[ident]
        except KeyError:
            raise LearningError(f"Учебный блок {ident!r} не найден.") from None

    def unit_view(self, ident, track):
        unit = self.get_unit(ident)
        if track not in unit["tracks"]:
            raise LearningError("Этот блок не входит в выбранный маршрут.")
        data = self.set_current_unit(ident, track)
        source, extracted_hints = _split_hints(_course_resource(unit["source"]))
        assignment = _assignment_prompt(source)
        hints = unit.get("hints", extracted_hints)
        in_transfer = bool(unit.get("transfer_task") and ident in data["completed"])
        wants_transfer = in_transfer or unit.get("check_level") == "transfer"
        step_text = (unit.get("transfer_prompt", "") if in_transfer else
                     unit.get("check_prompt", "") if unit.get("check_level") == "transfer" else assignment)
        return {
            "id": ident,
            "version": unit.get("version", 1),
            "title": unit["title"],
            "objective": unit["objective"],
            "intro": unit.get(track + "_intro", ""),
            "first_step": unit.get(track + "_first_step") or
                          ("Выполни это задание в редакторе main.py ниже: " +
                           (step_text or unit.get(track + "_intro", "Измени программу."))),
            "result_location": unit.get("result_location") or (
                "Результат print() появится в панели вывода; графическое изображение — в окне Virtual Computer."
                if unit.get("category") == "python" else
                "Запусти программу, чтобы увидеть окно Virtual Computer, затем сравни его с условием проверки."
            ),
            "duration_minutes": unit.get("duration_minutes", 20),
            "task": unit.get("transfer_task") if in_transfer else unit.get("task"),
            "check_level": "transfer" if wants_transfer else "practice",
            "check_prompt": unit.get("transfer_prompt", unit.get("check_prompt", "")) if in_transfer else unit.get("check_prompt", ""),
            "skills": unit.get("skills", []),
            "skill_names": self._catalog_data.get("skill_names", {}),
            "hints": hints,
            "hints_used": data["hints_used"].get(f"{track}:{ident}", 0),
            "content_html": markdown.markdown(source, extensions=["fenced_code", "tables"]),
            "project": self.project_info(ident, track),
            "changed_after_check": self._changed_after_check(ident, track, data),
        }

    def _changed_after_check(self, ident, track, data=None):
        data = data or self.load_progress()
        record = data["verified_files"].get(f"{track}:{ident}")
        folder = self.project_dir(ident, track)
        script = folder / "main.py" if folder else None
        current_version = self.units[ident].get("version", 1)
        return bool(record and (
            record.get("course_version", current_version) != current_version or
            (script and script.is_file() and _file_digest(script) != record.get("sha256"))
        ))

    def project_dir(self, ident, track):
        data = self.load_progress()
        relative = data["projects"].get(f"{track}:{ident}")
        if relative:
            candidate = (self.root / relative).resolve()
            try:
                candidate.relative_to(self.root)
            except ValueError:
                raise LearningError("Путь учебного проекта вышел за пределы учебной папки.") from None
            if candidate.is_dir():
                return candidate
        return None

    def project_info(self, ident, track):
        folder = self.project_dir(ident, track)
        if folder is None:
            return None
        return {"path": str(folder), "script": str(folder / "main.py")}

    def read_code(self, ident, track):
        folder, _ = self.create_project(ident, track)
        script = folder / "main.py"
        if script.is_symlink():
            raise LearningError("Файл main.py не может быть символической ссылкой.")
        try:
            raw = script.read_bytes()
            content = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise LearningError("main.py не сохранён в UTF-8. Открой его во внешнем редакторе и выбери UTF-8.") from None
        except OSError as e:
            raise LearningError(f"Не удалось прочитать main.py: {e}") from None
        if len(raw) > _MAX_CODE_BYTES:
            raise LearningError("main.py больше 512 КиБ; открой файл во внешнем редакторе.")
        return {"script": str(script), "content": content, "sha256": hashlib.sha256(raw).hexdigest()}

    def save_code(self, ident, track, content, expected_sha256):
        if not isinstance(content, str):
            raise LearningError("Текст main.py должен быть строкой.")
        try:
            raw = content.encode("utf-8")
        except UnicodeEncodeError:
            raise LearningError("Текст содержит символ, который нельзя сохранить в UTF-8.") from None
        if len(raw) > _MAX_CODE_BYTES:
            raise LearningError("Размер main.py превышает 512 КиБ.")
        if not isinstance(expected_sha256, str):
            raise LearningError("Не передана версия файла для проверки конфликта.")
        with self.lock:
            folder, _ = self.create_project(ident, track)
            script = folder / "main.py"
            if script.is_symlink():
                raise LearningError("Файл main.py не может быть символической ссылкой.")
            try:
                current = script.read_bytes()
            except OSError as e:
                raise LearningError(f"Не удалось прочитать main.py: {e}") from None
            current_hash = hashlib.sha256(current).hexdigest()
            if current_hash != expected_sha256:
                try:
                    current_content = current.decode("utf-8")
                except UnicodeDecodeError:
                    current_content = None
                return {"conflict": True, "script": str(script), "current_sha256": current_hash,
                        "current_content": current_content}
            temp = None
            try:
                with tempfile.NamedTemporaryFile("wb", dir=folder, prefix=".main-", suffix=".tmp",
                                                 delete=False) as stream:
                    temp = Path(stream.name)
                    stream.write(raw)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temp, script)
            except OSError as e:
                if temp is not None:
                    temp.unlink(missing_ok=True)
                raise LearningError(f"Не удалось сохранить main.py: {e}") from None
            return {"conflict": False, "script": str(script), "sha256": hashlib.sha256(raw).hexdigest()}

    def create_project(self, ident, track, fresh=False):
        with self.lock:
            return self._create_project(ident, track, fresh)

    def _create_project(self, ident, track, fresh=False):
        unit = self.get_unit(ident)
        if track not in unit["tracks"]:
            raise LearningError("Этот блок не входит в выбранный маршрут.")
        current = None if fresh else self.project_dir(ident, track)
        if current is not None:
            key = f"{track}:{ident}"
            if (self.load_progress().get("activity_enabled", False) and key not in self.activity_source_baselines
                    and (current / "main.py").is_file()):
                self.activity_source_baselines[key] = _file_digest(current / "main.py")
            return current, False

        base = self.root / "work" / track / ident
        if base.exists() and not fresh and (base / "main.py").is_file():
            data = self.load_progress()
            data["projects"][f"{track}:{ident}"] = base.relative_to(self.root).as_posix()
            self.save_progress(data)
            if data.get("activity_enabled", False):
                self.activity_source_baselines[f"{track}:{ident}"] = _file_digest(base / "main.py")
            return base, False
        if base.exists():
            original = base
            while base.exists():
                stamp = time.strftime("%Y%m%d-%H%M%S")
                base = original.with_name(original.name + "-" + stamp + "-" + secrets.token_hex(2))
        base.mkdir(parents=True, exist_ok=False)
        starter = _course_resource(unit["starter"])
        source = _course_resource(unit["source"])
        (base / "main.py").write_text(starter, encoding="utf-8")
        (base / "lesson.md").write_text(source, encoding="utf-8")
        (base / "disk").mkdir()
        config_template = resources.files("vcomputer").joinpath("templates", "vcomputer.toml").read_text(encoding="utf-8")
        config = config_template.replace("{name}", unit["title"]).replace("{mode}", "text")
        config = config.replace("{width}", "320").replace("{height}", "240")
        (base / "vcomputer.toml").write_text(config, encoding="utf-8")

        data = self.load_progress()
        if data.get("activity_enabled", False):
            self.activity_source_baselines[f"{track}:{ident}"] = _file_digest(base / "main.py")
        data["projects"][f"{track}:{ident}"] = base.relative_to(self.root).as_posix()
        data["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        self.save_progress(data)
        return base, True

    def record_check(self, ident, result, track="junior", script=None):
        with self.lock:
            if script is not None:
                self.record_first_edit(ident, track, script)
            self._record_check(ident, result, track, script)

    def record_first_edit(self, ident, track, script):
        """Record the first saved change since this activity session's file baseline."""
        with self.lock:
            unit = self.get_unit(ident)
            if track not in unit["tracks"]:
                raise LearningError("Этот блок не входит в выбранный маршрут.")
            if not self.load_progress().get("activity_enabled", False):
                return False
            script = Path(script).resolve()
            try:
                script.relative_to(self.root)
                current_digest = _file_digest(script)
            except (OSError, ValueError):
                return False
            key = f"{track}:{ident}"
            baseline = self.activity_source_baselines.get(key)
            if baseline is None:
                self.activity_source_baselines[key] = current_digest
                return False
            if current_digest == baseline:
                return False
            if any(event.get("event") == "first_edit_detected" and
                   event.get("session_id") == self.activity_session_id
                   for event in self.activity_journal.events()):
                return False
            return self.record_activity("first_edit_detected", unit_id=ident, track=track)

    def record_hint(self, ident, track):
        unit = self.get_unit(ident)
        if track not in unit["tracks"]:
            raise LearningError("Этот блок не входит в выбранный маршрут.")
        source, extracted = _split_hints(_course_resource(unit["source"]))
        hints = unit.get("hints", extracted)
        key = f"{track}:{ident}"
        with self.lock:
            data = self.load_progress()
            used = int(data["hints_used"].get(key, 0))
            if used >= len(hints):
                raise LearningError("Для этого задания больше нет подсказок.")
            data["hints_used"][key] = used + 1
            data["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            self.save_progress(data)
            self.record_activity("hint_used", unit_id=ident, track=track, hint_index=used + 1)
            return {"index": used + 1, "text": hints[used], "used": used + 1, "total": len(hints)}

    def _record_check(self, ident, result, track="junior", script=None):
        unit = self.get_unit(ident)
        task_id = result.get("task_id", unit.get("task"))
        is_transfer = (unit.get("check_level") == "transfer" or
                       (unit.get("transfer_task") and task_id == unit["transfer_task"]))
        passed = bool(result.get("passed"))
        if not passed:
            self.record_activity("check_result", unit_id=ident, track=track, task_id=task_id,
                                 level="transfer" if is_transfer else "practice", passed=False)
            return
        data = self.load_progress()
        if ident not in data["completed"]:
            data["completed"].append(ident)
        if is_transfer and ident not in data["mastered"]:
            data["mastered"].append(ident)
        for skill in unit.get("skills", []):
            if skill not in data["practiced_skills"]:
                data["practiced_skills"].append(skill)
            if is_transfer and skill not in data["mastered_skills"]:
                data["mastered_skills"].append(skill)
        if script is not None:
            data["verified_files"][f"{track}:{ident}"] = {
                "sha256": _file_digest(script),
                "task_id": task_id,
                "course_version": unit.get("version", 1),
                "checked_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            }
        award = {
            "python_01_start": "first_edit",
            "python_05_functions": "first_function",
            "lesson_01_memory": "first_byte",
            "lesson_02_symbols": "frame_builder",
            "lesson_03_console": "input_handler",
            "lesson_05_palette": "palette_explorer",
            "lesson_09_animation": "animator",
            "lesson_10_pages": "page_flipper",
            "lesson_12_mouse": "input_handler",
            "lesson_13_sound": "sound_maker",
            "lesson_16_files": "data_saver",
            "lesson_17_project": "game_maker",
            "lesson_04_pixel": "pixel_artist",
        }.get(ident)
        award_new = bool(award and award not in data["achievements"])
        if award_new:
            data["achievements"].append(award)
        data["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        self.save_progress(data)
        self.record_activity("check_result", unit_id=ident, track=track, task_id=task_id,
                             level="transfer" if is_transfer else "practice", passed=True)
        if award_new:
            self.record_activity("achievement_earned", unit_id=ident, track=track, achievement_id=award)


def _file_digest(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class RunSession:
    def __init__(self, trace_path=None):
        self.process = None
        self.output = bytearray()
        self.output_truncated = False
        self.error = None
        self.folder = None
        self.stopped_by_user = False
        self.lock = threading.Lock()
        self.reader = None
        self.trace_path = Path(trace_path) if trace_path else None
        self.trace_run_id = None

    def start(self, folder, inspector=False):
        if self.process is not None and self.process.poll() is None:
            raise LearningError("Программа уже запущена. Останови её перед новым запуском.")
        if self.reader is not None and self.reader.is_alive():
            self.reader.join(timeout=1)
            if self.reader.is_alive():
                raise LearningError("Предыдущий вывод программы ещё обрабатывается. Подожди немного и повтори запуск.")
        script = Path(folder) / "main.py"
        if not script.is_file():
            raise LearningError("Файл main.py не найден. Сначала создай учебный проект.")
        self.output = bytearray()
        self.output_truncated = False
        self.error = None
        self.stopped_by_user = False
        env = dict(os.environ)
        env.pop("VCOMPUTER_EXIT", None)
        env.pop("VCOMPUTER_CHECK_MODE", None)
        env.pop("VCOMPUTER_INSPECTOR_PATH", None)
        env.pop("VCOMPUTER_INSPECTOR_RUN_ID", None)
        env.pop("VCOMPUTER_INSPECTOR_SCRIPT", None)
        if self.trace_path is not None:
            self.trace_path.parent.mkdir(parents=True, exist_ok=True)
            self.trace_path.unlink(missing_ok=True)
            if inspector:
                self.trace_run_id = secrets.token_urlsafe(8)
                env["VCOMPUTER_INSPECTOR_PATH"] = str(self.trace_path)
                env["VCOMPUTER_INSPECTOR_RUN_ID"] = self.trace_run_id
                env["VCOMPUTER_INSPECTOR_SCRIPT"] = str(script.resolve())
            else:
                self.trace_run_id = None
        else:
            self.trace_run_id = None
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        env["VCOMPUTER_LAUNCHED_FROM_HELPER"] = "1"
        kwargs = {}
        if os.name == "nt":
            kwargs["creationflags"] = (getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) |
                                        getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            kwargs["start_new_session"] = True
        self.process = subprocess.Popen(
            [sys.executable, "-m", "vcomputer", "run", "main.py"],
            cwd=str(folder), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            stdin=subprocess.PIPE, bufsize=0, **kwargs,
        )
        proc = self.process
        self.folder = Path(folder).resolve()
        self.reader = threading.Thread(target=self._read_output, args=(proc,), daemon=True)
        self.reader.start()
        return self.process.pid

    def send_input(self, value):
        proc = self.process
        if proc is None or proc.poll() is not None:
            raise LearningError("Программа уже завершилась и не может принять ввод.")
        if not isinstance(value, str) or len(value) > 4096:
            raise LearningError("Ответ должен содержать не более 4096 символов.")
        try:
            proc.stdin.write((value + "\n").encode("utf-8"))
            proc.stdin.flush()
        except (BrokenPipeError, OSError, ValueError):
            raise LearningError("Программа уже завершилась и не может принять ввод.") from None

    def _read_output(self, proc):
        try:
            while True:
                chunk = proc.stdout.read(8192)
                if not chunk:
                    break
                with self.lock:
                    self.output.extend(chunk)
                    if len(self.output) > _MAX_OUTPUT:
                        del self.output[:-_MAX_OUTPUT]
                        self.output_truncated = True
        except (OSError, ValueError) as e:
            self.error = str(e)

    def stop(self):
        proc = self.process
        if proc is None or proc.poll() is not None:
            return False
        _kill_process_tree(proc)
        self.stopped_by_user = True
        return True

    def status(self):
        if self.process is not None and self.process.poll() is not None and self.reader is not None:
            self.reader.join(timeout=0.1)
        with self.lock:
            output = bytes(self.output[-16000:]).decode("utf-8", errors="replace")
            truncated = self.output_truncated
        return {
            "running": bool(self.process and self.process.poll() is None),
            "returncode": self.process.poll() if self.process else None,
            "stopped_by_user": self.stopped_by_user,
            "output": output,
            "truncated": truncated,
            "error": self.error,
            "script": str(self.folder / "main.py") if self.folder else None,
            "inspector_available": bool(self.trace_path and self.trace_path.is_file()),
        }


def _kill_process_tree(proc):
    if proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           capture_output=True, timeout=5, check=False)
        else:
            import signal
            import os as _os
            _os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                _os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        try:
            proc.kill()
        except OSError:
            pass
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


class LearningService:
    def __init__(self, workspace):
        self.workspace = workspace
        self.workspace.record_activity("session_start", track=self.workspace.load_progress()["track"])
        self.token = secrets.token_urlsafe(32)
        self.run_session = RunSession(workspace.state_dir / "inspector.json")

    def handler(self):
        service = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "VirtualComputerLearning/1"
            sys_version = ""

            def log_message(self, fmt, *args):
                return

            def _host_ok(self):
                return self.headers.get("Host") == self.server.expected_host

            def _auth_ok(self, origin_required=False):
                if not self._host_ok() or self.headers.get("X-VC-Token") != service.token:
                    return False
                if origin_required and self.headers.get("Origin") != self.server.origin:
                    return False
                return True

            def _send(self, status, content_type, body, extra_headers=None):
                if isinstance(body, str):
                    body = body.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Content-Security-Policy", "default-src 'self'; connect-src 'self'; "
                                 "style-src 'self'; script-src 'self'; img-src 'self' data:; "
                                 "object-src 'none'; frame-ancestors 'none'")
                for name, value in (extra_headers or {}).items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body)

            def _json(self, status, data):
                self._send(status, "application/json; charset=utf-8",
                           json.dumps(data, ensure_ascii=False).encode("utf-8"))

            def do_GET(self):
                if not self._host_ok():
                    self._send(403, "text/plain; charset=utf-8", "Доступ запрещён")
                    return
                path = urlsplit(self.path).path
                if path == "/":
                    page = resources.files("vcomputer").joinpath("learn_ui", "index.html").read_text(encoding="utf-8")
                    self._send(200, "text/html; charset=utf-8", page.replace("__VC_TOKEN__", service.token))
                    return
                if path in ("/app.js", "/styles.css"):
                    name = path[1:]
                    item = resources.files("vcomputer").joinpath("learn_ui", name)
                    ctype = "text/javascript; charset=utf-8" if name.endswith(".js") else "text/css; charset=utf-8"
                    self._send(200, ctype, item.read_text(encoding="utf-8"))
                    return
                if not path.startswith("/api/") or not self._auth_ok():
                    self._json(403, {"error": "Доступ к API запрещён."})
                    return
                query = parse_qs(urlsplit(self.path).query)
                try:
                    if path == "/api/code":
                        ident = query.get("id", [""])[0]
                        track = query.get("track", [service.workspace.load_progress()["track"]])[0]
                        self._json(200, service.workspace.read_code(ident, track))
                    elif path == "/api/catalog":
                        track = query.get("track", [service.workspace.load_progress()["track"]])[0]
                        self._json(200, {"track": track, "units": service.workspace.list_units(track)})
                    elif path == "/api/progress":
                        progress = service.workspace.load_progress()
                        progress["workspace_path"] = str(service.workspace.root)
                        progress["skill_names"] = service.workspace._catalog_data.get("skill_names", {})
                        progress["achievement_catalog"] = ACHIEVEMENTS
                        progress["activity_event_count"] = service.workspace.activity_journal.count()
                        progress["activity_summary"] = service.workspace.activity_journal.summary()
                        self._json(200, progress)
                    elif path == "/api/activity/export":
                        self._json(200, service.workspace.activity_journal.export())
                    elif path == "/api/portfolio":
                        self._json(200, {"projects": service.workspace.portfolio.list()})
                    elif path == "/api/portfolio/samples":
                        self._json(200, {"samples": service.workspace.portfolio.samples()})
                    elif path == "/api/unit":
                        ident = query.get("id", [""])[0]
                        track = query.get("track", [service.workspace.load_progress()["track"]])[0]
                        self._json(200, service.workspace.unit_view(ident, track))
                    elif path == "/api/run/status":
                        self._json(200, service.run_session.status())
                    elif path == "/api/inspector":
                        trace = service.run_session.trace_path
                        if trace is None or not trace.is_file():
                            self._json(200, {"version": 1, "run_id": service.run_session.trace_run_id,
                                             "script": None, "snapshots": []})
                        else:
                            try:
                                data = json.loads(trace.read_text(encoding="utf-8"))
                                after = int(query.get("after", ["-1"])[0])
                                data["snapshots"] = [snap for snap in data.get("snapshots", [])
                                                     if int(snap.get("frame", -1)) > after]
                                data["run_id"] = service.run_session.trace_run_id or data.get("run_id")
                                self._json(200, data)
                            except (OSError, json.JSONDecodeError):
                                self._json(200, {"version": 1, "run_id": service.run_session.trace_run_id,
                                                 "snapshots": [], "updating": True})
                            except ValueError:
                                self._json(400, {"error": "Номер кадра должен быть целым числом."})
                    else:
                        self._json(404, {"error": "Страница не найдена."})
                except LearningError as e:
                    self._json(400, {"error": str(e)})
                except Exception as e:  # noqa: BLE001 — ошибка остаётся локальной и видимой в помощнике
                    self._json(500, {"error": f"Не удалось открыть учебный блок: {e}"})

            def do_POST(self):
                if not self._auth_ok(origin_required=True):
                    self._json(403, {"error": "Доступ к действию запрещён."})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    length = _MAX_PACKAGE_BODY + 1
                path = urlsplit(self.path).path
                body_limit = (_MAX_PACKAGE_BODY if path == "/api/portfolio/import" else
                              _MAX_CODE_BODY if path == "/api/code/save" else
                              _MAX_PREVIEW_BODY if path == "/api/portfolio/preview" else _MAX_BODY)
                if length < 0 or length > body_limit:
                    self._json(413, {"error": "Запрос слишком большой."})
                    return
                if self.headers.get_content_type() != "application/json":
                    self._json(415, {"error": "Ожидается запрос application/json."})
                    return
                try:
                    payload = json.loads(self.rfile.read(length) or b"{}")
                    if not isinstance(payload, dict):
                        raise ValueError("ожидался JSON-объект")
                except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
                    self._json(400, {"error": "Не удалось прочитать запрос."})
                    return
                try:
                    if path == "/api/code/save":
                        result = service.workspace.save_code(payload.get("id"), payload.get("track"),
                                                             payload.get("content"), payload.get("expected_sha256"))
                        status = 409 if result.get("conflict") else 200
                        self._json(status, result)
                    elif path == "/api/run/input":
                        service.run_session.send_input(payload.get("value"))
                        self._json(200, {"sent": True})
                    elif path == "/api/session/shutdown":
                        self._json(200, {"stopping": True})
                        threading.Thread(target=self.server.shutdown, daemon=True).start()
                    elif path == "/api/activity/settings":
                        self._json(200, service.workspace.set_activity_enabled(payload.get("enabled")))
                    elif path == "/api/workspace/open":
                        _open_workspace_folder(service.workspace.root)
                        self._json(200, {"path": str(service.workspace.root)})
                    elif path == "/api/activity":
                        action = payload.get("action")
                        fields = {key: payload.get(key) for key in ("screen", "unit_id", "track", "seconds", "outcome")
                                  if key in payload}
                        if action not in ("screen_opened", "active_time", "run_result"):
                            raise LearningError("Неизвестный тип локального события.")
                        recorded = service.workspace.record_activity(action, **fields)
                        self._json(200, {"recorded": recorded,
                                         "event_count": service.workspace.activity_journal.count(),
                                         "summary": service.workspace.activity_journal.summary()})
                    elif path == "/api/hint":
                        self._json(200, service.workspace.record_hint(payload.get("id"), payload.get("track")))
                    elif path == "/api/track":
                        data = service.workspace.set_track(payload.get("track"))
                        self._json(200, {"track": data["track"]})
                    elif path == "/api/workspace":
                        ident, track = payload.get("id"), payload.get("track")
                        folder, created = service.workspace.create_project(ident, track)
                        self._json(200, {"path": str(folder), "script": str(folder / "main.py"), "created": created})
                    elif path == "/api/new-attempt":
                        current = service.workspace.project_dir(payload.get("id"), payload.get("track"))
                        if current is not None and service.run_session.status()["running"] and service.run_session.folder == current.resolve():
                            raise LearningError("Сначала останови программу, затем создавай новую попытку.")
                        folder, _ = service.workspace.create_project(payload.get("id"), payload.get("track"), fresh=True)
                        self._json(200, {"path": str(folder), "script": str(folder / "main.py"), "created": True})
                    elif path == "/api/portfolio/add":
                        unit = service.workspace.get_unit(payload.get("id"))
                        track = payload.get("track")
                        if track not in unit["tracks"]:
                            raise LearningError("Этот блок не входит в выбранный маршрут.")
                        folder = service.workspace.project_dir(unit["id"], track)
                        if folder is None:
                            folder, _ = service.workspace.create_project(unit["id"], track)
                        item = service.workspace.portfolio.add(
                            folder, payload.get("title") or unit["title"],
                            payload.get("description") or unit["objective"], payload.get("skills") or unit.get("skills", []))
                        self._json(200, item)
                    elif path == "/api/portfolio/create":
                        skills = payload.get("skills", [])
                        if isinstance(skills, str):
                            skills = [item.strip() for item in skills.split(",") if item.strip()]
                        self._json(200, service.workspace.portfolio.create(
                            payload.get("title"), payload.get("description", ""), skills))
                    elif path == "/api/portfolio/update":
                        skills = payload.get("skills", [])
                        if isinstance(skills, str):
                            skills = [item.strip() for item in skills.split(",") if item.strip()]
                        self._json(200, service.workspace.portfolio.update(
                            payload.get("id"), payload.get("title"), payload.get("description", ""), skills))
                    elif path == "/api/portfolio/preview":
                        encoded = payload.get("image")
                        if not isinstance(encoded, str):
                            raise ProjectError("Не найдено изображение PNG.")
                        try:
                            preview = base64.b64decode(encoded, validate=True)
                        except (ValueError, base64.binascii.Error):
                            raise ProjectError("Не удалось прочитать изображение PNG.") from None
                        service.workspace.portfolio.set_preview(payload.get("id"), preview)
                        self._json(200, {"saved": True})
                    elif path == "/api/portfolio/export":
                        title, package = service.workspace.portfolio.export(payload.get("id"))
                        self._send(200, "application/vnd.virtualcomputer.project+zip", package,
                                   {"Content-Disposition": 'attachment; filename="virtual-computer-project.vcproject"'})
                    elif path == "/api/portfolio/import":
                        encoded = payload.get("package")
                        if not isinstance(encoded, str):
                            raise ProjectError("Не найдено содержимое .vcproject пакета.")
                        try:
                            package = base64.b64decode(encoded, validate=True)
                        except (ValueError, base64.binascii.Error):
                            raise ProjectError("Не удалось прочитать содержимое .vcproject.") from None
                        self._json(200, service.workspace.portfolio.import_archive(package))
                    elif path == "/api/portfolio/sample":
                        self._json(200, service.workspace.portfolio.import_sample(payload.get("id")))
                    elif path == "/api/portfolio/open":
                        folder = service.workspace.portfolio.folder(payload.get("id"))
                        _open_editor(folder / "main.py", service.workspace.root)
                        self._json(200, {"script": str(folder / "main.py")})
                    elif path == "/api/portfolio/run":
                        folder = service.workspace.portfolio.folder(payload.get("id"))
                        pid = service.run_session.start(folder, inspector=bool(payload.get("inspector", False)))
                        self._json(200, {"pid": pid, "path": str(folder / "main.py")})
                    elif path == "/api/open":
                        folder = service.workspace.project_dir(payload.get("id"), payload.get("track"))
                        if folder is None:
                            folder, _ = service.workspace.create_project(payload.get("id"), payload.get("track"))
                        _open_editor(folder / "main.py", service.workspace.root)
                        self._json(200, {"script": str(folder / "main.py")})
                    elif path == "/api/run":
                        ident, track = payload.get("id"), payload.get("track")
                        folder = service.workspace.project_dir(ident, track)
                        if folder is None:
                            folder, _ = service.workspace.create_project(ident, track)
                        service.workspace.record_first_edit(ident, track, folder / "main.py")
                        pid = service.run_session.start(folder, inspector=bool(payload.get("inspector", False)))
                        self._json(200, {"pid": pid, "path": str(folder / "main.py"),
                                         "activity_event_count": service.workspace.activity_journal.count()})
                    elif path == "/api/stop":
                        self._json(200, {"stopped": service.run_session.stop()})
                    elif path == "/api/check":
                        unit = service.workspace.get_unit(payload.get("id"))
                        progress = service.workspace.load_progress()
                        in_transfer = bool(unit.get("transfer_task") and unit["id"] in progress["completed"])
                        task = unit.get("transfer_task") if in_transfer else unit.get("task")
                        if not task:
                            raise LearningError("Для этого блока пока нет автоматической проверки.")
                        folder = service.workspace.project_dir(unit["id"], payload.get("track"))
                        if folder is None:
                            folder, _ = service.workspace.create_project(unit["id"], payload.get("track"))
                        from .checking import check_task
                        script = folder / "main.py"
                        result = check_task(task, script, folder)
                        service.workspace.record_check(unit["id"], result, payload.get("track"), script)
                        self._json(200, result)
                    else:
                        self._json(404, {"error": "Действие не найдено."})
                except LearningError as e:
                    self._json(400, {"error": str(e)})
                except ProjectError as e:
                    self._json(400, {"error": str(e)})
                except Exception as e:  # noqa: BLE001
                    self._json(500, {"error": f"Не удалось выполнить действие: {e}"})

            def do_OPTIONS(self):
                self._send(403, "text/plain; charset=utf-8", "Доступ запрещён")

        return Handler


def _launch_idle(script):
    executable = sys.executable
    options = {}
    if os.name == "nt":
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        if pythonw.is_file():
            executable = str(pythonw)
        options["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen([executable, "-m", "idlelib", str(script)], cwd=str(script.parent), **options)


def _open_workspace_folder(folder):
    """Open this learner's fixed workspace root in the platform file manager."""
    folder = Path(folder).resolve()
    try:
        if os.name == "nt":
            os.startfile(str(folder))
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(folder)], cwd=str(folder),
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        else:
            subprocess.Popen(["xdg-open", str(folder)], cwd=str(folder),
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
    except (OSError, subprocess.SubprocessError) as error:
        raise LearningError(f"Не удалось открыть папку с работами: {error}") from None


def _open_editor(script, workspace_root):
    script = Path(script).resolve()
    settings_path = workspace_root / ".vcomputer" / "learning.toml"
    editor = "auto"
    if settings_path.is_file():
        try:
            settings = tomllib.loads(settings_path.read_text(encoding="utf-8"))
            editor = str(settings.get("editor", "auto"))
        except (OSError, tomllib.TOMLDecodeError) as e:
            raise LearningError(f"Ошибка в .vcomputer/learning.toml: {e}") from None
    if editor == "auto":
        try:
            import idlelib  # noqa: F401
            _launch_idle(script)
            return
        except ImportError:
            editor = "system"
    if editor == "idle":
        try:
            import idlelib  # noqa: F401
        except ImportError:
            raise LearningError("IDLE не установлен. Укажи редактор в .vcomputer/learning.toml.") from None
        _launch_idle(script)
        return
    if editor == "system":
        if os.name == "nt":
            os.startfile(str(script))
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(script)], cwd=str(script.parent))
        else:
            subprocess.Popen(["xdg-open", str(script)], cwd=str(script.parent))
        return
    try:
        argv = shlex.split(editor, posix=os.name != "nt")
    except ValueError as e:
        raise LearningError(f"Не удалось разобрать команду редактора: {e}") from None
    if not argv:
        raise LearningError("Команда редактора пуста.")
    subprocess.Popen([*argv, str(script)], cwd=str(script.parent))


def start_learning(root, track=None, open_browser=True, launcher_ready=False, desktop=False):
    workspace = LearningWorkspace(root)
    desktop_lock = None
    desktop_state = workspace.state_dir / "desktop-session.json"
    tray_icon = None
    if desktop and sys.platform.startswith("linux"):
        try:
            import fcntl
            desktop_lock = (workspace.state_dir / "desktop-session.lock").open("a+")
            try:
                fcntl.flock(desktop_lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                deadline = time.monotonic() + 5
                existing_url = None
                while time.monotonic() < deadline:
                    try:
                        existing_url = json.loads(desktop_state.read_text(encoding="utf-8")).get("url")
                    except (OSError, json.JSONDecodeError):
                        time.sleep(0.1)
                        continue
                    break
                desktop_lock.close()
                if existing_url:
                    webbrowser.open(existing_url)
                    return
                raise LearningError("Учебный помощник уже запускается, но адрес страницы пока недоступен.")
        except ImportError:
            raise LearningError("Блокировка учебного сеанса недоступна на этой системе.") from None
    if track:
        workspace.set_track(track)
    service = LearningService(workspace)
    server = ThreadingHTTPServer(("127.0.0.1", 0), service.handler())
    server.daemon_threads = True
    host, port = server.server_address
    server.expected_host = f"127.0.0.1:{port}"
    server.origin = f"http://{server.expected_host}"
    url = server.origin + "/"
    if desktop and sys.platform.startswith("linux"):
        temp_state = desktop_state.with_suffix(".tmp")
        temp_state.write_text(json.dumps({"pid": os.getpid(), "url": url}, ensure_ascii=False), encoding="utf-8")
        try:
            temp_state.chmod(0o600)
        except OSError:
            pass
        os.replace(temp_state, desktop_state)
    if launcher_ready:
        print(f"VC_LEARN_READY\t{url}\t{service.token}", flush=True)
    else:
        say(f"Учебный помощник: {url}\nПапка работ: {workspace.root}\nОстановить: Ctrl+C", sys.stdout)
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    if desktop and sys.platform.startswith("linux"):
        try:
            import pystray
            from PIL import Image, ImageDraw
            tray_image = Image.new("RGBA", (64, 64), (28, 83, 130, 255))
            draw = ImageDraw.Draw(tray_image)
            draw.rectangle((12, 12, 52, 52), outline=(255, 255, 255, 255), width=4)
            draw.line((20, 42, 30, 22, 43, 42), fill=(255, 255, 255, 255), width=4)
            tray_icon = pystray.Icon("Virtual Computer", tray_image, "Virtual Computer",
                menu=pystray.Menu(
                    pystray.MenuItem("Открыть помощник", lambda icon, item: webbrowser.open(url)),
                    pystray.MenuItem("Завершить", lambda icon, item: server.shutdown())))
            threading.Thread(target=tray_icon.run, daemon=True, name="vcomputer-tray").start()
        except Exception:
            tray_icon = None
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        say("\nУчебный помощник остановлен.", sys.stdout)
    finally:
        service.run_session.stop()
        server.server_close()
        if tray_icon is not None:
            try:
                tray_icon.stop()
            except Exception:
                pass
        if desktop_lock is not None:
            try:
                desktop_state.unlink(missing_ok=True)
            except OSError:
                pass
            desktop_lock.close()
