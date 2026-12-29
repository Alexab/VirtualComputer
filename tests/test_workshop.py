"""Опыты курса используют общую историю запусков и независимые задания."""

import json

import pytest

from vcomputer.experiment_tasks import spec
from vcomputer.learning import LearningError, LearningService, LearningWorkspace
from vcomputer.learning.experiment import ExperimentConflict
from vcomputer.project_exchange import ProjectError, _compatible_version


def _act(workshop, view, action, **kwargs):
    return workshop.action(dict(track=view["track"], attempt_id=view["attempt_id"], action=action, **kwargs))


def test_preview_numbers_refer_only_to_the_five_local_prototypes():
    for version in range(1, 6):
        assert _compatible_version(f"0.2.0.dev{version}") == "0.1.2"
    for version in ("0.2.0.dev6", "0.2.0", "0.3.0"):
        with pytest.raises(ProjectError):
            _compatible_version(version)


def test_workshop_catalog_and_private_answers(tmp_path):
    service = LearningService(LearningWorkspace(tmp_path))
    for track in ("junior", "adult"):
        ids = [row["id"] for row in service.workspace.list_units(track) if row["workshop"]]
        assert len(ids) == 28 and "lesson_01_memory" not in ids
        for unit in ids:
            workshop = service.workshop(unit)
            view = workshop.view(track)
            assert view["question"] and len(view["options"]) >= 2 and view["stage"] == "predict"
            assert not {"solution", "cases", "answer", "explanation"} & view.keys()
            assert view["hints"] == [] and view["completed"] == []
            json.dumps(view)
    with pytest.raises(LearningError):
        service.workshop("../unit")


def test_real_prediction_practice_and_transfer_survive_reload(tmp_path):
    root = tmp_path / "Новый ученик"
    ws = LearningWorkspace(root)
    task = "lesson_04_pixel"
    workshop = LearningService(ws).workshop(task)
    view = _act(workshop, workshop.view("junior"), "open")
    with pytest.raises(LearningError):
        _act(workshop, view, "run", code=view["code"], sha256=view["sha256"])
    view = _act(workshop, view, "predict", prediction="unknown")
    with pytest.raises(LearningError):
        _act(workshop, view, "run", prediction="unknown", code="pass", sha256=view["sha256"])
    view = _act(workshop, view, "run", prediction="unknown", code=view["code"], sha256=view["sha256"])
    assert view["result"]["passed"] and view["result"]["rows"] and view["explanation"]
    view = _act(workshop, view, "next")
    assert view["stage"] == "practice"
    with pytest.raises(LearningError):
        _act(workshop, view, "next")
    for count in (1, 2, 3):
        view = _act(workshop, view, "hint")
        assert len(view["hints"]) == count
    with pytest.raises(ExperimentConflict):
        _act(workshop, view, "save", sha256="stale", code="pass")
    for stage in ("practice", "transfer"):
        solution = spec(task, "junior", stage, 0)["solution"]
        view = _act(workshop, view, "run", code=solution, sha256=view["sha256"])
        assert view["result"]["passed"], view["result"]
        if stage == "practice":
            view = _act(workshop, view, "next")
            assert view["hints_used"] == 0
    first = view["attempt_id"]
    view = _act(workshop, view, "retry")
    assert view["variant"] == 1 and not view["result"]
    workshop = LearningService(LearningWorkspace(root)).workshop(task)
    again = _act(workshop, view, "select", target_id=first)
    assert again["code"] == solution and again["result"]["passed"]
    adult = workshop.view("adult")
    assert adult["completed"] == ["predict", "practice", "transfer"] and not adult["attempts"]
    assert not ws.load_progress()["completed"]
