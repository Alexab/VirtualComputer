"""Одна модель в сборщике, отладчике и проверке CLI."""

import json
import os
import subprocess
import sys

import pytest

from vcomputer.assembly import AssemblyError, TABLE, assemble
from vcomputer.asm_course import LESSONS, SAMPLE, grade, introduction, lesson, version
from vcomputer.learning import LearningWorkspace
from vcomputer.learning.cpu import ProcessorWorkshop
from vcomputer.learning.experiment import ExperimentConflict
from vcomputer.memmap import USER_RAM, VIDEO0
from vcomputer.processor import Processor


@pytest.mark.parametrize("uid", LESSONS)
def test_routes_teach_the_same_commands_with_distinct_focus_and_new_questions(uid):
    for stage in ("practice", "transfer"):
        junior, adult = [lesson(uid, track, stage) for track in ("junior", "adult")]
        assert junior["starter"] == adult["starter"]
        assert junior["focus"] != adult["focus"]
        assert junior["explanation"] and junior["debrief"]
        assert junior["question"] and junior["options"][junior["answer"]]
        assert junior["version"] == version(uid) > 1
        if stage == "practice":
            practice = junior["question"]
            assert len(junior["hints"]) == 3
            assert grade(uid, junior["hints"][-1])["passed"]
            assert not grade(uid, junior["starter"])["passed"]
        else:
            assert junior["question"] != practice and not junior["hints"]
            assert not grade(uid + "_transfer", junior["starter"])["passed"]


def test_demo_distinguishes_register_memory_and_frame_without_disclosing_transfer_address():
    rows = introduction()
    assert [(r["a"], r["colour"], r["frame"]) for r in rows] == [(12, 7, 0), (12, 12, 0), (12, 12, 1)]
    assert rows[1]["bytes"] == [3, 2, 0, 16]
    wrong = grade("asm_01_store_transfer", "HALT")
    assert not wrong["passed"]
    assert "VIDEO0 + 7" not in str(wrong) and "11" not in str(wrong)
    assert grade("asm_01_store_transfer", "LDI GREEN\nSTORE VIDEO0 + 7\nHALT")["passed"]
    changed = "LDI BLUE\nSTORE VIDEO0 + 3\nLDI GREEN\nSTORE VIDEO0 + 7\nHALT"
    assert not grade("asm_01_store_transfer", changed)["passed"]


def test_sum_replaces_unrelated_previous_answer_and_explains_wrapping():
    source = "LOAD Y\nADD Z\nADD X\nSTORE RESULT\nHALT\nX: .byte 1\nY: .byte 3\nZ: .byte 0\nRESULT: .byte 5"
    rows = grade("asm_02_sum_transfer", source)["rows"]
    assert rows[0]["label"] != rows[1]["label"] and rows[0]["after"] == rows[1]["after"] == "15"
    assert rows[-1]["after"] == "66" and "322" in rows[-1]["note"]
    assert not grade("asm_02_sum_transfer", source.replace("ADD X", "ADD RESULT"))["passed"]


def test_counter_ignores_neither_intermediate_result_nor_the_zero_case():
    src = ("LOAD N\nSTORE RESULT\nloop: LOAD N\nJZ done\nSUB ONE\nSTORE N\nJMP loop\n"
           "done: HALT\nN: .byte 3\nONE: .byte 1\nRESULT: .byte 0")
    failed = grade("asm_03_branch", src)
    assert failed["code"] == 1 and "RESULT" in failed["message"]
    # Новая версия должна принимать и два отдельных прибавления за оборот.
    task = lesson("asm_03_branch", "junior", "practice")
    separate = task["hints"][-1].replace("ADD ONE\nSTORE RESULT", "ADD ONE\nSTORE RESULT\nADD ONE\nSTORE RESULT")
    assert grade("asm_03_branch_transfer", separate)["passed"]


def test_bytes_addresses_forward_names_and_comments():
    source = "цвет = VIDEO0 + 3\nLDI 0b111\nSTORE цвет ; левый фон\nJMP done\nskip: WAIT\ndone: HALT"
    program = assemble(source)
    assert program.image[:8] == bytes([1, 7, 0, 0, 3, 3, 0, 16])
    assert program.image[8:12] == bytes([6, 16, 0, 2])
    cpu = Processor(program)
    cpu.advance()
    assert cpu.status == "halted" and cpu.pc == USER_RAM + 20
    assert cpu.memory[VIDEO0 + 3] == 7 and cpu.steps == 4 and cpu.frame == 1
    assert cpu.trace[1]["write"] == 7 and cpu.trace[1]["line"] == 3
    assert len({op.opcode for op in TABLE}) == len(TABLE)


