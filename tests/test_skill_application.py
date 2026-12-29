"""Самооценки не подменяют проверку и остаются на компьютере ученика."""

import io
import json
import threading
import zipfile
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from vcomputer.learning import LearningService, LearningWorkspace
from vcomputer.learning.experiment import LetterExperiment
from vcomputer.project_exchange import ProjectError


SKILL = "memory_addressing"
WHERE = "В функции draw меняю фон клетки двери."
WHY = "У клетки четыре байта. Если сдвинуться на три, изменится только фон."


def test_local_assessment_is_separate_from_grades_and_packages(tmp_path):
    ws = LearningWorkspace(tmp_path / "Работа А")
    project = ws.portfolio.create("Дверь", skills=[SKILL])
    key = project["id"]
    disk = ws.portfolio.folder(key) / "Disk"
    disk.mkdir(exist_ok=True)
    (disk / "personal.py").write_text("answer=42", encoding="utf-8")
    before = ws.progress_path.read_bytes()
    assert ws.portfolio.assessments() == []
    ws.portfolio.assess(key, SKILL, WHERE, WHY)
    resumed = LearningWorkspace(ws.root)
    row, = resumed.portfolio.assessments(answers=True)
    assert row["where"] == WHERE and row["why"] == WHY and not row["changed"]
    assert resumed.portfolio.assessments(skill_id="keyboard_input") == []
    for route in ("junior", "adult"):
        state = LetterExperiment(resumed).view(route)
        assert state["applications"] == [
            {"project_id": key, "title": "Дверь", "skill_id": SKILL, "changed": False}
        ]
        assert state["completed"] == []
    assert ws.progress_path.read_bytes() == before
    assert not ws.activity_journal.path.exists()
    _, package = ws.portfolio.export(key)
    with zipfile.ZipFile(io.BytesIO(package)) as archive:
        for name in archive.namelist():
            assert "personal.py" not in name
            contents = archive.read(name)
            assert WHERE.encode() not in contents and WHY.encode() not in contents
            assert b"self_assessments" not in contents
    recipient = LearningWorkspace(tmp_path / "Работа Б")
    recipient.portfolio.import_archive(package)
    assert recipient.portfolio.assessments() == []


def test_portfolio_restores_answers_before_writing_another_backup(tmp_path):
    ws = LearningWorkspace(tmp_path)
    key = ws.portfolio.create("Дверь")["id"]
    ws.portfolio.assess(key, SKILL, WHERE, WHY)
    ws.portfolio.update(key, "Моя дверь")
    ws.portfolio.path.write_bytes(b"broken")
    restored = LearningWorkspace(tmp_path).portfolio
    assert restored.assessments(answers=True)[0]["why"] == WHY
    restored.update(key, "Окно")
    restored.path.unlink()
    assert restored.assessments(answers=True)[0]["where"] == WHERE
    restored.path.write_text('{"schema_version": 2}', encoding="utf-8")
    with pytest.raises(ProjectError, match="Версия"):
        restored.list()
    assert json.loads(restored.path.read_bytes()) == {"schema_version": 2}


def test_assessment_detects_work_changes_but_ignores_cover_description_and_disk(tmp_path):
    portfolio = LearningWorkspace(tmp_path).portfolio
    key = portfolio.create("Сцена")["id"]
    folder = portfolio.folder(key)
    (folder / "assets").mkdir(exist_ok=True)
    (folder / "disk").mkdir(exist_ok=True)
    asset = folder / "assets" / "sprite.bin"
    asset.write_bytes(b"abc")
    portfolio.assess(key, SKILL, WHERE, WHY)
    portfolio.update(key, "Сцена 2", "Новая подпись")
    (folder / "disk" / "save.txt").write_bytes(b"progress")
    assert portfolio.assessments()[0]["title"] == "Сцена 2"
    assert not portfolio.assessments()[0]["changed"]
    asset.write_bytes(b"xyz")
    assert portfolio.assessments()[0]["changed"]
    asset.write_bytes(b"abc")
    assert not portfolio.assessments()[0]["changed"]
    (folder / "helper.py").write_text("n=1", encoding="utf-8")
    assert portfolio.assessments()[0]["changed"]
    portfolio.assess(key, SKILL, WHERE, "Доработано")
    assert not portfolio.assessments()[0]["changed"]
    portfolio.assess(key, "text_video", WHERE, WHY)
    portfolio.unassess(key, SKILL)
    assert portfolio.assessments()[0]["skill_id"] == "text_video"
    assert (folder / "helper.py").is_file()
    with pytest.raises(ProjectError):
        portfolio.unassess(key, SKILL)


def test_assessment_api_validates_answers_and_never_grants_an_award(tmp_path):
    ws = LearningWorkspace(tmp_path)
    key = ws.portfolio.create("Окно")["id"]
    service = LearningService(ws)
    with ThreadingHTTPServer(("127.0.0.1", 0), service.handler()) as server:
        server.expected_host = f"127.0.0.1:{server.server_port}"
        server.origin = f"http://{server.expected_host}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def api(path, body=None):
            headers = {"X-VC-Token": service.token, "Origin": server.origin, "Content-Type": "application/json"}
            data = json.dumps(body).encode() if body is not None else None
            with urlopen(Request(server.origin + "/api/" + path, data=data, headers=headers), timeout=8) as response:
                return json.load(response)

        try:
            body = dict(id=key, skill_id=SKILL, where=WHERE, why=WHY)
            for change in (dict(skill_id="invented"), dict(skill_id=[]), dict(id="../missing"),
                           dict(where="  "), dict(why="x" * 601), dict(why=None)):
                with pytest.raises(HTTPError) as error:
                    api("portfolio/assess", {**body, **change})
                assert error.value.code == 400
            assert not api("progress")["project_assessments"]
            assert api("portfolio/assess", body) == {"saved": True}
            catalog = api("portfolio")
            assert SKILL in catalog["skill_names"]
            assert catalog["projects"][0]["assessments"][0]["why"] == WHY
            progress = api("progress")
            assert len(progress["project_assessments"]) == 1
            assert WHY not in json.dumps(progress, ensure_ascii=False)
            assert not progress["mastered_skills"] and not progress["achievements"]
            assert api("portfolio/unassess", dict(id=key, skill_id=SKILL)) == {"removed": True}
            assert not api("progress")["project_assessments"]
            assert api("portfolio")["projects"][0]["assessments"] == []
        finally:
            server.shutdown()
            thread.join(5)
