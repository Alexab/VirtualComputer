"""Подтверждения привязаны к конкретной проверке, роли и версии."""

import json

import pytest

from vcomputer.experiment_tasks import spec
from vcomputer.learning import LearningError, LearningWorkspace, evidence
from vcomputer.learning.experiment import CourseExperiment, LetterExperiment


def _record(ws, unit, folder, *, transfer=False, track="junior", passed=True):
    task = unit["transfer_task" if transfer else "task"]
    result = {"passed": passed, "task_id": task, "run_id": f"run-{task}", "source_sha256": "a" * 64}
    ws.record_check(unit["id"], result, track, folder / "main.py")


def test_catalog_has_check_specific_skills_for_all_activities(tmp_path):
    ws = LearningWorkspace(tmp_path)
    names = ws._catalog_data["skill_names"].keys()
    for ident, unit in ws.units.items():
        if unit.get("transfer_task"):
            for stage in ("practice", "transfer"):
                assert set() < set(evidence.skills_for(ident, "lesson", stage)) <= names
        if unit.get("workshop_version"):
            assert not evidence.skills_for(ident, "workshop", "predict")
            for stage in ("practice", "transfer"):
                assert set() < set(evidence.skills_for(ident, "workshop", stage)) <= names


@pytest.mark.parametrize("ident,practice,transfer", [
    ("python_03_conditions", ["python_conditions"], ["python_conditions"]),
    ("python_06_lists", ["python_lists"], ["python_lists"]),
    ("lesson_02_symbols", ["text_video"], ["text_video"]),
    ("lesson_03_console", ["python_conditions"], ["python_conditions"]),
    ("lesson_04_pixel", ["pixel_video"], ["pixel_video"]),
    ("lesson_06_functions", ["drawing_functions", "memory_addressing"], ["drawing_functions"]),
    ("lesson_07_shapes", ["pixel_video"], ["pixel_video"]),
    ("lesson_14_game", ["pixel_video"], ["game_state", "keyboard_input"]),
    ("lab_02_ring_buffer", ["ring_buffers"], ["ring_buffers"]),
    ("lab_03_rle", ["binary_formats"], ["binary_formats"]),
    ("lab_05_pcm", ["audio_samples"], ["audio_samples"]),
    ("lab_06_vm", ["virtual_machines"], ["virtual_machines"]),
])
def test_only_the_checked_behavior_gets_credit(tmp_path, ident, practice, transfer):
    ws = LearningWorkspace(tmp_path)
    unit = ws.units[ident]
    folder, _ = ws.create_project(ident, "junior")
    _record(ws, unit, folder)
    progress = ws.load_progress()
    assert progress["practiced_skills"] == practice and not progress["mastered_skills"]
    _record(ws, unit, folder, transfer=True)
    progress = ws.load_progress()
    assert progress["mastered_skills"] == transfer
    rows = evidence.summary(progress, ws.units)
    assert {row["stage"]: row["skills"] for row in rows} == {"practice": practice, "transfer": transfer}
    assert all(row["language"] == "python" and row["version"] == unit["version"] for row in rows)


def test_hint_scope_and_attempt_switch_during_check(tmp_path):
    ws = LearningWorkspace(tmp_path)
    ident = "python_03_conditions"
    unit = ws.units[ident]
    original, _ = ws.create_project(ident, "junior")
    ws.record_hint(ident, "junior")
    payload = {"id": ident, "track": "junior", "script": str(original / "main.py"), "task": unit["task"]}
    ws.update_study(dict(payload, action="explain", previous="", text="Мой личный ответ"))
    ws.update_study(dict(payload, action="stage", stage="practice"))
    _record(ws, unit, original, passed=False)
    assert ws.load_progress()["unit_stages"]
    other, _ = ws.create_project(ident, "junior", fresh=True)
    _record(ws, unit, original)
    assert not ws.load_progress()["unit_stages"]
    _record(ws, unit, other)
    _record(ws, unit, other, transfer=True)
    ws.record_hint(ident, "junior")
    _record(ws, unit, other, transfer=True)
    rows = evidence.summary(LearningWorkspace(tmp_path).load_progress(), ws.units)
    assert "Мой личный ответ" not in json.dumps(rows, ensure_ascii=False)
    a = original.relative_to(ws.root).as_posix()
    b = other.relative_to(ws.root).as_posix()
    assert {(r["attempt_id"], r["stage"], r["assisted"], r["explained"]) for r in rows} == {
        (a, "practice", True, True), (b, "practice", False, False),
        (b, "transfer", False, False), (b, "transfer", True, False),
    }


