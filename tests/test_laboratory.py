"""Пользовательские действия лаборатории с настоящим процессом и папкой ученика."""

import threading
from types import SimpleNamespace

import pytest

from vcomputer import lab_course
from vcomputer.learning import (
    LearningError,
    LearningService,
    LearningWorkspace,
    laboratory,
)
from vcomputer.learning.experiment import ExperimentConflict


@pytest.fixture
def lab(tmp_path):
    service = LearningService(LearningWorkspace(tmp_path / "Курс с пробелами"))
    try:
        yield service.lab
    finally:
        service.lab.close()


def act(lab, view, action, **data):
    keys = ("id", "track", "language", "stage", "sha256")
    payload = {key: view[key] for key in keys}
    if view["debug"]:
        payload.update(run_id=view["debug"]["run_id"], seq=view["debug"]["seq"] + 1)
    return lab.action(dict(payload, action=action, **data))


def solution(view):
    task = lab_course.spec(view["id"], view["track"], view["stage"], view["language"])
    return {"code": task["solution"], "circuit": task["solution_circuit"], "prediction": "unknown"}


@pytest.mark.parametrize("language", ["python", "asm"])
def test_short_pulse_steps_restart_and_stale_commands(lab, language):
    start = lab.view("junior", "button", "practice", language)
    assert "answer" not in start and "cases" not in start
    with pytest.raises(LearningError, match="прогноз"):
        act(lab, start, "run")
    view = act(lab, start, "run", paused=True, **solution(start))
    assert view["debug"]["status"] == "paused", view["debug"]["error"]
    assert view["debug"]["tick"] == 0 and "explanation" not in view
    assert not view["observation"] and "answer" not in view
    first = act(lab, view, "event", events={"button": 1})
    second = act(lab, first, "event", events={"button": 0})
    with pytest.raises(ExperimentConflict):
        act(lab, first, "frame")
    on = act(lab, second, "frame")
    assert on["observation"]["tick"] == 1 and on["explanation"]
    assert on["debug"]["modules"]["lamp"] == 1
    assert (on["debug"]["applied_seq"], on["debug"]["applied_tick"]) == (1, 1)
    off = act(lab, on, "frame")
    assert off["debug"]["modules"]["lamp"] == 0
    assert off["observation"] == on["observation"] and off["observation"]["modules"]["lamp"] == 1
    assert (off["debug"]["applied_seq"], off["debug"]["applied_tick"]) == (2, 2)
    stopped = act(lab, off, "stop")
    assert lab.session._run.proc is None
    again = act(lab, stopped, "run", paused=True)
    assert again["debug"]["status"] == "paused", again["debug"]["error"]
    assert again["debug"]["history"] == []
    assert again["debug"]["previous"] == stopped["debug"]["history"]
    with pytest.raises(ExperimentConflict):
        act(lab, off, "frame")
    assert lab.view("junior")["debug"]["run_id"] == again["debug"]["run_id"]


def test_delayed_manual_frame_keeps_both_button_events(lab, monkeypatch):
    start = lab.view("junior", "button", "practice", "asm")
    view = act(lab, start, "run", paused=True, **solution(start))
    assert view["debug"]["status"] == "paused", view["debug"]["error"]
    worker = lab.session._worker
    # Моделируем задержку между командой и пробуждением рабочего потока.
    clock = SimpleNamespace(monotonic=lambda: 3.0 if threading.current_thread() is worker else 0.0)
    monkeypatch.setattr(laboratory, "time", clock)
    pressed = act(lab, view, "event", events={"button": 1})
    released = act(lab, pressed, "event", events={"button": 0})
    on = act(lab, released, "frame")
    off = act(lab, on, "frame")
    assert [(s["debug"]["modules"]["lamp"], s["debug"]["applied_seq"]) for s in (on, off)] == [
        (1, 1), (0, 2),
    ]


def test_stop_does_not_kill_during_process_cleanup(monkeypatch):
    # Закрытие процесса в рабочем потоке длится дольше ожидания в stop.
    # Попытка kill в этот момент обращалась к уже закрываемому дескриптору.
    killed = threading.Event()

    class SlowCleanup:
        def __init__(self, *args):
            self.current = {}
            self.proc = SimpleNamespace(is_alive=lambda: True, kill=killed.set)

        def close(self):
            killed.wait(.6)
            self.proc = None

    monkeypatch.setattr(laboratory, "DeviceRun", SlowCleanup)
    board = laboratory.LiveBoard("asm", "HALT", {"modules": []}, paused=True, previous=[])
    board.close()
    assert not killed.is_set()
    assert not board._worker.is_alive()
    assert board._run.proc is None


