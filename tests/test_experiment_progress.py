"""Опыт с парой букв не заменяет попытки и прогресс основного курса."""

import hashlib
from http.server import ThreadingHTTPServer
import json
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import zipfile

import pytest

from vcomputer import experiments
from vcomputer.learning import LearningError, LearningService, LearningWorkspace
from vcomputer.learning.experiment import ExperimentConflict, LetterExperiment
from vcomputer.learning import snapshots


def act(experiment, current, action, **fields):
    payload = {"action": action, "track": current["track"], "attempt_id": current["attempt_id"]}
    if action in ("save", "run"):
        payload.update(code=current["code"], sha256=current["sha256"])
    if action == "run":
        payload["prediction"] = current["prediction"]
    return experiment.action({**payload, **fields})


def start(experiment, track="junior"):
    return act(experiment, experiment.view(track), "open")


def test_offered_after_saved_edit_without_activity_collection(tmp_path):
    ws = LearningWorkspace(tmp_path)
    test = LetterExperiment(ws)
    progress = ws.progress_path.read_bytes()
    assert not test.view("junior")["offered"]
    assert progress == ws.progress_path.read_bytes()
    initial = ws.read_code("python_01_start", "junior")
    assert not test.view("junior")["offered"]
    ws.save_code("python_01_start", "junior", 'print("Привет!")', initial["sha256"])
    assert test.view("junior")["offered"] and not test.view("adult")["offered"]
    assert not ws.activity_journal.path.exists()


def test_original_memory_lesson_untouched_and_shared_experiment_progress(tmp_path):
    ws = LearningWorkspace(tmp_path / "Новая папка с пробелами")
    unit = "lesson_01_memory"
    old, _ = ws.create_project(unit, "junior")
    (old / "main.py").write_text("# Это моя работа", encoding="utf-8")
    before = ws.load_progress()
    experiment = LetterExperiment(ws)
    state = start(experiment)
    assert state["result"] is None and state["prediction"] is None
    with pytest.raises(LearningError, match="прогноз"):
        act(experiment, state, "run")
    with pytest.raises(LearningError, match="текущий шаг"):
        act(experiment, state, "next")
    state = act(experiment, state, "predict", prediction="left")
    assert state["result"] is None
    experiment = LetterExperiment(LearningWorkspace(ws.root))
    assert experiment.view("junior") == state
    result = act(experiment, state, "run")
    assert result["result"]["prediction"] == "left"
    assert result["result"]["passed"] and result["result"]["differences"] == [6]
    assert result["completed"] == ["predict"]  # Неверная догадка не штрафует.
    assert not result["observed"] and result["observation"] is None
    with pytest.raises(ExperimentConflict):
        act(experiment, result, "observe", run_id="outdated", offset=6)
    run = result["result"]["run_id"]
    wrong = act(experiment, result, "observe", run_id=run, offset=2)
    assert not wrong["observed"] and wrong["observation"]["correct"] is False
    found = act(experiment, wrong, "observe", run_id=run, offset=6)
    assert found["observed"] and found["observation"]["correct"]
    assert experiment.view("junior") == found
    practice = act(experiment, result, "next")
    assert practice["stage"] == "practice" and practice["attempt_id"] != state["attempt_id"]
    for level in range(1, 4):
        practice = act(experiment, practice, "hint")
        assert practice["hints_used"] == len(practice["hints"]) == level
    with pytest.raises(LearningError):
        act(experiment, practice, "hint")
    practice = act(experiment, practice, "run", code=practice["code"] + "vc.mem[vc.VIDEO0+3] = vc.BLUE\n")
    assert practice["result"]["passed"] and practice["result"]["differences"] == [3]
    assert practice["result"]["hints_used"] == 3
    transfer = act(experiment, practice, "next")
    assert transfer["stage"] == "transfer" and transfer["cols"] == 32
    assert transfer["hints"] == []
    with pytest.raises(LearningError):
        act(experiment, transfer, "hint")
    transfer = act(experiment, transfer, "run", code=transfer["code"] +
                   "vc.poke(vc.VIDEO0 + (2 * vc.cols() + 6) * 4 + 3, vc.GREEN)\n")
    assert transfer["result"]["passed"] and transfer["result"]["differences"] == [7]
    assert transfer["completed"] == ["predict", "practice", "transfer"]
    assert act(experiment, transfer, "close")["active"] is False
    adult = start(experiment, "adult")
    assert adult["completed"] == transfer["completed"]
    assert adult["observed"] and adult["observation"] is None
    assert set(adult["folders"]) == {"junior", "adult"}
    assert adult["stage"] == "predict" and len(adult["attempts"]) == 1
    assert (old / "main.py").read_text(encoding="utf-8") == "# Это моя работа"
    assert ws.project_dir(unit, "junior") == old
    assert all(ws.load_progress()[k] == before[k] for k in before if k != "updated_at")
    assert not ws.activity_journal.path.exists()


