"""Контрольные примеры методического аудита для лабораторных работ."""

import re
from xml.etree import ElementTree

import pytest

from tools.course_solutions import PRACTICE_SOLUTIONS, TRANSFER_SOLUTIONS
from tools.make_illustrations import OUT, make_all
from vcomputer.checking import check_task
from vcomputer.learning.catalog import _catalog, _course_resource


def test_illustrations_match_the_generator_and_parse_as_svg():
    figures = make_all()
    assert set(figures) == {p.name for p in OUT.glob("*.svg")}
    for name, content in figures.items():
        assert (OUT / name).read_text(encoding="utf-8") == content, name
        svg = ElementTree.fromstring(content)
        assert svg.findtext("{http://www.w3.org/2000/svg}title"), name


def test_pcm_lesson_converts_amplitudes_to_unsigned_device_bytes():
    from vcomputer import memmap
    from vcomputer.memory import Memory, wr16
    from vcomputer.sound import RATE, SoundChip

    text = _course_resource("courses/labs/05_pcm.md")
    snippets = re.findall(r"^```python\n(.*?)^```$", text, re.MULTILINE | re.DOTALL)
    ns = {}
    for block in snippets:
        exec(block, ns)  # noqa: S102 — только штатные фрагменты из учебного пакета
    data = Memory().data
    chip = SoundChip(data, fps=60)
    samples = ns["make_samples"](1, 4, 4)
    assert samples == [0, 127, 0, -127]
    # В тексте ученик видит таблицу, преобразование в bytes пишет самостоятельно.
    assert "pcm_bytes" not in ns and "mix_waves" not in ns
    reference = {}
    exec(TRANSFER_SOLUTIONS["lab_05_pcm"], reference)  # noqa: S102 — эталон из репозитория
    raw = reference["pcm_bytes"](samples)
    assert raw == bytes([128, 255, 128, 1])
    assert reference["pcm_bytes"]([-64, 0, 64]) == bytes([64, 128, 192])
    data[memmap.PCM_BUF:memmap.PCM_BUF + 4] = raw
    wr16(data, memmap.PCM_RATE, RATE)
    wr16(data, memmap.PCM_LEN, 4)
    data[memmap.PCM_VOLUME] = 255
    data[memmap.PCM_CTRL] = 1
    mixed = [0.0] * 4
    chip._pcm(4, mixed)
    assert mixed[0] == mixed[2] == 0
    assert mixed[1] == -mixed[3] > 0


def _broken_solutions():
    yield "lab_01_line", "task", """def bresenham_line(x, y, x1, y1):
    if x == x1:
        return []
    d = 1 if x < x1 else -1
    return [[i, round(y + (y1-y)*(i-x)/(x1-x))] for i in range(x, x1+d, d)]
"""
    yield "lab_03_rle", "task", PRACTICE_SOLUTIONS["lab_03_rle"].replace(
        "def decode_runs(encoded):", "def unused(encoded):"
    ).replace("decode_runs(encoded)", "values")
    yield "lab_04_time_step", "transfer_task", """def simulate_steps(speed, dt, total_time):
    steps = int(total_time / dt + 1e-9)
    return [steps, round(steps * speed * dt, 4)]
"""
    yield "lab_05_pcm", "task", PRACTICE_SOLUTIONS["lab_05_pcm"].replace("/sample_rate", "/8")
    yield "lab_05_pcm", "transfer_task", PRACTICE_SOLUTIONS["lab_05_pcm"] + """
def mix_waves(freq1, freq2, sample_rate, count):
    a = make_samples(freq1, sample_rate, count)
    return a if freq2 else [round(x/2) for x in a]
def pcm_bytes(samples):
    return bytes(x + 128 for x in samples)
"""
    yield "lab_06_vm", "task", PRACTICE_SOLUTIONS["lab_06_vm"].replace(
        "elif op=='JMP': pc=args[0]", "elif op=='JMP': pass")


@pytest.mark.parametrize("unit,key,code", [pytest.param(*case, id=case[0] + case[1]) for case in _broken_solutions()])
def test_partial_lab_behavior_cannot_confirm_the_skill(tmp_path, unit, key, code):
    correct = TRANSFER_SOLUTIONS if key == "transfer_task" else PRACTICE_SOLUTIONS
    assert code != correct[unit]
    script = tmp_path / "main.py"
    script.write_text(code, encoding="utf-8")
    task = _catalog()[1][unit][key]
    result = check_task(task, script, tmp_path)
    assert result["code"] == 1 and not result["passed"], result


@pytest.mark.parametrize("uid", [f"lab_{name}" for name in (
    "01_line", "02_ring_buffer", "03_rle", "04_time_step", "05_pcm", "06_vm")])
def test_starter_prints_a_small_example(uid, capsys):
    unit = _catalog()[1][uid]
    exec(_course_resource(unit["starter"]), {"__name__": "__main__"})  # noqa: S102 — заготовка курса
    assert capsys.readouterr().out.strip() and "print()" in unit["result_location"]


def test_lost_remainder_reports_the_first_wrong_frame(tmp_path):
    script = tmp_path / "main.py"
    script.write_text(TRANSFER_SOLUTIONS["lab_04_time_step"].replace("left + delta", "delta"), encoding="utf-8")
    result = check_task("lab_04_time_step_transfer", script, tmp_path)
    assert result["code"] == 1 and "кадр 2" in result["diagnostics"][0]["location"]
    assert result["diagnostics"][0]["expected"] == "[1, 20]"


def test_slice_of_remaining_values_does_not_demonstrate_queue_operations(tmp_path):
    script = tmp_path / "main.py"
    script.write_text("def ring_overwrite_trace(values, capacity): return values[-capacity:]\n", encoding="utf-8")
    result = check_task("lab_02_ring_buffer_transfer", script, tmp_path)
    assert result["code"] == 1 and "ring_state" in result["details"]


@pytest.mark.parametrize("before,after,explanation", [
    ("memory=list(memory); ", "", "изменила исходные данные"),
    ("range(100)", "range(99)", "Результат функции"),
    ("'halted':halted", "'halted':int(halted)", "Результат функции"),
])
def test_interpreter_has_a_step_budget_and_cannot_overwrite_input(tmp_path, before, after, explanation):
    script = tmp_path / "main.py"
    reference = PRACTICE_SOLUTIONS["lab_06_vm"]
    assert before in reference
    script.write_text(reference.replace(before, after), encoding="utf-8")
    result = check_task("lab_06_vm", script, tmp_path)
    assert result["code"] == 1 and explanation in result["details"]


def test_pcm_transfer_checks_real_bytes_not_just_numbers(tmp_path):
    script = tmp_path / "main.py"
    script.write_text(TRANSFER_SOLUTIONS["lab_05_pcm"].replace("return bytes(", "return list("), encoding="utf-8")
    result = check_task("lab_05_pcm_transfer", script, tmp_path)
    assert result["code"] == 1 and "pcm_bytes" in result["details"] and "Тип результата" in result["details"]
