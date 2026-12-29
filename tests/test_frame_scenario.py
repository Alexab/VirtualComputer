"""Проверка событий клавиатуры на границах виртуальных кадров одного запуска."""

import hashlib

import pytest

import vcomputer as vc
from vcomputer.checking import check_frame_scenario
from vcomputer.learning import LearningError


BACKGROUND = vc.VIDEO0 + 3
FRAMES = [
    {"keys": [], "expected": 0},
    {"keys": [vc.KEY_SPACE], "expected": 1},
    {"keys": [vc.KEY_SPACE], "expected": 1},
    {"keys": [], "expected": 0},
    {"keys": [vc.KEY_A], "expected": 0},
]
PROGRAM = """\
while vc.running():
    vc.mem[vc.VIDEO0 + 3] = int(vc.key_down(vc.KEY_SPACE))
    vc.vsync()
"""


def _check(tmp_path, source, frames=FRAMES, **kwargs):
    script = tmp_path / "main.py"
    script.write_text("import vcomputer as vc\n" + source, encoding="utf-8")
    return check_frame_scenario(script, tmp_path, frames, **kwargs)


def test_repeated_scenario_replays_edges_and_holding_inside_one_process(tmp_path):
    source = """\
events = [None, (vc.KEY_SPACE, True), None, (vc.KEY_SPACE, False), (vc.KEY_A, True)]
for index, expected in enumerate(events):
    assert vc.frames() == index
    assert vc.millis() == index * 1000 // 60
    assert vc.read_key() == expected
    assert vc.read_key() is None
    vc.poke(vc.VIDEO0 + 3, int(vc.key_down(vc.KEY_SPACE)))
    vc.vsync()
"""
    first = _check(tmp_path, source)
    assert first["passed"] and first["code"] == 0, first
    assert first == _check(tmp_path, source)
    assert [row["actual"] for row in first["observations"]] == [0, 1, 1, 0, 0]
    assert first["frames"] == len(FRAMES) and first["final"]["actual"] == 0
    assert not first["diagnostics"] and not first["total_mismatches"]


def test_direct_writes_follow_changed_timing_including_input_zero(tmp_path):
    assert _check(tmp_path, PROGRAM)["passed"]
    shifted = [FRAMES[1], FRAMES[2], FRAMES[3], FRAMES[0], FRAMES[4]]
    result = _check(tmp_path, PROGRAM, shifted)
    assert result["passed"], result
    assert [row["actual"] for row in result["observations"]] == [1, 1, 0, 0, 0]


@pytest.mark.parametrize("expression, wrong, clue", [
    ("0", [1, 2], "нажатие"),
    ("int(vc.read_key() == (vc.KEY_SPACE, True))", [2], "удержание"),
    ("int(vc.frames() >= 1)", [3, 4], "отпускание"),
    ("int(vc.key_down(vc.KEY_SPACE) or vc.key_down(vc.KEY_A))", [4], "A"),
])
def test_each_discrepancy_has_frame_input_address_expected_and_actual(tmp_path, expression, wrong, clue):
    result = _check(tmp_path, PROGRAM.replace("int(vc.key_down(vc.KEY_SPACE))", expression))
    assert not result["passed"] and result["code"] == 1, result
    assert [row["frame"] for row in result["diagnostics"]] == wrong
    assert result["total_mismatches"] == len(wrong)
    row = result["diagnostics"][0]
    assert row["address"] == BACKGROUND and row["keys"] == FRAMES[wrong[0]]["keys"]
    assert row["expected"] == FRAMES[wrong[0]]["expected"]
    assert row["actual"] == 1 - row["expected"]
    assert clue in row["input"] and clue in result["message"]
    assert f"Кадр {wrong[0]}" in result["message"] and "0x100003" in result["message"]


def test_early_exit_cannot_replace_the_last_frame_with_a_matching_final_byte(tmp_path):
    result = _check(tmp_path, PROGRAM.replace("while vc.running():", "for _ in range(4):"))
    assert result["code"] == 1 and result["frames"] == 4, result
    assert result["final"]["actual"] == 0 and result["total_mismatches"] == 1
    row = result["diagnostics"][0]
    assert row["frame"] == 4 and row["expected"] == 0
    assert row["source"] is None and row["actual"] is None
    assert "пропущен" in result["message"]


def test_explicit_final_read_accepts_a_program_that_ends_without_vsync(tmp_path):
    frames = [FRAMES[0], {**FRAMES[1], "endpoint": "end"}]
    result = _check(tmp_path, "vc.vsync()\nvc.mem[vc.VIDEO0 + 3] = int(vc.key_down(vc.KEY_SPACE))", frames)
    assert result["passed"] and result["frames"] == 1, result
    assert [row["source"] for row in result["observations"]] == ["vsync", "end"]
    assert result["final"] == {"frame": 1, "address": BACKGROUND, "actual": 1}


