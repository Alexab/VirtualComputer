"""Опыт с двумя буквами. Сравниваем конец двух запусков без трассировки Python."""

from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import time

from .checking import _MAX_SECONDS, _check_once, _ignore_project
from .glyphs import glyph
from .learning import LearningError, _file_digest
from .memmap import (
    CELL_SIZE, CHAR_W, MEM_SIZE, MODE_TEXT, PALETTE, TXT_COLS, TXT_FONT_H, TXT_ROWS,
    VID_HEIGHT, VID_MODE, VID_SHOW, VID_WIDTH, VIDEO0,
)
from .memory import rd16
from .palette import BLUE, COLOR_NAMES, GREEN, RED


def describe(stage, *, variant=0):
    """Условия опыта без ответа на вопрос и без адреса искомого байта."""
    if stage not in ("predict", "practice", "transfer"):
        raise LearningError("Неизвестный шаг опыта с двумя буквами.")
    if type(variant) is not int or variant < 0:
        raise LearningError("Неверный номер варианта опыта.")
    width, row, col = 320, 0, 0
    if stage == "transfer":
        # 286 расположений в сетке 32×15 даже при высоком шрифте.
        # Прежняя пара (3, 2), (4, 2) с известным ответом исключена.
        width, row, col = 256, 2 + variant % 11, 5 + variant % 26
    cols = width // CHAR_W
    color = {"predict": RED, "practice": BLUE, "transfer": GREEN}[stage]
    return {
        "stage": stage, "width": width, "height": 240, "cols": cols,
        "row": row, "col": col, "address": VIDEO0 + (row * cols + col) * CELL_SIZE,
        "target_color": color, "target_name": COLOR_NAMES[color],
    }


def _initial_program(info):
    return (
        "import vcomputer as vc\n\n"
        f"vc.set_mode(vc.MODE_TEXT, {info['width']}, {info['height']})\n"
        "vc.text_cursor(False)\n"
        f"vc.write_at({info['col']}, {info['row']}, \"АБ\", vc.WHITE, vc.BLACK)\n\n"
    )


def starter(stage, *, variant=0):
    info = describe(stage, variant=variant)
    if stage == "predict":
        last_line = "vc.poke(vc.VIDEO0 + 6, vc.RED)"
    else:
        letter = "А" if stage == "practice" else "Б"
        last_line = f"# Измените только фон буквы «{letter}». Добавьте одну строку ниже."
    return _initial_program(info) + last_line + "\n"


def _observe(project, deadline):
    """Используем тот же процесс, виртуальные часы и конечный снимок, что при check."""
    digest = _file_digest(project / "main.py")
    if time.monotonic() >= deadline:
        return {"code": 3, "message": "Время опыта истекло. Повторите запуск."}
    result = _check_once({"max_frames": 120}, Path("main.py"), project, deadline, digest,
                         capture_final=True)
    result["checked_sha256"] = digest
    return result


def _incompatible(info, memory, reference):
    if len(memory) != MEM_SIZE:
        return "Не удалось получить полный снимок памяти."
    if memory[VID_MODE] != MODE_TEXT:
        return "Нужен текстовый режим vc.MODE_TEXT. Верните его и повторите опыт."
    if memory[VID_SHOW] != 0:
        return "Выбрана другая видеостраница. Верните показ страницы VIDEO0 и повторите опыт."
    font = memory[TXT_FONT_H]
    if (rd16(memory, VID_WIDTH) != info["width"] or rd16(memory, VID_HEIGHT) != info["height"]
            or rd16(memory, TXT_COLS) != info["cols"] or font not in (8, 16)
            or rd16(memory, TXT_ROWS) != info["height"] // font
            or font != reference[TXT_FONT_H]):
        return (f"Изменилась сетка текста. Верните размер {info['width']}×{info['height']} "
                f"({info['cols']} столбцов) и исходный шрифт, затем повторите опыт.")
    if memory[PALETTE:PALETTE + 768] != reference[PALETTE:PALETTE + 768]:
        return "Палитра изменилась. Верните исходную палитру и меняйте байты текстовых клеток."
    for letter in "АБ":
        if glyph(letter, font, memory) != glyph(letter, font, reference):
            return (f"Изменился рисунок буквы «{letter}» в шрифте. "
                    "Верните исходный шрифт и меняйте байты текстовых клеток.")
    return ""


