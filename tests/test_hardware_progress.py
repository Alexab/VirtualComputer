"""Проверки истории до 0.1.12 и новых независимых свидетельств ученика."""

import pytest

from vcomputer import asm_course, lab_course
from vcomputer.learning import LearningError, LearningService, LearningWorkspace
from vcomputer.learning.experiment import ExperimentConflict
from vcomputer.learning.hardware_progress import summary


@pytest.fixture
def service(tmp_path):
    tutor = LearningService(LearningWorkspace(tmp_path / "Работа ученика"))
    try:
        yield tutor
    finally:
        tutor.cpu.close()
        tutor.lab.close()


def act(mode, view, action, **changes):
    payload = {
        k: view[k] for k in ("id", "track", "language", "stage", "attempt_id", "sha256")
    }
    return mode.action({**payload, "action": action, **changes})


def test_legacy_credits_use_correct_language_and_do_not_infer_independence():
    data = {
        "assembly": {"passed": {"asm_03_branch_transfer": {"version": 1}}},
        "laboratory": {
            "passed": {
                "lamp_practice": {"language": "asm"},
                "door_practice": {},
                "irq_transfer": {"language": "asm"},
            },
            "routes": {
                "junior": {
                    "attempts": {
                        "lamp_practice_python": [{"check": {"passed": True}}],
                        "button_transfer_python": [{"check": {"passed": False}}],
                    }
                }
            },
        },
    }
    rows = summary(data)
    assert {
        (c["source"], c["id"], c["stage"], c["language"], c["previous_version"])
        for c in rows
    } == {
        ("lab", "lamp", "practice", "python", False),
        ("lab", "lamp", "practice", "asm", False),
        ("lab", "irq", "transfer", "asm", True),
        ("cpu", "asm_03_branch", "transfer", "asm", True),
    }
    assert all(c["assisted"] is None for c in rows)


@pytest.mark.parametrize("kind", ["cpu", "lab"])
def test_old_attempt_is_available_after_rechecking_new_version(service, kind):
    mode = getattr(service, kind)
    if kind == "cpu":
        uid, section, key = "asm_03_branch", "assembly", "asm_03_branch"
        solution = {"code": asm_course.lesson(uid, "junior", "practice")["hints"][-1]}
        digest_key = "checked_sha256"
    else:
        uid, section, key = "button", "laboratory", "button_practice_python"
        task = lab_course.spec(uid, "junior", "practice", "python")
        solution = {"code": task["solution"], "circuit": task["solution_circuit"]}
        digest_key = "source"
    view = act(mode, mode.view("junior", uid), "save", **solution)
    data = mode.ws.load_progress()
    route = data[section]["routes"]["junior"]
    route.pop("selected")
    item = route["attempts"][key][0]
    item.pop("version")
    item.pop("evidence")
    item.update(
        started=True, prediction="1", check={"passed": True, digest_key: view["sha256"]}
    )
    mode.ws.save_progress(data)
    reopened = mode.view("junior", uid)
    assert (
        reopened["previous_version"]
        and not reopened["check"]
        and not reopened["forecast"]
    )
    assert reopened["history"][0]["previous_version"]
    assert not next(t for t in reopened["lessons"] if t["id"] == uid)["practice"]
    fresh = act(mode, reopened, "retry")
    assert fresh["attempt_no"] == 2 and not fresh["previous_version"]
    old = act(mode, fresh, "select", selected=reopened["attempt_id"])
    assert old["code"] == solution["code"] and old["attempt_no"] == 1
    verified = act(mode, old, "check", prediction="unknown")
    expected_version = asm_course.version(uid) if kind == "cpu" else lab_course.version(uid)
    assert verified["check"]["passed"] and verified["check"]["version"] == expected_version > 1
    assert verified["forecast"]["correct"] is None and not verified["observation"]
    assert verified["check"]["assisted"] is None
    assert (
        verified["history"][0]["previous_version"] and verified["history"][0]["passed"]
    )
    assert {row["previous_version"] for row in summary(mode.ws.load_progress())} == {
        True,
        False,
    }
    old = mode.ws.load_progress()[section]["routes"]["junior"]["attempts"][key][0]
    assert (
        old["prediction"] == "1" and old["past_checks"][0][digest_key] == view["sha256"]
    )


