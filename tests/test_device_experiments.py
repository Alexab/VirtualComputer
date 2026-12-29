"""Пять опытов с устройствами. Наблюдения получены через реальный дочерний процесс."""

import json

import pytest

from vcomputer.device_experiments import UNITS
from vcomputer.experiment_tasks import execute, spec
from vcomputer.learning import LearningError


FRAME, DIALOG, PIXEL, PALETTE, KEYBOARD = UNITS


def _run(folder, task, source, success):
    (folder / "main.py").write_text(source, encoding="utf-8")
    result = execute(task, folder, timeout=30)
    assert result["passed"] is success and result["code"] == (0 if success else 1), result
    assert result["rows"] and all(row["ok"] for row in result["rows"]) == success
    for row in result["rows"]:
        assert set(row) == {"label", "before", "after", "ok", "note"}
        assert row["label"] and row["before"] and row["after"]
        assert row["ok"] or row["note"]
    json.dumps(result, ensure_ascii=False, allow_nan=False)
    return result["rows"]


@pytest.mark.parametrize("unit", UNITS)
@pytest.mark.parametrize("stage", ["predict", "practice", "transfer"])
def test_stages_run_real_programs_and_have_both_routes(tmp_path, unit, stage):
    junior = spec(unit, "junior", stage)
    adult = spec(unit, "adult", stage)
    assert junior["instruction"] != adult["instruction"]
    assert junior["unit_id"] == adult["unit_id"] == unit
    assert junior["solution"] == adult["solution"]
    assert junior["code"] == adult["code"] and junior["cases"] == adult["cases"]
    assert len(junior["hints"]) == (3 if stage == "practice" else 0)
    assert junior["question"] and 2 <= len(junior["options"]) <= 4
    assert 0 <= junior["answer"] < len(junior["options"])
    assert junior["explanation"] and junior["challenge"]
    if stage == "predict":
        assert junior["solution"] == junior["code"]
    else:
        _run(tmp_path, junior, junior["code"], False)
    _run(tmp_path, adult, adult["solution"], True)


@pytest.mark.parametrize("unit", UNITS)
def test_retry_changes_transfer_without_reusing_old_solution(tmp_path, unit):
    first = spec(unit, "junior", "transfer")
    retry = spec(unit, "adult", "transfer", variant=1)
    assert retry["cases"] != first["cases"] and retry["solution"] != first["solution"]
    _run(tmp_path, retry, first["solution"], False)
    _run(tmp_path, retry, retry["solution"], True)


@pytest.mark.parametrize("unit,old,new", [
    (FRAME, 'range(y + 1, bottom)', 'range(1 + y, bottom)'),
    (DIALOG, 'if text == "стоп":', 'if text in ["стоп"]:'),
    (PIXEL, 'vc.poke(vc.VIDEO0 + y * w + w - 1, vc.GREEN)', 'vc.gfx.pixel(w - 1, y, vc.GREEN)'),
    (PALETTE, 'vc.set_color(5, 210, 60, 25)', 'vc.mem[vc.PALETTE+15:vc.PALETTE+18] = bytes([210, 60, 25])'),
    (KEYBOARD, 'vc.key_down(vc.KEY_A)', 'vc.mem[vc.KEY_STATE + vc.KEY_A]'),
])
def test_alternative_solutions_use_the_same_data(tmp_path, unit, old, new):
    task = spec(unit, "adult", "transfer")
    assert old in task["solution"]
    _run(tmp_path, task, task["solution"].replace(old, new), True)


@pytest.mark.parametrize("unit,change,label", [
    (FRAME, 'vc.put_char(1, 0, "X")', "Соседние"),
    (FRAME, 'vc.poke(vc.VIDEO0 + 3, vc.RED)', "Фон"),
    (FRAME, 'vc.put_char(4, 2, "X")', "Стороны"),
    (FRAME, 'vc.put_char(3, 2, "X")', "Углы"),
    (FRAME, 'def frame(x, y, w, h): pass', "Углы"),
    (DIALOG, 'vc.read_line()', 'vc.read_line'),
    (DIALOG, 'vc.write("Лишняя реплика")', 'Экран'),
    (PIXEL, 'vc.poke(vc.VIDEO0 + (y + 1) * w, vc.GREEN)', 'Точка (0, 9)'),
    (PIXEL, 'vc.gfx.pixel(10, 10, vc.RED)', 'Остальной экран'),
    (PALETTE, 'vc.clear()', 'Точка'),
    (PALETTE, 'vc.gfx.pixel(5, 3, 5)', 'Точка (5, 3)'),
    (PALETTE, 'vc.set_color(5, 60, 210, 25)', 'RGB'),
    (PALETTE, 'vc.set_color(8, 60, 210, 25)', 'Другие цвета'),
])
def test_unrequested_side_effects_and_bad_data_are_visible(tmp_path, unit, change, label):
    task = spec(unit, "junior", "transfer")
    rows = _run(tmp_path, task, task["solution"] + change + "\n", False)
    assert any(label in row["label"] and not row["ok"] for row in rows)


@pytest.mark.parametrize("condition,run,frame", [
    ("True", 1, 0),
    ("vc.key_down(vc.KEY_SPACE)", 1, 1),
    ("frame in (1, 2)", 2, 0),
    ("vc.key_down(vc.KEY_A) or vc.key_down(vc.KEY_SPACE)", 1, 4),
    ("vc.key_down(vc.KEY_A) and not vc.key_down(vc.KEY_SPACE)", 2, 3),
])
def test_keyboard_checks_each_input_including_a_different_press_time(tmp_path, condition, run, frame):
    task = spec(KEYBOARD, "junior", "transfer")
    source = task["solution"].replace("vc.key_down(vc.KEY_A)", condition)
    rows = _run(tmp_path, task, source, False)
    assert len(rows) == 10
    assert not rows[(run - 1) * 5 + frame]["ok"]


def test_neighbor_changed_for_one_frame_and_missing_frame_are_distinct(tmp_path):
    task = spec(KEYBOARD, "adult", "practice")
    source = task["solution"].replace("range(5)", "range(4)").replace(
        "    vc.vsync()", "    vc.mem[vc.VIDEO0 + 6] = 8 if frame == 1 else 7\n    vc.vsync()")
    rows = _run(tmp_path, task, source, False)
    assert rows[0]["ok"] and not rows[1]["ok"] and rows[2]["ok"]
    assert "другая часть" in rows[1]["note"] and rows[4]["after"] == "Нет кадра"


def test_dialog_cannot_replace_keyboard_input_by_printing_a_prepared_transcript(tmp_path):
    task = spec(DIALOG, "adult", "practice")
    transcript = "\n".join(task["cases"][0]["lines"])
    rows = _run(tmp_path, task, f"import vcomputer as vc\nvc.write({transcript!r})", False)
    assert rows[0]["ok"] and not rows[1]["ok"] and rows[1]["after"] == "0"


def test_invalid_workshop_parameters_are_rejected():
    with pytest.raises(LearningError):
        spec(FRAME, "adult", "transfer", variant=-1)