def _compare(info, result):
    before, after = result["before"], result["after"]
    expected = before.copy()
    target = {"predict": 6, "practice": 3, "transfer": 7}[info["stage"]]
    expected[target] = info["target_color"]
    result["comparable"] = True
    result["differences"] = [i for i, value in enumerate(after) if value != before[i]]
    wrong = [i for i, value in enumerate(after) if value != expected[i]]
    result["mismatches"] = wrong
    result["passed"] = not wrong
    result["code"] = 1 if wrong else 0
    if not wrong:
        result["message"] = "Изменился один байт. Коды обеих букв остались прежними."
        return
    if info["stage"] == "transfer":
        # Не выделяем пропущенную запись. Её адрес ученик ещё ищет.
        result["mismatches"] = [i for i in wrong if i in result["differences"]]
        result["message"] = ("В паре есть изменения. Сравните их с условием задачи."
                             if result["differences"] else "В этой паре букв нет изменений.")
        result["details"] = "Сверьте число клеток в строке, координаты и назначение изменяемого байта."
        return
    result["message"] = "Результат отличается от задания. Сравните восемь байтов."
    fields = ("младший байт кода", "старший байт кода", "цвет текста", "фон")
    result["details"] = "\n".join(
        f"Байт {i} ({fields[i % CELL_SIZE]} буквы «{'АБ'[i // CELL_SIZE]}»): "
        f"ожидалось {expected[i]}, получено {after[i]}."
        for i in wrong
    )


def run_experiment(stage, folder, timeout=15, *, variant=0):
    """Запустить исходный пример и работу ученика с общим пределом реального времени."""
    info = describe(stage, variant=variant)
    if not isinstance(timeout, (int, float)) or not 0.1 <= timeout <= _MAX_SECONDS:
        raise LearningError(f"Ограничение времени должно быть от 0,1 до {_MAX_SECONDS} секунд.")
    deadline = time.monotonic() + timeout
    result = {
        "passed": False, "code": 2, "message": "", "details": "",
        "before": None, "after": None, "comparable": False, "differences": [], "mismatches": [],
        "before_frame": None, "after_frame": None, "endpoint": "program_end",
        "before_source": "Исходный пример", "after_source": "Ваша программа",
    }
    try:
        with TemporaryDirectory(prefix="vcomputer-pair-") as directory:
            student = Path(directory) / "student"
            baseline = Path(directory) / "baseline"
            shutil.copytree(folder, student, ignore=_ignore_project)
            baseline.mkdir()
            (baseline / "main.py").write_text(_initial_program(info), encoding="utf-8")
            # Не подхватываем vcomputer.toml из родительской папки временного каталога.
            config = student / "vcomputer.toml"
            if not config.exists():
                config.write_text("", encoding="utf-8")
            shutil.copyfile(config, baseline / "vcomputer.toml")
            reference = None
            for name, project in (("before", baseline), ("after", student)):
                observed = _observe(project, deadline)
                if name == "after":
                    result["checked_sha256"] = observed.get("checked_sha256")
                if observed["code"]:
                    result.update(code=observed["code"], message=observed["message"],
                                  details=observed.get("details", ""))
                    return result
                memory = observed["memory"]
                if reference is None:
                    reference = memory
                issue = _incompatible(info, memory, reference)
                if issue:
                    result.update(code=1 if name == "after" else 2, message=issue)
                    return result
                address = info["address"]
                result[name] = list(memory[address:address + 2 * CELL_SIZE])
                result[name + "_frame"] = observed["frames"]
    except (LearningError, OSError, subprocess.SubprocessError) as error:
        result["message"] = f"Не удалось подготовить опыт: {error}"
        return result
    _compare(info, result)
    return result
