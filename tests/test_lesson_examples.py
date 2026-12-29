"""Исполняем именно опубликованные в Markdown примеры, а не их копии из тестов."""

import re

import pytest

from vcomputer.checking import check_task
from vcomputer.learning.catalog import _catalog, _course_resource


_, UNITS = _catalog()


def examples(ident, language="python"):
    source = _course_resource(UNITS[ident]["source"])
    blocks = re.findall(rf"^```{language}\n(.*?)^```$", source, re.MULTILINE | re.DOTALL)
    assert blocks, f"В {ident} не найден пример {language}"
    return blocks


@pytest.mark.parametrize("ident", sorted(UNITS))
def test_published_code_compiles(ident):
    for code in examples(ident):
        compile(code, UNITS[ident]["source"], "exec")


# Вводные примеры с другими данными сначала проверяем без изменений,
# затем повторяем правки из условия в той же программе.
_PRACTICE_EDITS = {
    "python_01_start": (("Привет, команда!", "Привет, Виртуальный компьютер!"),),
    "python_03_conditions": (
        ("налево", "да"), ("К реке", "Продолжаем"), ("направо", "может быть"),
        ("В лес", "Подумаем ещё немного"), ("Остановимся", "Попробуйте ещё раз"),
    ),
    "lesson_03_console": (
        ("    reads += 1\n", ""), ("    n = int(text)", "    reads += 1\n    n = int(text)"),
        ("Строк:", "Попыток:"),
    ),
}


@pytest.mark.parametrize("ident", [
    "python_01_start", "python_02_values", "python_03_conditions",
    "python_05_functions", "python_06_lists",
    "lesson_02_symbols", "lesson_03_console", "lesson_05_palette",
    "lesson_06_functions", "lesson_07_shapes", "lesson_08_sprites",
    "lesson_09_animation", "lesson_10_pages", "lesson_11_keyboard",
    "lesson_12_mouse", "lesson_13_sound", "lesson_14_game",
    "lesson_15_font", "lesson_16_files", "lesson_17_project",
    "lab_01_line", "lab_02_ring_buffer", "lab_03_rle", "lab_04_time_step",
    "lab_05_pcm", "lab_06_vm",
])
def test_published_solution_passes_practice(ident, tmp_path):
    script = tmp_path / "main.py"
    source = examples(ident)[0]
    if ident in _PRACTICE_EDITS:
        script.write_text(source, encoding="utf-8")
        result = check_task(UNITS[ident]["task"], script, tmp_path, timeout=45)
        assert result["code"] == 1, result
        for before, after in _PRACTICE_EDITS[ident]:
            assert before in source
            source = source.replace(before, after)
    script.write_text(source, encoding="utf-8")
    if ident == "lesson_17_project":
        (tmp_path / "project.md").write_text(examples(ident, "markdown")[0], encoding="utf-8")
    result = check_task(UNITS[ident]["task"], script, tmp_path, timeout=45)
    assert result["passed"], result


def test_loop_transfer_needs_two_inputs_and_new_output(tmp_path):
    ident = "python_04_loops"
    script = tmp_path / "main.py"
    source = examples(ident)[1]
    script.write_text(source, encoding="utf-8")
    assert check_task(UNITS[ident]["transfer_task"], script, tmp_path, timeout=45)["code"] == 1
    script.write_text("start = int(input())\nstop = int(input())\n"
                      + source.replace("range(2, 5)", "range(start, stop)").replace("Клетка", "Шаг"),
                      encoding="utf-8")
    result = check_task(UNITS[ident]["transfer_task"], script, tmp_path, timeout=45)
    assert result["passed"], result


def test_keyboard_transfer_requires_a_new_binding(tmp_path):
    ident = "lesson_11_keyboard"
    script = tmp_path / "main.py"
    code = examples(ident)[1]
    script.write_text(code, encoding="utf-8")
    task = UNITS[ident]["transfer_task"]
    assert check_task(task, script, tmp_path, timeout=45)["code"] == 1
    script.write_text(code.replace("vc.KEY_A", "vc.KEY_D").replace("Выбран левый ход", "Шаг вправо"),
                      encoding="utf-8")
    result = check_task(task, script, tmp_path, timeout=45)
    assert result["passed"], result


