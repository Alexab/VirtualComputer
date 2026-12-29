"""Проверки 0.1.2 после обновления с предыдущей версии курса."""

import hashlib

import pytest

from vcomputer.checking import check_task
from vcomputer.learning import LearningService, LearningWorkspace


@pytest.mark.parametrize("ident", ["lesson_08_sprites", "lesson_14_game"])
def test_updated_device_assignment_keeps_the_previous_program(tmp_path, ident):
    ws = LearningWorkspace(tmp_path)
    unit = ws.units[ident]
    folder, _ = ws.create_project(ident, "junior")
    script = folder / "main.py"
    previous_source = script.read_bytes() + "# Работа ученика из прежней версии\n".encode()
    script.write_bytes(previous_source)
    ws.record_check(ident, {"task_id": unit["task"], "passed": True}, "junior", script)
    old = ws.load_progress()
    old["verified_files"]["junior:" + ident]["course_version"] = 2
    ws.save_progress(old)

    updated = LearningWorkspace(tmp_path)
    view = updated.unit_view(ident, "junior")
    assert view["previous_version"] and not view["file_changed"]
    assert view["task"] == unit["task"]
    assert updated.create_project(ident, "junior")[0] == folder
    assert script.read_bytes() == previous_source


@pytest.mark.parametrize("unit_id, program", [
    ("python_01_start", 'print("Привет, Виртуальный компьютер! Ещё одна фраза")'),
    ("python_01_start", 'print("Лишняя строка")\nprint("Привет, Виртуальный компьютер!")'),
    ("python_04_loops", 'print("Шаг 7")'),
    ("python_04_loops", 'for n in range(int(input()) + 1): print("Шаг", n)'),
    ("python_04_loops", 'for n in reversed(range(int(input()))): print("Шаг", n)'),
])
def test_output_must_match_the_assignment(tmp_path, unit_id, program):
    ws = LearningWorkspace(tmp_path)
    folder, _ = ws.create_project(unit_id, "adult")
    script = folder / "main.py"
    script.write_text(program, encoding="utf-8")
    result = check_task(ws.units[unit_id]["task"], script, folder)
    assert result["code"] == 1 and not result["passed"], result


@pytest.mark.parametrize("transfer", [False, True])
def test_updated_check_retains_progress_and_rechecks_the_right_task(tmp_path, transfer):
    ws = LearningWorkspace(tmp_path)
    ident = "python_01_start"
    unit = ws.units[ident]
    folder, _ = ws.create_project(ident, "junior")
    script = folder / "main.py"
    task = unit["transfer_task" if transfer else "task"]
    text = "Сегодня я написал свою программу!" if transfer else "Привет, Виртуальный компьютер!"
    script.write_text(f'print("{text}")', encoding="utf-8")
    ws.record_check(ident, {"task_id": task, "passed": True}, "junior", script)
    old = ws.load_progress()
    old["verified_files"]["junior:" + ident]["course_version"] = 1
    ws.save_progress(old)

    ws = LearningWorkspace(tmp_path)
    view = ws.unit_view(ident, "junior")
    assert view["previous_version"] and not view["file_changed"]
    assert view["task"] == task
    listed = next(row for row in ws.list_units("junior") if row["id"] == ident)
    assert listed["task"] == task and listed["completed"]
    assert listed["mastered"] == transfer
    result = LearningService(ws)._run_unit_check(ident, "junior")
    assert result["passed"] and result["task_id"] == task
    updated = ws.unit_view(ident, "junior")
    assert updated["task"] == unit["transfer_task"]
    assert not updated["changed_after_check"]
    assert old["achievements"] == ws.load_progress()["achievements"]


def test_edit_between_execution_and_recording_is_not_certified(tmp_path):
    ws = LearningWorkspace(tmp_path)
    ident = "python_01_start"
    folder, _ = ws.create_project(ident, "junior")
    script = folder / "main.py"
    script.write_text('print("Привет, Виртуальный компьютер!")', encoding="utf-8")
    original = script.read_bytes()
    result = check_task(ws.units[ident]["task"], script, folder)
    assert result["passed"]
    script.write_text('print("Изменено")', encoding="utf-8")
    ws.record_check(ident, result, "junior", script)
    view = ws.unit_view(ident, "junior")
    assert view["verified_sha256"] == hashlib.sha256(original).hexdigest()
    assert view["file_changed"] and not view["previous_version"]
    script.write_bytes(original)
    assert not ws.unit_view(ident, "junior")["changed_after_check"]
