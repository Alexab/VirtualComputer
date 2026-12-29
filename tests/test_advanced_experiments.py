"""Опыты основной части курса и лабораторий через штатный исполнитель."""

import json

import pytest

from vcomputer.advanced_experiments import UNITS
from vcomputer.experiment_tasks import execute, spec
from vcomputer.learning import LearningError


def _run(folder, task, code, expected):
    (folder / "main.py").write_text(code, encoding="utf-8")
    result = execute(task, folder)
    json.dumps(result, ensure_ascii=False, allow_nan=False)
    assert result["code"] == expected and result["passed"] == (expected == 0), result
    assert result["rows"] and all(row["ok"] for row in result["rows"]) == result["passed"]
    for row in result["rows"]:
        assert all(isinstance(row[k], str) for k in ("label", "before", "after", "note"))
        assert type(row["ok"]) is bool and (row["ok"] or row["note"])
    return result["rows"]


@pytest.mark.parametrize("unit", UNITS)
@pytest.mark.parametrize("stage", ["predict", "practice", "transfer"])
def test_routes_and_variants(unit, stage):
    junior = spec(unit, "junior", stage)
    adult = spec(unit, "adult", stage)
    for task in (junior, adult):
        assert task["unit_id"] == unit
        assert all(task[k] for k in ("instruction", "title", "explanation", "question", "challenge"))
        assert 2 <= len(set(task["options"])) == len(task["options"]) <= 4
        assert 0 <= task["answer"] < len(task["options"])
        if stage == "practice":
            assert len(task["hints"]) == 3
            assert all(task["solution"] not in hint for hint in task["hints"][:2])
            assert task["solution"] in task["hints"][2]
        else:
            assert not task["hints"]
    for field in ("instruction", "title", "explanation"):
        assert junior[field] != adult[field]
    for field in ("solution", "code", "cases"):
        assert junior[field] and junior[field] == adult[field]
    if stage == "transfer":
        other = spec(unit, "junior", stage, 1)
        assert other["instruction"] != junior["instruction"]
        assert other["cases"] != junior["cases"]
        for n in (0, 1, 2, 19, 88, 125):
            variant = spec(unit, "junior", stage, n)
            for k in ("solution", "code"):
                compile(variant[k], "main.py", "exec")


@pytest.mark.parametrize("unit", UNITS)
@pytest.mark.parametrize("stage", ["predict", "practice", "transfer"])
def test_examples_pass_and_starters_need_work(tmp_path, unit, stage):
    task = spec(unit, "junior", stage, 1)
    _run(tmp_path, task, task["solution"], 0)
    if stage == "predict":
        assert task["solution"] == task["code"]
    else:
        _run(tmp_path, task, task["code"], 1)


@pytest.mark.parametrize("unit", UNITS)
def test_practice_code_does_not_pass_transfer(tmp_path, unit):
    task = spec(unit, "adult", "transfer")
    old = spec(unit, "adult", "practice")
    _run(tmp_path, task, old["solution"], 1)


@pytest.mark.parametrize("track,step,variant", [("x", "predict", 0), ("adult", "-", 0),
                                                ("junior", "transfer", -1), ("junior", "practice", True)])
def test_bad_request(track, step, variant):
    with pytest.raises(LearningError):
        spec("lesson_06_functions", track, step, variant)


@pytest.mark.parametrize("unit,before,after,bad_label", [
    ("lesson_09_animation", "    vc.gfx.clear(vc.BLACK)", "    pass", "Положение 2"),
    ("lesson_10_pages", "vc.vsync()", "vc.mem[vc.VID_SHOW] = 1\nvc.vsync()", "Кадр 2"),
    ("lesson_14_game", "if restart:", "if False:", "Позиция, очки, конец"),
    ("lab_06_vm", "pc += 1", "pc += 4", "Вызов 1, pc"),
    ("lab_05_pcm", "64, 192", "192, 64", "Отсчёты"),
])
def test_observations_pinpoint_a_single_mistake(tmp_path, unit, before, after, bad_label):
    task = spec(unit, "adult", "practice")
    rows = _run(tmp_path, task, task["solution"].replace(before, after), 1)
    assert any(r["label"] == bad_label and not r["ok"] for r in rows), rows


def test_record_cases_only_modify_the_test_disk(tmp_path):
    file = tmp_path / "disk" / "score.txt"
    file.parent.mkdir()
    file.write_bytes(b"999")
    task = spec("lesson_16_files", "adult", "practice")
    rows = _run(tmp_path, task, task["solution"], 0)
    assert rows[2]["after"] == "7 7"
    assert rows[-2]["after"] == "0 1"
    assert file.read_bytes() == b"999"
