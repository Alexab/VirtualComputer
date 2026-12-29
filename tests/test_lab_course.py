"""Контроль учебных программ на обоих языках и реальных схемах."""

import json
import re
from contextlib import closing
from copy import deepcopy

import pytest

from vcomputer import lab
from vcomputer.assembly import assemble
from vcomputer.lab_course import LESSONS, observe, spec, validate
from vcomputer.lab_runtime import DeviceRun, simulate
from vcomputer.learning import LearningError
from vcomputer.processor import Processor, blank_memory

_PAIRS = [(uid, lang) for uid in LESSONS if uid != "free"
          for lang in ("python", "asm") if uid != "irq" or lang == "asm"]


@pytest.mark.parametrize("uid,lang", _PAIRS)
@pytest.mark.parametrize("stage", ["practice", "transfer"])
def test_course_descriptions_and_reference_wiring(uid, lang, stage):
    a = spec(uid, "junior", stage, lang)
    b = spec(uid, "adult", stage, lang)
    assert a["instruction"] != b["instruction"]
    assert a["code"] and a["code"] != a["solution"]
    assert a["explanation"] and a["question"] and 0 <= a["answer"] < len(a["options"])
    assert a["cases"] == b["cases"] and a["cases"]
    assert a["code"] == b["code"] and a["solution"] == b["solution"]
    assert a["solution_circuit"] == b["solution_circuit"]
    assert validate(uid, stage, b["solution_circuit"]) == ""
    if stage == "practice":
        assert len(a["hints"]) == 3 and a["solution"] in a["hints"][-1]
    else:
        assert not a["hints"]
        assert spec(uid, "junior", "practice", lang)["cases"] != a["cases"]
    json.dumps(a, ensure_ascii=False, allow_nan=False)


@pytest.mark.parametrize("uid,lang", _PAIRS)
@pytest.mark.parametrize("stage", ["practice", "transfer"])
def test_lab_examples_and_incomplete_solutions(uid, lang, stage):
    task = spec(uid, "junior", stage, lang)
    for case in task["cases"]:
        history = simulate(lang, task["solution"], task["solution_circuit"], case["inputs"])
        rows = observe(case, history)
        assert rows and all(row["ok"] for row in rows), [row for row in rows if not row["ok"]]
        assert all(isinstance(row[k], str) for row in rows for k in ("before", "after", "label", "note"))
        if uid == "alarm" and case is task["cases"][0]:
            active = int(stage == "transfer")
            assert history[0]["modules"]["door"] == active
            assert history[40]["modules"]["door"] == 1 - active
            assert history[150]["modules"]["door"] == active
            assert history[349]["out"] == 9
            assert history[350]["out"] == 8
            assert history[351]["out"] == 0
            assert all(s["dir"] == 9 and not s["out"] & ~9 for s in history)
    case = task["cases"][0]
    history = simulate(lang, task["code"], task["solution_circuit"], case["inputs"])
    assert any(not row["ok"] and row["note"] for row in observe(case, history))


def test_button_needs_separate_lines_and_wiring_order_is_irrelevant():
    task = spec("button", "adult", "practice", "python")
    assert validate("button", "practice", task["circuit"])
    circuit = deepcopy(task["solution_circuit"])
    circuit["wires"] = [pair[::-1] for pair in reversed(circuit["wires"])]
    assert not validate("button", "practice", circuit)
    circuit["wires"].append(["button.out", "lamp.in"])
    assert validate("button", "practice", circuit)
    assert validate("button", "transfer", task["solution_circuit"])
    assert validate("button", "practice", {"version": 1})


@pytest.mark.parametrize("stage,source,target", [("practice", 2, 5), ("transfer", 1, 4)])
@pytest.mark.parametrize("lang", ["python", "asm"])
def test_button_signals_match_wiring_and_prompts(stage, source, target, lang):
    for track in ("junior", "adult"):
        task = spec("button", track, stage, lang)
        assert task["solution_circuit"]["wires"] == [
            ["button.out", f"P{source}"], [f"P{target}", "lamp.in"]]
        for field in ("instruction", "question", "explanation"):
            assert set(re.findall(r"P[0-7]", task[field])) == {f"P{source}", f"P{target}"}
        if stage == "practice":
            assert all(str(1 << pin) in task["hints"][1] for pin in (source, target))
        else:
            assert not task["hints"]
        for case in task["cases"]:
            for state in case["checks"]:
                assert state["dir"] == 1 << target
                assert state["out"] == state[f"pins.P{source}"] << target