@pytest.mark.parametrize("source,line", [
    ("", 1), ("LDI 256", 1), ("JMP USER_RAM+1", 1), ("WAIT 0", 1),
    ("JZ data\ndata: .byte 0", 1), ("STORE USER_RAM", 1), ("LDI missing", 1),
    ("LDI 1\nX: HALT\nx: .byte 0", 3), ("LOAD 0x500000", 1),
    ("LDI 1\nSTORE 0\n.byte 0\nHALT", 4), ("LOAD 0, 1", 1),
    ("A1=B1\nB1=A1\nHALT", 1), ("NOP", 1), ("HALT\n.byte 256", 2),
])
def test_bad_program(source, line):
    with pytest.raises(AssemblyError) as error:
        assemble(source)
    assert error.value.detail["line"] == line
    assert error.value.detail["column"] >= 1


def test_byte_wrap_branch_and_wait_equivalent_to_steps():
    program = assemble("LDI 255\nADD one\nJZ done\nHALT\ndone: SUB one\nWAIT\nHALT\none: .byte 1")
    one = Processor(program)
    two = Processor(program)
    for _ in range(5):
        one.step()
    two.advance()
    assert one.trace == two.trace
    assert one.frame == 1 and one.pc == USER_RAM + 24 and one.a == 255
    assert one.trace[1]["next_a"] == 0
    two.step()
    assert two.pc == program.end and two.status == "halted"


def test_invalid_fetch_keeps_fault_address_and_budget_is_finite():
    cpu = Processor(assemble("here: JMP here"))
    cpu.advance()
    assert cpu.steps == 256 and cpu.frame == 1 and cpu.pc == USER_RAM
    cpu.step()
    assert cpu.snapshot()["evicted"] == 1
    cpu.memory[USER_RAM] = 255
    cpu.step()
    assert cpu.status == "error" and cpu.pc == USER_RAM and cpu.error["line"] == 1
    cpu = Processor(assemble("LDI 0"))
    cpu.advance()
    assert cpu.pc == USER_RAM + 4 and cpu.error


def test_check_uses_different_inputs_and_termination():
    assert grade("asm_01_store", SAMPLE)["passed"]
    assert grade("asm_01_store_transfer", SAMPLE)["code"] == 1
    assert grade("asm_01_store", "again: JMP again")["code"] == 1
    assert grade("asm_01_store", "LDI -1")["code"] == 2
    tail = "STORE RESULT\nHALT\nX: .byte 1\nY: .byte 2\nZ: .byte 3\nRESULT: .byte 0"
    assert grade("asm_02_sum", "LOAD Y\nADD X\n" + tail)["passed"]
    assert grade("asm_02_sum_transfer", "LOAD Z\nADD X\nADD Y\n" + tail)["passed"]
    assert grade("asm_02_sum", "LDI 13\n" + tail)["code"] == 1


def test_branch_inputs_and_changed_rule():
    src = lesson("asm_03_branch", "junior", "practice")["hints"][-1]
    assert grade("asm_03_branch", src)["passed"]
    assert grade("asm_03_branch_transfer", src)["code"] == 1
    result = grade("asm_03_branch_transfer", src.replace("ADD ONE", "ADD ONE\nADD ONE"))
    assert result["passed"] and [row["before"] for row in result["rows"]] == ["0", "1", "3", "7", "13"]
    assert result["rows"][2]["note"] == "N: 3 → 2 → 1 → 0"
    assert grade("asm_03_branch", src.replace("SUB ONE", "ADD ONE"))["code"] == 1


@pytest.mark.parametrize("task,extra", [("asm_03_branch", ""), ("asm_03_branch_transfer", "ADD N\n")])
def test_branch_rejects_direct_substitution_without_loop(task, extra):
    source = (f"LOAD N\n{extra}STORE RESULT\nLDI 0\nSTORE N\nHALT\n"
              "N: .byte 3\nONE: .byte 1\nRESULT: .byte 0\n")
    result = grade(task, source)
    assert result["code"] == 1
    assert "N" in result["message"] and not result["rows"][-1]["ok"]


@pytest.mark.parametrize("task,extra", [("asm_03_branch", ""), ("asm_03_branch_transfer", "ADD ONE\n")])
def test_branch_accepts_result_first_and_other_labels(task, extra):
    source = ("again: LOAD N\nJZ finish\nLOAD RESULT\nADD ONE\n" + extra +
              "STORE RESULT\nLOAD N\nSUB ONE\nSTORE N\nJMP again\nfinish: HALT\n"
              "N: .byte 3\nONE: .byte 1\nRESULT: .byte 0\n")
    assert grade(task, source)["passed"]


def test_jump_back_to_halt_is_not_a_loop():
    block = "LOAD N\nJZ end\nSUB ONE\nSTORE N\nLOAD RESULT\nADD ONE\nSTORE RESULT\n"
    source = ("JMP start\nend: HALT\nstart:\n" + block * 14 +
              "HALT\nN: .byte 3\nONE: .byte 1\nRESULT: .byte 0\n")
    result = grade("asm_03_branch", source)
    assert result["code"] == 1 and "повторяться" in result["message"]


