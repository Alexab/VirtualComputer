"""Контрпримеры к проверкам 5–16. Проверяем эффекты на живой машине без окна."""

import pytest

from tools.course_solutions import PRACTICE_SOLUTIONS, TRANSFER_SOLUTIONS
from vcomputer.checking import check_task
from vcomputer.learning.catalog import _catalog, _course_resource

_, UNITS = _catalog()
GFX = "import vcomputer as vc\nvc.set_mode(vc.MODE_GFX)\n"


def _check(tmp_path, unit, source, *, transfer=False, passed=False):
    task = UNITS[unit]["transfer_task" if transfer else "task"]
    script = tmp_path / "main.py"
    script.write_text(source, encoding="utf-8")
    result = check_task(task, script, tmp_path, timeout=40)
    assert result["code"] == (0 if passed else 1), result
    if not passed:
        assert result["diagnostics"], result
    return result["details"]


@pytest.mark.parametrize("expression", [
    "0 <= x < 320 and y < 240",
    "0 <= x < w and y < h",
    "int(0 <= x < w and 0 <= y < h)",
])
def test_bounds_require_actual_dimensions_and_booleans(tmp_path, expression):
    _check(tmp_path, "lesson_06_functions",
           f"def in_bounds(x,y,w,h):\n    return {expression}\n", transfer=True)


def test_function_without_picture_and_red_flood_are_not_drawings(tmp_path):
    _check(tmp_path, "lesson_06_functions", "def pixel_address(x,y,width): return y*width+x\n")
    reason = _check(tmp_path, "lesson_07_shapes", GFX + "vc.gfx.clear(vc.RED)\n")
    assert "Фон у отрезка" in reason
    code = TRANSFER_SOLUTIONS["lesson_07_shapes"]
    assert "Центр окружности" in _check(
        tmp_path, "lesson_07_shapes", code.replace("vc.YELLOW)", "vc.YELLOW, fill=True)"), transfer=True)


def test_saved_star_is_not_a_background_colored_hole(tmp_path):
    unit = "lesson_08_sprites"
    for color in ("BLACK", "DARK_BLUE"):
        detail = _check(tmp_path, unit, PRACTICE_SOLUTIONS[unit] + f"vc.gfx.pixel(21,22,vc.{color})\n")
        assert "Прозрачный фон" in detail and "(21, 22)" in detail
    wrapped = TRANSFER_SOLUTIONS[unit] + "vc.mem[vc.VIDEO0 + 41 * vc.width()] = vc.BLUE\n"
    assert "Отсечение" in _check(tmp_path, unit, wrapped, transfer=True)


def test_animation_step_vs_frame_and_erasure(tmp_path):
    unit = "lesson_09_animation"
    code = TRANSFER_SOLUTIONS[unit]
    shifted = code.replace("10 + frame * 2", "10 + frame * 2 + int(frame == 18)")
    detail = _check(tmp_path, unit, shifted, transfer=True)
    assert "шаг 18, кадр 20" in detail and "(46, 20)" in detail
    detail = _check(tmp_path, unit, code.replace("range(60)", "range(20)"), transfer=True)
    assert "нет снимка кадра 22" in detail and "шаг 20" in detail
    detail = _check(tmp_path, unit, code.replace("vc.gfx.clear(vc.BLACK)", "pass"), transfer=True)
    assert "Очистка следов" in detail
    single = code.replace("vc.gfx.clear(vc.BLACK)", "vc.gfx.pixel(8 + 2 * frame, 20, vc.BLACK)")
    _check(tmp_path, unit, single, transfer=True, passed=True)


def test_hidden_page_keeps_previous_picture(tmp_path):
    unit = "lesson_10_pages"
    code = PRACTICE_SOLUTIONS[unit].replace(
        "vc.gfx.pixel(20, 20, vc.BLUE)",
        "vc.mem[vc.VIDEO0 + 20*vc.width()+20] = vc.BLUE\nvc.gfx.pixel(20, 20, vc.BLUE)")
    detail = _check(tmp_path, unit, code)
    assert "Страница 0" in detail and "кадр 3" in detail