@pytest.mark.parametrize("uid,stage,period", [
    ("timer", "practice", 250), ("timer", "transfer", 100),
    ("irq", "practice", 250), ("irq", "transfer", 500),
])
def test_timer_question_matches_the_scheduled_events(uid, stage, period):
    for track in ("junior", "adult"):
        for lang in (("asm",) if uid == "irq" else ("python", "asm")):
            task = spec(uid, track, stage, lang)
            for field in ("instruction", "question", "explanation"):
                assert f"{period} мс" in task[field]
            checks = task["cases"][0]["checks"]
            assert all(s["timer.period"] == period for s in checks)
            events = sum(s["timer.pending"] for s in checks)
            assert task["options"][task["answer"]] == str(events)
            assert events == 2000 // period
            assert checks[-2]["out"] == events - 1
            assert checks[-1]["out"] == events
            assert sum(s["timer.irq"] for s in checks) == (events if uid == "irq" else 0)


def _timer_states(task, lang, steps):
    """Читаем по такту, не накапливая тысячи полных снимков в памяти."""
    code, circuit = task["solution"], task["solution_circuit"]
    if lang == "python":
        with closing(DeviceRun(lang, code, circuit)) as run:
            for _ in range(steps):
                yield run.step({}), None
    else:
        # У учебного процессора есть собственная граница такта. Вызов напрямую
        # экономит десятки тысяч пересылок трассы по межпроцессному каналу.
        memory = blank_memory()
        board = lab.Board(memory, circuit)
        cpu = Processor(assemble(code), memory, board.tick, board)
        for _ in range(steps):
            cpu.advance()
            yield board.snapshot(), cpu


@pytest.mark.parametrize("uid,lang", [("timer", "python"), ("timer", "asm"), ("irq", "asm")])
@pytest.mark.parametrize("stage", ["practice", "transfer"])
def test_timer_reference_program_runs_past_byte_wrap(uid, lang, stage):
    task = spec(uid, "junior", stage, lang)
    period = task["cases"][0]["checks"][0]["timer.period"]
    steps = 257 * period // lab.TICK_MS + 1
    with closing(_timer_states(task, lang, steps)) as states:
        for tick, (snap, cpu) in enumerate(states, 1):
            now = tick * lab.TICK_MS
            count = (now - lab.TICK_MS) // period
            assert snap["time_ms"] == now
            assert snap["dir"] == 31 and snap["out"] == count % 256
            assert snap["timer"]["pending"] == int(now % period == 0)
            if count in (31, 32, 255, 256, 257) and now % period == lab.TICK_MS:
                lamps = sum(snap["modules"][f"lamp{i}"] << i for i in range(5))
                assert lamps == count % 32
                if uid == "irq":
                    trace = list(cpu.trace)[-12:]
                    assert any(row["irq"] == "enter" for row in trace)
                    assert any(row["name"] == "IRET" for row in trace)
                    assert cpu.context is None
    assert tick == steps and snap["out"] == 1


def test_short_trace_and_wrong_direction_cannot_pass():
    task = spec("button", "junior", "practice", "python")
    case = task["cases"][0]
    assert not observe(case, [])[0]["ok"]
    wrong = task["solution"].replace("DIR] = 32", "DIR] = 36")
    states = simulate("python", wrong, task["solution_circuit"], case["inputs"])
    assert any(not row["ok"] and "конфликт" in row["note"] for row in observe(case, states))


def test_free_has_no_automatic_grade():
    task = spec("free", "junior", "practice", "asm")
    assert not task["cases"] and not task["hints"]
    assert not validate("free", "practice", task["circuit"])
    for args in (("bad", "adult", "practice", "asm"), ("button", "x", "practice", "python"),
                 ("lamp", "junior", "x", "python"), ("traffic", "adult", "practice", "x")):
        with pytest.raises(LearningError):
            spec(*args)


def _alternative(lang, source):
    """Другой способ записи байтов в Python или загрузки констант на процессоре."""
    if lang == "python":
        return re.sub(r"m\[(vc\.\w+)\] = (.+)", r"vc.poke(\1, \2)", source)
    values = {}

    def to_load(match):
        value = match[1]
        name = f"constant_{value}"
        values[name] = value
        return f"LOAD {name}"

    body = re.sub(r"LDI (\d+)\b", to_load, source)
    return body + "".join(f"{name}: .byte {n}\n" for name, n in values.items())


