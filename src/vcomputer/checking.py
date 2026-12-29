"""Изолированный запуск и поведенческая проверка учебных заданий."""

import hashlib
import json
import os
import secrets
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import ExitStack, contextmanager, nullcontext

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib
from importlib import resources
from pathlib import Path

from . import foundation_checks, function_checks
from .learning import _MAX_OUTPUT, LearningError, _catalog, _file_digest
from .memmap import (
    FONT8,
    MODE_GFX,
    PAGES,
    PALETTE,
    SND_CH,
    TXT_FONT_H,
    VID_SHOW,
    VIDEO0,
)
from .proc_tree import ProcessJob, kill_process_tree, popen_tree_kwargs

_FRAME_LIMIT = 600
_MAX_SECONDS = 120
_SERVICE_NAMES = {".git", ".vcomputer", ".venv", "venv", "env", "__pycache__", "screenshots"}
_CHECK_SERVICE_NAMES = _SERVICE_NAMES | {".pytest_cache", ".ruff_cache", ".mypy_cache", "activity.jsonl"}


def _check_catalog():
    raw = tomllib.loads(resources.files("vcomputer").joinpath("courses", "checks.toml").read_text(encoding="utf-8"))
    versions = {unit[key]: unit["version"] for unit in _catalog()[1].values()
                for key in ("task", "transfer_task") if unit.get(key)}
    result = {}
    for item in raw.get("checks", []):
        ident = item.get("id", "")
        if not ident or ident in result:
            raise LearningError(f"В списке проверок повторяется идентификатор {ident!r}.")
        if ident not in versions:
            raise LearningError(f"Проверка {ident!r} не связана с версией задания в каталоге курса.")
        result[ident] = dict(item, version=versions[ident])
    return result


def _ignore_project(directory, names):
    return {name for name in names if name in _SERVICE_NAMES or name.endswith((".pyc", ".pyo"))}


def _excluded(name):
    folded = name.casefold()
    return folded in _CHECK_SERVICE_NAMES or folded.endswith((".pyc", ".pyo"))


def _is_source_directory(path):
    """Проверить узел до обхода или чтения. В Windows так же исключаются junction."""
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise LearningError("В проекте для проверки нельзя использовать ссылки на файлы или папки.")
    if stat.S_ISDIR(info.st_mode):
        return True
    if not stat.S_ISREG(info.st_mode):
        raise LearningError("Проект для проверки может содержать только обычные файлы и папки.")
    return False


def _program_paths(folder, script):
    # Не используем resolve() до проверки каждого компонента пути: ссылка может
    # вести наружу, в родительский каталог или на специальный файл.
    root = Path(os.path.abspath(Path(folder).expanduser()))
    path = Path(os.path.abspath(Path(script).expanduser()))
    try:
        entry = path.relative_to(root)
    except ValueError:
        raise LearningError("Файл проверки должен находиться внутри папки проекта.") from None
    try:
        if not _is_source_directory(root) or not entry.parts:
            raise LearningError("Укажите файл программы внутри папки проекта.")
        current = root
        for part in entry.parts:
            if _excluded(part):
                raise LearningError("Выберите программу вне служебных папок проекта.")
            current = current / part
            directory = _is_source_directory(current)
        if directory:
            raise LearningError(f"Файл программы не найден: {path}")
    except (FileNotFoundError, NotADirectoryError):
        raise LearningError(f"Файл программы не найден: {path}") from None
    return root, entry


def _ignore_check_files(directory, names):
    # copytree вызывает ignore до обхода каталога и открытия файлов, включая disk/.
    ignored = {name for name in names if _excluded(name)}
    for name in names:
        if name not in ignored:
            _is_source_directory(Path(directory) / name)
    return ignored


def source_digests(folder, task_id, version, script="main.py"):
    """Вернуть (checked_sha256, source_sha256) за одно чтение файлов, без входов диска."""
    root, relative_script = _program_paths(folder, Path(folder) / script)
    hashes = {}

    def visit(directory):
        for path in directory.iterdir():
            if _excluded(path.name) or (directory == root and path.name.casefold() == "disk"):
                continue
            if _is_source_directory(path):
                visit(path)
            elif (task_id == "lesson_17_project" and version >= 2 and directory == root
                  and path.name in {"project.json", "preview.png"}):
                # Добавление в портфолио меняет обложку и метаданные.
                # Сама записка project.md входит в проверенную версию.
                continue
            else:
                hashes[path.relative_to(root).as_posix()] = _file_digest(path)

    visit(root)
    # В Windows --script MAIN.py и файл main.py обозначают одну и ту же программу.
    entry = next((name for name in hashes if Path(name) == relative_script), relative_script.as_posix())
    if entry not in hashes:
        # Даже нестандартная точка входа --script сама является исходником.
        hashes[entry] = _file_digest(root / relative_script)
    # Для обычного main.py формат совпадает с learning.snapshots.SourceSnapshot.
    manifest = [task_id, version, hashes]
    if entry != "main.py":
        manifest.append(entry)
    key = json.dumps(manifest, sort_keys=True).encode("utf-8")
    return hashes[entry], hashlib.sha256(key).hexdigest()