def test_turning_point_and_releasing_the_mouse_do_not_repaint_the_image(tmp_path):
    unit = "lesson_12_mouse"
    code = TRANSFER_SOLUTIONS[unit]
    wrong = code.replace("    vc.vsync()", "    else:\n        vc.gfx.pixel(*vc.mouse_pos(), vc.GREEN)\n    vc.vsync()")
    assert "вне экрана" in _check(tmp_path, unit, wrong, transfer=True)
    wrong = code.replace("    if vc.mouse_inside()", "    vc.gfx.clear(vc.DARK_BLUE)\n    if vc.mouse_inside()")
    assert "Мышь" in _check(tmp_path, unit, wrong, transfer=True)
    wrong = code.replace("vc.YELLOW", "vc.RED")
    assert "правая кнопка" in _check(tmp_path, unit, wrong, transfer=True)


def test_tone_must_start_but_may_finish_before_exit(tmp_path):
    unit = "lesson_13_sound"
    code = PRACTICE_SOLUTIONS[unit].replace("660, 200", "660, ms=200") + "vc.vsync(30)\n"
    _check(tmp_path, unit, code, passed=True)
    for before, after, issue in (
        ("wave=", "volume=0, wave=", "Громкость"),
        ("vc.SINE", "vc.SQUARE", "Форма волны"),
        ("tone(0", "tone(1", "канал 0"),
        ("vc.vsync", "vc.stop(0)\nvc.vsync", "не включался"),
    ):
        assert issue in _check(tmp_path, unit, code.replace(before, after))


def test_snake_can_be_played_from_the_exercise_template(tmp_path):
    unit = "lesson_14_game"
    code = _course_resource(UNITS[unit]["starter"]).replace("x, y, vc.YELLOW", "x, y, vc.GREEN")
    _check(tmp_path, unit, code, passed=True)
    _check(tmp_path, unit, code, transfer=True)
    play = (code.replace("play = False", "play = True").replace("(50, 30)", "(21, 20)")
            .replace("score += 0", "score += 1")
            .replace("moves = {", "moves = {\n    vc.KEY_UP: (0, -1), vc.KEY_DOWN: (0, 1),"))
    _check(tmp_path, unit, play, transfer=True, passed=True)


@pytest.mark.parametrize(("before", "after", "reason"), [
    ("score += 1", "score += 0", "рост и первое очко"),
    ("head != snake[1]", "True", "разворот"),
    ("elif alive and", "elif", "после столкновения"),
    ("key == vc.KEY_ENTER", "False", "перезапуск"),
    ("snake.pop()", "pass", "движение вверх"),
    ("vc.KEY_LEFT: (-1, 0), ", "", "разрешённый поворот влево"),
])
def test_snake_control_is_visible_on_the_screen(tmp_path, before, after, reason):
    unit = "lesson_14_game"
    code = TRANSFER_SOLUTIONS[unit]
    assert reason in _check(tmp_path, unit, code.replace(before, after), transfer=True)


def test_glyph_has_to_be_visible_with_unchanged_neighbors(tmp_path):
    unit = "lesson_15_font"
    code = TRANSFER_SOLUTIONS[unit]
    for before, after, reason in (
        ("vc.set_font(8)", "vc.set_font(16)", "Шрифт"),
        ("'AAB'", "'ААБ'", "клетка"),
        ("vc.WHITE", "vc.BLACK", "Видимость буквы"),
        ("0b10000110", "0b01100001", "Глиф шрифта"),
        ("+ 4]", "+ 3]", "Лишнее изменение шрифта"),
        ("0b10000110", "0b10000110\nvc.mem[vc.FONT8+65*8] ^= 1", "Лишнее изменение шрифта"),
    ):
        assert reason in _check(tmp_path, unit, code.replace(before, after), transfer=True)


def test_record_format_and_previous_score(tmp_path):
    unit = "lesson_16_files"
    for suffix in ("0", " ", "\\n\\n"):
        code = PRACTICE_SOLUTIONS[unit].replace("120", "120" + suffix)
        assert "ровно" in _check(tmp_path, unit, code)
    reset = TRANSFER_SOLUTIONS[unit].replace("max(score, best)", "score")
    assert "после 7 набрали 1" in _check(tmp_path, unit, reset, transfer=True)
