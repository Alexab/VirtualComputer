"""Опыт с двумя буквами: реальные конечные состояния двух изолированных программ."""

import hashlib
import json

import pytest

from vcomputer.experiments import describe, run_experiment, starter
from vcomputer.learning import LearningError


PAIR = [16, 4, 7, 0, 17, 4, 7, 0]


def _run(folder, stage, extra="", **options):
    source = starter(stage) + extra + "\n"
    (folder / "main.py").write_text(source, encoding="utf-8")
    result = run_experiment(stage, folder, **options)
    json.dumps(result, ensure_ascii=False, allow_nan=False)
    return result


@pytest.mark.parametrize("stage, width, row, col, address, color, name", [
    ("predict", 320, 0, 0, 0x100000, 8, "RED"),
    ("practice", 320, 0, 0, 0x100000, 12, "BLUE"),
    ("transfer", 256, 2, 5, 0x100114, 11, "GREEN"),
])
def test_experiment_describes_input_without_the_answer(stage, width, row, col, address, color, name):
    assert describe(stage) == {
        "stage": stage, "width": width, "height": 240, "cols": width // 8,
        "row": row, "col": col, "address": address, "target_color": color, "target_name": name,
    }
    if stage != "predict":
        assert "vc.poke(" not in starter(stage) and "vc.mem[" not in starter(stage)


def test_experiment_records_the_end_without_a_single_vsync(tmp_path, monkeypatch):
    monkeypatch.setenv("VCOMPUTER_SIZE", "640x480")
    monkeypatch.setenv("VCOMPUTER_FONT", "16")
    result = _run(tmp_path, "predict")
    assert result["passed"] and result["code"] == 0 and result["comparable"], result
    assert result["endpoint"] == "program_end"
    assert result["before_frame"] == result["after_frame"] == 0
    assert result["before"] == PAIR and result["after"] == [16, 4, 7, 0, 17, 4, 8, 0]
    assert result["differences"] == [6] and not result["mismatches"]
    assert result["checked_sha256"] == hashlib.sha256((tmp_path / "main.py").read_bytes()).hexdigest()


@pytest.mark.parametrize("stage, index, color, source", [
    ("practice", 3, 12, "vc.poke(vc.VIDEO0 + 3, vc.BLUE)"),
    ("practice", 3, 12, "vc.poke16(vc.VIDEO0 + 2, vc.WHITE + 256 * vc.BLUE)"),
    ("practice", 3, 12, "vc.mem[vc.VIDEO0 + 3] = vc.BLUE"),
    ("practice", 3, 12, "vc.mem[vc.VIDEO0 + 2:vc.VIDEO0 + 4] = bytes([vc.WHITE, vc.BLUE])"),
    ("transfer", 7, 11, "vc.mem[vc.VIDEO0 + (2 * vc.cols() + 6) * 4 + 3] = vc.GREEN"),
])
def test_alternative_writes_produce_identical_observations(tmp_path, stage, index, color, source):
    result = _run(tmp_path, stage, source)
    assert result["passed"] and result["code"] == 0, result
    expected = PAIR.copy()
    expected[index] = color
    assert result["before"] == PAIR and result["after"] == expected
    assert result["differences"] == [index] and not result["mismatches"]


@pytest.mark.parametrize("stage, source, differences, wrong", [
    ("practice", "", [], [3]),
    ("practice", "vc.poke(vc.VIDEO0 + 7, vc.BLUE)", [7], [3, 7]),
    ("practice", "vc.poke(vc.VIDEO0 + 3, vc.BLUE)\nvc.poke16(vc.VIDEO0 + 4, ord('B'))", [3, 4, 5], [4, 5]),
    ("practice", "vc.poke(vc.VIDEO0 + 3, vc.BLUE)\nvc.poke(vc.VIDEO0 + 2, vc.RED)", [2, 3], [2]),
])
def test_only_the_requested_change_is_accepted(tmp_path, stage, source, differences, wrong):
    result = _run(tmp_path, stage, source)
    assert result["comparable"] and not result["passed"] and result["code"] == 1, result
    assert result["differences"] == differences and result["mismatches"] == wrong
    for index in wrong:
        assert f"Байт {index}" in result["details"]


