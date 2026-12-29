"""Один источник прерывания, сохранение контекста и часы стенда."""

import pytest
from vcomputer import lab, lab_course
from vcomputer.assembly import AssemblyError, assemble
from vcomputer.lab_runtime import DeviceRun
from vcomputer.processor import Processor, blank_memory


def interrupt(handler, *, vector=None):
    memory = blank_memory()
    program = assemble("WAIT\nback: JMP back\nservice: " + handler + "\nIRET")
    board = lab.Board(memory, dict(version=1, modules=[], wires=[]))
    vector = program.labels["SERVICE"] if vector is None else vector
    memory[lab.TIMER_VECTOR:lab.TIMER_VECTOR + 3] = vector.to_bytes(3, "little")
    memory[lab.TIMER_MASK] = 1
    memory[lab.TIMER_PERIOD] = 10
    memory[lab.TIMER_CTRL] = 1
    cpu = Processor(program, memory, board.tick, board)
    cpu.a = 99
    assert cpu.step()
    assert board.interrupt_pending()
    return cpu


def test_delay_in_handler_restores_mask_and_pc_no_nested_entry():
    cpu = interrupt("LDI 1\nSTORE TIMER_MASK\nWAIT\nSTORE TIMER_ACK")
    interrupted = cpu.pc
    cpu.step()
    assert cpu.trace[-1]["irq"] == "enter" and cpu.trace[-1]["interrupted_pc"] == interrupted
    assert cpu.context == {"pc": interrupted, "a": 99, "mask": 1}
    assert cpu.memory[lab.TIMER_MASK] == 0
    cpu.advance()
    assert cpu.board.time_ms == 20
    cpu.step()
    cpu.step()
    assert cpu.trace[-1]["name"] == "IRET" and cpu.context is None
    assert cpu.pc == interrupted and cpu.a == 99 and cpu.memory[lab.TIMER_MASK] == 1
    assert not cpu.board.interrupt_pending() and cpu.memory[lab.TIMER_PENDING] == 0
    cpu.step()
    assert cpu.trace[-1]["irq"] is None


def test_missing_ack_reports_immediate_repeat():
    cpu = interrupt("LDI 42")
    cpu.step()
    cpu.step()
    cpu.step()
    assert cpu.trace[-1]["irq"] == "repeat" and cpu.board.time_ms == 10


def test_faults_preserve_pc_and_state():
    for cpu in (interrupt("LDI 1", vector=1), Processor(assemble("IRET"))):
        before = cpu.pc, cpu.steps, cpu.a
        assert not cpu.step() and cpu.status == "error"
        assert "вне" in cpu.error["message"]
        assert (cpu.pc, cpu.steps, cpu.a) == before
    for code in ("LDI lo(0)", "IRET"):
        with pytest.raises(AssemblyError):
            assemble(code, isa=2)
    assert list(assemble("LDI lo(0x123456)\nLDI HI(0x123456)\nLDI bank(0x123456)").image[1::4]) == [86, 52, 18]


@pytest.mark.parametrize("fps", [30, 60, 120])
def test_eight_events_in_two_seconds_observation_rate_independent(fps):
    task = lab_course.spec("irq", "adult", "practice", "asm")
    mem = blank_memory()
    board = lab.Board(mem, task["solution_circuit"])
    cpu = Processor(assemble(task["solution"]), mem, board.tick, board)
    events = 0
    for tick in range(1, 201):
        cpu.advance()
        if tick * fps // 100 != (tick - 1) * fps // 100:
            board.snapshot()
        events += board.interrupt_pending()
    assert board.time_ms == 2000 and events == 8
    assert mem[lab.GPIO_OUT] == 7
    cpu.advance()
    assert mem[lab.GPIO_OUT] == 8


def test_paused_instruction_and_whole_tick_use_same_process():
    task = lab_course.spec("irq", "adult", "practice", "asm")
    runner = DeviceRun("asm", task["solution"], task["solution_circuit"])
    try:
        snap = runner.step({}, single=True)
        assert snap["tick"] == 0 and snap["cpu"]["steps"] == 1
        for _ in range(25):
            snap = runner.step({})
        assert snap["tick"] == 25 and snap["timer"]["pending"] == 1
        snap = runner.step({}, single=True)
        assert snap["tick"] == 25
        assert snap["cpu"]["trace"][-1]["irq"] == "enter"
        assert snap["cpu"]["context"]
        snap = runner.step({})
        assert snap["tick"] == 26 and snap["out"] == 1 and not snap["cpu"]["context"]
    finally:
        runner.close()