def test_repair_assembly_and_preserve_attempt(lab):
    start = lab.view("adult", "lamp", "practice", "asm")
    error = act(lab, start, "run", code="LDI 0\nXXX", prediction="0")
    assert error["debug"]["status"] == "error"
    assert error["debug"]["error"]["line"] == 2
    assert not error["observation"] and "answer" not in error and "explanation" not in error
    fixed = act(lab, error, "check", **solution(error))
    assert fixed["check"]["passed"]
    assert fixed["check"]["first_sample"]["modules"]["lamp"] == 1
    assert fixed["forecast"]["choice"] == "0" and not fixed["observation"]
    assert act(lab, fixed, "save", code="HALT")["check"] is None
    with pytest.raises(ExperimentConflict):
        act(lab, fixed, "save", code="WAIT")
    new = act(lab, lab.view("adult"), "retry")
    assert new["code"] == start["code"] and new["attempts"] == 2
    assert any(p.read_text(encoding="utf-8") == "HALT" for p in lab.ws.root.rglob("main.asm"))


def test_transfer_portfolio_and_other_route(lab):
    start = lab.view("junior", "door", "transfer", "python")
    checked = act(lab, start, "check", **solution(start))
    assert checked["check"]["passed"]
    saved = act(lab, checked, "portfolio", note="Дверь управляет светом.")
    project, = lab.ws.portfolio.list()
    assert project["id"] == saved["project_id"]
    assert project["description"] == "Дверь управляет светом."
    other = lab.view("adult", "door", "transfer", "asm")
    lesson = next(x for x in other["lessons"] if x["id"] == "door")
    assert not lesson["transfer"] and not lesson["practice"]
    assert [(c["language"], c["stage"]) for c in other["credits"]] == [("python", "transfer")]
    assert other["attempts"] == 0 and not other["hints"]


@pytest.mark.parametrize("language", ["python", "asm"])
def test_retry_button_transfer_keeps_new_pins_after_practice(lab, language):
    practice = lab.view("junior", "button", "practice", language)
    act(lab, practice, "save", **solution(practice))
    transfer = lab.view("junior", "button", "transfer", language)
    copied = act(lab, transfer, "check", **solution(practice))
    assert not copied["check"]["passed"]
    retried = act(lab, copied, "retry")
    assert retried["attempts"] == 2 and retried["stage"] == "transfer"
    assert retried["code"] == transfer["code"] and retried["circuit"]["wires"] == []
    assert retried["prediction"] is None and not retried["hints"]
    current = act(lab, retried, "check", **solution(retried))
    assert current["check"]["passed"]
    assert current["circuit"]["wires"] == [["button.out", "P1"], ["P4", "lamp.in"]]
    restored = lab.view("junior")
    for field in ("instruction", "question", "explanation"):
        assert "P1" in restored[field] and "P4" in restored[field]
        assert "P2" not in restored[field] and "P5" not in restored[field]
    assert lab.view("junior", "button", "practice", language)["circuit"] == solution(practice)["circuit"]


@pytest.mark.parametrize("language", ["asm", "python"])
def test_replay_applies_case_inputs_on_boundaries_including_held_button(lab, language):
    start = lab.view("junior", "button", "practice", language)
    assert len(start["scenarios"]) >= 2
    assert all(set(s) == {"label", "ticks"} for s in start["scenarios"])
    with pytest.raises(LearningError, match="сценарий"):
        act(lab, start, "run", replay=-1, **solution(start))
    with pytest.raises(LearningError):
        act(lab, start, "run", replay=0, prediction="unknown")
    view = act(lab, start, "run", replay=0, **solution(start))
    assert view["debug"]["status"] == "paused"
    assert view["debug"]["replay"]["changes"] == {"button": 0}
    with pytest.raises(LearningError, match="Входы задаёт"):
        act(lab, view, "event", events={"button": 1})
    for i, pressed in enumerate([0, 1, 1, 0, 1], 1):
        if language == "asm":
            view = act(lab, view, "step")
            assert view["debug"]["tick"] == i - 1
            assert view["debug"]["values"]["button"] == pressed
        view = act(lab, view, "frame")
        snap = view["debug"]
        assert snap["tick"] == i and snap["time_ms"] == i * 10
        assert snap["modules"]["lamp"] == pressed
    assert snap["replay"]["changes"] is None and snap["status"] == "stopped"
    assert not view["check"] and not view["credits"]
    other = act(lab, view, "run", replay=1)
    assert other["debug"]["replay"]["changes"] == {"button": 1}
    assert act(lab, other, "frame")["debug"]["modules"]["lamp"] == 1