@pytest.mark.parametrize("kind", ["cpu", "lab"])
def test_attempt_hints_and_reflection_do_not_move_or_grade_files(service, kind):
    mode = getattr(service, kind)
    view = mode.view("junior")
    assert not view["hints"] and view["hint_total"] == 3 and "answer" not in view
    for level in range(1, 4):
        view = act(mode, view, "hint", level=level)
        assert view["assisted"] and view["full_solution"] == (level == 3)
        assert len(mode.view("junior")["hints"]) == level
    old = act(mode, view, "save", reflection="Мой вывод")
    with pytest.raises(ExperimentConflict):
        act(mode, old, "save", previous_reflection="", reflection="Другая вкладка")
    fresh = act(mode, old, "retry")
    assert not fresh["hints"] and not fresh["assisted"] and not fresh["reflection"]
    assert not fresh["check"] and not fresh["credits"] and not fresh["observation"]
    assert fresh["sha256"] == old["sha256"]
    with pytest.raises(ExperimentConflict):
        act(mode, old, "save", code="wrong attempt")
    with pytest.raises(LearningError):
        act(mode, fresh, "select", selected="..")
    prior = act(mode, fresh, "select", selected=old["attempt_id"])
    assert prior["assisted"] and mode.view("junior")["reflection"] == "Мой вывод"
    assert not mode.view("adult")["assisted"] and not summary(mode.ws.load_progress())


def test_forecast_does_not_change_with_resubmission_or_impersonate_an_observation(
    service,
):
    lab = service.lab
    task = lab_course.spec("button", "junior", "practice", "python")
    wrong = str(1 - task["answer"])
    start = lab.view("junior", "button")
    failed = act(lab, start, "check", prediction=wrong)
    assert not failed["check"]["passed"] and not failed["observation"]
    assert "answer" not in failed and "correct" not in failed["forecast"]
    solved = act(
        lab,
        failed,
        "check",
        prediction=str(task["answer"]),
        code=task["solution"],
        circuit=task["solution_circuit"],
    )
    assert solved["check"]["passed"] and not solved["observation"]
    assert (
        solved["forecast"]["choice"] == wrong and solved["forecast"]["correct"] is False
    )
    assert solved["prediction"] == str(task["answer"])
    assert solved["check"]["assisted"] is False
    for _ in range(3):
        solved = act(lab, solved, "hint")
    assert solved["assisted"] and not solved["check"]["assisted"]
    broken = act(lab, solved, "check", circuit=task["circuit"])
    assert not broken["check"]["passed"] and broken["check"]["assisted"]
    assert broken["credits"][0]["assisted"] is False
    assert (
        not broken["history"][0]["previous_version"] and broken["history"][0]["passed"]
    )
    assert not lab.view("junior", "button", "practice", "asm")["hints"]


def test_both_languages_keep_their_own_records_after_restart(service):
    lab = service.lab
    for language in ("python", "asm"):
        view = lab.view("adult", "lamp", "practice", language)
        task = lab_course.spec("lamp", "adult", "practice", language)
        if language == "asm":
            for _ in range(3):
                view = act(lab, view, "hint")
        result = act(
            lab, view, "check", prediction=str(task["answer"]), code=task["solution"]
        )
        assert result["forecast"]["correct"] is True and result["check"]["passed"]
    rows = summary(LearningWorkspace(lab.ws.root).load_progress())
    assert {(c["language"], c["assisted"]) for c in rows} == {
        ("asm", True),
        ("python", False),
    }
    for language in ("python", "asm"):
        view = lab.view("junior", "lamp", "practice", language)
        assert len(view["credits"]) == 2 and not view["check"] and not view["history"]


def test_summary_does_not_confuse_a_hint_with_a_solution_or_expose_notes(service):
    cpu = service.cpu
    hinted = act(cpu, cpu.view("junior"), "hint")
    checked = act(cpu, hinted, "check", code=asm_course.SAMPLE, prediction="1")
    credit, = checked["credits"]
    assert credit["assisted"] and credit["hints_used"] == 1
    assert not credit["full_solution"] and not credit["explained"]
    note = "Значение A попадает в видеопамять после STORE."
    explained = act(cpu, checked, "save", reflection=note)
    assert explained["credits"][0]["explained"]
    assert note not in str(explained["credits"])
    assert explained["forecast"]["correct"] and not explained["observation"]
    assert explained["check"]["passed"] and explained["credits"][0]["track"] == "junior"


