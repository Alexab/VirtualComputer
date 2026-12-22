"""Каталог курса, загрузка ресурсов, подсказки и квизы."""

from __future__ import annotations

import hashlib
from html.parser import HTMLParser
from importlib import resources
from pathlib import Path
import re

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib

import markdown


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
    {"id": "frame_builder", "title": "Строитель рамок", "about": "Вы собрали фигуру из клеток и циклов."},
    {"id": "first_function", "title": "Своя функция", "about": "Вы создали повторно используемый инструмент."},
    {"id": "pixel_artist", "title": "Пиксельный художник", "about": "Вы записали цвет в видеопамять."},
    {"id": "palette_explorer", "title": "Исследователь палитры", "about": "Вы изменили цветовую палитру."},
    {"id": "animator", "title": "Аниматор", "about": "Вы создали меняющееся изображение."},
    {"id": "page_flipper", "title": "Две страницы", "about": "Вы использовали двойную буферизацию."},
    {"id": "input_handler", "title": "Управление работает", "about": "Вы обработали клавиатуру или мышь."},
    {"id": "sound_maker", "title": "Звукорежиссёр", "about": "Вы создали звук или мелодию."},
    {"id": "data_saver", "title": "Сохранил данные", "about": "Вы записали и загрузили данные проекта."},
    {"id": "game_maker", "title": "Своя игра", "about": "Вы завершили и описали собственную игру."},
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
            capture = heading.group(1).strip().casefold() in {"задание", "задания"}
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


def _file_digest(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