def test_changed_conditions_preserve_past_attempts_but_require_new_check(tmp_path, monkeypatch):
    ws = LearningWorkspace(tmp_path)
    experiment = LetterExperiment(ws)
    monkeypatch.setattr(experiments, "run_experiment", lambda *a, **kw: {"passed": True, "code": 0})
    a = act(experiment, start(experiment), "predict", prediction="unknown")
    a = act(experiment, a, "run")
    previous = ws.load_progress()["experiments"]["two_letters"]
    experiment.version += 1
    b = start(experiment)
    assert b["completed"] == [] and b["attempt_id"] != a["attempt_id"]
    assert b["previous"][0]["finished_at"] == a["result"]["finished_at"]
    assert b["previous"][0]["version"] == a["version"]
    history = ws.load_progress()["experiments"]["two_letters"]["history"]
    assert len(history) == 1 and history[0]["routes"] == previous["routes"]
    old = history[0]["routes"]["junior"]["attempts"][a["attempt_id"]]
    assert experiment._report(old) == a["result"]
    assert (experiment._folder("junior", a["attempt_id"]) / "main.py").is_file()
    with pytest.raises(LearningError, match="версия"):
        LetterExperiment(ws).view("junior")


def test_dev4_report_and_solution_remain_in_history_without_answering_new_task(tmp_path):
    ws = LearningWorkspace(tmp_path)
    experiment = LetterExperiment(ws)
    assert experiment.version == 2
    # Прежний формат не знал поля variant. Файлы нужны самому ученику и после обновления.
    key, run_id = "1" * 24, "2" * 24
    old_attempt = dict(attempt_id=key, stage="transfer", version=1, passed=True, result_id=run_id)
    route = dict(active=False, current=key, attempts={key: old_attempt})
    old_stage = dict(version=1, completed=["predict", "practice", "transfer"], observed=True,
                     routes={"junior": route})
    program = 'import vcomputer as vc\nvc.poke(vc.VIDEO0 + 275, vc.GREEN)\n'
    folder = experiment._folder("junior", key)
    folder.mkdir(parents=True)
    (folder / "main.py").write_text(program, encoding="utf-8")
    report = dict(attempt_id=key, run_id=run_id, stage="transfer", version=1, passed=True,
                  finished_at="2026-01-01", source_sha256="a" * 64, message="Прежний зачёт")
    archive = experiment.archive / "runs" / f"{run_id}.json"
    archive.parent.mkdir(parents=True)
    archive.write_text(json.dumps(report), encoding="utf-8")
    data = ws.load_progress()
    data.setdefault("experiments", {})["two_letters"] = old_stage
    ws.save_progress(data)
    current = start(experiment)
    assert current["completed"] == [] and not current["observed"]
    assert current["previous"] == [dict(track="junior", version=1, stage="transfer", passed=True,
                                        finished_at=report["finished_at"], message=report["message"])]
    store = ws.load_progress()["experiments"]["two_letters"]
    previous, = store["history"]
    assert all(previous[k] == value for k, value in old_stage.items())
    assert (folder / "main.py").read_text(encoding="utf-8") == program
    assert json.loads(archive.read_text(encoding="utf-8")) == report


def test_transfer_positions_persist_and_change_across_new_attempts_and_tracks(tmp_path, monkeypatch):
    def reach_transfer(exp, track):
        state = act(exp, start(exp, track), "predict", prediction="unknown")
        for _ in range(2):
            state = act(exp, act(exp, state, "run"), "next")
        return state

    exp = LetterExperiment(LearningWorkspace(tmp_path))
    with monkeypatch.context() as patch:
        patch.setattr(experiments, "run_experiment", lambda *a, **kw: {"passed": True, "code": 0})
        first = reach_transfer(exp, "junior")
        second = act(exp, first, "retry")
        third = reach_transfer(exp, "adult")
    assert len({s["address"] for s in (first, second, third)}) == 3
    for index, state in enumerate((first, second, third)):
        assert state["variant"] == index
        assert state["code"] == experiments.starter("transfer", variant=index)
        assert state["address"] == experiments.describe("transfer", variant=index)["address"]
    exp = LetterExperiment(LearningWorkspace(tmp_path))
    reopened = exp.view("junior")
    assert reopened["address"] == second["address"] and reopened["attempt_id"] == second["attempt_id"]
    wrong = act(exp, second, "run", code=second["code"] + "vc.poke(vc.VIDEO0 + 283, vc.GREEN)\n")
    assert not wrong["result"]["passed"] and "transfer" not in wrong["completed"]
    assert wrong["result"]["differences"] == wrong["result"]["mismatches"] == []
    solved = act(exp, wrong, "run", code=second["code"] +
                 f"vc.mem[vc.VIDEO0 + ({second['row']} * vc.cols() + {second['col'] + 1}) * 4 + 3] = vc.GREEN\n")
    assert solved["result"]["variant"] == second["variant"] and solved["result"]["passed"]
    back = act(exp, solved, "select", target_id=first["attempt_id"])
    assert back["address"] == first["address"] and back["code"] == first["code"]
    restored = act(exp, back, "select", target_id=second["attempt_id"])
    assert restored["address"] == second["address"] and restored["result"] == solved["result"]


