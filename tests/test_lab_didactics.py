"""Промежуточные события важны не меньше последнего значения на плате."""

from copy import deepcopy
from itertools import pairwise

import pytest

from vcomputer import lab, lab_course
from vcomputer.assembly import TABLE, assemble
from vcomputer.memmap import USER_RAM
from vcomputer.processor import Processor, blank_memory


def _asm(uid, stage="transfer"):
    return lab_course.spec(uid, "junior", stage, "asm")


def _simulate(task, code, number=0):
    """Тестируем редакторские заготовки непосредственно на модели процессора."""
    memory = blank_memory()
    board = lab.Board(memory, task["solution_circuit"])
    cpu = Processor(assemble(code), memory, board.tick, board)
    history = []
    for changes in task["cases"][number]["inputs"]:
        board.apply(changes)
        cpu.advance()
        assert cpu.error is None
        snapshot = board.snapshot()
        snapshot["cpu"] = {"interrupt": cpu.interrupt.copy()}
        history.append(snapshot)
        if cpu.status == "halted":
            break
    return history, cpu


def _errors(task, source, number=0):
    history, _ = _simulate(task, source, number)
    return [row for row in lab_course.observe(task["cases"][number], history) if not row["ok"]]


@pytest.mark.parametrize("uid", lab_course.LESSONS)
@pytest.mark.parametrize("track", ["junior", "adult"])
def test_wiring_table_prediction_and_language_reference(uid, track):
    for lang in (["asm"] if uid == "irq" else ["python", "asm"]):
        practice = lab_course.spec(uid, track, "practice", lang)
        if uid == "free":
            assert not practice["question"] and not practice["options"] and practice["answer"] is None
            assert not practice["cases"] and not practice["hints"]
            tasks = [practice]
        else:
            transfer = lab_course.spec(uid, track, "transfer", lang)
            assert practice["question"] != transfer["question"]
            assert practice["cases"] != transfer["cases"]
            assert not transfer["hints"]
            assert len(practice["hints"]) == 3
            for a, b in practice["solution_circuit"]["wires"]:
                assert f"{a} ↔ {b}" in practice["hints"][-1]
            tasks = [practice, transfer]
        for task in tasks:
            assert task["forecast_version"] == 2
            assert len(task["steps"]) == 3 and all(task["steps"])
            table = task["table"]
            assert table["rows"] and all(len(row) == len(table["headers"]) for row in table["rows"])
            assert all(isinstance(cell, str) for row in table["rows"] for cell in row)
            if lang == "asm":
                assert set(task["opcodes"]) <= {op.name for op in TABLE}
                for source in (task["code"], task["solution"]):
                    program = assemble(source)
                    used = {program.image[pc - USER_RAM] for pc in program.lines}
                    assert {op.name for op in TABLE if op.opcode in used} <= set(task["opcodes"])
            else:
                assert not task["opcodes"]


@pytest.mark.parametrize("uid", [uid for uid in lab_course.LESSONS if uid != "free"])
def test_asm_reference_starter_and_old_solution(uid):
    for stage in ("practice", "transfer"):
        task = _asm(uid, stage)
        for i in range(len(task["cases"])):
            assert not _errors(task, task["solution"], i)
        assert _errors(task, task["code"])
    assert _errors(task, _asm(uid, "practice")["solution"])


def test_lamp_preserves_existing_output_and_traffic_retains_pilot():
    lamp = _asm("lamp")
    states, _ = _simulate(lamp, lamp["solution"])
    assert [(s["dir"], s["out"]) for s in states] == [(1, 1), (5, 5)]
    assert "такт 2" in _errors(lamp, lamp["solution"].replace("ORI 4", "LDI 4"))[0]["label"]
    traffic = _asm("traffic")
    states, _ = _simulate(traffic, traffic["solution"])
    assert [s["out"] - 128 for s in states] == [4, 2, 1, 6]
    missing = traffic["solution"].replace("ANDI 248\nORI 2", "ANDI 120\nORI 2")
    assert "такт 2" in _errors(traffic, missing)[0]["label"]


def test_open_door_and_unplugged_pin_have_different_connection_flags():
    circuit = deepcopy(_asm("door")["solution_circuit"])
    for connected in (True, False):
        if not connected:
            circuit["wires"].pop(0)
        board = lab.Board(bytearray(256), circuit)
        board.apply({"door": 1})
        assert board.memory[lab.GPIO_IN] & 4 == 0
        assert bool(board.memory[lab.GPIO_CONNECTED] & 4) == connected


def test_edge_and_bounce_have_different_tasks_and_confirm_times():
    for stage, toggles, index in (("practice", 2, 4), ("transfer", 1, 5)):
        edge = _asm("edge", stage)
        states, _ = _simulate(edge, edge["solution"])
        sequence = [0, *[s["modules"]["lamp"] for s in states]]
        assert sum(a != b for a, b in pairwise(sequence)) == toggles
        bounce = _asm("bounce", stage)
        states, _ = _simulate(bounce, bounce["solution"])
        assert [s["modules"]["lamp"] for s in states].index(1) == index
    # Правка лишь длины серии не должна устранять ошибку со сбросом счётчика.
    assert _errors(bounce, bounce["code"].replace("limit: .byte 1", "limit: .byte 4"))


