"""Фактические проверки примеров и контрольные пробы из методического аудита."""

import re

import pytest

from vcomputer.checking import check_task
from vcomputer.foundation_checks import exact_output, python_error
from vcomputer.learning import LearningWorkspace
from vcomputer.learning.catalog import _catalog, _course_resource, _quizzes

_, UNITS = _catalog()
QUIZZES = _quizzes()


def _examples(unit):
    source = _course_resource(UNITS[unit]["source"])
    return re.findall(r"^```python\n(.*?)^```$", source, re.MULTILINE | re.DOTALL)


def _execute(source):
    """Запускаем только встроенные примеры курса в отдельном пространстве имён."""
    namespace = {}
    exec(source, namespace)  # noqa: S102
    return namespace


def test_foundation_quizzes_keep_feedback_attached_to_each_option():
    units = [key for key in UNITS if key.startswith(("python_", "lesson_01_", "lesson_02_",
                                                     "lesson_03_", "lesson_04_"))]
    for key in units:
        for question in QUIZZES[key]:
            assert len(set(question["options"])) == 4, key
            assert len(set(question["explanations"])) == 4, key
            for index, feedback in enumerate(question["explanations"]):
                expected = "Верно." if index == question["correct"] else "Неверно."
                assert feedback.startswith(expected), (key, question["prompt"], feedback)


def test_syntax_error_on_the_second_line_prevents_the_first_print(capsys):
    source = _examples("python_01_start")[0]
    _execute(source)
    assert capsys.readouterr().out == "Привет, команда!\n"
    with pytest.raises(SyntaxError) as error:
        _execute(source + 'print("Финиш)\n')
    assert error.value.lineno == 2
    assert capsys.readouterr().out == ""


def test_dialog_example_has_a_fallback_for_empty_and_unexpected_answers(capsys, monkeypatch):
    source = _examples("python_03_conditions")[0]
    for answer, output in [("налево", "К реке"), ("направо", "В лес"),
                           ("прямо", "Остановимся"), ("", "Остановимся")]:
        monkeypatch.setattr("builtins.input", lambda prompt, answer=answer: answer)
        _execute(source)
        assert capsys.readouterr().out == output + "\n"


def test_inventory_copy_and_second_name_have_different_effects(capsys):
    source = _examples("python_06_lists")[1]
    _execute(source)
    assert capsys.readouterr().out == "2 3\n"
    _execute(source.replace("colours.copy()", "colours"))
    assert capsys.readouterr().out == "3 3\n"


@pytest.mark.parametrize("track", ["junior", "adult"])
def test_routes_distinguish_recalculation_and_the_two_input_locations(tmp_path, track):
    ws = LearningWorkspace(tmp_path / "Занятия")
    card = ws.unit_view("python_02_values", track)["content_html"]
    assert "20" in card and "24" in card and "total = price * count" in card
    assert "обновляется автоматически" not in card
    dialog = ws.unit_view("python_03_conditions", track)["content_html"]
    game = ws.unit_view("lesson_03_console", track)
    assert "Ответ программе" in dialog
    assert "в окне Virtual Computer" in game["result_location"]
    assert "vc.read_line" in game["content_html"] and "input()" in game["content_html"]


def test_reassigning_the_price_does_not_change_an_earlier_total(capsys, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda: "6")
    practice, trace = _examples("python_02_values")
    _execute(practice)
    assert capsys.readouterr().out == "24\n"
    _execute(trace)
    assert capsys.readouterr().out == "20\n24\n"
    prediction, formula, _ = QUIZZES["python_02_values"]
    assert prediction["options"][prediction["correct"]] == "Число 24"
    assert "автоматически" not in formula["options"][formula["correct"]]


def test_empty_range_and_explicit_while_stop():
    text = _course_resource(UNITS["python_04_loops"]["source"])
    assert "max(0, b - a)" in text and "`range(6, 3)` | Нет значений | 0" in text
    assert "`range(6, 3, -1)` | 6, 5, 4 | 3" in text
    quiz = QUIZZES["python_04_loops"][1]
    assert "n = 0" in quiz["prompt"] and "n < 3" in quiz["prompt"]
    assert "печатать 0" in quiz["options"][quiz["correct"]]
    assert "break" in text and "IndentationError" in text