def test_retries_archive_code_and_keep_prediction_at_run_time(tmp_path, monkeypatch):
    ws = LearningWorkspace(tmp_path)
    experiment = LetterExperiment(ws)
    monkeypatch.setattr(experiments, "run_experiment", lambda *a, **kw: {"passed": True, "code": 0})
    a = start(experiment)
    a = act(experiment, a, "predict", prediction="unknown")
    a = act(experiment, a, "run", code=a["code"] + "# моя версия")
    b = act(experiment, a, "predict", prediction="right")
    assert b["result"] is None
    b = act(experiment, b, "run")
    assert b["result"]["run_id"] != a["result"]["run_id"]
    assert a["result"]["prediction"] == "unknown"
    assert len(list((experiment.archive / "runs").glob("*.json"))) == 2
    assert len(list((experiment.archive / "sources").glob("*.zip"))) == 1
    c = act(experiment, b, "retry")
    assert not c["prediction"] and "# моя версия" not in c["code"]
    assert c["completed"] == ["predict"]
    with pytest.raises(ExperimentConflict):
        act(experiment, b, "save")
    with pytest.raises(LearningError):
        act(experiment, c, "select", target_id="../other")
    d = act(experiment, c, "select", target_id=b["attempt_id"])
    assert d["code"] == b["code"] and d["result"] == b["result"]
    assert act(experiment, d, "restart")["attempt_id"] not in (b["attempt_id"], c["attempt_id"])


def test_edited_while_running_is_graded_against_archived_copy(tmp_path, monkeypatch):
    experiment = LetterExperiment(LearningWorkspace(tmp_path))
    state = start(experiment)
    state = act(experiment, state, "predict", prediction="right")
    folder = experiment._folder("junior", state["attempt_id"])
    (folder / "helper.py").write_bytes(b"answer = 6")
    (folder / "disk").mkdir()
    (folder / "disk" / "private.txt").write_bytes(b"old")

    def run(stage, copy, *, variant):
        assert stage == "predict" and variant == 0
        assert experiment.view("junior")["running"] is True
        assert not experiment.view("adult")["running"]
        assert not (copy / "disk" / "private.txt").exists()
        assert (copy / "helper.py").read_bytes() == b"answer = 6"
        assert (copy / "main.py").read_text(encoding="utf-8") == state["code"]
        (folder / "helper.py").write_bytes(b"answer = 2")
        (copy / "main.py").write_text("# Changed by user program")
        with pytest.raises(ExperimentConflict):
            act(experiment, state, "run")
        return {"passed": True, "code": 0}

    monkeypatch.setattr(experiments, "run_experiment", run)
    result = act(experiment, state, "run")
    assert not result["running"]
    assert result["changed_after_run"]
    assert result["result"]["checked_sha256"] == state["sha256"]
    archive = experiment.archive / "sources" / (result["result"]["source_sha256"] + ".zip")
    with zipfile.ZipFile(archive) as source:
        assert source.read("main.py").decode("utf-8") == state["code"]
        assert source.read("helper.py") == b"answer = 6"
        assert source.namelist() == ["helper.py", "main.py", "vcomputer.toml"]
    with pytest.raises(LearningError, match="текущий шаг"):
        act(experiment, result, "next")
    (folder / "helper.py").write_bytes(b"answer = 6")
    assert not experiment.view("junior")["changed_after_run"]
    with (folder / "vcomputer.toml").open("a") as out:
        out.write("# Changed")
    assert experiment.view("junior")["changed_after_run"]
    (folder / "main.py").write_bytes(b"# external")
    with pytest.raises(ExperimentConflict):
        act(experiment, state, "save", code="print('overwrite')")
    assert (folder / "main.py").read_bytes() == b"# external"
    assert experiment.view("junior")["sha256"] == hashlib.sha256(b"# external").hexdigest()


def test_limit_checked_before_overwriting_code(tmp_path, monkeypatch):
    exp = LetterExperiment(LearningWorkspace(tmp_path))
    state = start(exp)
    folder = exp._folder("junior", state["attempt_id"])
    size = sum(p.stat().st_size for p in folder.iterdir())
    monkeypatch.setattr(snapshots, "_MAX_TOTAL", size)
    with pytest.raises(LearningError, match="20 МиБ"):
        act(exp, state, "save", code=state["code"] + "# изменение")
    assert exp.view("junior") == state


