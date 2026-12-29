import json
import pytest

from vcomputer import config
from vcomputer.lab import LabError
from vcomputer.lab_runtime import project_files, simulate
from vcomputer.machine import Machine
from vcomputer.memmap import SYS_VERSION


CIRCUIT = {
    "version": 1,
    "modules": [{"type": "button", "id": "key", "version": 1}, {"type": "led", "id": "lamp", "version": 1}],
    "wires": [["key.out", "P2"], ["P5", "lamp.in"]],
}
PYTHON = """import vcomputer as vc
assert vc.mem[vc.SYS_VERSION] == 3
vc.mem[vc.GPIO_DIR:vc.GPIO_OUT+1] = bytes([32, 0])
n = 0
while True:
    assert vc.millis() == n * 10
    vc.mem[vc.GPIO_OUT] = 32 if vc.peek(vc.GPIO_IN) & 4 else 0
    n += 1
    vc.vsync()
"""
ASM = """LDI 32
STORE GPIO_DIR
loop: LOAD GPIO_IN
ANDI 4
JZ off
LDI 32
off: STORE GPIO_OUT
WAIT
JMP loop
"""


@pytest.mark.parametrize("language,source", [("asm", ASM), ("python", PYTHON)])
def test_two_languages_same_board_timing(language, source):
    rows = simulate(language, source, CIRCUIT, [{"key": 1}, {}, {"key": 0}, {"key": 1}])
    assert [row["time_ms"] for row in rows] == [10, 20, 30, 40]
    assert [row["modules"]["lamp"] for row in rows] == [1, 1, 0, 1]


def test_empty_regular_machine_and_bad_project(tmp_path):
    file = tmp_path / "vcomputer.toml"
    file.write_text("[computer]\nthreaded=true\n")
    machine = Machine(config.load(file))
    assert machine.data[SYS_VERSION] == 2 and machine.board is None
    data = project_files("python", PYTHON, CIRCUIT)
    for name, value in data.items():
        (tmp_path / name).write_text(value, encoding="utf-8")
    machine = Machine(config.load(file))
    assert not machine.config.threaded and machine.data[SYS_VERSION] == 3
    file.write_text('[lab]\nprofile=3\ncircuit="../outside.json"\n')
    with pytest.raises(config.ConfigError):
        config.load(file)
    file.write_text(data["vcomputer.toml"])
    (tmp_path / "circuit.json").write_text(json.dumps({**CIRCUIT, "wires":[["x", "P0"]]}))
    with pytest.raises(config.ConfigError):
        config.load(file)


def test_errors_and_timeout_close_child():
    with pytest.raises(LabError, match="Строка 2"):
        simulate("python", "x = 1\nx =\n", CIRCUIT, [{}])
    with pytest.raises(TimeoutError):
        simulate("python", "while True: pass", CIRCUIT, [{}], timeout=1.5)