def test_delay_counts_from_start_and_button_works_during_countdown():
    task = _asm("delay")
    assert "LDI 232\nSTORE TIMER_PERIOD\nLDI 3" not in task["code"]
    states, cpu = _simulate(task, task["solution"])
    assert cpu.memory[lab.TIMER_PERIOD:lab.TIMER_PERIOD + 2] == bytes([232, 3])
    assert states[43]["modules"]["pilot"] == 1
    assert states[99]["timer"]["pending"] == states[99]["modules"]["lamp"] == 1
    assert states[100]["timer"]["pending"] == states[100]["modules"]["lamp"] == 0


def test_irq_needs_entry_ack_and_return_even_when_the_output_matches():
    task = _asm("irq")
    code = task["solution"]
    states, cpu = _simulate(task, code)
    assert states[49]["timer"]["irq"] and states[49]["cpu"]["interrupt"]["enter"] == 0
    assert states[50]["cpu"]["interrupt"]["enter"] == 1
    interrupt = states[-1]["cpu"]["interrupt"]
    assert interrupt["enter"] == interrupt["ack"] == interrupt["iret"] == 4
    assert interrupt["repeat"] == 0
    entry = next(line for line in reversed(cpu.trace) if line["irq"])
    leave = next(line for line in reversed(cpu.trace) if line["name"] == "IRET")
    assert interrupt["vector"] == entry["pc"]
    assert interrupt["pc"] == entry["interrupted_pc"] == leave["next_pc"]
    assert interrupt["a"] == leave["next_a"]
    omitted = code.replace("IRET", "JMP loop")
    assert "IRET" in _errors(task, omitted)[0]["note"]
    unconfirmed = code.replace("STORE TIMER_ACK\n", "")
    bad, _ = _simulate(task, unconfirmed)
    assert bad[50]["cpu"]["interrupt"]["repeat"] > 0
    assert _errors(task, unconfirmed)
    # Правильные цифры и запрос IRQ без выполнения обработчика не доказывают владение IRQ.
    for state in states:
        state["cpu"]["interrupt"]["enter"] = 0
    assert any(not row["ok"] for row in lab_course.observe(task["cases"][0], states))


@pytest.mark.parametrize("stage", ["practice", "transfer"])
def test_analog_boundaries_and_actual_pwm_pulse(stage):
    adc = _asm("adc", stage)
    states, _ = _simulate(adc, adc["solution"])
    by_knob = {s["values"]["knob"]: s["adc"] for s in states}
    assert [by_knob[n] for n in (499, 500)] == [127, 128]
    if stage == "transfer":
        assert states[0]["modules"]["lamp"] == 0
        for code in (112, 128, 143):
            assert {s["modules"]["lamp"] for s in states if s["adc"] == code} == {0, 1}
        assert {111, 144} <= set(by_knob.values())
    pwm = _asm("pwm", stage)
    assert "XORI 255" not in pwm["code"]
    states, _ = _simulate(pwm, pwm["solution"])
    duty = {s["adc"]: s["brightness"]["lamp"] for s in states}
    assert [duty[k] for k in (0, 128, 255)] == ([0, 128, 255] if stage == "practice" else [255, 127, 0])
    pulse = next(s for s in states if s["adc"] == 128)
    pulse["pwm"]["edges"][-1][0] += 1
    rows = lab_course.observe(pwm["cases"][0], states)
    assert any(not row["ok"] and "фронт" in row["note"] for row in rows)


def test_uart_queue_and_spi_previous_byte():
    task = _asm("uart", "practice")
    states, _ = _simulate(task, task["solution"])
    assert states[-1]["uart"]["sent"] == [7, 0, 8]
    task = _asm("uart")
    states, _ = _simulate(task, task["solution"])
    assert states[4]["uart"]["tx_queue"] == [10]
    assert states[5]["uart"]["sent"] == [10, 10]
    task = _asm("spi")
    states, _ = _simulate(task, task["solution"])
    assert [s["spi"]["rx"] for s in states] == [0, 0, 0, 0, 165, 0]
    assert states[-1]["modules"] == {"first": 0, "second": 90}
    circuit = deepcopy(task["solution_circuit"])
    circuit["wires"].remove(["second.miso", "SPI_MISO"])
    assert "SPI_RX" in lab_course.validate("spi", "transfer", circuit)


@pytest.mark.parametrize("good,bad,note", [
    ("LDI 65", "LDI 64", "другого датчика"),
    ("LDI 65", "LDI 66", "Нет подтверждения"),
    ("LDI 0\nSTORE I2C_FIELD", "LDI 1\nSTORE I2C_FIELD", "версия"),
    ("loop: LDI 1", "LDI 1\nSTORE GPIO_DIR\nloop: LDI 1", "DIR"),
])
def test_i2c_errors_explain_different_observations(good, bad, note):
    task = _asm("i2c")
    assert "LDI 65" not in task["code"]
    assert note in _errors(task, task["solution"].replace(good, bad))[0]["note"]


def test_alarm_reopening_exactly_at_expiry_keeps_light_on():
    task = _asm("alarm")
    assert task["code"] == _asm("alarm", "practice")["solution"]
    first, _ = _simulate(task, task["solution"])
    assert [s["out"] for s in first[348:351]] == [1, 9, 8]
    states, _ = _simulate(task, task["solution"], 2)
    assert [s["out"] for s in states[198:202]] == [1, 9, 9, 1]
    assert states[399]["modules"]["lamp"] == 1 and states[400]["modules"]["lamp"] == 0
