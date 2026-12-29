"""Регрессионная проверка честности переноса (аналог test_learn_transfer_regression в SmarTrain):
эталонное решение практики обязано пройти практику и НЕ пройти проверку переноса без правок."""

import pytest

from vcomputer.checking import check_task
from vcomputer.learning import LearningWorkspace
from tools.course_solutions import PRACTICE_SOLUTIONS


@pytest.mark.parametrize("unit_id, code", PRACTICE_SOLUTIONS.items())
def test_practice_solution_passes_practice_and_fails_transfer(tmp_path, unit_id, code):
    ws = LearningWorkspace(tmp_path / unit_id)
    unit = ws.units[unit_id]
    folder, _ = ws.create_project(unit_id, "adult")
    script = folder / "main.py"
    script.write_text(code, encoding="utf-8")

    practice = check_task(unit["task"], script, folder, timeout=15)
    assert practice["passed"] and practice["code"] == 0, f"{unit_id} practice failed: {practice}"

    transfer = check_task(unit["transfer_task"], script, folder, timeout=15)
    assert not transfer["passed"] and transfer["code"] == 1, (
        f"{unit_id}: ожидалось невыполненное условие {unit['transfer_task']}, получено {transfer}"
    )
