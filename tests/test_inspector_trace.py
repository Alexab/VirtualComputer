"""Контракт ограниченной записи инспектора, отдельно от проверок заданий."""

import base64
import json
from types import SimpleNamespace

from vcomputer import api
from vcomputer.learning.runner import RunSession
from vcomputer.machine import _InspectorTrace
from vcomputer.memmap import (
    FRAME_COUNTER, MEM_SIZE, MODE_GFX, MODE_RGB, MODE_TEXT, PAGES, TXT_COLS, TXT_FONT_H, TXT_ROWS,
    VID_DRAW, VID_HEIGHT, VID_MODE, VID_SHOW, VID_WIDTH,
)
from vcomputer.memory import wr16, wr32


def _machine(width, height, mode=MODE_GFX):
    data = bytearray(MEM_SIZE)
    data[VID_MODE] = mode
    data[VID_SHOW], data[VID_DRAW] = 1, 0
    wr16(data, VID_WIDTH, width)
    wr16(data, VID_HEIGHT, height)
    wr16(data, TXT_COLS, width // 8)
    wr16(data, TXT_ROWS, height // 16)
    data[TXT_FONT_H] = 16
    return SimpleNamespace(data=data)


def _read(trace):
    raw = trace.path.read_bytes()
    assert len(raw) <= trace.MAX_BYTES
    return json.loads(raw)


def test_text_trace_keeps_both_pages_and_exact_eviction_history(tmp_path):
    trace = _InspectorTrace(tmp_path / "trace.json")
    machine = _machine(160, 120, MODE_TEXT)
    for frame in range(1, 15):
        wr32(machine.data, FRAME_COUNTER, frame)
        machine.data[PAGES[0]:PAGES[0] + 4] = bytes((0x16, 4, frame, 0))
        machine.data[PAGES[1]:PAGES[1] + 4] = bytes((65, 0, 7, frame))
        trace.capture(machine)
    data = _read(trace)
    assert data["evicted"] == {"first_frame": 1, "last_frame": 2, "count": 2}
    assert data["first_frame"] == 3 and data["last_frame"] == 14
    assert len(data["snapshots"]) == 12
    last = data["snapshots"][-1]
    assert last["show_page"] == 1 and last["draw_page"] == 0
    assert (last["page_base"], last["other_page_base"]) == (PAGES[1], PAGES[0])
    assert (last["columns"], last["rows"], last["font_height"]) == (20, 7, 16)
    assert len(base64.b64decode(last["pixels"])) == 20 * 7 * 4
    assert base64.b64decode(last["pixels"])[:4] == b"A\0\x07\x0e"
    assert base64.b64decode(last["other_pixels"])[:4] == b"\x16\x04\x0e\0"
    trace.reset()
    assert not _read(trace)["evicted"]["count"]
    assert not _read(trace)["snapshots"]


def test_rgb_stride_and_size_limit_include_the_hidden_page(tmp_path):
    trace = _InspectorTrace(tmp_path / "trace.json")
    width, height = 2048, 1024
    machine = _machine(width, height, MODE_RGB)
    for frame in (1, 6, 12, 18):
        wr32(machine.data, FRAME_COUNTER, frame)
        machine.data[PAGES[0] + 4 * width + 4] = frame
        trace.capture(machine)
    data = _read(trace)
    assert 2 <= len(data["snapshots"]) < 4
    assert data["evicted"]["count"] == 4 - len(data["snapshots"])
    assert data["evicted"]["last_frame"] < data["first_frame"]
    last = data["snapshots"][-1]
    assert last["scale"] == 4
    assert base64.b64decode(last["pixels"])[513] == 0
    assert base64.b64decode(last["other_pixels"])[513] == 18


def test_trace_never_reads_beyond_a_page_or_writes_an_oversized_snapshot(tmp_path):
    trace = _InspectorTrace(tmp_path / "trace.json")
    machine = _machine(65535, 65535)
    trace.capture(machine)
    last = _read(trace)["snapshots"][-1]
    assert last["pixels"] is None and last["other_pixels"] is None
    trace.MAX_BYTES = 1000
    wr32(machine.data, FRAME_COUNTER, 6)
    trace.capture(machine)
    data = _read(trace)
    assert not data["snapshots"] and data["evicted"]["count"] == 2


def test_end_of_program_replaces_same_frame_after_direct_and_api_writes(tmp_path, vc):
    machine = api._machine
    assert machine.inspector is None
    trace = machine.inspector = _InspectorTrace(tmp_path / "trace.json")
    vc.set_mode(vc.MODE_TEXT, 160, 120)
    assert _read(trace)["last_frame"] == 1
    vc.poke16(vc.VIDEO0, ord("Ж"))
    vc.poke(vc.VIDEO0 + 2, 11)
    vc.mem[vc.VIDEO0 + 3] = 8
    vc.mem[vc.VIDEO1:vc.VIDEO1 + 4] = b"B\0\x07\x01"
    machine.set_finished()
    vc.vsync(6)
    data = _read(trace)
    assert data["final"] and data["first_frame"] == data["last_frame"] == 1
    assert data["evicted"]["count"] == 0
    assert len(data["snapshots"]) == 1
    last = data["snapshots"][0]
    assert base64.b64decode(last["pixels"])[:4] == b"\x16\x04\x0b\x08"
    assert base64.b64decode(last["other_pixels"])[:4] == b"B\0\x07\x01"


def test_trace_follows_applied_geometry_instead_of_bad_register_request(tmp_path, vc):
    machine = api._machine
    vc.set_mode(vc.MODE_GFX, 160, 120)
    trace = machine.inspector = _InspectorTrace(tmp_path / "trace.json")
    vc.poke16(VID_WIDTH, 65535)
    vc.vsync(5)
    last = _read(trace)["snapshots"][-1]
    assert last["width"] == 160
    assert len(base64.b64decode(last["pixels"])) == 160 * 120


def test_session_reports_which_run_owns_the_trace(tmp_path):
    session = RunSession(tmp_path / "trace.json")
    assert session.status()["inspector_run_id"] is None
    session.trace_run_id = "another-run"
    assert session.status()["inspector_run_id"] == "another-run"