@pytest.mark.parametrize("source,changed", [
    ("", []),
    ("vc.poke(vc.VIDEO0 + 275, vc.GREEN)", []),  # Ответ, показанный в dev4.
    ("vc.poke(vc.VIDEO0 + (2 * 40 + 6) * 4 + 3, vc.GREEN)", []),
    ("vc.poke(vc.VIDEO0 + 279, vc.GREEN)", [3]),
    ("vc.poke(vc.VIDEO0 + 282, vc.GREEN)", [6]),
])
def test_transfer_feedback_shows_actual_changes_without_identifying_the_answer(tmp_path, source, changed):
    result = _run(tmp_path, "transfer", source)
    assert result["comparable"] and not result["passed"] and result["code"] == 1
    assert result["differences"] == result["mismatches"] == changed
    feedback = result["message"] + result["details"]
    assert "пар" in feedback
    for answer in ("283", "10011B", "1048859", "7", "ожидалось 11"):
        assert answer not in feedback


@pytest.mark.parametrize("letter", ["А", "Б"])
@pytest.mark.parametrize("height", [8, 16])
def test_changed_letter_shape_invalidates_comparison_even_at_same_font_height(tmp_path, height, letter):
    (tmp_path / "vcomputer.toml").write_text(f"[computer]\nfont = {height}\n", encoding="utf-8")
    result = _run(tmp_path, "predict", (
        f"assert vc.peek(vc.TXT_FONT_H) == {height}\n"
        f"addr = vc.FONT{height} + vc.to_code('{letter}') * {height}\n"
        f"vc.mem[addr:addr+{height}] = bytes({height})"
    ))
    assert not result["comparable"] and not result["passed"] and result["code"] == 1, result
    assert "шрифт" in result["message"].lower() and f"«{letter}»" in result["message"]
    assert result["before"] == PAIR and result["after"] is None


def test_font_comparison_concerns_only_the_active_shapes_used_in_the_pair(tmp_path):
    result = _run(tmp_path, "predict", (
        "vc.poke(vc.FONT8 + vc.to_code('В') * 8, 255)\n"
        "vc.poke(vc.FONT16 + vc.to_code('Б') * 16, 255)"
    ))
    assert result["comparable"] and result["passed"], result


@pytest.mark.parametrize("change, reason", [
    ("vc.poke(vc.VID_SHOW, 1)", "VIDEO0"),
    ("vc.set_mode(vc.MODE_GFX)", "MODE_TEXT"),
    ("vc.set_mode(vc.MODE_TEXT, 256, 240)", "320×240"),
    ("vc.set_font(16)", "шрифт"),
    ("vc.set_color(vc.RED, 0, 0, 0)", "палитр"),
])
def test_incompatible_snapshots_have_no_invented_bytes_or_differences(tmp_path, change, reason):
    result = _run(tmp_path, "predict", change)
    assert not result["comparable"] and not result["passed"] and result["code"] == 1, result
    assert result["before"] == PAIR and result["after"] is None
    assert not result["differences"] and not result["mismatches"]
    assert reason.lower() in result["message"].lower()


def test_student_code_and_disk_are_isolated_and_the_checked_copy_is_identified(tmp_path):
    disk = tmp_path / "Личный диск"
    disk.mkdir()
    (tmp_path / "vcomputer.toml").write_text(f"[disk]\nroot = '{disk.as_posix()}'\n", encoding="utf-8")
    extra = (
        "from pathlib import Path\n"
        "assert not vc.disk.exists('test.txt')\n"
        "vc.disk.save_text('test.txt', 'ok')\n"
        "Path(__file__).write_text('raise RuntimeError()', encoding='utf-8')"
    )
    result = _run(tmp_path, "predict", extra)
    assert result["passed"], result
    assert not (disk / "test.txt").exists()
    assert not (tmp_path / "disk").exists()
    assert result == run_experiment("predict", tmp_path)


def test_execution_error_and_timeout_are_not_failed_predictions(tmp_path):
    error = _run(tmp_path, "predict", "raise ValueError('программа остановилась')")
    assert error["code"] == 2 and error["after"] is None and not error["comparable"]
    assert "main.py" in error["details"] and "ValueError" in error["details"]
    timeout = _run(tmp_path, "predict", "while True: pass", timeout=1)
    assert timeout["code"] == 3 and timeout["after"] is None and not timeout["comparable"]


def test_invalid_experiment_requests_are_rejected(tmp_path):
    with pytest.raises(LearningError):
        run_experiment("unknown", tmp_path)
    with pytest.raises(LearningError):
        run_experiment("practice", tmp_path, timeout=0)
    missing = run_experiment("practice", tmp_path)
    assert missing["code"] == 2 and missing["after"] is None and not missing["comparable"]
