import json
import threading
import urllib.request

import pytest

from vcomputer.activity import ActivityJournal
from vcomputer.learning import LearningError, LearningService, LearningWorkspace


def test_activity_is_disabled_until_explicit_opt_in(tmp_path):
    workspace = LearningWorkspace(tmp_path / "учебная папка")
    assert workspace.load_progress()["activity_enabled"] is False
    assert workspace.activity_source_baselines == {}
    assert workspace.record_activity("screen_opened", screen="lesson", unit_id="lesson_01_memory",
                                     track="junior") is False
    code = workspace.read_code("python_01_start", "junior")
    workspace.save_code("python_01_start", "junior", "print(1)\n", code["sha256"])
    assert not workspace.activity_journal.path.exists()


def test_existing_progress_without_activity_setting_migrates_with_collection_off(tmp_path):
    workspace = LearningWorkspace(tmp_path / "learn")
    progress = workspace.load_progress()
    del progress["activity_enabled"]
    workspace.progress_path.write_text(json.dumps(progress), encoding="utf-8")
    assert LearningWorkspace(tmp_path / "learn").load_progress()["activity_enabled"] is False


def test_opt_in_records_course_events_and_exports_only_redacted_fields(tmp_path):
    workspace = LearningWorkspace(tmp_path / "learn")
    enabled = workspace.set_activity_enabled(True)
    assert enabled["enabled"] is True and enabled["event_count"] == 1
    workspace.set_track("adult")
    workspace.record_activity("screen_opened", screen="lesson", unit_id="lesson_04_pixel", track="adult")
    workspace.record_activity("active_time", screen="lesson", unit_id="lesson_04_pixel",
                              track="adult", seconds=18)
    workspace.record_hint("python_03_conditions", "adult")
    workspace.record_check("lesson_04_pixel", {"passed": False, "task_id": "pixel_first"}, "adult")
    workspace.record_check("lesson_04_pixel", {"passed": True, "task_id": "pixel_first"}, "adult")

    raw = workspace.activity_journal.path.read_text(encoding="utf-8")
    assert "session_id" in raw and '"timestamp"' in raw
    exported = workspace.activity_journal.export()
    assert exported["format"] == "virtual-computer-pilot-activity"
    assert exported["event_count"] == len(exported["events"])
    assert exported["privacy"]["contains_absolute_time"] is False
    names = [event["event"] for event in exported["events"]]
    assert "route_changed" in names and "hint_used" in names and names.count("check_result") == 2
    assert "achievement_earned" in names
    assert workspace.activity_journal.summary() == {
        "screen_openings": 1, "lesson_openings": 1, "portfolio_openings": 0,
        "active_seconds": 18, "hints": 1, "checks_passed": 1, "checks_failed": 1,
        "launch_errors": 0, "first_edits": 0, "first_edit_delay_average_seconds": None,
        "achievements": 1,
    }
    for event in exported["events"]:
        assert "session_id" not in event and "timestamp" not in event
        assert not {"path", "script", "code", "output", "name", "email"}.intersection(event)

    workspace.set_activity_enabled(False)
    count = workspace.activity_journal.count()
    assert workspace.record_activity("screen_opened", screen="portfolio", track="adult") is False
    assert workspace.activity_journal.count() == count


def test_first_changed_source_is_detected_once_without_copying_code(tmp_path):
    workspace = LearningWorkspace(tmp_path / "learn")
    workspace.set_activity_enabled(True)
    folder, _ = workspace.create_project("lesson_04_pixel", "junior")
    script = folder / "main.py"
    assert workspace.record_first_edit("lesson_04_pixel", "junior", script) is False
    script.write_text("# learner's private source\n", encoding="utf-8")
    assert workspace.record_first_edit("lesson_04_pixel", "junior", script) is True
    assert workspace.record_first_edit("lesson_04_pixel", "junior", script) is False
    other, _ = workspace.create_project("lesson_05_palette", "junior")
    (other / "main.py").write_text("# another changed starter\n", encoding="utf-8")
    assert workspace.record_first_edit("lesson_05_palette", "junior", other / "main.py") is False
    events = workspace.activity_journal.export()["events"]
    changed = [event for event in events if event["event"] == "first_edit_detected"]
    assert len(changed) == 1
    assert "code" not in changed[0] and "path" not in changed[0]
    assert workspace.activity_journal.summary()["first_edits"] == 1
    assert workspace.activity_journal.summary()["first_edit_delay_average_seconds"] is not None