def test_unreadable_attempt_keeps_navigation_available(tmp_path):
    exp = LetterExperiment(LearningWorkspace(tmp_path))
    first = start(exp)
    second = act(exp, first, "retry")
    script = exp._folder("junior", first["attempt_id"]) / "main.py"
    script.unlink()
    broken = act(exp, second, "select", target_id=first["attempt_id"])
    assert "main.py" in broken["unavailable"] and not broken["sha256"]
    exp = LetterExperiment(LearningWorkspace(tmp_path))
    assert exp.view("junior") == broken
    recovered = act(exp, broken, "select", target_id=second["attempt_id"])
    assert recovered == second and not script.exists()
    script.write_bytes(b"\xff")
    broken = act(exp, recovered, "select", target_id=first["attempt_id"])
    assert "UTF-8" in broken["unavailable"]
    assert not act(exp, broken, "retry")["unavailable"]
    assert script.read_bytes() == b"\xff"


def test_snapshot_excludes_disk_with_mixed_case_and_interrupted_rerun_keeps_result(tmp_path, monkeypatch):
    exp = LetterExperiment(LearningWorkspace(tmp_path))
    state = act(exp, start(exp), "predict", prediction="left")
    disk = exp._folder("junior", state["attempt_id"]) / "Disk"
    disk.mkdir()
    (disk / "work.txt").write_bytes(b"test")
    monkeypatch.setattr(experiments, "run_experiment", lambda *a, **kw: {"passed": True, "code": 0})
    checked = act(exp, state, "run")
    with zipfile.ZipFile(exp.archive / "sources" / (checked["result"]["source_sha256"] + ".zip")) as z:
        assert all("disk" not in name.lower() for name in z.namelist())

    def fail(*args, **kwargs):
        during = exp.view("junior")
        assert during["running"] and during["result"] is None
        raise OSError("no space")

    monkeypatch.setattr(experiments, "run_experiment", fail)
    with pytest.raises(OSError):
        act(exp, checked, "run")
    assert exp.view("junior") == checked
    run_id = checked["result"]["run_id"]
    partial = {"attempt_id": state["attempt_id"], "run_id": run_id}
    (exp.archive / "runs" / f"{run_id}.json").write_text(json.dumps(partial), encoding="utf-8")
    assert exp.view("junior")["result"] is None
    with pytest.raises(LearningError, match="текущий шаг"):
        act(exp, checked, "next")


def test_run_uses_the_prediction_saved_by_the_current_tab(tmp_path):
    exp = LetterExperiment(LearningWorkspace(tmp_path))
    state = act(exp, start(exp), "predict", prediction="left")
    second = act(exp, state, "predict", prediction="right")
    with pytest.raises(ExperimentConflict, match="Прогноз"):
        act(exp, state, "run", code="# старый прогноз")
    assert exp.view("junior") == second


def test_existing_progress_backup_recovers_experiment(tmp_path):
    ws = LearningWorkspace(tmp_path)
    e = LetterExperiment(ws)
    state = act(e, start(e), "predict", prediction="both")
    act(e, state, "close")
    ws.progress_path.write_bytes(b"broken")
    assert LetterExperiment(LearningWorkspace(tmp_path)).view("junior") == state


def test_experiment_api_uses_existing_session_and_detects_conflicts(tmp_path):
    service = LearningService(LearningWorkspace(tmp_path))
    with ThreadingHTTPServer(("127.0.0.1", 0), service.handler()) as server:
        server.expected_host = f"127.0.0.1:{server.server_port}"
        server.origin = f"http://{server.expected_host}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            path = server.origin + "/api/experiment"
            headers = {"X-VC-Token": service.token, "Content-Type": "application/json"}
            with pytest.raises(HTTPError) as err:
                urlopen(path, timeout=5)
            assert err.value.code == 403
            with urlopen(Request(path + "?track=adult", headers=headers), timeout=5) as response:
                data = json.load(response)
            body = json.dumps({"action": "open", "track": "adult", "attempt_id": data["attempt_id"]}).encode()
            with pytest.raises(HTTPError) as err:
                urlopen(Request(path, body, headers=headers), timeout=5)
            assert err.value.code == 403
            headers["Origin"] = server.origin
            with urlopen(Request(path, body, headers=headers), timeout=5) as response:
                data = json.load(response)
                assert data["active"] and data["track"] == "adult"
            with pytest.raises(HTTPError) as err:
                urlopen(Request(path, body, headers=headers), timeout=5)
            assert err.value.code == 409
        finally:
            server.shutdown()
            thread.join(5)
