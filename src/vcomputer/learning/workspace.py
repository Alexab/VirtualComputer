"""Рабочее пространство ученика: проекты, прогресс, попытки и транзакционная запись."""

from __future__ import annotations

import hashlib
from importlib import resources
import json
from pathlib import Path
import secrets
import threading
import time

from ..activity import ActivityJournal
from ..file_lock import atomic_write_bytes, atomic_write_text, file_lock
from ..lesson_markup import render_lesson_html
from ..project_exchange import ProjectPortfolio
from .catalog import (
    ACHIEVEMENTS,
    LearningError,
    _ACTIVITY_EVENTS,
    _ID,
    _MAX_CODE_BYTES,
    _assignment_prompt,
    _catalog,
    _course_resource,
    _file_digest,
    _quizzes,
    _split_hints,
)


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
        self._quizzes = _quizzes()
        self.lock = threading.RLock()
        self.root.mkdir(parents=True, exist_ok=True)
        self.state_dir.mkdir(exist_ok=True)
        self.portfolio = ProjectPortfolio(self.root, self.state_dir)
        self._ensure_progress()
        if self.load_progress().get("activity_enabled", False):
            self._capture_activity_source_baselines()

    def _ensure_progress(self):
        with file_lock(self.progress_path):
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
        with file_lock(self.progress_path):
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
        with self.lock, file_lock(self.progress_path):
            self.state_dir.mkdir(parents=True, exist_ok=True)
            payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
            atomic_write_text(
                self.progress_path,
                payload,
                backup_suffix=".json.bak" if backup else None,
            )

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
        with self.lock, file_lock(self.progress_path):
            data = self.load_progress()
            data["track"] = track
            self.save_progress(data)
            self.record_activity("route_changed", track=track)
            return data

    def set_activity_enabled(self, enabled):
        if type(enabled) is not bool:
            raise LearningError("Состояние локальной статистики должно быть да или нет.")
        with self.lock, file_lock(self.progress_path):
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
            return {
                "enabled": enabled,
                "event_count": self.activity_journal.count(),
                "summary": self.activity_journal.summary(),
            }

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
        with self.lock, file_lock(self.progress_path):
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
            in_transfer = bool(unit.get("transfer_task") and unit["id"] in completed)
            wants_transfer = in_transfer or unit.get("check_level") == "transfer"
            result.append({
                "id": unit["id"],
                "title": unit["title"],
                "category": unit.get("category", "hardware"),
                "duration_minutes": unit.get("duration_minutes", 20),
                "objective": unit["objective"],
                "intro": unit.get(track + "_intro", ""),
                "task": unit.get("task"),
                "check_level": "transfer" if wants_transfer else "practice",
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
            "category": unit.get("category", "hardware"),
            "title": unit["title"],
            "objective": unit["objective"],
            "intro": unit.get(track + "_intro", ""),
            "first_step": unit.get(track + "_first_step") or
                          ("Выполните это задание в редакторе main.py ниже: " +
                           (step_text or unit.get(track + "_intro", "Измените программу."))),
            "result_location": unit.get("result_location") or (
                "Результат print() появится в панели вывода; графическое изображение — в окне Virtual Computer."
                if unit.get("category") == "python" else
                "Запустите программу, чтобы увидеть окно Virtual Computer, затем сравните его с условием проверки."
            ),
            "duration_minutes": unit.get("duration_minutes", 20),
            "task": unit.get("transfer_task") if in_transfer else unit.get("task"),
            "check_level": "transfer" if wants_transfer else "practice",
            "check_prompt": unit.get("transfer_prompt", unit.get("check_prompt", "")) if in_transfer else unit.get("check_prompt", ""),
            "skills": unit.get("skills", []),
            "skill_names": self._catalog_data.get("skill_names", {}),
            "hints": hints,
            "hints_used": data["hints_used"].get(f"{track}:{ident}", 0),
            "quiz": self._quizzes.get(ident, []),
            "content_html": render_lesson_html(source, track=track),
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
            raise LearningError("main.py не сохранён в UTF-8. Откройте его во внешнем редакторе и выберите UTF-8.") from None
        except OSError as e:
            raise LearningError(f"Не удалось прочитать main.py: {e}") from None
        if len(raw) > _MAX_CODE_BYTES:
            raise LearningError("main.py больше 512 КиБ; откройте файл во внешнем редакторе.")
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
                return {
                    "conflict": True,
                    "script": str(script),
                    "current_sha256": current_hash,
                    "current_content": current_content,
                }
            try:
                atomic_write_bytes(script, raw)
            except OSError as e:
                raise LearningError(f"Не удалось сохранить main.py: {e}") from None
            return {"conflict": False, "script": str(script), "sha256": hashlib.sha256(raw).hexdigest()}

    def create_project(self, ident, track, fresh=False):
        with self.lock, file_lock(self.progress_path):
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

    def list_attempts(self, ident, track):
        unit = self.get_unit(ident)
        if track not in unit["tracks"]:
            raise LearningError("Этот блок не входит в выбранный маршрут.")
        work_track_dir = self.root / "work" / track
        active_dir = self.project_dir(ident, track)
        attempts = []
        if work_track_dir.is_dir():
            prefix = f"{ident}-"
            for entry in sorted(work_track_dir.iterdir(), key=lambda p: p.name):
                if not entry.is_dir() or entry.is_symlink():
                    continue
                if entry.name != ident and not entry.name.startswith(prefix):
                    continue
                script = entry / "main.py"
                if not script.is_file() or script.is_symlink():
                    continue
                try:
                    stat = script.stat()
                    mtime = time.strftime("%Y-%m-%d %H:%M", time.localtime(stat.st_mtime))
                except OSError:
                    mtime = ""
                attempts.append({
                    "name": entry.name,
                    "label": "Основная попытка" if entry.name == ident else f"Попытка {entry.name[len(prefix):]}",
                    "active": active_dir is not None and entry.resolve() == active_dir.resolve(),
                    "modified": mtime,
                })
        return attempts

    def select_attempt(self, ident, track, folder_name):
        unit = self.get_unit(ident)
        if track not in unit["tracks"]:
            raise LearningError("Этот блок не входит в выбранный маршрут.")
        if not isinstance(folder_name, str) or not folder_name:
            raise LearningError("Не указано имя попытки.")
        if "/" in folder_name or "\\" in folder_name or ".." in folder_name:
            raise LearningError("Недопустимое имя попытки.")
        if folder_name != ident and not folder_name.startswith(f"{ident}-"):
            raise LearningError("Выбранная папка не относится к этому уроку.")
        target = (self.root / "work" / track / folder_name).resolve()
        work_root = (self.root / "work" / track).resolve()
        if not target.is_relative_to(work_root) or not (target / "main.py").is_file() or (target / "main.py").is_symlink():
            raise LearningError("Попытка не найдена.")
        with self.lock, file_lock(self.progress_path):
            data = self.load_progress()
            data["projects"][f"{track}:{ident}"] = target.relative_to(self.root.resolve()).as_posix()
            data["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            self.save_progress(data)
        return {"path": str(target), "script": str(target / "main.py"), "name": folder_name}

    def record_check(self, ident, result, track="junior", script=None):
        with self.lock, file_lock(self.progress_path):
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
        _, extracted = _split_hints(_course_resource(unit["source"]))
        hints = unit.get("hints", extracted)
        key = f"{track}:{ident}"
        with self.lock, file_lock(self.progress_path):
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
            "lesson_04_pixel": "pixel_artist",
            "lesson_05_palette": "palette_explorer",
            "lesson_06_functions": "first_function",
            "lesson_09_animation": "animator",
            "lesson_10_pages": "page_flipper",
            "lesson_11_keyboard": "input_handler",
            "lesson_12_mouse": "input_handler",
            "lesson_13_sound": "sound_maker",
            "lesson_16_files": "data_saver",
            "lesson_17_project": "game_maker",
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
