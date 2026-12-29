"""Зачёт после обновления проверяется повторным чтением учебной папки."""

import json
import shutil

import pytest

from tools import verify_learning_upgrade as upgrade
from vcomputer.learning import LearningWorkspace


@pytest.fixture(scope="module")
def prepared(tmp_path_factory):
    root = tmp_path_factory.mktemp("upgrade") / "Начальная папка"
    upgrade.prepare(root)
    return root


@pytest.fixture
def previous_workspace(tmp_path, prepared):
    root = shutil.copytree(prepared, tmp_path / "Работы ученика")
    manifest = root / "before.json"
    state = json.loads(manifest.read_text(encoding="utf-8"))
    state["version"] = "0.1.2.dev1"
    # В ранней сборке 0.1.2 сохранялся только отпечаток main.py.
    # Условия уже были версии 2, а в 0.1.1 ещё версии 1.
    workspace = LearningWorkspace(root)
    progress = workspace.load_progress()
    progress["verified_files"] = state["verified_files"]
    for record in progress["verified_files"].values():
        for key in list(record):
            if key not in ("sha256", "course_version", "task_id", "checked_at"):
                del record[key]
    workspace.save_progress(progress)
    manifest.write_text(json.dumps(state), encoding="utf-8")
    return root


@pytest.mark.parametrize("old_conditions", [True, False])
def test_recheck_persists_when_course_version_changes_or_stays_the_same(previous_workspace, old_conditions):
    root = previous_workspace
    manifest = root / "before.json"
    state = json.loads(manifest.read_text(encoding="utf-8"))
    old = LearningWorkspace(root)
    if old_conditions:
        state["version"] = "0.1.1"
        state["verified_files"][upgrade.KEY]["course_version"] = 1
        data = old.load_progress()
        data["verified_files"] = state["verified_files"]
        old.save_progress(data)
        manifest.write_text(json.dumps(state), encoding="utf-8")
    assert old.unit_view(upgrade.UNIT, upgrade.TRACK)["previous_version"] is old_conditions
    upgrade.verify(root)
    reopened = LearningWorkspace(root)
    view = reopened.unit_view(upgrade.UNIT, upgrade.TRACK)
    data = reopened.load_progress()
    assert view["previous_version"] is False
    assert view["changed_after_check"] is False
    assert view["verified_run_id"] == data["verified_files"][upgrade.KEY]["run_id"]
    assert view["verified_run_id"]
    assert data["projects"] == state["projects"]
    assert data["achievements"] == state["achievements"]
    assert upgrade.OTHER_UNIT in data["mastered"]
    for relative, digest in state["files"].items():
        assert upgrade.fingerprint(root / relative) == digest


def test_a_successful_check_without_a_new_record_does_not_pass(previous_workspace, monkeypatch):
    monkeypatch.setattr(LearningWorkspace, "record_check", lambda *args: None)
    with pytest.raises(ValueError, match="Нет записи повторной проверки"):
        upgrade.verify(previous_workspace)


def test_recording_cannot_remove_previous_achievements(previous_workspace, monkeypatch):
    record = LearningWorkspace.record_check

    def broken_record(workspace, *args):
        record(workspace, *args)
        progress = workspace.load_progress()
        progress["achievements"] = ["first_edit"]
        workspace.save_progress(progress)

    monkeypatch.setattr(LearningWorkspace, "record_check", broken_record)
    with pytest.raises(ValueError, match="achievements"):
        upgrade.verify(previous_workspace)


@pytest.mark.parametrize("problem, message", [
    ("project", "активная попытка"),
    ("transfer", "mastered"),
    ("record", "прежний зачёт"),
    ("disk", "рекорд.txt"),
])
def test_altered_baseline_is_rejected_before_recording(previous_workspace, monkeypatch, problem, message):
    workspace = LearningWorkspace(previous_workspace)
    progress = workspace.load_progress()
    if problem == "project":
        progress["projects"][upgrade.KEY] = f"work/{upgrade.TRACK}/{upgrade.UNIT}"
    elif problem == "transfer":
        progress["mastered"].clear()
    elif problem == "record":
        del progress["verified_files"][f"{upgrade.TRACK}:{upgrade.OTHER_UNIT}"]
    elif problem == "disk":
        folder = workspace.project_dir(upgrade.UNIT, upgrade.TRACK)
        (folder / "disk" / "рекорд.txt").write_text("0", encoding="utf-8")
    workspace.save_progress(progress)
    monkeypatch.setattr(upgrade, "check_task", lambda *args: pytest.fail("Проверка началась слишком рано"))
    with pytest.raises(ValueError, match=message):
        upgrade.verify(previous_workspace)
