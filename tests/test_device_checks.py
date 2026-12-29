"""Видимый рисунок, реакции на клавиши и изоляция запусков при проверке."""

import hashlib
from importlib import resources

import pytest

from vcomputer.checking import check_task


def _check(tmp_path, task_id, source):
    script = tmp_path / "main.py"
    script.write_text("import vcomputer as vc\n" + source, encoding="utf-8")
    return check_task(task_id, script, tmp_path)


@pytest.mark.parametrize("task, index, rgb", [
    ("lesson_05_palette", 12, (20, 180, 240)),
    ("lesson_05_palette_transfer", 5, (240, 80, 40)),
])
def test_palette_requires_pixels_on_the_visible_page(tmp_path, task, index, rgb):
    color = f"vc.set_color({index}, {rgb[0]}, {rgb[1]}, {rgb[2]})\n"
    text_only = _check(tmp_path, task, color)
    assert text_only["code"] == 1, text_only
    assert "MODE_GFX" in text_only["details"]

    graphics = "vc.set_mode(vc.MODE_GFX)\n" + color
    for drawing in (
        "",
        f"vc.gfx.pixel(10, 10, {index})\n",
        f"vc.mem[vc.VIDEO1:vc.VIDEO1 + 2] = bytes([{index}, {index}])\n",
        f"vc.mem[vc.VIDEO0 + 80000:vc.VIDEO0 + 80002] = bytes([{index}, {index}])\n",
    ):
        missing = _check(tmp_path, task, graphics + drawing)
        assert missing["code"] == 1, missing
        assert "пиксел" in missing["details"].lower()
        assert str(index) in missing["details"]
        assert missing["diagnostics"]

    other = 8 if index == 12 else 11
    three = (
        "p = vc.VIDEO1 + 10 * vc.width() + 10\n"
        f"vc.mem[p:p+3] = bytes([{index}, {other}, {index}])\n"
        "vc.poke(vc.VID_SHOW, 1)\n"
    )
    visible = _check(tmp_path, task, graphics + three)
    assert visible["passed"], visible
    wrong_index = _check(tmp_path, task, graphics + three + "vc.mem[p+1] = 3\n")
    assert wrong_index["code"] == 1 and wrong_index["diagnostics"][0]["group"] == "Рисунок"
    wrong_rgb = _check(tmp_path, task, graphics + three + f"vc.set_color({other}, 0, 0, 0)\n")
    assert wrong_rgb["code"] == 1 and "Сохраните соседние цвета" in wrong_rgb["details"]


@pytest.mark.parametrize("task, key, phrase", [
    ("lesson_11_space", "KEY_SPACE", "Прыжок!"),
    ("lesson_11_space_transfer", "KEY_D", "Шаг вправо"),
])
def test_keyboard_rejects_unsolicited_message(tmp_path, task, key, phrase):
    for condition, reason in (
        ("True", "отпускан"),
        ("event and event[1]", "нажати"),
        (f"event and event[0] == vc.{key}", "отпускан"),
        (f"not event or event == (vc.{key}, True)", "удержание"),
        (f"vc.key_down(vc.{key})", "быстрое нажатие"),
    ):
        result = _check(tmp_path, task, (
            "while vc.running():\n"
            "    event = vc.read_key()\n"
            f"    if {condition}:\n"
            f"        vc.write({phrase!r})\n"
            "    vc.vsync()\n"
        ))
        assert result["code"] == 1, (condition, result)
        assert reason in result["details"].lower()
        assert phrase in result["details"]
        assert result["diagnostics"]


@pytest.mark.parametrize("task, key, phrase", [
    ("lesson_11_space", "KEY_SPACE", "Прыжок!"),
    ("lesson_11_space_transfer", "KEY_D", "Шаг вправо"),
])
def test_keyboard_accepts_event_loop_and_other_messages(tmp_path, task, key, phrase):
    result = _check(tmp_path, task, (
        "vc.write('Начало\\n')\n"
        "while vc.running():\n"
        "    event = vc.read_key()\n"
        f"    if event == (vc.{key}, True):\n"
        f"        vc.write({phrase!r})\n"
        "    elif event:\n"
        "        vc.write('Другое событие')\n"
        "    vc.vsync()\n"
    ))
    assert result["passed"], result


def test_keyboard_cases_use_one_source_snapshot_and_independent_disks(tmp_path):
    source = (
        "from pathlib import Path\n"
        "assert not vc.disk.exists('once.txt')\n"
        "vc.disk.save_text('once.txt', 'ok')\n"
        "Path(__file__).write_text('raise RuntimeError()', encoding='utf-8')\n"
        "while vc.running():\n"
        "    if vc.read_key() == (vc.KEY_SPACE, True):\n"
        "        vc.write('Прыжок!')\n"
        "    vc.vsync()\n"
    )
    result = _check(tmp_path, "lesson_11_space", source)
    assert result["passed"], result
    script = (tmp_path / "main.py").read_bytes()
    assert result["checked_sha256"] == hashlib.sha256(script).hexdigest()
    assert not (tmp_path / "disk" / "once.txt").exists()