def test_final_byte_at_another_address_and_disk_isolation_without_vsync(tmp_path):
    result = _check(tmp_path, """\
from pathlib import Path
vc.disk.save_text('test.txt', 'ok')
vc.mem[vc.VIDEO0 + 6] = int(vc.key_down(vc.KEY_SPACE))
Path(__file__).write_text('pass', encoding='utf-8')
""", [FRAMES[1]], address=vc.VIDEO0 + 6)
    assert result["passed"] and result["frames"] == 0, result
    assert result["observations"][0]["source"] == "end"
    assert result["final"]["address"] == vc.VIDEO0 + 6
    assert result["checked_sha256"] == hashlib.sha256((tmp_path / "main.py").read_bytes()).hexdigest()
    assert not (tmp_path / "disk" / "test.txt").exists()


def test_neighbors_are_checked_even_if_repaired_by_the_next_frame(tmp_path):
    source = """\
while vc.running():
    background = int(vc.key_down(vc.KEY_SPACE))
    right = 0 if vc.frames() == 2 else 17
    vc.mem[vc.VIDEO0 + 2 : vc.VIDEO0 + 5] = bytes([7, background, right])
    vc.vsync()
"""
    neighbors = {BACKGROUND + 1: 17, BACKGROUND - 1: 7}
    result = _check(tmp_path, source, preserve=neighbors)
    assert result["code"] == 1 and result["total_mismatches"] == 1, result
    assert [row["actual"] for row in result["observations"]] == [0, 1, 1, 0, 0]
    assert result["observations"][-1]["preserved"] == [
        {"address": BACKGROUND - 1, "expected": 7, "actual": 7},
        {"address": BACKGROUND + 1, "expected": 17, "actual": 17},
    ]
    error = result["diagnostics"][0]
    assert error["source"] == "vsync" and error["frame"] == 2
    assert error["address"] == BACKGROUND + 1 and error["actual"] == 0 and error["expected"] == 17
    assert "удержание" in result["message"] and "0x100004" in result["message"]
    assert _check(tmp_path, source.replace("0 if vc.frames() == 2 else 17", "17"), preserve=neighbors)["passed"]
    default = _check(tmp_path, source)
    assert default["passed"] and "preserved" not in default["observations"][0]


@pytest.mark.parametrize("with_vsync", [False, True])
def test_neighbors_are_observed_on_program_end_even_without_a_final_vsync(tmp_path, with_vsync):
    frames = [FRAMES[0], {**FRAMES[1], "endpoint": "end"}] if with_vsync else [FRAMES[1]]
    source = "vc.poke(vc.VIDEO0 + 4, 17)\n"
    if with_vsync:
        source += "vc.poke(vc.VIDEO0 + 3, 0)\nvc.vsync()\n"
    source += "vc.poke16(vc.VIDEO0 + 3, int(vc.key_down(vc.KEY_SPACE)))"
    result = _check(tmp_path, source, frames, preserve={BACKGROUND + 1: 17})
    assert result["code"] == 1 and result["total_mismatches"] == 1, result
    assert result["observations"][-1]["actual"] == 1
    error = result["diagnostics"][0]
    assert error["source"] == "end" and error["frame"] == len(frames) - 1
    assert error["address"] == BACKGROUND + 1 and error["actual"] == 0 and error["expected"] == 17
    assert _check(tmp_path, source.replace("poke16", "poke"), frames, preserve={BACKGROUND + 1: 17})["passed"]


def test_missing_frame_does_not_forge_zero_neighbor_or_use_final_value(tmp_path):
    result = _check(tmp_path, "vc.mem[vc.VIDEO0 + 4] = 0", FRAMES[:2], preserve={BACKGROUND + 1: 0})
    assert result["code"] == 1 and result["total_mismatches"] == 4, result
    assert all(row["preserved"][0]["actual"] is None for row in result["observations"])
    assert all(error["source"] is None and error["actual"] is None for error in result["diagnostics"])


@pytest.mark.parametrize("preserve", [
    [], {BACKGROUND: 0}, {-1: 0}, {vc.MEM_SIZE: 0}, {False: 0},
    {0: -1}, {0: 256}, {0: True},
])
def test_invalid_neighbors_rejected_before_launch(tmp_path, preserve):
    with pytest.raises(LearningError, match="соседн|Основной адрес|Ожидается байт"):
        check_frame_scenario(tmp_path / "main.py", tmp_path, FRAMES, preserve=preserve)


def test_timeout_and_exception_remain_distinct_from_a_missing_frame(tmp_path):
    assert _check(tmp_path, "while True: pass", timeout=0.2)["code"] == 3
    result = _check(tmp_path, "raise ValueError('ошибка')")
    assert result["code"] == 2 and "ValueError" in result["details"]


@pytest.mark.parametrize("frames, address", [
    ([], BACKGROUND),
    (FRAMES, vc.MEM_SIZE),
    ([{"keys": [256], "expected": 0}], BACKGROUND),
    ([{"keys": [], "expected": -1}], BACKGROUND),
    ([{**FRAMES[0], "endpoint": "end"}, FRAMES[1]], BACKGROUND),
])
def test_invalid_timeline_is_rejected_before_launch(tmp_path, frames, address):
    with pytest.raises(LearningError):
        check_frame_scenario(tmp_path / "main.py", tmp_path, frames, address=address)