def test_independent_lights_multiple_input_orders():
    single = "loop: LOAD KEY_STATE+KEY_SPACE\nSTORE VIDEO0+3\nWAIT\nJMP loop"
    dual = ("loop: LOAD KEY_STATE+KEY_LEFT\nSTORE VIDEO0+7\n"
            "LOAD KEY_STATE+KEY_RIGHT\nSTORE VIDEO0+3\nWAIT\nJMP loop")
    assert grade("asm_04_input", single)["passed"]
    result = grade("asm_04_input_transfer", dual)
    assert result["passed"] and len(result["rows"]) == 12
    assert result["rows"][2]["before"] == "Влево (128), Вправо (129)"
    assert result["rows"][2]["after"] == "[1, 1]"
    assert result["rows"][3]["after"] == "[1, 0]"
    assert result["rows"][4]["after"] == "[0, 0]"
    missed = grade("asm_04_input_transfer", single)
    assert "клавиши" in missed["message"] and len(missed["rows"]) == 1
    for wrong in ("HALT", single, dual.replace("KEY_RIGHT", "KEY_LEFT"),
                  dual.replace("+7", "+6"), "X: JMP X"):
        assert grade("asm_04_input_transfer", wrong)["code"] == 1


def _cli(folder, *args):
    env = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy",
               PYTHONIOENCODING="utf-8", PYGAME_HIDE_SUPPORT_PROMPT="1")
    env.pop("VCOMPUTER_CONFIG", None)
    return subprocess.run([sys.executable, "-m", "vcomputer", *args], env=env, cwd=folder,
                          capture_output=True, timeout=30, encoding="utf-8")


def test_cli_default_and_explicit_entry(tmp_path):
    (tmp_path / "vcomputer.toml").write_text('[run]\nmain="main.asm"\n')
    (tmp_path / "main.asm").write_text(SAMPLE, encoding="utf-8")
    (tmp_path / "main.py").write_text("print(42)")
    res = _cli(tmp_path, "run", "--exit")
    assert res.returncode == 0, res.stderr
    res = _cli(tmp_path, "check", "asm_01_store", "--json")
    assert res.returncode == 0 and json.loads(res.stdout)["passed"], (res.stdout, res.stderr)
    res = _cli(tmp_path, "check", "asm_01_store", "--script", "main.py", "--json")
    assert res.returncode == 2 and ".asm" in json.loads(res.stdout)["message"]
    res = _cli(tmp_path, "run", "--exit", "main.py")
    assert res.returncode == 0 and "42" in res.stdout


def test_debug_child_and_reopen(tmp_path, monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    ws = LearningWorkspace(tmp_path / "Процессор")
    lab = ProcessorWorkshop(ws)
    state = lab.view("junior")
    current = dict(id=state["id"], track="junior", stage="practice")
    try:
        view = lab.action(dict(current, action="assemble", code=SAMPLE, sha256=state["sha256"]))
        snap = view["debug"]
        assert snap and not snap["steps"], view
        msg = dict(current, action="step", seq=1, run_id=snap["run_id"])
        assert lab.action(msg)["debug"]["a"] == 8
        with pytest.raises(ExperimentConflict):
            lab.action(msg)
        snap = lab.action(dict(msg, action="frame", seq=2))["debug"]
        assert snap["status"] == "halted" and snap["cells"][0]["fg"] == 8
        remember = dict(current, action="remember", sha256=view["sha256"], run_id=snap["run_id"], seq=2, step=2)
        with pytest.raises(ExperimentConflict):
            lab.action(dict(remember, step=20))
        note, = lab.action(dict(remember, write=99))["snapshots"]
        assert note["step"] == 2 and note["write"] == 8 and note["address"] == VIDEO0 + 2
        assert lab.action(remember)["snapshots"] == [note]
        assert ProcessorWorkshop(ws).view("junior")["snapshots"] == [note]
        assert lab.view("junior")["debug"]["steps"] == 3
        fresh = lab.action(dict(msg, action="reset", seq=3))["debug"]
        assert fresh["steps"] == 0 and fresh["run_id"] != snap["run_id"]
        with pytest.raises(ExperimentConflict):
            lab.action(msg)
        with pytest.raises(ExperimentConflict):
            lab.action(remember)
        changed = lab.action(dict(current, action="save", code=SAMPLE+"\n", sha256=view["sha256"]))
        assert changed["changed"]
        checked = lab.action(dict(current, action="check", sha256=changed["sha256"]))
        assert checked["check"]["passed"]
        assert lab.view("adult")["lessons"][0]["practice"]
    finally:
        lab.close()
