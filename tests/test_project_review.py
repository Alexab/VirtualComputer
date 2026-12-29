"""Урок 17. Редактирование записки не присваивает навыки за запуск программы."""

import pytest

from tools.course_audit import PROJECT_SOLUTION
from vcomputer.checking import check_task
from vcomputer.learning import LearningError, LearningWorkspace
from vcomputer.learning.project_review import (
    HEADINGS,
    RUBRIC,
    UNIT,
    fields,
    update,
    view,
)

CONTENTS = ["Зажми клавишу пробела.", "Координата задаёт адрес точки.", "Добавил возврат при отпускании."]


@pytest.mark.parametrize("track", ["junior", "adult"])
def test_project_review_and_portfolio_follow_the_checked_attempt(tmp_path, track):
    root = tmp_path / "Новая папка"
    ws = LearningWorkspace(root)
    folder, _ = ws.create_project(UNIT, track)
    script = folder / "main.py"
    script.write_text(PROJECT_SOLUTION, encoding="utf-8")
    form = view(ws, script, ws.verification_info(UNIT, track))
    assert not form["sha256"] and not form["run_id"] and form["values"] == [""] * 3
    request = {"action": "save", "track": track, "script": str(script), "values": CONTENTS, "sha256": ""}
    saved = update(ws, request)["review"]
    assert saved["values"] == CONTENTS and saved["sha256"]
    notes = folder / "project.md"
    assert all(f"## {title}" in notes.read_text(encoding="utf-8") for title in HEADINGS)
    with pytest.raises(LearningError, match="изменился"):
        update(ws, request)
    ws = LearningWorkspace(root)
    assert view(ws, script, ws.verification_info(UNIT, track)) == saved
    result = check_task(UNIT, script, folder)
    assert result["passed"], result
    assert result["project_status"] == {"runs": True, "output": True, "described": True}
    ws.record_check(UNIT, result, track, script)
    progress = ws.load_progress()
    assert progress["completed"] == [UNIT]
    assert not progress["mastered"] and not progress["achievements"] and not progress["practiced_skills"]
    status = ws.verification_info(UNIT, track)
    assert status["checks"][0]["assessment"] == "technical"
    assessment = {"action": "assess", "track": track, "script": str(script), "sha256": saved["sha256"],
                      "run_id": result["run_id"], "answers": [True] * len(RUBRIC)}
    with pytest.raises(LearningError, match="каждому"):
        update(ws, {**assessment, "answers": [True, False]})
    assert update(ws, assessment)["review"]["assessed"]
    assert "game_maker" in ws.load_progress()["achievements"]
    assert not ws.load_progress()["mastered_skills"]
    item = ws.portfolio.add(folder, "Моя игра")
    assert (ws.portfolio.folder(item["id"]) / "project.md").read_bytes() == notes.read_bytes()
    ws.record_check(UNIT, {**result, "run_id": "repeat"}, track, script)
    assert view(ws, script, ws.verification_info(UNIT, track))["assessed"]
    script.write_text("print('другая версия')", encoding="utf-8")
    with pytest.raises(LearningError, match="Проверьте"):
        update(ws, {**assessment, "run_id": "repeat"})
    assert not view(ws, script, ws.verification_info(UNIT, track))["assessed"]
    new, _ = ws.create_project(UNIT, track, fresh=True)
    with pytest.raises(LearningError, match="попытка"):
        update(ws, request)
    assert not (new / "project.md").exists()
    assert fields(notes.read_text(encoding="utf-8")) == CONTENTS


def test_preserve_existing_notes_and_detect_external_edits(tmp_path):
    ws = LearningWorkspace(tmp_path)
    folder, _ = ws.create_project(UNIT, "adult")
    script = folder / "main.py"
    path = folder / "project.md"
    path.write_bytes("# Игра\r\n## Как играть\r\nПрежняя версия\r\n## Автор\r\nЯ\r\n".encode("utf-8-sig"))
    form = view(ws, script, ws.verification_info(UNIT, "adult"))
    assert form["values"] == ["Прежняя версия", "", ""]
    payload = {"action": "save", "script": str(script), "track": "adult", "values": CONTENTS, "sha256": form["sha256"]}
    result = update(ws, payload)["review"]
    assert result["values"] == CONTENTS
    raw = path.read_bytes()
    assert raw.startswith("# Игра\r\n".encode("utf-8-sig"))
    assert "## Автор\r\nЯ\r\n".encode() in raw
    path.write_bytes(raw + b"\nExternal edit")
    with pytest.raises(LearningError, match="изменился"):
        update(ws, {**payload, "sha256": result["sha256"]})
    assert path.read_bytes().endswith(b"External edit")
    path.write_bytes(b"\xff")
    assert "error" in view(ws, script, ws.verification_info(UNIT, "adult"))
    with pytest.raises(LearningError, match="UTF-8"):
        update(ws, payload)


def test_extra_sections_cannot_fill_in_blank_answers():
    assert fields("## Как играть\n## Автор\nДлинное имя автора\n") == ["", "", ""]
    with pytest.raises(LearningError, match="повторяется"):
        fields("## Как играть\n## Как играть\n")