def test_low_byte_full_character_and_cell_address(vc):
    source = _course_resource(UNITS["lesson_01_memory"]["starter"])
    _execute(source.replace('ord("A")', 'ord("Ж")'))
    assert (vc.peek(vc.VIDEO0), vc.peek(vc.VIDEO0 + 1), vc.peek16(vc.VIDEO0)) == (22, 4, 1046)
    assert vc.to_code("Ж") == 134
    assert vc.char_at(5, 2) == "Ж"
    vc.put_char(4, 3, "К")
    assert vc.peek16(vc.VIDEO0 + 496) == ord("К")
    vc.put_char(31, 0, "X")
    assert vc.peek16(vc.VIDEO0 + 124) == ord("X")
    # Вопрос иллюстрирует другой адрес, не выдавая готовый расчёт для переноса.
    address = QUIZZES["lesson_01_memory"][1]
    assert "(6, 2)" in address["prompt"] and "(4, 3)" not in address["prompt"]
    assert "344" in address["explanations"][address["correct"]]
    vc.put_char(6, 2, "Ж")
    assert vc.peek16(vc.VIDEO0 + 344) == ord("Ж")
    for letter, expected in [("A", (65, 0, 65)), ("А", (16, 4, 1040))]:
        vc.put_char(0, 0, letter)
        assert (vc.peek(vc.VIDEO0), vc.peek(vc.VIDEO0 + 1), vc.peek16(vc.VIDEO0)) == expected


def test_write_at_keeps_cursor_and_next_write_continues_first_row(vc, capsys):
    _execute(_examples("lesson_03_console")[1])
    assert capsys.readouterr().out.splitlines() == ["(3, 0)", "(3, 0)", "(4, 0)"]
    assert "".join(vc.char_at(i, 0) for i in range(4)) == "ABC!"
    assert vc.char_at(0, 1) == "X"


def test_guess_counts_decimal_guesses_only(vc, monkeypatch):
    monkeypatch.setattr("random.randint", lambda lo, hi: 17)
    # Надстрочная двойка проходит isdigit(), но int("²") не определён.
    vc.api._machine.keyboard.push_text("\nкот\n²\n10\n17\n")
    code = _examples("lesson_03_console")[0]
    state = _execute(code)
    assert state["reads"] == 5
    assert "Строк: 5" in _screen(vc)
    vc.clear()
    vc.api._machine.keyboard.push_text("\nкот\n²\n10\n17\n")
    code = code.replace("    reads += 1\n", "").replace("    n = int(text)", "    reads += 1\n    n = int(text)")
    state = _execute(code.replace("Строк:", "Попыток:"))
    assert state["reads"] == 2
    assert "Попыток: 2" in _screen(vc)


def _screen(vc):
    lines = ["".join(vc.char_at(x, y) for x in range(vc.cols())) for y in range(vc.rows())]
    return "\n".join(lines)


def test_pixel_address_uses_current_width_and_wraps_only_in_linear_memory(vc):
    vc.set_mode(vc.MODE_GFX, 160, 120)
    _execute(_examples("lesson_04_pixel")[0])
    assert vc.width() == 160
    vc.poke(vc.VIDEO0 + vc.width(), vc.GREEN)
    assert vc.gfx.get_pixel(0, 1) == vc.GREEN
    assert vc.gfx.get_pixel(159, 0) != vc.GREEN
    for width, offset in [(320, 643), (256, 515)]:
        vc.set_mode(vc.MODE_GFX, width, 240)
        vc.poke(vc.VIDEO0 + offset, vc.RED)
        vc.poke(vc.VIDEO0 + offset + 1, vc.BLUE)
        vc.poke(vc.VIDEO0 + offset + width, vc.GREEN)
        assert vc.gfx.get_pixel(3, 2) == vc.RED
        assert vc.gfx.get_pixel(4, 2) == vc.BLUE
        assert vc.gfx.get_pixel(3, 3) == vc.GREEN


