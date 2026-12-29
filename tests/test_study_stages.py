"""Контекст объяснения и помощи при смене задания, попытки и маршрута."""

import pytest

from vcomputer.learning import LearningError, LearningWorkspace

COURSE = ("python_03_conditions", "lesson_01_memory", "lesson_08_sprites")


def selection(ws, ident, track="junior"):
    folder, _ = ws.create_project(ident, track)
    return {"id": ident, "track": track, "task": ws.unit_view(ident, track)["task"], "script": str(folder / "main.py")}


@pytest.mark.parametrize("ident", COURSE)
def test_study_round_trip(tmp_path, ident):
    ws = LearningWorkspace(tmp_path / "Работа 1")
    current = selection(ws, ident)
    original = ws.project_dir(ident, "junior")
    view = ws.unit_view(ident, "junior")
    assert view["check_level"] == "practice"
    for hint in view["hints"]:
        assert ws.record_hint(ident, "junior")["text"] == hint
    with pytest.raises(LearningError, match="больше нет"):
        ws.record_hint(ident, "junior")
    ws.update_study(dict(current, action="explain", previous="", text="Первый ответ"))
    assert not ws.load_progress()["completed"]
    ws.record_check(ident, {"passed": True, "task_id": current["task"]}, "junior", original / "main.py")
    second = selection(ws, ident)
    assert second["script"] == current["script"] and second["task"] != current["task"]
    transfer = ws.unit_view(ident, "junior")
    assert transfer["check_level"] == "transfer" and transfer["hints_used"] == 0
    assert not transfer["explanation"]
    assert "<h2>Новая задача</h2>" in transfer["content_html"]
    assert "<h2>Задание</h2>" not in transfer["content_html"]
    for field in ("check_prompt", "first_step", "why_question", "hints"):
        assert transfer[field] != view[field]
    ws.record_hint(ident, "junior")
    ws.update_study(dict(second, action="stage", stage="practice"))
    back = ws.unit_view(ident, "junior")
    assert back["hints_used"] == 3 and back["explanation"] == "Первый ответ"
    ws.update_study(dict(current, action="stage", stage="transfer"))
    ws.record_check(ident, {"passed": True, "task_id": second["task"]}, "junior", original / "main.py")
    ws.create_project(ident, "junior", fresh=True)
    fresh = ws.unit_view(ident, "junior")
    assert fresh["check_level"] == "practice" and fresh["hints_used"] == 0 and not fresh["explanation"]
    other = ws.unit_view(ident, "adult")
    assert other["other_track"] == "junior" and other["check_level"] == "practice" and not other["hints_used"]
    ws.select_attempt(ident, "junior", original.name)
    ws = LearningWorkspace(ws.root)
    previous = ws.unit_view(ident, "junior")
    assert previous["check_level"] == "transfer" and previous["hints_used"] == 1
    assert ident in ws.load_progress()["mastered"]


def test_stale_selection_does_not_change_explanation_or_hints(tmp_path):
    ws = LearningWorkspace(tmp_path)
    ident = COURSE[0]
    current = selection(ws, ident)
    note = dict(current, action="explain", previous="", text="Новый ответ")
    ws.update_study(note)
    with pytest.raises(LearningError, match="в другой вкладке"):
        ws.update_study(dict(note, text="Старый ответ"))
    with pytest.raises(LearningError, match="2000"):
        ws.update_study(dict(note, text="а" * 2001))
    ws.update_study(dict(current, action="stage", stage="transfer"))
    for _ in range(2):
        with pytest.raises(LearningError, match="в другой вкладке"):
            ws.record_hint(ident, "junior", current["task"], current["script"])
        with pytest.raises(LearningError, match="в другой вкладке"):
            ws.update_study(note)
        assert ws.unit_view(ident, "junior")["hints_used"] == 0
        ws.create_project(ident, "junior", fresh=True)


def test_legacy_hints_stay_with_the_original_work(tmp_path):
    ws = LearningWorkspace(tmp_path)
    ident = COURSE[1]
    initial = selection(ws, ident)
    data = ws.load_progress()
    data["hints_used"]["junior:" + ident] = 2
    ws.save_progress(data)
    assert ws.unit_view(ident, "junior")["hints_used"] == 2
    ws.update_study(dict(initial, action="stage", stage="transfer"))
    assert ws.record_hint(ident, "junior")["index"] == 1
    ws.update_study(dict(selection(ws, ident), action="stage", stage="practice"))
    assert ws.unit_view(ident, "junior")["hints_used"] == 2
    ws.units = {**ws.units, ident: dict(ws.units[ident], version=ws.units[ident]["version"] + 1)}
    assert ws.unit_view(ident, "junior")["hints_used"] == 0


def test_current_assignment_preserves_theory_and_later_discussion():
    from vcomputer.learning.teaching import current_assignment

    text = "# Тема\n\n## Задание\n\n### Шаг 1\n\nСтарая цель.\n\n## Обсудим\n\nЧто изменилось?"
    changed = current_assignment(text, "Что вернёт x < 10?")
    assert "Старая цель" not in changed and "Шаг 1" not in changed
    assert "# Тема" in changed and "Что изменилось?" in changed and "x &lt; 10?" in changed
