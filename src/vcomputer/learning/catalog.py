"""Каталог курса, загрузка ресурсов, подсказки и квизы."""

from __future__ import annotations

import hashlib
import re
from functools import lru_cache
from importlib import resources
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib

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
    {"id": "first_edit", "title": "Первая правка", "about": "Вы изменили и запустили обычный файл Python."},
    {"id": "first_byte", "title": "Первый байт", "about": "Вы записали данные в память компьютера."},
    {"id": "frame_builder", "title": "Строитель рамок", "about": "Вы собрали рамку из клеток."},
    {"id": "first_function", "title": "Своя функция", "about": "Вы создали повторно используемый инструмент."},
    {"id": "pixel_artist", "title": "Пиксельный художник", "about": "Вы записали цвет в видеопамять."},
    {"id": "palette_explorer", "title": "Исследователь палитры", "about": "Вы изменили цветовую палитру."},
    {"id": "animator", "title": "Аниматор", "about": "Вы создали меняющееся изображение."},
    {"id": "page_flipper", "title": "Две страницы", "about": "Вы использовали двойную буферизацию."},
    {"id": "input_handler", "title": "Управление работает", "about": "Вы обработали клавиатуру или мышь."},
    {"id": "sound_maker", "title": "Звукорежиссёр", "about": "Вы создали звук или мелодию."},
    {"id": "data_saver", "title": "Сохранил данные", "about": "Вы записали данные на виртуальный диск."},
    {"id": "game_maker", "title": "Своя игра", "about": "Самооценка после демонстрации игры и объяснения своего правила."},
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


def _quizzes():
    try:
        raw = tomllib.loads(_course_resource("courses/quizzes.toml"))
    except LearningError:
        return {}
    return {
        item["unit_id"]: item.get("questions", [])
        for item in raw.get("quizzes", [])
        if isinstance(item, dict) and item.get("unit_id")
    }


@lru_cache(maxsize=1)
def _steps():
    """Статические инструкции читаются один раз из установленного пакета."""
    try:
        return tomllib.loads(_course_resource("courses/steps.toml"))
    except tomllib.TOMLDecodeError as exc:
        raise LearningError("Не удалось прочитать шаги курса в steps.toml.") from exc


def _catalog():
    raw = tomllib.loads(_course_resource("courses/catalog.toml"))
    labs = tomllib.loads(_course_resource("courses/labs.toml"))
    raw.setdefault("units", []).extend(labs.get("units", []))
    raw.setdefault("skill_names", {}).update(labs.get("skill_names", {}))
    steps = _steps()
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
        # Рекомендуем повторить уже встречавшиеся блоки, но не закрываем доступ.
        guide = steps.get(ident)
        previous = guide.get("prerequisites") if isinstance(guide, dict) else None
        if (not isinstance(previous, list) or not all(isinstance(uid, str) and uid in units for uid in previous)
                or len(set(previous)) != len(previous)):
            raise LearningError(f"Проверьте список рекомендуемых занятий для {ident} в steps.toml.")
        item["prerequisites"] = previous.copy()
        if "workshop_version" in item and (
            type(item["workshop_version"]) is not int or item["workshop_version"] < 1
            or not item.get("skills") or item["skills"][0] not in raw["skill_names"]
        ):
            raise LearningError(f"Проверьте версию и навык опыта {ident}.")
        match = re.fullmatch(r"lesson_(\d+)_.+", ident)
        if match:
            item["lesson_number"] = int(match.group(1))
        units[ident] = item
    for experiment_id, spec in raw.get("experiments", {}).items():
        if (not _ID.fullmatch(experiment_id) or spec.get("unit_id") not in units
                or spec.get("skill_id") not in raw["skill_names"]
                or type(spec.get("version")) is not int or spec["version"] < 1
                or not spec.get("entry_points") or not set(spec["entry_points"]) <= units.keys()
                or not set(spec.get("prerequisites", [])) <= raw["skill_names"].keys()
                or any(len(spec.get(f"{track}_hints", [])) != 3 for track in ("junior", "adult"))):
            raise LearningError(f"Проверьте связи, версию и подсказки опыта {experiment_id}.")
        for ident in spec["entry_points"]:
            units[ident].setdefault("experiments", []).append(experiment_id)
    return raw, units


def _file_digest(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