def test_old_attempts_keep_their_own_version_and_unattributed_help(tmp_path):
    ws = LearningWorkspace(tmp_path)
    ident = "python_03_conditions"
    unit = ws.units[ident]
    folder, _ = ws.create_project(ident, "junior")
    data = ws.load_progress()
    data["mastered_skills"] = ["keyboard_input"]
    data["verified_files"]["junior:" + ident] = {
        "sha256": "f" * 64, "course_version": 1, "transfer": True,
        "hints_used": 3, "task_id": unit["transfer_task"],
    }
    ws.save_progress(data)
    _record(ws, unit, folder)
    data = ws.load_progress()
    current, old = evidence.summary(data, ws.units)
    assert old["previous_version"] and old["stage"] == "transfer" and old["assisted"] is None
    assert old["skills"] == [] and current["skills"] == ["python_conditions"]
    assert not current["previous_version"] and data["mastered_skills"] == ["keyboard_input"]


def test_unrelated_task_cannot_credit_a_different_lesson(tmp_path):
    ws = LearningWorkspace(tmp_path)
    ident = "lesson_11_keyboard"
    folder, _ = ws.create_project(ident, "junior")
    task = ws.units["python_03_conditions"]["transfer_task"]
    with pytest.raises(LearningError, match="другому заданию"):
        ws.record_check(ident, {"task_id": task, "passed": True}, "junior", folder / "main.py")
    assert not evidence.summary(ws.load_progress(), ws.units)
    assert not ws.load_progress()["completed"]


def _act(workshop, view, action, **changes):
    return workshop.action(dict(track=view["track"], attempt_id=view["attempt_id"], action=action,
                                sha256=view["sha256"], prediction="unknown", **changes))


def test_success_is_preserved_if_new_code_fails_or_hints_are_opened_later(tmp_path):
    ws = LearningWorkspace(tmp_path)
    ident = "python_01_start"
    workshop = CourseExperiment(ws, ident)
    view = _act(workshop, workshop.view("adult"), "open")
    view = _act(workshop, view, "predict")
    view = _act(workshop, view, "run", code=view["code"])
    view = _act(workshop, view, "next")
    solution = spec(ident, "adult", "practice", 0)["solution"]
    view = _act(workshop, view, "run", code=solution)
    first = view["result"]["run_id"]
    for _ in range(3):
        view = _act(workshop, view, "hint")
    view = _act(workshop, view, "run", code="pass")
    assert not view["result"]["passed"]
    prediction, practice = evidence.summary(ws.load_progress(), ws.units)
    assert prediction["skills"] == [] and prediction["stage"] == "predict"
    assert practice["run_id"] == first and not practice["assisted"]
    assert practice["track"] == "adult" and practice["attempt_id"] == view["attempt_id"]
    view = _act(workshop, view, "run", code=solution)
    view = _act(workshop, view, "next")
    _act(workshop, view, "run", code=spec(ident, "adult", "transfer", 0)["solution"])
    data = ws.load_progress()
    rows = evidence.summary(data, ws.units)
    assert any(row["full_solution"] and row["hints_used"] == 3 and row["assisted"] for row in rows)
    assert any(row["stage"] == "transfer" and not row["assisted"] for row in rows)
    assert all(row["source"] == "workshop" for row in rows)
    assert not data["completed"] and not data["mastered"]


def test_letter_archive_does_not_infer_a_successful_run_from_the_last_result(tmp_path):
    ws = LearningWorkspace(tmp_path)
    workshop = LetterExperiment(ws)
    old = {"stage": "transfer", "result_id": "later-failure", "passed": True, "version": 1}
    data = {"experiments": {workshop.ident: {
        "version": workshop.version, "routes": {}, "completed": ["practice"],
        "history": [{"version": 1, "routes": {"junior": {"attempts": {"old": old}}}}],
    }}}
    row, = evidence.summary(data, ws.units)
    assert row["source"] == "experiment" and row["id"] == "lesson_01_memory"
    assert row["previous_version"] and row["run_id"] is None and row["assisted"] is None
    assert evidence.skills_for(row["id"], "experiment", "transfer") == ["memory_addressing"]


def test_project_roles_and_updated_portfolio_are_separate(tmp_path):
    ws = LearningWorkspace(tmp_path)
    ident = "lesson_17_project"
    unit = ws.units[ident]
    folder, _ = ws.create_project(ident, "junior")
    _record(ws, unit, folder)
    data = ws.load_progress()
    path = folder.relative_to(ws.root).as_posix()
    data["project_reviews"] = {path + ":" + "a" * 64: {"source": "self", "project": path, "track": "junior"}}
    data["project_assessments"] = [
        {"project_id": "other", "title": "Проект", "skill_id": "text_video", "changed": True},
    ]
    readiness, review, portfolio = evidence.summary(data, ws.units)
    assert readiness["stage"] == "technical" and readiness["skills"] == []
    assert review["source"] == "self" and review["skills"] == ["independent_project"]
    assert review["version"] == readiness["version"]
    assert portfolio["changed"] and portfolio["stage"] == "applied" and portfolio["language"] is None
    assert evidence.skills_for(ident, "workshop", "transfer") == ["keyboard_input"]
    assert not data["mastered_skills"] and not data["practiced_skills"]