def test_recheck_keeps_legacy_credit_even_if_the_last_run_failed(service):
    cpu = service.cpu
    uid = "asm_03_branch"
    first = act(cpu, cpu.view("junior", uid), "save")
    data = cpu.ws.load_progress()
    state = data["assembly"]
    state["passed"][uid] = {"version": 1, "track": "junior", "source": "earlier"}
    state["routes"]["junior"]["attempts"][uid][0]["check"] = {"passed": False}
    cpu.ws.save_progress(data)
    solution = asm_course.lesson(uid, "junior", "practice")["hints"][-1]
    verified = act(cpu, first, "check", code=solution)
    assert verified["check"]["passed"]
    assert {row["previous_version"] for row in verified["credits"]} == {True, False}


def test_cpu_blank_start_evidence_survives_reopening_a_previously_populated_file(service):
    cpu = service.cpu
    uid = "asm_03_branch"
    task = uid + "_transfer"
    start = cpu.view("junior", uid, "transfer")
    assert start["from_blank"] and start["code"] == ""
    source = asm_course.lesson(uid, "junior", "practice")["hints"][-1].replace("ADD ONE", "ADD ONE\nADD ONE")
    old = act(cpu, start, "save", code=source)
    state = cpu.ws.load_progress()
    item = state["assembly"]["routes"]["junior"]["attempts"][task][0]
    item.pop("from_blank")
    item["version"] = 2
    item["evidence"] = {"2": {"reflection": "Моё старое объяснение."}}
    cpu.ws.save_progress(state)
    rechecked = act(cpu, old, "check", from_blank=True)
    assert rechecked["check"]["passed"] and not rechecked["check"]["from_blank"]
    assert not rechecked["credits"][0]["from_blank"]
    assert rechecked["older_notes"][0]["reflection"] == "Моё старое объяснение."
    fresh = act(cpu, rechecked, "retry")
    assert fresh["from_blank"] and fresh["code"] == "" and not fresh["check"]
    verified = act(cpu, fresh, "check", code=source)
    assert verified["check"]["passed"] and verified["check"]["from_blank"]
    assert verified["credits"][0]["from_blank"]
    restored = act(cpu, verified, "select", selected=old["attempt_id"])
    assert not restored["from_blank"] and restored["credits"][0]["from_blank"]
    assert cpu.view("adult", uid, "transfer")["credits"][0]["from_blank"]


def test_cpu_first_prediction_is_distinct_from_failed_assembly_and_key_plan(service):
    cpu = service.cpu
    start = cpu.view("adult", "asm_04_input", "transfer")
    pairs = ["00", "01", "11", "10"]
    prediction = act(cpu, start, "save", pairs=pairs)
    assert prediction["pairs"] == pairs and not prediction["pairs_locked"]
    failed = act(cpu, prediction, "assemble", code="BAD", prediction="1", pairs=pairs)
    assert failed["check"]["code"] == 2 and not failed["observation"]
    assert "answer" not in failed and "debrief" not in failed
    assert failed["forecast"]["choice"] == "1" and "correct" not in failed["forecast"]
    assert failed["pairs_locked"]
    with pytest.raises(ExperimentConflict):
        act(cpu, failed, "save", pairs=["00"] * 4)
    with pytest.raises(LearningError):
        act(cpu, failed, "save", pairs=["00"])
    checked = act(cpu, failed, "check", code="HALT", prediction="2")
    assert checked["forecast"]["choice"] == "1" and not checked["forecast"]["correct"]
    assert checked["pairs"] == pairs and checked["debrief"] and not checked["observation"]
    assert not checked["check"]["passed"]


def test_cpu_free_program_has_no_automatic_credit_and_example_has_own_file(service):
    cpu = service.cpu
    start = cpu.view("adult", "free")
    assert start["code"] == "" and not start["options"]
    mine = act(cpu, start, "save", code="LDI 7\nHALT", reflection="В A число 7.")
    example = act(cpu, mine, "retry", example=True)
    assert example["code"] == asm_course.SAMPLE and example["attempt_id"] != mine["attempt_id"]
    with pytest.raises(LearningError):
        act(cpu, example, "check")
    old = act(cpu, example, "select", selected=mine["attempt_id"])
    assert old["code"] == mine["code"] and old["reflection"] == mine["reflection"]
    assert not old["check"] and not summary(cpu.ws.load_progress())
