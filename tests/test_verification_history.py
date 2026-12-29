"""Подтверждение относится к конкретной сохранённой попытке и её условиям."""

import json

import pytest

from vcomputer import file_lock
from vcomputer.checking import check_task
from vcomputer.learning import LearningError, LearningWorkspace


UNIT = "python_01_start"
TRACK = "junior"
KEY = f"{TRACK}:{UNIT}"


@pytest.mark.parametrize("damage", [None, b"\xff", b"[]", b'{"schema_version":1,"verified_files":[]}',
                                    b'{"schema_version":1,"mastered":null}'])
def test_missing_damaged_or_invalid_progress_recovers_the_last_good_copy(tmp_path, damage):
    ws = LearningWorkspace(tmp_path)
    ws.set_track("adult")
    ws.create_project(UNIT, TRACK)
    saved = ws.progress_path.with_suffix(".json.bak").read_bytes()
    if damage is None:
        ws.progress_path.unlink()
    else:
        ws.progress_path.write_bytes(damage)
    restored = LearningWorkspace(tmp_path)
    assert restored.load_progress() == json.loads(saved)
    assert restored.progress_path.with_suffix(".json.bak").read_bytes() == saved


def test_unsupported_progress_version_is_never_replaced_from_old_backup(tmp_path):
    ws = LearningWorkspace(tmp_path)
    ws.set_track("adult")
    newer = b'{"schema_version":2,"track":"adult"}'
    ws.progress_path.write_bytes(newer)
    with pytest.raises(LearningError, match="Формат"):
        LearningWorkspace(tmp_path)
    assert ws.progress_path.read_bytes() == newer


def test_failed_backup_keeps_both_files_intact(tmp_path, monkeypatch):
    ws = LearningWorkspace(tmp_path)
    ws.set_track("adult")
    backup = ws.progress_path.with_suffix(".json.bak")
    before = ws.progress_path.read_bytes(), backup.read_bytes()
    real_replace = file_lock.os.replace

    def fail_copy(source, destination):
        if destination == backup:
            raise OSError("no space")
        real_replace(source, destination)

    monkeypatch.setattr(file_lock.os, "replace", fail_copy)
    with pytest.raises(OSError, match="no space"):
        ws.set_track("junior")
    assert (ws.progress_path.read_bytes(), backup.read_bytes()) == before


def _check(ws, folder):
    task = ws.units[UNIT]["task"]
    script = folder / "main.py"
    script.write_text('print("Привет, Виртуальный компьютер!")', encoding="utf-8")
    result = check_task(task, script, folder)
    assert result["passed"], result
    return result


def test_post_check_change_to_resources_or_settings_is_visible(tmp_path):
    ws = LearningWorkspace(tmp_path)
    folder, _ = ws.create_project(UNIT, TRACK)
    config = folder / "vcomputer.toml"
    original = config.read_bytes()
    result = _check(ws, folder)
    config.write_bytes(original + b"\n# width\n")
    ws.record_check(UNIT, result, TRACK, folder / "main.py")
    view = ws.unit_view(UNIT, TRACK)
    assert view["changed_after_check"] and view["project_changed"]
    assert not view["file_changed"] and not view["previous_version"]
    config.write_bytes(original)
    (folder / "disk" / "notes").write_bytes(b"test")
    assert not ws.verification_info(UNIT, TRACK)["changed_after_check"]
    (folder / "helpers.py").write_bytes(b"value = 5")
    assert ws.list_units(TRACK)[0]["project_changed"]
    record, = ws.verification_info(UNIT, TRACK)["checks"]
    assert record["run_id"] == result["run_id"]
    assert record["source_sha256"] == result["source_sha256"]
    assert record["message"] == result["message"] and record["prompt"]


def test_switch_before_result_keeps_it_with_the_correct_attempt(tmp_path):
    ws = LearningWorkspace(tmp_path)
    a, _ = ws.create_project(UNIT, TRACK)
    first = _check(ws, a)
    b, _ = ws.create_project(UNIT, TRACK, fresh=True)
    ws.record_check(UNIT, first, TRACK, a / "main.py")
    assert ws.verification_info(UNIT, TRACK)["checks"] == []
    second = _check(ws, b)
    ws.record_check(UNIT, second, TRACK, b / "main.py")
    assert ws.verification_info(UNIT, TRACK)["checks"][0]["run_id"] == second["run_id"]
    restarted = LearningWorkspace(tmp_path)
    restarted.select_attempt(UNIT, TRACK, a.name)
    row, = restarted.verification_info(UNIT, TRACK)["checks"]
    assert row["run_id"] == first["run_id"]
    assert restarted.verification_info(UNIT, "adult")["checks"] == []


def test_old_format_and_old_conditions_remain_readable(tmp_path):
    ws = LearningWorkspace(tmp_path)
    original, _ = ws.create_project(UNIT, TRACK)
    check = _check(ws, original)
    saved = ws.load_progress()
    old = {"sha256": check["checked_sha256"], "task_id": check["task_id"],
           "checked_at": "2026-01-01T10:00:00+0300", "course_version": 1}
    saved["verified_files"][KEY] = old.copy()
    ws.save_progress(saved)
    ws.create_project(UNIT, TRACK, fresh=True)
    assert not ws.verification_info(UNIT, TRACK)["checks"]
    ws.select_attempt(UNIT, TRACK, original.name)
    assert ws.verification_info(UNIT, TRACK)["previous_version"]
    for _ in range(2):
        ws.record_check(UNIT, check, TRACK, original / "main.py")
    history = LearningWorkspace(tmp_path).verification_info(UNIT, TRACK)["checks"]
    assert len(history) == 2
    assert history[1]["course_version"] == 1 and history[1]["checked_at"] == old["checked_at"]
    assert history[0]["run_id"] == check["run_id"]


def test_two_identical_starters_cannot_be_overwritten_from_an_old_tab(tmp_path):
    ws = LearningWorkspace(tmp_path)
    original = ws.read_code(UNIT, TRACK)
    ws.create_project(UNIT, TRACK, fresh=True)
    current = ws.read_code(UNIT, TRACK)
    assert original["sha256"] == current["sha256"]
    conflict = ws.save_code(UNIT, TRACK, "# wrong attempt", original["sha256"], original["script"])
    assert conflict["conflict"]
    assert ws.read_code(UNIT, TRACK) == current