def source_digest(folder, task_id, version, script="main.py"):
    """Отпечаток текущего проекта для сравнения с source_sha256 результата check_task."""
    return source_digests(folder, task_id, version, script)[1]


def _kill(proc):
    if proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           capture_output=True, timeout=5, check=False)
        else:
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        proc.kill()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


def _read_u16(mem, address):
    if address < 0 or address + 2 > len(mem):
        return None
    return mem[address] | (mem[address + 1] << 8)


def _active_page(memory):
    if len(memory) > VID_SHOW:
        return PAGES[memory[VID_SHOW] & 1]
    return VIDEO0


def _text_font_height(memory):
    if len(memory) > TXT_FONT_H and memory[TXT_FONT_H] in (8, 16):
        return int(memory[TXT_FONT_H])
    return 8


def _palette_errors(check, report, memory):
    index = int(check["index"])
    offset = PALETTE + index * 3
    actual = tuple(memory[offset:offset + 3])
    expected = tuple(check["rgb"])
    if actual != expected:
        yield "Палитра", f"цвет {index}", f"RGB {expected}", f"RGB {actual}"
    minimum = check.get("min_pixels", 0)
    if not minimum:
        return
    if report.get("mode") != MODE_GFX:
        yield "Рисунок", "видеорежим", "MODE_GFX", "другой режим"
        return
    start = _active_page(memory)
    count = memory.count(index, start, start + report["width"] * report["height"])
    if count < minimum:
        yield "Рисунок", f"индекс {index} на экране", f"не менее {minimum} пикселей", str(count)


