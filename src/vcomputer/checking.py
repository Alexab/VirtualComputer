"""Изолированный запуск и поведенческая проверка учебных заданий."""

import ast
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib
from importlib import resources
from pathlib import Path

from .memmap import FONT8, MODE_GFX, PALETTE, PAGES, SND_CH, TXT_FONT_H, VIDEO0, VID_SHOW
from .learning import LearningError
from .proc_tree import ProcessJob, kill_process_tree, popen_tree_kwargs


_FRAME_LIMIT = 600
_MAX_SECONDS = 120


def _check_catalog():
    raw = tomllib.loads(resources.files("vcomputer").joinpath("courses", "checks.toml").read_text(encoding="utf-8"))
    result = {}
    for item in raw.get("checks", []):
        ident = item.get("id", "")
        if not ident or ident in result:
            raise LearningError(f"В списке проверок повторяется идентификатор {ident!r}.")
        result[ident] = item
    return result


def _ignore_project(directory, names):
    ignored = {".git", ".vcomputer", ".venv", "venv", "env", "__pycache__", "screenshots"}
    return {name for name in names if name in ignored or name.endswith((".pyc", ".pyo"))}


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


def _evaluate(check, report, memory, project):
    kind = check.get("kind")
    stdout = report.get("stdout", "")
    if kind == "stdout_contains":
        expected = str(check.get("expected", ""))
        passed = expected in stdout
        detail = "" if passed else f"В выводе программы не найдено: {expected!r}\n\nВывод:\n{stdout[-4000:]}"
        return passed, detail

    if kind == "stdout_equals":
        expected = str(check.get("expected", "")).replace("\r\n", "\n").strip()
        actual = stdout.replace("\r\n", "\n").strip()
        passed = actual == expected
        detail = "" if passed else f"Ожидался точный вывод {expected!r}, получено {actual[-4000:]!r}."
        return passed, detail

    if kind == "function_returns":
        observations = report.get("function_results", {}).get(check["name"])
        calls = check.get("calls", [])
        if not isinstance(observations, list) or len(observations) != len(calls):
            return False, f"Не найдена функция {check['name']} или её не удалось проверить."
        wrong = []
        for index, (actual, wanted) in enumerate(zip(observations, calls), 1):
            if actual.get("value") != wanted.get("expected") or actual.get("error"):
                wrong.append(f"вызов {index}: ожидалось {wanted.get('expected')!r}, получено {actual.get('value')!r}")
        return not wrong, "" if not wrong else "Результат функции не совпал: " + "; ".join(wrong)

    if kind == "global_list_contains":
        value = report.get("observed_globals", {}).get(check["variable"])
        expected = check.get("contains")
        passed = isinstance(value, list) and expected in value
        return passed, "" if passed else f"В списке {check['variable']} не найден элемент {expected!r}."

    if kind == "stdout_distinct_branches":
        outputs = report.get("branch_outputs", [])
        cases = check.get("cases", [])
        if not isinstance(outputs, list) or len(outputs) != len(cases):
            return False, "Не удалось проверить программу на всех тестовых ответах."
        cleaned = [str(item).replace("\r\n", "\n").strip() for item in outputs]
        if any(not item for item in cleaned):
            return False, "Для каждого из трёх ответов программа должна вывести непустую строку."
        if len(set(cleaned)) != len(cleaned):
            return False, (
                "Ответ на «может быть» совпал с одним из остальных вариантов. "
                f"Полученные выводы: {cleaned!r}"
            )
        return True, ""

    if kind == "global_product":
        values = report.get("observed_globals", {})
        left, right, result = (values.get(check[key]) for key in ("left", "right", "result"))
        passed = all(isinstance(value, (int, float)) and not isinstance(value, bool)
                     for value in (left, right, result))
        passed = passed and result == left * right and result == check.get("expected")
        detail = "" if passed else (
            f"Проверь, что {check['result']} вычисляется как {check['left']} × {check['right']} "
            f"и даёт {check.get('expected')}. Получено: {left!r}, {right!r}, {result!r}."
        )
        return passed, detail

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

    if kind == "text_contains":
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
        expected = str(check.get("expected", ""))
        passed = expected in screen
        detail = "" if passed else f"На экране не найден текст {expected!r}.\n\nЭкран:\n{screen.rstrip()}"
        return passed, detail

    if kind == "text_frame":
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
                wrong.append(f"({col}, {row}) → {char}")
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
        passed = actual == expected
        return passed, "" if passed else f"В пикселе ({x}, {y}) ожидался цвет {expected}, получен {actual}."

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
        offset = PALETTE + int(check["index"]) * 3
        actual = tuple(memory[offset:offset + 3])
        expected = tuple(int(value) for value in check["rgb"])
        passed = actual == expected
        return passed, "" if passed else f"Для цвета {check['index']} ожидался RGB {expected}, получено {actual}."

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
        notes = project / "project.md"
        try:
            content = notes.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return False, "Создай project.md: в нём опиши правила, работу с памятью и своё изменение."
        missing = [heading for heading in check.get("headings", []) if heading not in content]
        if missing:
            return False, "В project.md добавь разделы: " + ", ".join(missing)
        sections = {}
        current = None
        for line in content.splitlines():
            heading = line.strip().lstrip("#").strip()
            if line.lstrip().startswith("#") and heading in check.get("headings", []):
                current = heading
                sections.setdefault(current, [])
            elif current is not None:
                sections[current].append(line.strip())
        minimum_section_characters = int(check.get("minimum_section_characters", 12))
        empty_sections = [heading for heading in check.get("headings", [])
                          if len(" ".join(sections.get(heading, [])).strip()) < minimum_section_characters]
        if empty_sections:
            return False, "Добавь по одному-двум предложениям в разделы: " + ", ".join(empty_sections)

        script = project / "main.py"
        if script.stat().st_size < int(check.get("minimum_script_bytes", 40)):
            return False, "В main.py пока слишком мало кода для проекта."
        try:
            tree = ast.parse(script.read_text(encoding="utf-8"), filename="main.py")
        except (OSError, UnicodeDecodeError, SyntaxError) as error:
            return False, f"Не удалось прочитать Python-код проекта: {error}"
        aliases = set()
        imported_names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                aliases.update(alias.asname or alias.name.split(".")[0]
                               for alias in node.names if alias.name == "vcomputer")
            elif isinstance(node, ast.ImportFrom) and node.module == "vcomputer":
                imported_names.update(alias.asname or alias.name for alias in node.names)
        uses_computer_api = any(
            isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
            and node.id in aliases | imported_names
            for node in ast.walk(tree)
        )
        if not uses_computer_api:
            return False, "Используй API компьютера из vcomputer в своей программе."

        width, height = int(report.get("width", 0)), int(report.get("height", 0))
        page_start = PAGES[memory[VID_SHOW] & 1] if len(memory) > VID_SHOW else None
        visible = False
        if page_start is not None and report.get("mode") == MODE_GFX and width > 0 and height > 0:
            end = page_start + width * height
            visible = end <= len(memory) and any(memory[page_start:end])
        elif page_start is not None and report.get("mode") == 0 and width >= 8 and height >= 8:
            columns, rows = width // 8, height // 8
            for index in range(columns * rows):
                offset = page_start + index * 4
                if offset + 1 >= len(memory):
                    break
                codepoint = memory[offset] | (memory[offset + 1] << 8)
                if codepoint and not chr(codepoint).isspace():
                    visible = True
                    break
        if not visible:
            return False, "Проверка не нашла видимый текст или цветной пиксель на экране. Покажи состояние игры."
        return True, "Программа запустилась, показала экран, а заметки описывают правила, память и твоё изменение. Попроси партнёра проверить игру."

    if kind == "disk_text":
        name = str(check["name"])
        path = (project / "disk" / name).resolve()
        try:
            path.relative_to((project / "disk").resolve())
            content = path.read_text(encoding="utf-8")
        except (OSError, ValueError, UnicodeDecodeError):
            content = None
        expected = str(check.get("expected", ""))
        passed = content is not None and expected in content
        return passed, "" if passed else f"На виртуальном диске не найден файл {name!r} с нужным текстом."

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
        if actual != expected:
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
    elif kind == "text_frame" and report.get("mode") == 0:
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
        offset = PALETTE + int(check["index"]) * 3
        actual = tuple(memory[offset:offset + 3])
        expected = tuple(int(v) for v in check["rgb"])
        if actual != expected:
            add("Палитра", f"цвет {check['index']}", f"RGB {expected}", f"RGB {actual}")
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
    elif kind == "function_returns":
        observed = report.get("function_results", {}).get(check.get("name"), [])
        for index, (actual, wanted) in enumerate(zip(observed, check.get("calls", [])), 1):
            if actual.get("value") != wanted.get("expected") or actual.get("error"):
                add("Результат функции", f"вызов {index}", wanted.get("expected"), actual.get("value"))
    if not rows and detail:
        rows.append({"group": "Результат проверки", "location": "", "expected": "", "actual": detail})
    return rows[:50], len(rows)