def test_forecast_revision_preserves_check_and_help_without_reusing_answer(lab, monkeypatch):
    original = lab_course.spec
    view = lab.view("adult", "lamp")
    view = act(lab, view, "hint")
    view = act(lab, view, "check", **solution(view))
    assert view["check"]["passed"] and view["forecast"]["choice"] == "unknown"

    def revised(*args):
        return {**original(*args), "forecast_version": view["forecast_version"] + 1}

    monkeypatch.setattr(lab_course, "spec", revised)
    fresh = lab.view("adult", "lamp")
    assert not fresh["forecast"] and "answer" not in fresh and not fresh["prediction"]
    assert fresh["previous_forecast"] and fresh["hints"] == view["hints"] and fresh["check"]["passed"]
    saved = act(lab, fresh, "save")
    assert saved["previous_forecast"] and not saved["forecast"]
    data = lab.ws.load_progress()["laboratory"]["routes"]["adult"]
    item = data["attempts"]["lamp_practice_python"][0]
    facts = item["evidence"][str(saved["version"])]
    assert facts["past_forecasts"][0]["forecast"] == view["forecast"]


def test_free_can_store_explanation_without_any_automatic_credit(lab):
    start = lab.view("adult", "free", "practice", "asm")
    assert not start["scenarios"]
    note = "Зажигаю лампу на первом такте."
    saved = act(lab, start, "save", reflection=note)
    saved = act(lab, saved, "portfolio", note=saved["reflection"])
    project, = lab.ws.portfolio.list()
    assert project["description"] == note and saved["project_id"] == project["id"]
    assert not saved["check"] and not saved["forecast"] and not saved["credits"]


@pytest.mark.parametrize("language", ["asm", "python"])
def test_free_keeps_previous_wiring_for_comparison_after_changing_a_wire(lab, language):
    free = lab.view("junior", "free", "practice", language)
    sample = solution(lab.view("junior", "lamp", "practice", language))
    first = act(lab, free, "run", paused=True, **sample)
    first = act(lab, first, "frame")
    assert first["debug"]["modules"]["lamp"] == 1
    assert first["observation"]["tick"] == 1 and not first["forecast"]
    moved = {**first["circuit"], "wires": [["P1", "lamp.in"]]}
    second = act(lab, first, "run", paused=True, circuit=moved)
    second = act(lab, second, "frame")
    assert second["debug"]["previous_circuit"] == first["circuit"]
    assert second["debug"]["previous"][0]["modules"]["lamp"] == 1
    assert second["debug"]["modules"]["lamp"] == 0
    assert second["observation"]["source"] == first["sha256"]
    assert not second["check"] and not second["credits"]


def test_worksheet_records_first_answers_separately_and_rejects_stale_write(lab):
    start = lab.view("adult", "traffic", "practice", "asm")
    assert start["table"]["rows"][0][2] == "?" and not start["worksheet"]
    with pytest.raises(LearningError, match="таблице"):
        act(lab, start, "save", worksheet={"0:0": "не вопрос"})
    first = act(lab, start, "save", worksheet={"0:2": "4"})
    paused = act(lab, first, "run", prediction="unknown", paused=True)
    assert paused["forecast"]["worksheet"] == {"0:2": "4"} and not paused["observation"]
    stopped = act(lab, paused, "stop")
    corrected = act(lab, stopped, "save", worksheet={"0:2": "1"}, previous_worksheet=first["worksheet"])
    assert corrected["worksheet"] == {"0:2": "1"} and corrected["forecast"]["worksheet"] == first["worksheet"]
    with pytest.raises(ExperimentConflict, match="Таблица"):
        act(lab, stopped, "save", worksheet={"0:2": "0"}, previous_worksheet=first["worksheet"])
    assert lab.view("adult", "traffic", "practice", "asm")["worksheet"] == corrected["worksheet"]
    assert not act(lab, corrected, "retry")["worksheet"]


@pytest.mark.parametrize("track", ["junior", "adult"])
@pytest.mark.parametrize("language", ["asm", "python"])
def test_public_guide_has_only_learner_material_and_replay_titles(lab, track, language):
    for uid in laboratory.TOPICS:
        if uid == "irq" and language == "python":
            continue
        for stage in (["practice"] if uid == "free" else ["practice", "transfer"]):
            view = lab.view(track, uid, stage, language)
            assert len(view["steps"]) == 3 and view["table"]["headers"] and view["table"]["rows"]
            assert all(len(row) == len(view["table"]["headers"]) for row in view["table"]["rows"])
            assert not {"solution", "solution_circuit", "cases", "checks", "answer", "explanation"} & view.keys()
            assert all(set(s) == {"label", "ticks"} and s["ticks"] > 0 for s in view["scenarios"])
            assert view["hint_total"] == (3 if stage == "practice" and uid != "free" else 0)
            if uid == "free":
                assert not view["options"] and not view["scenarios"]
            else:
                assert view["options"] and view["scenarios"]
            if language == "python":
                assert not view["operations"]
            elif uid == "irq":
                assert any(op["name"] == "IRET" for op in view["operations"])