def test_loop_examples(capsys, monkeypatch):
    basic, segment, menu = examples("python_04_loops")
    for code, label, steps in [(basic, "Шаг", range(5)), (segment, "Клетка", range(2, 5))]:
        exec(code, {})
        assert capsys.readouterr().out.splitlines() == [f"{label} {n}" for n in steps]
    for choices in (["стоп"], ["лес", "река", "стоп"]):
        answers = iter(choices)
        monkeypatch.setattr("builtins.input", lambda: next(answers))
        exec(menu, {})  # noqa: S102 — опубликованный пример
        assert capsys.readouterr().out.splitlines() == [f"Выбрано {s}" for s in choices[:-1]]


def test_first_character_and_pixel_examples(vc):
    exec(examples("lesson_01_memory")[0], {})
    assert vc.peek16(vc.VIDEO0) == ord("A")
    assert vc.peek(vc.VIDEO0 + 2) == vc.RED
    for block in examples("lesson_04_pixel"):
        exec(block, {})
    assert vc.gfx.get_pixel(160, 120) == vc.RED
    assert vc.gfx.get_pixel(100, 100) == vc.YELLOW


def test_console_example_handles_too_large_guess(vc, monkeypatch):
    # В обычных проверках встречаются только верный и слишком маленький ответы.
    monkeypatch.setattr("random.randint", lambda lo, hi: 17)
    vc.api._machine.keyboard.push_text("20\n17\n")
    exec(examples("lesson_03_console")[0], {})
    assert vc.char_at(0, 2) == "М"  # «Меньше»


def test_manual_sprite_preserves_background(vc):
    ready, manual = examples("lesson_08_sprites")
    scope = {}
    exec(ready, scope)
    vc.gfx.clear(vc.YELLOW)
    exec(manual, scope)
    assert vc.gfx.get_pixel(20, 20) == vc.YELLOW
    assert vc.gfx.get_pixel(21, 20) == vc.GREEN


def test_mouse_brush_and_eraser(vc, monkeypatch):
    mouse = vc.api._machine.mouse
    mouse.move(40, 30, True)
    mouse.button(vc.BTN_LEFT, True)
    colors = []

    def next_frame():
        colors.append(vc.gfx.get_pixel(40, 30))
        mouse.button(vc.BTN_LEFT, False)
        mouse.button(vc.BTN_RIGHT, True)

    monkeypatch.setattr(vc, "running", lambda: len(colors) < 2)
    monkeypatch.setattr(vc, "vsync", next_frame)
    exec(examples("lesson_12_mouse")[1], {})
    assert colors == [vc.BLUE, vc.BLACK]


def test_tone_sequence(vc):
    exec(examples("lesson_13_sound")[1], {})
    assert vc.peek16(vc.SND_CH) == 880


def test_game_extension_moves_head_and_clears_tail(vc):
    scope = {}
    for block in examples("lesson_14_game"):
        exec(block, scope)
    assert scope["snake"][0] == (21, 20)
    assert vc.gfx.get_pixel(21, 20) == vc.GREEN
    assert vc.gfx.get_pixel(18, 20) == vc.BLACK


def test_ring_trace_retries_after_each_refusal():
    scope = {}
    exec(examples("lab_02_ring_buffer")[0], scope)
    trace = scope["ring_trace"]
    assert trace([], 2) == [[], [], True]
    assert trace([1, 2, 3, 4], 2) == [[True, True, False, True, False, True], [1, 2, 3, 4], True]


def test_fixed_step_handles_apparent_rounding_boundary():
    scope = {}
    exec(examples("lab_04_time_step")[1], scope)
    assert scope["simulate_steps"](10, 0.1, 0.3) == [3, 3.0]
    assert scope["simulate_steps"](10, 0.1, 0.35) == [3, 3.0]


def test_single_interval_example_does_not_pass_accumulator_task(tmp_path):
    script = tmp_path / "main.py"
    script.write_text("\n".join(examples("lab_04_time_step")), encoding="utf-8")
    result = check_task(UNITS["lab_04_time_step"]["transfer_task"], script, tmp_path)
    assert result["code"] == 1 and "accumulate_steps" in result["details"]


def test_vm_fetches_halt_once_and_keeps_source_memory():
    scope = {}
    exec(examples("lab_06_vm")[0], scope)
    run = scope["run"]
    original = [9, 0]
    result = run([["LOAD", 0], ["JZ", 3], ["STORE", 1], ["HALT"]], original)
    assert result == {"acc": 9, "memory": [9, 9], "pc": 4, "halted": True}
    assert original == [9, 0]
    assert run([["JMP", 0]], []) == {"acc": 0, "memory": [], "pc": 0, "halted": False}