def test_editor_records_only_the_first_saved_change_before_any_run_or_check(tmp_path):
    workspace = LearningWorkspace(tmp_path / "learn")
    ident, track = "python_01_start", "junior"
    folder, _ = workspace.create_project(ident, track)
    script = folder / "main.py"
    script.write_bytes(b"print(0)\r\n")
    workspace.set_activity_enabled(True)
    code = workspace.read_code(ident, track)
    for unchanged in (code["content"], "print(0)\n"):
        saved = workspace.save_code(ident, track, unchanged, code["sha256"])
        assert not saved["conflict"] and not saved["changed"]
        assert saved["sha256"] == code["sha256"]
    assert workspace.activity_journal.summary()["first_edits"] == 0

    script.write_bytes(b"print(1)\n")
    conflict = workspace.save_code(ident, track, "print(2)\n", code["sha256"])
    assert conflict["conflict"]
    assert workspace.activity_journal.summary()["first_edits"] == 0

    saved = workspace.save_code(ident, track, "print(2)\n", conflict["current_sha256"])
    assert not saved["conflict"] and saved["changed"]
    assert workspace.activity_journal.summary()["first_edits"] == 1
    workspace.save_code(ident, track, "print(3)\n", saved["sha256"])
    assert not workspace.record_first_edit(ident, track, script)
    workspace.record_check(ident, {"passed": False, "task_id": "python_01_greeting"}, track, script)
    events = workspace.activity_journal.export()["events"]
    assert [row["event"] for row in events] == ["session_start", "first_edit_detected", "check_result"]
    assert events[1]["unit_id"] == ident and events[1]["track"] == track
    assert "print(" not in json.dumps(events)


def test_editor_saves_code_when_pilot_journal_is_unwritable(tmp_path, monkeypatch):
    workspace = LearningWorkspace(tmp_path / "learn")
    workspace.set_activity_enabled(True)
    ident, track = "python_01_start", "adult"
    code = workspace.read_code(ident, track)

    def unavailable(*args):
        raise PermissionError("Журнал недоступен")

    monkeypatch.setattr(workspace.activity_journal, "append", unavailable)
    saved = workspace.save_code(ident, track, "print(1)\n", code["sha256"])
    assert not saved["conflict"]
    loaded = workspace.read_code(ident, track)
    assert loaded["sha256"] == saved["sha256"] and loaded["content"] == "print(1)\n"


def test_previously_edited_file_is_not_misreported_as_new_session_edit(tmp_path):
    root = tmp_path / "learn"
    previous_session = LearningWorkspace(root)
    folder, _ = previous_session.create_project("lesson_04_pixel", "junior")
    script = folder / "main.py"
    script.write_text("print('saved in an earlier session')\n", encoding="utf-8")

    workspace = LearningWorkspace(root)
    workspace.set_activity_enabled(True)
    assert workspace.record_first_edit("lesson_04_pixel", "junior", script) is False
    script.write_text("print('new change in this session')\n", encoding="utf-8")
    assert workspace.record_first_edit("lesson_04_pixel", "junior", script) is True
    assert workspace.activity_journal.summary()["first_edits"] == 1


def test_edits_before_opt_in_become_baseline_not_pilot_events(tmp_path):
    workspace = LearningWorkspace(tmp_path / "learn")
    folder, _ = workspace.create_project("lesson_04_pixel", "junior")
    script = folder / "main.py"
    assert workspace.activity_source_baselines == {}
    script.write_text("print('changed before consent')\n", encoding="utf-8")
    workspace.set_activity_enabled(True)
    assert "junior:lesson_04_pixel" in workspace.activity_source_baselines
    assert workspace.record_first_edit("lesson_04_pixel", "junior", script) is False
    script.write_text("print('changed after consent')\n", encoding="utf-8")
    assert workspace.record_first_edit("lesson_04_pixel", "junior", script) is True
    assert workspace.activity_journal.summary()["first_edits"] == 1
    workspace.set_activity_enabled(False)
    assert workspace.activity_source_baselines == {}