def check_task(task_id, script, project_root, timeout=15):
    checks = _check_catalog()
    check = checks.get(task_id)
    if check is None:
        raise LearningError(f"Проверка {task_id!r} не найдена в каталоге курса.")
    if not isinstance(timeout, (int, float)) or not 0.1 <= timeout <= _MAX_SECONDS:
        raise LearningError(f"Ограничение времени должно быть от 0,1 до {_MAX_SECONDS} секунд.")
    project_root = Path(project_root).expanduser().resolve()
    script = Path(script).expanduser().resolve()
    if not script.is_file():
        raise LearningError(f"Файл программы не найден: {script}")
    try:
        relative_script = script.relative_to(project_root)
    except ValueError:
        raise LearningError("Файл проверки должен находиться внутри папки проекта.") from None

    with tempfile.TemporaryDirectory(prefix="vcomputer-check-") as temp_name:
        temp = Path(temp_name)
        project = temp / "project"
        try:
            shutil.copytree(project_root, project, ignore=_ignore_project)
        except OSError as e:
            raise LearningError(f"Не удалось подготовить копию проекта: {e}") from None
        report_path, memory_path = temp / "report.json", temp / "memory.bin"
        command = [sys.executable, "-m", "vcomputer._check_runner", relative_script.as_posix(),
                   str(report_path), str(memory_path), str(check.get("max_frames", _FRAME_LIMIT))]
        env = dict(os.environ)
        env.update({
            "SDL_VIDEODRIVER": "dummy",
            "SDL_AUDIODRIVER": "dummy",
            "PYGAME_HIDE_SUPPORT_PROMPT": "1",
            "PYTHONIOENCODING": "utf-8",
            "VCOMPUTER_THREADED": "0",
            "VCOMPUTER_CHECK_MODE": "1",
            "VCOMPUTER_CHECK_RANDOM_SEED": str(check.get("random_seed", 0)),
            "VCOMPUTER_MAX_FRAMES": str(check.get("max_frames", _FRAME_LIMIT)),
            "VCOMPUTER_CHECK_INPUT": json.dumps(check.get("input", ""), ensure_ascii=False),
            "VCOMPUTER_CHECK_FUNCTIONS": json.dumps(
                [{"name": check["name"], "calls": check.get("calls", [])}]
                if check.get("kind") == "function_returns" else [], ensure_ascii=False),
            "VCOMPUTER_CHECK_GLOBALS": json.dumps(
                [check["variable"]] if check.get("kind") == "global_list_contains" else
                [check[key] for key in ("left", "right", "result")]
                if check.get("kind") == "global_product" else [], ensure_ascii=False),
            "VCOMPUTER_CHECK_CAPTURE_FRAMES": json.dumps(check.get("capture_frames", [])),
            "VCOMPUTER_CHECK_KEY_EVENTS": json.dumps(check.get("key_events", [])),
            "VCOMPUTER_CHECK_MOUSE_EVENTS": json.dumps(check.get("mouse_events", [])),
            "VCOMPUTER_CHECK_STDIN_CASES": json.dumps(
                check.get("cases", []) if check.get("kind") == "stdout_distinct_branches" else [],
                ensure_ascii=False,
            ),
        })
        env.pop("VCOMPUTER_INSPECTOR_PATH", None)
        env.pop("VCOMPUTER_EXIT", None)
        kwargs = popen_tree_kwargs()
        if os.name == "nt":
            kwargs["creationflags"] = (
                kwargs.get("creationflags", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            )
        proc = subprocess.Popen(command, cwd=str(project), env=env, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **kwargs)
        job = ProcessJob()
        job.assign(proc)
        output = bytearray()
        output_truncated = False
        output_lock = threading.Lock()

        def drain_output():
            nonlocal output_truncated
            while True:
                chunk = proc.stdout.read(8192)
                if not chunk:
                    return
                with output_lock:
                    output.extend(chunk)
                    if len(output) > 1024 * 1024:
                        del output[:-1024 * 1024]
                        output_truncated = True

        reader = threading.Thread(target=drain_output, daemon=True)
        reader.start()
        try:
            stdin_data = str(check.get("stdin", "")).encode("utf-8")
            if stdin_data:
                proc.stdin.write(stdin_data)
            proc.stdin.close()
        except (BrokenPipeError, OSError):
            pass
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            kill_process_tree(proc, job=job)
            return {"passed": False, "code": 3, "message": "Проверка превысила ограничение времени. Остановите бесконечный цикл и попробуйте снова."}
        finally:
            job.close()
        reader.join(timeout=1)
        with output_lock:
            stdout = bytes(output).decode("utf-8", errors="replace")
            log_truncated = output_truncated
        if log_truncated:
            stdout = "… начало вывода сокращено после 1 МиБ …\n" + stdout
        if not report_path.is_file():
            detail = stdout[-4000:]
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
        passed, detail = _evaluate(check, report, memory, project)
        diagnostics, total_mismatches = _diagnostics(check, report, memory, project, detail)
        return {
            "passed": passed,
            "code": 0 if passed else 1,
            "message": check.get("success", "Задание выполнено.") if passed else "Пока не получилось выполнить все условия.",
            "details": detail,
            "diagnostics": diagnostics,
            "total_mismatches": total_mismatches,
            "task_id": task_id,
            "returncode": proc.returncode,
            "frames": report.get("frames", 0),
        }