@pytest.mark.parametrize("unit,task,source", [
    ("python_03_conditions", "python_03_branch_transfer", 'print("Запускаем игру")'),
    ("python_04_loops", "python_04_eight_steps_transfer", 'print("Шаг 3\\nШаг 4\\nШаг 5")'),
    ("python_06_lists", "python_06_inventory_transfer", 'items = ["фонарь"]'),
    ("lesson_03_console", "lesson_03_guess", 'import vcomputer as vc\nvc.write("Попыток: 12")'),
    ("lesson_04_pixel", "lesson_04_pixel",
     "import vcomputer as vc\nvc.set_mode(vc.MODE_GFX)\nvc.gfx.clear(vc.GREEN)"),
], ids=["constant-reply", "no-loop", "discarded-items", "wrong-count", "solid-fill"])
def test_reject_incomplete_work(tmp_path, unit, task, source):
    ws = LearningWorkspace(tmp_path / "Проверка")
    folder, _ = ws.create_project(unit, "junior", fresh=True)
    script = folder / "main.py"
    script.write_text(source + "\n", encoding="utf-8")
    result = check_task(task, script, folder, timeout=45)
    assert result["code"] == 1 and not result["passed"] and result["details"], result


def test_greeting_permits_one_line_ending_and_reports_the_first_difference():
    assert not exact_output("Текст", "Текст")
    assert not exact_output("Текст", "Текст\r\n")
    assert "позиции 1" in exact_output("Текст", " Текст")
    assert "позиции 6" in exact_output("Текст", "Текст ")
    assert "перевод строки" in exact_output("Текст", "Текст\n\n")


@pytest.mark.parametrize("start,stop,output,problem", [
    (3, 6, "Шаг 3\nШаг 4\n", "Пропущена строка 3 «Шаг 5»"),
    (3, 6, "Шаг 3\nШаг 5\n", "Строка 2. Ожидалось «Шаг 4»"),
    (3, 3, "Шаг 3\n", "Лишняя строка 1"),
    (0, 0, "\n", "Лишняя строка 1"),
])
def test_steps_identify_first_wrong_line(start, stop, output, problem):
    task = {"kind": "steps", "stdin": f"{start}\n{stop}\n", "input_case": {"start": start, "stop": stop}}
    report = {"stdout": output, "observed_globals": {}, "prompts": ["", ""]}
    assert problem in python_error(task, report)


@pytest.mark.parametrize("task,source,detail", [
    ("python_02_result", "price = int(input())\ncount = 4\ntotal = 24\nprint(total)", "цена 2"),
    ("python_02_result", "price = int(input())\ncount = 4\ntotal = price*count", "print(total)"),
    ("python_03_branch", "print(input())", "«да»"),
    ("python_03_branch_transfer",
     "s = input()\nprint('Запускаем игру' if s == 'да' else 'Выход')", "«может быть»"),
    ("python_05_double", "def double(x): return x+x\nprint(24)", "вызовите double(12)"),
    ("python_05_double", "def double(x): print(x); return x+x\nprint(double(12))", "не печатать"),
    ("python_05_double", "def double(x): pass\nprint(double(12))", "None"),
    ("python_06_inventory", "items = ['ключ', 'компас', 'карта', 'фонарик']", "items[1]"),
    ("python_06_inventory", "items = ['ключ', 'карта', 'фонарик', 'компас']\nprint(items)", "Строка 1"),
    ("lesson_03_guess", 'import vcomputer as vc\nvc.read_line()\nvc.write("Попыток: 12")', "на экране — 12"),
    ("lesson_03_guess", 'import vcomputer as vc\nvc.read_line()\nvc.write("Попыток: 1")', "30, затем 50"),
    ("lesson_03_guess", 'import vcomputer as vc\nvc.read_line()\nvc.read_line()', "После победы"),
], ids=["constant-price", "no-output", "echo", "no-fallback", "no-demo", "print-inside", "no-return",
        "wrong-order", "one-line", "wrong-total", "constant-total", "extra-read"])
def test_reports_reason_for_incomplete_program(tmp_path, task, source, detail):
    script = tmp_path / "main.py"
    script.write_text(source + "\n", encoding="utf-8")
    result = check_task(task, script, tmp_path, timeout=45)
    assert result["code"] == 1 and detail in result["details"], result
    assert result["diagnostics"], result