@pytest.mark.parametrize("task, color, point", [
    ("lesson_12_mouse_pixel", "BLUE", (12, 20)),
    ("lesson_12_mouse_pixel_transfer", "RED", (40, 30)),
])
def test_mouse_requires_the_button_and_current_position_inside_the_screen(tmp_path, task, color, point):
    bg = "vc.DARK_BLUE" if color == "RED" else "vc.BLACK"
    for condition, position, reason in (
        ("True", "vc.mouse_pos()", "без нажатия"),
        ("vc.mouse_down(vc.BTN_LEFT)", "vc.mouse_pos()", "вне экрана"),
        ("vc.mouse_down(vc.BTN_LEFT) and vc.mouse_inside()", repr(point), "у левой границы"),
    ):
        result = _check(tmp_path, task, (
            "vc.set_mode(vc.MODE_GFX)\n"
            f"vc.gfx.clear({bg})\n"
            "while vc.running():\n"
            f"    if {condition}:\n"
            f"        x, y = {position}\n"
            f"        vc.gfx.pixel(x, y, vc.{color})\n"
            "    vc.vsync()\n"
        ))
        assert result["code"] == 1, (condition, result)
        assert reason in result["details"]
        assert result["diagnostics"][0]["group"] == "Мышь"

    starter = resources.files("vcomputer").joinpath("lessons", "12_mouse", "start.py").read_text(encoding="utf-8")
    if color == "RED":
        starter = starter.replace("vc.BLACK", bg).replace(
            "    vc.vsync()",
            "    elif vc.mouse_inside() and vc.mouse_down(vc.BTN_RIGHT):\n"
            "        vc.gfx.pixel(*vc.mouse_pos(), vc.YELLOW)\n    vc.vsync()",
        )
    result = _check(tmp_path, task, starter.replace("vc.GREEN", f"vc.{color}"))
    assert result["passed"], result


@pytest.mark.parametrize("task, name, answer", [
    ("lesson_16_record", "record.txt", "рекорд=120"),
    ("lesson_16_record_transfer", "score.txt", "7"),
])
def test_disk_checks_require_a_new_file_and_preserve_the_original(tmp_path, task, name, answer):
    disk = tmp_path / "disk"
    disk.mkdir()
    (disk / name).write_text(answer, encoding="utf-8")
    (disk / "input.txt").write_text("data", encoding="utf-8")
    stale = _check(tmp_path, task, "pass\n")
    assert stale["code"] == 1, stale
    assert (disk / name).read_text(encoding="utf-8") == answer

    (tmp_path / "vcomputer.toml").write_text(f"[disk]\nroot = '{disk.as_posix()}'\n", encoding="utf-8")
    (disk / name).write_text("мой рекорд", encoding="utf-8")
    source = f"vc.disk.save_text({name!r}, {answer!r})\n"
    if task.endswith("_transfer"):
        source = (
            "old = vc.disk.load_text('score.txt').strip() if vc.disk.exists('score.txt') else ''\n"
            "score = int(vc.read_line())\n"
            "best = max(score, int(old) if old.isdecimal() else 0)\n"
            "vc.disk.save_text('score.txt', str(best))\n"
        )
    saved = _check(tmp_path, task, "assert vc.disk.load_text('input.txt') == 'data'\n" + source)
    assert saved["passed"], saved
    assert (disk / name).read_text(encoding="utf-8") == "мой рекорд"


def test_stdout_answer_is_independent_of_stderr(tmp_path):
    result = _check(tmp_path, "python_01_greeting_transfer", (
        "import sys\n"
        "print('Сегодня я написал свою программу!')\n"
        "print('!' * (1024 * 1024 + 50), file=sys.stderr)\n"
    ))
    assert result["passed"], result

    wrong_stream = _check(tmp_path, "python_01_greeting_transfer", (
        "import sys\n"
        "print('Сегодня я написал свою программу!', file=sys.stderr)\n"
    ))
    assert wrong_stream["code"] == 1, wrong_stream

    truncated = _check(tmp_path, "python_01_greeting_transfer", (
        "print('x' + ' ' * (1024 * 1024 + 50))\n"
        "print('Сегодня я написал свою программу!')\n"
    ))
    assert truncated["code"] == 1, truncated
    assert "1 МиБ" in truncated["details"]


def test_check_keeps_diagnostics_for_exceptions_and_missing_reports(tmp_path):
    error = _check(tmp_path, "python_01_greeting_transfer", "raise ValueError('ошибка в программе')\n")
    assert error["code"] == 2
    assert error["task_id"] == "python_01_greeting_transfer"
    assert "ValueError: ошибка в программе" in error["details"]
    assert "main.py" in error["details"]
    missing = _check(tmp_path, "python_01_greeting", (
        "import os, sys\n"
        "print('ошибка без отчёта', file=sys.stderr, flush=True)\n"
        "os._exit(1)\n"
    ))
    assert missing["code"] == 2
    assert "ошибка без отчёта" in missing["details"]
