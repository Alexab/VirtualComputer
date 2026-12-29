import pytest

from vcomputer.checking import check_task
from vcomputer.learning import LearningWorkspace
from tools.course_solutions import TRANSFER_SOLUTIONS


@pytest.mark.parametrize("unit_id, solution", TRANSFER_SOLUTIONS.items())
def test_transfer_task_accepts_new_conditions(tmp_path, unit_id, solution):
    workspace = LearningWorkspace(tmp_path / unit_id)
    unit = workspace.units[unit_id]
    folder, _ = workspace.create_project(unit_id, "adult")
    script = folder / "main.py"
    script.write_text(solution, encoding="utf-8")
    result = check_task(unit["transfer_task"], script, folder, timeout=15)
    assert result["passed"], (unit_id, result)


@pytest.mark.parametrize("unit_id", TRANSFER_SOLUTIONS)
def test_transfer_task_rejects_untouched_starter(tmp_path, unit_id):
    workspace = LearningWorkspace(tmp_path / unit_id)
    unit = workspace.units[unit_id]
    folder, _ = workspace.create_project(unit_id, "adult")
    result = check_task(unit["transfer_task"], folder / "main.py", folder, timeout=15)
    assert not result["passed"], (unit_id, result)


def test_each_practice_unit_has_a_separate_transfer_check(tmp_path):
    workspace = LearningWorkspace(tmp_path / "learn")
    from vcomputer.checking import _check_catalog
    from vcomputer.learning import _course_resource
    checks = _check_catalog()
    for unit in workspace.units.values():
        assert unit.get("version", 0) >= 1, unit["id"]
        assert unit.get("skills"), unit["id"]
        assert len(workspace.unit_view(unit["id"], "adult")["hints"]) == 3, unit["id"]
        assert unit.get("junior_intro") and unit.get("adult_intro"), unit["id"]
        _course_resource(unit["source"])
        _course_resource(unit["starter"])
        assert unit.get("task") in checks, unit["id"]
        if unit.get("check_level") == "transfer":
            assert unit["id"] == "lesson_17_project"
            assert unit.get("check_prompt"), unit["id"]
            continue
        assert unit.get("transfer_task"), unit["id"]
        assert unit.get("transfer_prompt"), unit["id"]
        assert unit["transfer_task"] in checks, unit["id"]


def test_practice_completes_before_transfer_and_only_transfer_confirms_mastery(tmp_path):
    workspace = LearningWorkspace(tmp_path / "learn")
    unit = workspace.units["python_01_start"]
    folder, _ = workspace.create_project(unit["id"], "adult")
    script = folder / "main.py"
    script.write_text('print("Привет, Виртуальный компьютер!")\n', encoding="utf-8")
    practice = check_task(unit["task"], script, folder)
    workspace.record_check(unit["id"], practice, "adult", script)

    progress = workspace.load_progress()
    assert unit["id"] in progress["completed"]
    assert unit["id"] not in progress["mastered"]
    view = workspace.unit_view(unit["id"], "adult")
    assert view["task"] == unit["transfer_task"]
    assert view["check_level"] == "transfer"

    script.write_text(TRANSFER_SOLUTIONS[unit["id"]], encoding="utf-8")
    transfer = check_task(view["task"], script, folder)
    workspace.record_check(unit["id"], transfer, "adult", script)
    progress = workspace.load_progress()
    assert unit["id"] in progress["mastered"]
    assert "python_run" in progress["mastered_skills"]