@pytest.mark.parametrize("event,fields", [
    ("screen_opened", {"screen": "private_file", "track": "junior"}),
    ("active_time", {"screen": "lesson", "unit_id": "lesson_01_memory", "track": "junior", "seconds": 121}),
    ("hint_used", {"unit_id": "lesson_01_memory", "track": "junior", "hint_index": 4}),
    ("check_result", {"unit_id": "lesson_01_memory", "track": "junior", "task_id": "bad task", "level": "practice", "passed": True}),
    ("run_result", {"screen": "lesson", "unit_id": "lesson_01_memory", "track": "junior", "outcome": "bad"}),
    ("screen_opened", {"screen": "lesson", "unit_id": "unknown_unit", "track": "adult"}),
])
def test_activity_event_validation_rejects_unexpected_or_invalid_fields(tmp_path, event, fields):
    workspace = LearningWorkspace(tmp_path / "learn")
    workspace.set_activity_enabled(True)
    with pytest.raises(LearningError):
        workspace.record_activity(event, **fields)


def test_journal_stays_bounded_and_export_ignores_corrupt_or_unexpected_rows(tmp_path):
    journal = ActivityJournal(tmp_path / "activity.jsonl")
    journal.MAX_BYTES = 1100
    for index in range(20):
        journal.append({"timestamp": float(index), "session_id": "local-session", "event": "route_changed",
                        "track": "junior", "ignored_private_field": "x" * 40})
    assert journal.path.stat().st_size <= journal.MAX_BYTES
    assert journal.count() < 20
    journal.path.write_bytes(
        b'{"schema_version":1,"event":"route_changed","timestamp":"NaN","session_id":"x","track":"adult"}\n'
        b'{"schema_version":1,"event":"private/path","timestamp":"NaN"}\n'
        b'{partial'
    )
    exported = journal.export()
    assert exported["event_count"] == 1
    assert all(row["event"] == "route_changed" for row in exported["events"])
    json.dumps(exported, allow_nan=False)


def test_http_activity_opt_in_and_export_are_local_authenticated_actions(tmp_path):
    workspace = LearningWorkspace(tmp_path / "learn")
    service = LearningService(workspace)
    from http.server import ThreadingHTTPServer

    server = ThreadingHTTPServer(("127.0.0.1", 0), service.handler())
    host, port = server.server_address
    server.expected_host = f"127.0.0.1:{port}"
    server.origin = f"http://{server.expected_host}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def post(path, payload):
        request = urllib.request.Request(
            server.origin + path,
            data=json.dumps(payload).encode("utf-8"),
            headers={"X-VC-Token": service.token, "Origin": server.origin,
                     "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request) as response:
            return json.loads(response.read().decode("utf-8"))

    def get(path):
        request = urllib.request.Request(server.origin + path, headers={"X-VC-Token": service.token})
        with urllib.request.urlopen(request) as response:
            return json.loads(response.read().decode("utf-8"))

    try:
        assert not workspace.activity_journal.path.exists()
        enabled = post("/api/activity/settings", {"enabled": True})
        assert enabled["enabled"] is True and enabled["event_count"] == 1
        post("/api/activity", {"action": "screen_opened", "screen": "lesson",
                                "unit_id": "lesson_01_memory", "track": "junior"})
        post("/api/activity", {"action": "active_time", "screen": "lesson",
                                "unit_id": "lesson_01_memory", "track": "junior", "seconds": 12})
        post("/api/activity", {"action": "run_result", "screen": "lesson",
                                "unit_id": "lesson_01_memory", "track": "junior", "outcome": "error"})
        progress = get("/api/progress")
        assert progress["activity_enabled"] is True
        assert progress["activity_event_count"] == 4
        assert progress["activity_summary"]["active_seconds"] == 12
        assert progress["activity_summary"]["launch_errors"] == 1
        exported = get("/api/activity/export")
        assert exported["event_count"] == 4
        assert any(row.get("outcome") == "error" for row in exported["events"])
        assert all("session_id" not in row and "timestamp" not in row for row in exported["events"])
        disabled = post("/api/activity/settings", {"enabled": False})
        assert disabled["enabled"] is False and disabled["event_count"] == 4
        assert disabled["summary"]["screen_openings"] == 1
        assert post("/api/activity", {"action": "screen_opened", "screen": "portfolio",
                                      "track": "junior"})["recorded"] is False
        assert workspace.activity_journal.count() == 4
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