@pytest.mark.parametrize("uid,lang", _PAIRS)
def test_other_program_and_frozen_output(uid, lang):
    task = spec(uid, "adult", "transfer" if uid == "lamp" else "practice", lang)
    code = _alternative(lang, task["solution"])
    assert code != task["solution"]
    case = task["cases"][0]
    history = simulate(lang, code, task["solution_circuit"], case["inputs"])
    assert all(r["ok"] for r in observe(case, history))
    frozen = deepcopy(history)
    for state in frozen:
        for key in ("dir", "out", "brightness", "pwm", "uart", "spi", "i2c"):
            state[key] = history[0][key]
        for name in state["modules"]:
            if name not in state["values"]:
                state["modules"][name] = history[0]["modules"][name]
    assert any(not r["ok"] for r in observe(case, frozen))


def test_history_checks_between_displayed_ticks():
    task = spec("delay", "adult", "practice", "python")
    case = task["cases"][0]
    history = simulate("python", task["solution"], task["solution_circuit"], case["inputs"])
    assert history[70]["modules"]["pilot"] == 1
    assert history[199]["timer"]["pending"] == 1
    assert history[200]["modules"]["lamp"] == 0
    history[50]["modules"]["lamp"] = 0
    rows = observe(case, history)
    assert len(rows) < 12 and any(not row["ok"] and "такт 51" in row["label"] for row in rows)


def test_alarm_chooses_other_gpio_and_restarts_at_new_event():
    task = spec("alarm", "junior", "practice", "python")
    circuit = deepcopy(task["solution_circuit"])
    assert validate("alarm", "practice", task["circuit"])
    circuit["wires"][0][1] = "P6"
    assert not validate("alarm", "practice", circuit)
    assert validate("alarm", "transfer", circuit)
    case = task["cases"][0]
    code = task["solution"].replace("GPIO_IN] & 4", "GPIO_IN] & 64")
    history = simulate("python", code, circuit, case["inputs"])
    assert all(r["ok"] for r in observe(case, history))
    assert history[200]["modules"]["lamp"] == 1
    assert history[349]["modules"]["pilot"] == history[349]["modules"]["lamp"] == 1
    assert history[350]["modules"]["lamp"] == 0
    history[50]["out"] |= 128
    assert any(not r["ok"] for r in observe(case, history))
    circuit["wires"][0][1] = "P0"
    assert validate("alarm", "practice", circuit)


@pytest.mark.parametrize("uid", ["spi", "i2c"])
def test_open_or_partial_bus_cannot_pass(uid):
    task = spec(uid, "junior", "transfer", "python")
    assert validate(uid, "transfer", task["circuit"])
    circuit = deepcopy(task["solution_circuit"])
    circuit["wires"].pop()
    assert validate(uid, "transfer", circuit)


def test_uart_queue_drops_new_byte_then_recovers():
    task = spec("uart", "junior", "practice", "python")
    case = next(case for case in task["cases"] if sum(bool(event) for event in case["inputs"]) > 16)
    history = simulate("python", task["solution"], task["solution_circuit"], case["inputs"])
    assert history[16]["uart"]["status"] & 4
    assert not history[17]["uart"]["status"] & 4
    assert history[18]["uart"]["rx"] == 0 and history[18]["uart"]["status"] & 32
    assert history[-1]["uart"]["status"] & 16
    assert history[-1]["uart"]["sent"] == [7, 0, *range(2, 16)]


def test_wrong_spi_order_and_unknown_i2c_address_get_useful_feedback():
    for uid, old, new in (("spi", "vc.vsync()\n", ""), ("i2c", "ADDR] = 64", "ADDR] = 66")):
        task = spec(uid, "junior", "practice", "python")
        broken = task["solution"].replace(old, new, 1)
        case = task["cases"][0]
        history = simulate("python", broken, task["solution_circuit"], case["inputs"])
        assert any(not row["ok"] and row["note"] for row in observe(case, history))


@pytest.mark.parametrize("uid", [key for key in LESSONS if key != "free"])
def test_changed_problem_needs_a_new_solution(uid):
    language = "asm" if uid == "irq" else "python"
    old = spec(uid, "junior", "practice", language)
    task = spec(uid, "junior", "transfer", language)
    case = task["cases"][0]
    history = simulate(language, old["solution"], task["solution_circuit"], case["inputs"])
    assert any(not row["ok"] for row in observe(case, history))
