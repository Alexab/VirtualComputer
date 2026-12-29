"""Шесть опытов Python через штатный исполнитель и контрольные наблюдения."""

import json

import pytest

from vcomputer.experiment_tasks import execute, spec
from vcomputer.learning import LearningError
from vcomputer.python_experiments import UNITS, observe


def _run(folder, task, code):
    (folder / "main.py").write_text(code, encoding="utf-8")
    result = execute(task, folder)
    json.dumps(result, ensure_ascii=False, allow_nan=False)
    for row in result["rows"]:
        assert all(isinstance(row[k], str) for k in ("label", "before", "after", "note"))
        assert type(row["ok"]) is bool and (row["ok"] or row["note"])
    return result


@pytest.mark.parametrize("unit", UNITS)
@pytest.mark.parametrize("stage", ["predict", "practice", "transfer"])
def test_routes_share_code_and_tests_with_distinct_presentations(unit, stage):
    junior = spec(unit, "junior", stage)
    adult = spec(unit, "adult", stage)
    assert junior["unit_id"] == adult["unit_id"] == unit
    for field in ("title", "instruction", "explanation"):
        assert junior[field] and adult[field] and junior[field] != adult[field]
    for field in ("code", "solution", "cases"):
        assert junior[field] and junior[field] == adult[field]
    for task in (junior, adult):
        assert task["challenge"] and task["question"]
        assert 2 <= len(set(task["options"])) == len(task["options"]) <= 4
        assert 0 <= task["answer"] < len(task["options"])
        if stage == "practice":
            assert len(task["hints"]) == 3
            assert all(task["solution"] not in hint for hint in task["hints"][:2])
            assert task["solution"] in task["hints"][2]
        else:
            assert not task["hints"]
    if stage == "transfer":
        other = spec(unit, "junior", "transfer", 1)
        assert other["instruction"] != junior["instruction"]
        assert other["cases"] != junior["cases"]
        assert other["solution"] != junior["solution"]


@pytest.mark.parametrize("unit", UNITS)
@pytest.mark.parametrize("stage", ["predict", "practice", "transfer"])
def test_examples_pass_and_unedited_exercises_do_not(tmp_path, unit, stage):
    task = spec(unit, "junior", stage, 1)
    result = _run(tmp_path, task, task["solution"])
    assert result["passed"] and result["code"] == 0 and result["rows"], result
    assert all(row["ok"] for row in result["rows"])
    if stage == "predict":
        assert task["solution"] == task["code"]
    else:
        starter = _run(tmp_path, task, task["code"])
        assert not starter["passed"] and starter["code"] == 1, starter
        assert any(not row["ok"] for row in starter["rows"])


@pytest.mark.parametrize("unit", UNITS)
def test_practice_solution_fails_under_changed_conditions(tmp_path, unit):
    task = spec(unit, "adult", "transfer", 0)
    code = spec(unit, "adult", "practice")["solution"]
    result = _run(tmp_path, task, code)
    assert result["code"] == 1 and not result["passed"], result


def test_first_difference_counts_characters_and_reports_syntax_line(tmp_path):
    task = spec(UNITS[0], "junior", "practice")
    wrong = _run(tmp_path, task, task["solution"].replace("Пуск!", "Пуск !"))
    assert wrong["code"] == 1
    diff = wrong["rows"][-1]
    assert diff["label"] == "Строка 2, знак 5"
    assert diff["before"] == "«!»" and diff["after"] == "Пробел"
    broken = _run(tmp_path, task, task["solution"].replace('Пуск!"', "Пуск!"))
    assert broken["code"] == 2 and "SyntaxError" in broken["details"]
    assert "line 2" in broken["details"]


def test_card_rejects_text_even_when_output_looks_correct(tmp_path):
    task = spec(UNITS[1], "adult", "transfer", 2)
    code = task["solution"].replace("print(total)", "total = str(total)\nprint(total)")
    result = _run(tmp_path, task, code)
    assert result["code"] == 1 and all("целое число" in row["note"] for row in result["rows"])


def test_gate_checks_both_sides_equality_and_invalid_input(tmp_path):
    task = spec(UNITS[2], "junior", "transfer", 3)
    wrong = task["solution"].replace(" > ", " >= ")
    result = _run(tmp_path, task, wrong)
    assert result["code"] == 1 and [r["ok"] for r in result["rows"]] == [True, False, True, True]
    assert result["rows"][-1]["after"] == "Нужно число"


def test_pattern_rejects_print_after_early_exit_with_correct_regular_steps(tmp_path):
    task = spec(UNITS[3], "adult", "transfer", 0)
    broken = task["solution"].replace("break", "pass")
    result = _run(tmp_path, task, broken)
    assert result["code"] == 1
    assert all(row["ok"] for row in result["rows"][:5])
    assert "Лимит 0" == result["rows"][4]["label"]
    assert any("стоп" in r["before"] and not r["ok"] for r in result["rows"])


def test_function_checks_side_effects_and_repeated_call(tmp_path):
    task = spec(UNITS[4], "junior", "practice")
    noisy = task["solution"].replace("    return", "    print(width)\n    return")
    result = _run(tmp_path, task, noisy)
    assert result["code"] == 1 and all("печатает" in row["note"] for row in result["rows"])
    assert result["rows"][0]["before"] == result["rows"][-1]["before"]


def test_list_requires_every_other_color_to_survive_and_accepts_negative_index(tmp_path):
    task = spec(UNITS[5], "adult", "transfer", 0)
    good = _run(tmp_path, task, task["solution"].replace("len(row) - 1", "-1"))
    assert good["passed"]
    wrong = _run(tmp_path, task, "def paint(row):\n    return [10] * len(row)\n")
    assert wrong["code"] == 1 and [row["ok"] for row in wrong["rows"]] == [False, True, False, False]


def test_text_observation_marks_missing_final_newline():
    case = spec(UNITS[0], "adult", "practice")["cases"][0]
    rows = observe(case, {"stdout": case["expected"].removesuffix("\n")})
    assert rows[-1]["before"] == "Перевод строки" and rows[-1]["after"] == "Конец вывода"


@pytest.mark.parametrize(("unit", "track", "stage", "variant"), [
    ("unknown", "adult", "predict", 0), (UNITS[0], "unknown", "predict", 0),
    (UNITS[0], "adult", "unknown", 0), (UNITS[0], "junior", "transfer", -1),
    (UNITS[0], "junior", "transfer", True),
])
def test_bad_request_is_rejected(unit, track, stage, variant):
    with pytest.raises(LearningError):
        spec(unit, track, stage, variant)