def _evaluate(check, report, memory, project):
    kind = check.get("kind")
    stdout = report.get("stdout", "")
    if kind == "stdout_contains":
        expected = str(check.get("expected", ""))
        passed = expected in stdout
        detail = "" if passed else f"В выводе программы не найдено: {expected!r}\n\nВывод:\n{stdout[-4000:]}"
        return passed, detail

    if kind == "stdout_equals":
        detail = foundation_checks.exact_output(check["expected"], stdout)
        return not detail, detail

    if kind in ("receipt", "dialog", "steps", "inventory") or "items" in check:
        detail = foundation_checks.python_error(check, report)
        if detail and "input_case" in check:
            detail = f"Сценарий «{check['input_case']['label']}». {detail}"
        if detail or kind != "function_returns":
            return not detail, detail

    if kind == "function_returns":
        wrong = [f"{group} · {location}. Ожидалось {expected}, получено {actual}."
                 for group, location, expected, actual in function_checks.mismatches(check, report)]
        if "demo" in check and not wrong:
            if not report.get("demo_called"):
                return False, f"В основной программе вызовите {check['name']}({check['demo']})."
            if foundation_checks.exact_output(check["demo_output"], stdout):
                return False, f"Выведите только результат вызова — {check['demo_output']}."
        return not wrong, "\n".join(wrong)

    if kind == "text_cell":
        width, height = report.get("width", 0), report.get("height", 0)
        font_h = _text_font_height(memory)
        cols, rows = width // 8, height // font_h
        col, row = int(check["col"]), int(check["row"])
        if report.get("mode") != 0 or not cols or not 0 <= col < cols or not 0 <= row < rows:
            return False, "Компьютер должен быть в текстовом режиме, а клетка — на экране."
        address = _active_page(memory) + (row * cols + col) * 4
        expected_char = ord(check["char"])
        actual_char = _read_u16(memory, address)
        actual_fg = memory[address + 2] if address + 2 < len(memory) else None
        passed = actual_char == expected_char and actual_fg == int(check["fg"])
        detail = "" if passed else (
            f"В клетке ({col}, {row}) ожидался символ {check['char']!r} с цветом {check['fg']}, "
            f"получено {actual_char!r} и цвет {actual_fg!r}."
        )
        return passed, detail

    if kind in ("text_contains", "guess"):
        width, height = report.get("width", 0), report.get("height", 0)
        font_h = _text_font_height(memory)
        cols, rows = width // 8, height // font_h
        if report.get("mode") != 0 or not cols or not rows:
            return False, "Компьютер должен быть в текстовом режиме."
        page_base = _active_page(memory)
        chars = []
        for row in range(rows):
            for col in range(cols):
                code = _read_u16(memory, page_base + (row * cols + col) * 4)
                if code:
                    chars.append(chr(code))
                else:
                    chars.append(" ")
        screen = "\n".join("".join(chars[row * cols:(row + 1) * cols]) for row in range(rows))
        if kind == "guess":
            case = check["input_case"]
            detail = foundation_checks.guess_error(case, report, screen)
            return not detail, f"Сценарий «{case['label']}». {detail}" if detail else ""
        expected = str(check.get("expected", ""))
        passed = expected in screen
        if "input_case" in check:
            case = check["input_case"]
            if passed == case["show"]:
                return True, ""
            problem = "не появилось" if case["show"] else "появилось, хотя не должно"
            return False, f"Сценарий «{case['label']}». Сообщение «{expected}» {problem}."
        detail = "" if passed else f"На экране не найден текст {expected!r}.\n\nЭкран:\n{screen.rstrip()}"
        return passed, detail

    if kind == "text_frame":
        if report.get("frame_error"):
            return False, report["frame_error"]
        width, height = report.get("width", 0), report.get("height", 0)
        font_h = _text_font_height(memory)
        cols, rows = width // 8, height // font_h
        x, y = int(check["col"]), int(check["row"])
        w, h = int(check["width"]), int(check["height"])
        if report.get("mode") != 0 or w < 2 or h < 2 or x < 0 or y < 0 or x + w > cols or y + h > rows:
            return False, "Рамка должна целиком помещаться в текстовом режиме."
        page_base = _active_page(memory)
        wanted = {}
        for col in range(x + 1, x + w - 1):
            wanted[(col, y)] = "─"
            wanted[(col, y + h - 1)] = "─"
        for row in range(y + 1, y + h - 1):
            wanted[(x, row)] = "│"
            wanted[(x + w - 1, row)] = "│"
        wanted.update({(x, y): "┌", (x + w - 1, y): "┐",
                       (x, y + h - 1): "└", (x + w - 1, y + h - 1): "┘"})
        wrong = []
        for (col, row), char in wanted.items():
            address = page_base + (row * cols + col) * 4
            if _read_u16(memory, address) != ord(char):
                code = _read_u16(memory, address)
                got = chr(code) if code else "пусто"
                wrong.append(f"({col}, {row}) ожидался {char!r}, получено {got!r}")
        return not wrong, "" if not wrong else "Не найдены элементы рамки: " + ", ".join(wrong[:8])

    if kind == "pixel":
        width, height = report.get("width", 0), report.get("height", 0)
        x, y = int(check["x"]), int(check["y"])
        if report.get("mode") != MODE_GFX:
            return False, "Переключите компьютер в графический режим MODE_GFX."
        if not (0 <= x < width and 0 <= y < height):
            return False, "Проверяемая точка должна находиться внутри экрана."
        address = _active_page(memory) + y * width + x
        actual = memory[address] if address < len(memory) else None
        expected = int(check["color"])
        if "input_case" in check:
            case = check["input_case"]
            if (actual == expected) == case["show"]:
                return True, ""
            problem = (f"ожидался цвет {expected}, получен {actual}" if case["show"]
                       else f"пиксель цвета {expected} не должен появляться")
            return False, f"Сценарий «{case['label']}». В точке ({x}, {y}) {problem}."
        if actual != expected:
            return False, f"В пикселе ({x}, {y}) ожидался цвет {expected}, получен {actual}."
        if "keep_drawing" in check:
            if (width, height) != tuple(check["keep_drawing"]):
                return False, f"Установите размер {check['keep_drawing'][0]}×{check['keep_drawing'][1]}."
            for px, py, color, label in ((x + 1, y, 0, "Фон справа"), (x, y + 1, 0, "Фон снизу"),
                                         (width // 2, height // 2, 8, "Центр"),
                                         (0, 100, 10, "Начало линии"), (width // 2, 100, 10, "Середина линии"),
                                         (width - 1, 100, 10, "Конец линии")):
                actual = memory[_active_page(memory) + py * width + px]
                if actual != color:
                    return False, f"{label} ({px}, {py}). Ожидался цвет {color}, получен {actual}."
        return True, ""

    if kind == "pixel_set":
        width, height = report.get("width", 0), report.get("height", 0)
        if report.get("mode") != MODE_GFX:
            return False, "Переключите компьютер в графический режим MODE_GFX."
        page_base = _active_page(memory)
        wrong = []
        for item in check.get("pixels", []):
            x, y, expected = map(int, item)
            address = page_base + y * width + x
            actual = memory[address] if 0 <= x < width and 0 <= y < height and address < len(memory) else None
            if actual != expected:
                wrong.append(f"({x}, {y}): ожидался цвет {expected}, получен {actual}")
        for item in check.get("empty_pixels", []):
            x, y = map(int, item)
            address = page_base + y * width + x
            actual = memory[address] if 0 <= x < width and 0 <= y < height and address < len(memory) else None
            if actual != 0:
                wrong.append(f"({x}, {y}): фон спрайта должен быть прозрачным, получен {actual}")
        return not wrong, "" if not wrong else "Не совпали точки: " + "; ".join(wrong[:8])

    if kind == "palette_rgb":
        errors = [f"{location}: ожидалось {expected}, получено {actual}."
                  for _, location, expected, actual in _palette_errors(check, report, memory)]
        return not errors, "\n".join(errors)

    if kind == "font_bytes":
        offset = FONT8 + int(check["glyph"]) * 8 + int(check["row"])
        actual = memory[offset] if 0 <= offset < len(memory) else None
        expected = int(check["value"])
        passed = actual == expected
        return passed, "" if passed else f"В строке глифа ожидался байт {expected}, получено {actual}."

    if kind == "sound_register":
        base = SND_CH + 16 * int(check.get("channel", 0))
        actual = {"frequency": _read_u16(memory, base), "wave": memory[base + 3],
                  "duration": _read_u16(memory, base + 6), "control": memory[base + 5]}
        wrong = [f"{name}: {actual[name]} (нужно {value})"
                 for name, value in check.items() if name in actual and actual[name] != int(value)]
        return not wrong, "" if not wrong else "Проверь звуковые регистры: " + ", ".join(wrong)

    if kind == "pixel_frames":
        import base64
        wrong = []
        snapshots = report.get("frame_snapshots", {})
        for item in check.get("frames", []):
            snap = snapshots.get(str(item["frame"]))
            if not snap:
                wrong.append(f"нет снимка кадра {item['frame']}")
                continue
            try:
                shown = base64.b64decode(snap["pixels"], validate=True)
            except (ValueError, KeyError):
                wrong.append(f"снимок кадра {item['frame']} повреждён")
                continue
            x, y, expected = int(item["x"]), int(item["y"]), int(item["color"])
            width, height = int(snap["width"]), int(snap["height"])
            actual = shown[y * width + x] if snap["mode"] == MODE_GFX and 0 <= x < width and 0 <= y < height else None
            if "page" in item and snap.get("show_page") != int(item["page"]):
                wrong.append(f"кадр {item['frame']}: показана страница {snap.get('show_page')}, ожидалась {item['page']}")
            if actual != expected:
                wrong.append(f"кадр {item['frame']}, точка ({x}, {y}): {actual}, ожидался цвет {expected}")
            for px, py in item.get("empty_pixels", []):
                empty = shown[py * width + px] if snap["mode"] == MODE_GFX and 0 <= px < width and 0 <= py < height else None
                if empty != 0:
                    wrong.append(f"кадр {item['frame']}, точка ({px}, {py}): прежний след не очищен ({empty})")
        return not wrong, "" if not wrong else "Состояние не совпало: " + "; ".join(wrong)

    if kind == "project_review":
        from .learning.project_review import evaluate
        return evaluate(check, report, memory, project, _text_font_height(memory))

    if kind == "disk_text":
        name = str(check["name"])
        path = (project / "disk" / name).resolve()
        try:
            path.relative_to(project.resolve() / "disk")
            content = path.read_bytes() if path.is_file() and path.stat().st_size <= 256 else None
        except (OSError, ValueError):
            content = None
        expected = check["expected"].encode("utf-8")
        passed = content in (expected, expected + b"\n", expected + b"\r\n")
        return passed, "" if passed else f"В файле {name} нужна ровно строка «{check['expected']}»."

    raise LearningError(f"Для типа проверки {kind!r} пока нет реализации.")


def _diagnostics(check, report, memory, project, detail):
    """Структурированные сообщения для интерфейса; limit сохраняется отдельно."""
    kind = check.get("kind")
    rows = []

    def add(group, location, expected, actual):
        rows.append({"group": group, "location": str(location),
                     "expected": str(expected), "actual": str(actual)})

    if kind == "pixel_set" and report.get("mode") == MODE_GFX:
        width, height = int(report.get("width", 0)), int(report.get("height", 0))
        page_base = _active_page(memory)
        for x, y, expected in check.get("pixels", []):
            x, y, expected = int(x), int(y), int(expected)
            address = page_base + y * width + x
            actual = memory[address] if 0 <= x < width and 0 <= y < height and address < len(memory) else None
            if actual != expected:
                add("Цветные точки спрайта", f"({x}, {y})", f"цвет {expected}", f"цвет {actual}")
        for x, y in check.get("empty_pixels", []):
            x, y = int(x), int(y)
            address = page_base + y * width + x
            actual = memory[address] if 0 <= x < width and 0 <= y < height and address < len(memory) else None
            if actual != 0:
                add("Прозрачный фон", f"({x}, {y})", "прозрачность (цвет 0)", f"цвет {actual}")
    elif kind == "pixel" and report.get("mode") == MODE_GFX:
        width, height = int(report.get("width", 0)), int(report.get("height", 0))
        x, y, expected = int(check["x"]), int(check["y"]), int(check["color"])
        address = _active_page(memory) + y * width + x
        actual = memory[address] if 0 <= x < width and 0 <= y < height and address < len(memory) else None
        if "input_case" in check:
            if detail:
                case = check["input_case"]
                wanted = f"цвет {expected}" if case["show"] else f"без точки цвета {expected}"
                add("Мышь", f"{case['label']}, ({x}, {y})", wanted, f"цвет {actual}")
        elif actual != expected:
            add("Пиксель экрана", f"({x}, {y})", f"цвет {expected}", f"цвет {actual}")
    elif kind == "text_cell" and report.get("mode") == 0:
        width, height = int(report.get("width", 0)), int(report.get("height", 0))
        font_h = _text_font_height(memory)
        cols, row_count = width // 8, height // font_h
        col, row = int(check["col"]), int(check["row"])
        if 0 <= col < cols and 0 <= row < row_count:
            address = _active_page(memory) + (row * cols + col) * 4
            actual_char = _read_u16(memory, address)
            actual_fg = memory[address + 2] if address + 2 < len(memory) else None
            if actual_char != ord(check["char"]):
                got = chr(actual_char) if actual_char else "пусто"
                add("Текстовая клетка", f"({col}, {row})", f"символ {check['char']!r}", f"{got!r} (код {actual_char})")
            if actual_fg != int(check["fg"]):
                add("Цвет символа", f"({col}, {row})", f"цвет {check['fg']}", f"цвет {actual_fg}")
    elif kind == "text_frame" and report.get("mode") == 0 and not report.get("frame_error"):
        width, height = int(report.get("width", 0)), int(report.get("height", 0))
        font_h = _text_font_height(memory)
        cols, row_count = width // 8, height // font_h
        x, y, w, h = int(check["col"]), int(check["row"]), int(check["width"]), int(check["height"])
        if w >= 2 and h >= 2 and x >= 0 and y >= 0 and x + w <= cols and y + h <= row_count:
            page_base = _active_page(memory)
            wanted = {(col, y): "─" for col in range(x + 1, x + w - 1)}
            wanted.update({(col, y + h - 1): "─" for col in range(x + 1, x + w - 1)})
            wanted.update({(x, row): "│" for row in range(y + 1, y + h - 1)})
            wanted.update({(x + w - 1, row): "│" for row in range(y + 1, y + h - 1)})
            wanted.update({(x, y): "┌", (x + w - 1, y): "┐", (x, y + h - 1): "└", (x + w - 1, y + h - 1): "┘"})
            for (col, row), char in sorted(wanted.items(), key=lambda pair: (pair[0][1], pair[0][0])):
                code = _read_u16(memory, page_base + (row * cols + col) * 4)
                if code != ord(char):
                    got = chr(code) if code else "пусто"
                    add("Элементы рамки", f"({col}, {row})", f"символ {char!r}", f"{got!r}")
    elif kind == "palette_rgb":
        for error in _palette_errors(check, report, memory):
            add(*error)
    elif kind == "text_contains" and "input_case" in check and detail and report.get("mode") == 0:
        case = check["input_case"]
        message = f"сообщение «{check['expected']}»"
        missing = "нет сообщения"
        expected, actual = (message, missing) if case["show"] else (missing, message)
        add("Клавиатура", case["label"], expected, actual)
    elif kind == "font_bytes":
        offset = FONT8 + int(check["glyph"]) * 8 + int(check["row"])
        actual = memory[offset] if 0 <= offset < len(memory) else None
        expected = int(check["value"])
        if actual != expected:
            add("Глиф шрифта", f"код {check['glyph']}, строка {check['row']}", f"0x{expected:02X} ({expected})",
                f"0x{actual:02X} ({actual})" if actual is not None else "вне памяти")
    elif kind == "pixel_frames":
        import base64
        snapshots = report.get("frame_snapshots", {})
        for item in check.get("frames", []):
            snap = snapshots.get(str(item["frame"]))
            if not snap:
                add("Кадры анимации", f"кадр {item['frame']}", "снимок кадра", "снимок отсутствует")
                continue
            try:
                pixels = base64.b64decode(snap["pixels"], validate=True)
            except (ValueError, KeyError):
                add("Кадры анимации", f"кадр {item['frame']}", "корректный снимок", "снимок повреждён")
                continue
            width, height = int(snap["width"]), int(snap["height"])
            x, y, wanted = int(item["x"]), int(item["y"]), int(item["color"])
            actual = pixels[y * width + x] if snap.get("mode") == MODE_GFX and 0 <= x < width and 0 <= y < height else None
            if "page" in item and snap.get("show_page") != int(item["page"]):
                add("Страница экрана", f"кадр {item['frame']}", f"страница {item['page']}", f"страница {snap.get('show_page')}")
            if actual != wanted:
                add("Кадры анимации", f"кадр {item['frame']}, точка ({x}, {y})", f"цвет {wanted}", f"цвет {actual}")
            for px, py in item.get("empty_pixels", []):
                px, py = int(px), int(py)
                actual_empty = pixels[py * width + px] if snap.get("mode") == MODE_GFX and 0 <= px < width and 0 <= py < height else None
                if actual_empty != 0:
                    add("Очистка следов", f"кадр {item['frame']}, точка ({px}, {py})", "цвет 0", f"цвет {actual_empty}")
    elif kind == "sound_register":
        base = SND_CH + 16 * int(check.get("channel", 0))
        actual = {"frequency": _read_u16(memory, base), "wave": memory[base + 3],
                  "duration": _read_u16(memory, base + 6), "control": memory[base + 5]}
        names = {"frequency": "частота", "wave": "форма волны", "duration": "длительность", "control": "управление"}
        for name, wanted in check.items():
            if name in actual and actual[name] != int(wanted):
                add("Звуковой регистр", names[name], wanted, actual[name])
    elif kind == "function_returns" and not ("items" in check and foundation_checks.python_error(check, report)):
        for mismatch in function_checks.mismatches(check, report):
            add(*mismatch)
    if not rows and detail:
        rows.append({"group": "Результат проверки", "location": "", "expected": "", "actual": detail})
    return rows[:50], len(rows)


def _scenarios(check):
    if "foundation_cases" in check:
        for case in check["foundation_cases"]:
            yield dict(check, input_case=case, **case)
    elif "key_cases" in check:
        for case in check["key_cases"]:
            events = [case] if "code" in case else []
            yield dict(check, input_case=case, key_events=events)
    elif "mouse_cases" in check:
        for case in check["mouse_cases"]:
            x, y = case["x"], case["y"]
            events = [{"action": "move", "x": x, "y": y, "inside": case["inside"]}]
            if case["pressed"]:
                events.append({"action": "button", "button": 1, "pressed": True})
            yield dict(check, input_case=case, mouse_events=events, x=x, y=y)
    else:
        yield check


def check_task(task_id, script, project_root, timeout=15):
    checks = _check_catalog()
    check = checks.get(task_id)
    if check is None:
        raise LearningError(f"Проверка {task_id!r} не найдена в каталоге курса.")
    return _check_project(check, script, project_root, timeout)


def check_frame_scenario(script, project_root, frames, *, address=VIDEO0 + 3, preserve=None, timeout=15):
    """Проверить байт в одном запуске с заданной последовательностью состояний клавиатуры.

    frames — список словарей {"keys": [код, ...], "expected": байт}. Индекс с нуля —
    номер кадра, keys — все удерживаемые клавиши. Кадр завершается вызовом vsync().
    Для последнего шага можно запросить endpoint="end" вместо vsync(). Если шаг
    всего один, по умолчанию достаточно и завершения программы без vsync().
    preserve — необязательное отображение {адрес: байт} для соседних байтов,
    которые должны иметь заданное значение в каждой из этих точек наблюдения.
    """
    from .frame_scenario import prepare

    check = prepare(frames, address, _FRAME_LIMIT, preserve=preserve)
    return _check_project(check, script, project_root, timeout)


def _check_project(check, script, project_root, timeout):
    if not isinstance(timeout, (int, float)) or not 0.1 <= timeout <= _MAX_SECONDS:
        raise LearningError(f"Ограничение времени должно быть от 0,1 до {_MAX_SECONDS} секунд.")
    project_root, relative_script = _program_paths(project_root, script)

    deadline = time.monotonic() + timeout
    # Снимок проекта един для всех сценариев, даже если ученик успел сохранить новую версию.
    with tempfile.TemporaryDirectory(prefix="vcomputer-source-") as source_name:
        source = Path(source_name) / "project"
        snapshot = {}
        try:
            shutil.copytree(project_root, source, ignore=_ignore_check_files)
            if check["kind"] == "disk_text":
                # Сохранённый раньше ответ не должен засчитать пустую программу.
                (source / "disk" / Path(check["name"]).name).unlink(missing_ok=True)
            if "id" in check:
                digest, fingerprint = source_digests(source, check["id"], check["version"], relative_script)
                snapshot = {
                    "run_id": secrets.token_hex(12), "source_sha256": fingerprint,
                    "source_script": relative_script.as_posix(),
                    "task_id": check["id"], "version": check["version"],
                }
            else:
                digest = _file_digest(source / relative_script)
        except OSError as e:
            raise LearningError(f"Не удалось подготовить копию проекта: {e}") from None
        result = _run_scenarios(check, relative_script, source, deadline, digest)
        result["checked_sha256"] = digest
        result.update(snapshot)
        return result


def _time_limit(check):
    message = "Время проверки истекло. Проверьте условие выхода из цикла или повторите при меньшей нагрузке."
    if "input_case" in check:
        message = f"Сценарий «{check['input_case']['label']}». " + message
    return {"passed": False, "code": 3, "message": message}


@contextmanager
def _prepare_pair(pair, relative_script, source, deadline, digest, *, capture_final=False):
    # Запуск Python с импортом библиотек может занимать большую часть 15 секунд.
    # Готовим максимум два интерпретатора. Разрешение на выполнение кода ученика
    # получает только текущий сценарий. При выходе освобождаем оба процесса.
    with ExitStack() as stack:
        prepared = []
        for case in pair:
            if time.monotonic() >= deadline:
                yield None
                return
            worker = None
            if len(pair) == 2:
                worker = stack.enter_context(_start_case(
                    case, relative_script, source, digest, gated=True, capture_final=capture_final))
            prepared.append(worker)
        yield prepared


def _run_scenarios(check, relative_script, source, deadline, digest):
    if check["kind"] == "record_runs":
        from .course_devices import record_runs
        return record_runs(check, relative_script, source, deadline, digest)
    cases = list(_scenarios(check))
    # Каждый сценарий оценивается по собственным входным данным.
    for start in range(0, len(cases), 2):
        pair = cases[start:start + 2]
        with _prepare_pair(pair, relative_script, source, deadline, digest) as prepared:
            if prepared is None:
                return _time_limit(pair[0])
            for case, worker in zip(pair, prepared):
                result = _check_once(case, relative_script, source, deadline, digest, prepared=worker)
                if not result["passed"]:
                    if "input_case" in case and result["code"] == 2:
                        result["message"] = f"Сценарий «{case['input_case']['label']}». " + result["message"]
                    return result

    return result


@contextmanager
def _start_case(check, relative_script, source, digest, *, capture_final=False, gated=False):
    with tempfile.TemporaryDirectory(prefix="vcomputer-check-") as temp_name:
        temp = Path(temp_name)
        # Отдельный процесс, диск и память для каждого набора событий.
        project = source
        if "input_case" in check:
            project = temp / "project"
            try:
                shutil.copytree(source, project, ignore=_ignore_check_files)
                if check.get("observe_case") and "disk_file" in check:
                    seed_path = project / "disk" / check["disk_file"]
                    seed_path.parent.mkdir(exist_ok=True)
                    if check.get("disk_seed") is None:
                        seed_path.unlink(missing_ok=True)
                    else:
                        seed_path.write_bytes(bytes(check["disk_seed"]))
                if _file_digest(project / relative_script) != digest:
                    raise LearningError("Во время подготовки проверки изменился файл программы. Повторите проверку.")
            except OSError as e:
                raise LearningError(f"Не удалось подготовить копию сценария: {e}") from None
        report_path, memory_path = temp / "report.json", temp / "memory.bin"
        command = [sys.executable, "-m", "vcomputer._check_runner", relative_script.as_posix(),
                   str(report_path), str(memory_path), str(check.get("max_frames", _FRAME_LIMIT))]
        env = dict(os.environ)
        timeline = check.get("kind") == "frame_byte"
        if timeline:
            path = temp / "timeline.json"
            # В дочерний процесс передаём только события и адреса наблюдения.
            path.write_text(json.dumps({"addresses": check["addresses"], "keys": check["keys"]}), encoding="utf-8")
            command.append(str(path))
        if gated:
            # Флаг завершает список аргументов даже при наличии пути к сценарию кадров.
            command.append("--await-start")
        if capture_final or timeline:
            # Переменные от запуска помощника не должны менять условия опыта.
            env = {key: value for key, value in env.items() if not key.startswith("VCOMPUTER_")}
        env.update({
            "SDL_VIDEODRIVER": "dummy",
            "SDL_AUDIODRIVER": "dummy",
            "PYGAME_HIDE_SUPPORT_PROMPT": "1",
            "PYTHONIOENCODING": "utf-8",
            "VCOMPUTER_THREADED": "0",
            "VCOMPUTER_SCALE": "1",
            "VCOMPUTER_CHECK_MODE": "1",
            "VCOMPUTER_CHECK_RANDOM_SEED": str(check.get("random_seed", 0)),
            "VCOMPUTER_MAX_FRAMES": str(check.get("max_frames", _FRAME_LIMIT)),
            "VCOMPUTER_CHECK_INPUT": json.dumps(check.get("input", ""), ensure_ascii=False),
            "VCOMPUTER_CHECK_FUNCTIONS": json.dumps(
                list(function_checks.requests(check))
                if check.get("kind") == "function_returns" else [], ensure_ascii=False),
            "VCOMPUTER_CHECK_GLOBALS": json.dumps(check.get("globals", []), ensure_ascii=False),
            "VCOMPUTER_CHECK_FOUNDATION": json.dumps(foundation_checks.options(check)),
            "VCOMPUTER_CHECK_COUNT_LINES": "1" if (check.get("observe_case") and "input" in check)
            or check.get("kind") == "guess" else "0",
            "VCOMPUTER_CHECK_CAPTURE_FRAMES": json.dumps(check.get("capture_frames", [])),
            "VCOMPUTER_CHECK_PAGES": "1" if check.get("capture_pages") else "0",
            "VCOMPUTER_CHECK_KEY_EVENTS": json.dumps(check.get("key_events", [])),
            "VCOMPUTER_CHECK_MOUSE_EVENTS": json.dumps(check.get("mouse_events", [])),
            "VCOMPUTER_CHECK_DEVICE": json.dumps(check) if "device" in check else "",
        })
        env.pop("VCOMPUTER_CONFIG", None)
        env.pop("VCOMPUTER_INSPECTOR_PATH", None)
        env.pop("VCOMPUTER_EXIT", None)
        kwargs = popen_tree_kwargs()
        if os.name == "nt":
            kwargs["creationflags"] = (
                kwargs.get("creationflags", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            )
        proc = subprocess.Popen(command, cwd=str(temp if gated else project), env=env, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0, **kwargs)
        job = ProcessJob()
        try:
            job.assign(proc)
            yield proc, job, project, report_path, memory_path
        finally:
            # При отказе первого сценария второй не должен запустить программу
            # или остаться ждать команду после возврата из check_task.
            if proc.poll() is None:
                kill_process_tree(proc, job=job)
            job.close()
            for pipe in (proc.stdin, proc.stdout, proc.stderr):
                if pipe is not None and not pipe.closed:
                    pipe.close()


def _check_once(check, relative_script, source, deadline, digest, *, capture_final=False, prepared=None):
    if time.monotonic() >= deadline:
        return _time_limit(check)
    worker = (nullcontext(prepared) if prepared is not None else
              _start_case(check, relative_script, source, digest, capture_final=capture_final))
    with worker as (proc, job, project, report_path, memory_path):
        timeline = check.get("kind") == "frame_byte"
        output = bytearray()
        errors = bytearray()
        output_truncated = False
        output_lock = threading.Lock()

        def drain_output(pipe, target):
            nonlocal output_truncated
            while True:
                chunk = pipe.read(8192)
                if not chunk:
                    return
                with output_lock:
                    target.extend(chunk)
                    # Один общий лимит. Диагностика stderr не вытесняет ответы из stdout.
                    excess = len(output) + len(errors) - _MAX_OUTPUT
                    if excess > 0:
                        del errors[:excess]
                    if len(output) > _MAX_OUTPUT:
                        del output[:-_MAX_OUTPUT]
                        output_truncated = True

        readers = [threading.Thread(target=drain_output, args=(pipe, target), daemon=True)
                   for pipe, target in ((proc.stdout, output), (proc.stderr, errors))]
        for reader in readers:
            reader.start()
        try:
            stdin_data = str(check.get("stdin", "")).encode("utf-8")
            if prepared is not None:
                stdin_data = b"\x01" + stdin_data
            if stdin_data:
                proc.stdin.write(stdin_data)
            proc.stdin.close()
        except (BrokenPipeError, OSError):
            pass
        try:
            proc.wait(timeout=max(0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            kill_process_tree(proc, job=job)
            return _time_limit(check)
        finally:
            job.close()
            # На POSIX отдельная сессия проверки может пережить главный процесс.
            # Иначе её потомки удерживают каналы вывода и временный диск.
            if os.name != "nt" and proc.returncode is not None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            for reader in readers:
                reader.join(timeout=1)
        with output_lock:
            stdout = bytes(output).decode("utf-8", errors="replace")
            stderr = bytes(errors).decode("utf-8", errors="replace")
            log_truncated = output_truncated
        if not report_path.is_file():
            detail = (stderr or stdout)[-4000:]
            return {"passed": False, "code": 2, "message": "Среда проверки не создала отчёт.", "details": detail}
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
            memory = memory_path.read_bytes() if memory_path.exists() else b""
        except (OSError, json.JSONDecodeError) as e:
            return {"passed": False, "code": 2, "message": f"Не удалось прочитать отчёт проверки: {e}"}
        report["stdout"] = stdout
        if report.get("error"):
            return {"passed": False, "code": 2, "message": "Программа завершилась с ошибкой.",
                    "details": report["error"]}
        if report.get("max_frames_reached") and not check.get("accept_frame_limit", False):
            return {"passed": False, "code": 1, "message": "Программа не завершилась в пределах отведённых кадров.",
                    "details": f"Предел: {report.get('max_frames')} кадров."}
        if check.get("observe_case"):
            if "disk_file" in check:
                target = project / "disk" / check["disk_file"]
                report["disk_bytes"] = None
                if target.is_file() and target.resolve().is_relative_to(project.resolve()):
                    with target.open("rb") as file:
                        report["disk_bytes"] = list(file.read(65537))
            if log_truncated:
                return {"code": 1, "message": "Вывод длиннее 1 МиБ. Проверьте число повторений."}
            report.update(code=0, memory=memory, stdout=stdout.replace("\r\n", "\n"))
            return report
        if capture_final:
            # Только внутренний вызов. В интерфейс передаётся выбранная область,
            # а не весь образ памяти программы.
            return {"code": 0, "frames": report["frames"], "memory": memory}
        if timeline:
            from .frame_scenario import compare
            return compare(check, report, memory)

        if "device" in check:
            rows = report.get("device_rows")
            if rows is None:
                return {"passed": False, "code": 2, "message": "Нет отчёта о работе устройства."}
            if check["kind"] == "function_returns":
                function = _grade(check, report, memory, project, proc.returncode, log_truncated)
                if not function["passed"]:
                    return function
            from .course_devices import result_with_rows
            return result_with_rows(check, rows, report["frames"], proc.returncode)
        return _grade(check, report, memory, project, proc.returncode, log_truncated)


def _grade(check, report, memory, project, returncode, log_truncated=False):
    if log_truncated and (check["kind"] in ("stdout_equals", "receipt", "steps", "dialog", "inventory")
                          or "items" in check or "demo" in check):
        passed, detail = False, "Вывод превысил 1 МиБ. Сократите его и запустите проверку снова."
    else:
        passed, detail = _evaluate(check, report, memory, project)
    diagnostics, total_mismatches = _diagnostics(check, report, memory, project, detail)
    return {
        "passed": passed,
        "code": 0 if passed else 1,
        "message": check.get("success", "Задание выполнено.") if passed else "Пока не получилось выполнить все условия.",
        "details": detail,
        "diagnostics": diagnostics,
        "total_mismatches": total_mismatches,
        **({"project_status": report["project_status"]} if "project_status" in report else {}),
        "returncode": returncode,
        "frames": report.get("frames", 0),
    }
