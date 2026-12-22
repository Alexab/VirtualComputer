"""Внутренний процесс для запуска программы в ускоренном headless-режиме."""

import json
import os
import random
import runpy
import sys
import contextlib
import io
import base64
from pathlib import Path


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 4:
        return 2
    script, report_name, memory_name, max_frames = argv
    script = Path(script).resolve()
    report_path, memory_path = Path(report_name), Path(memory_name)
    max_frames = int(max_frames)
    random.seed(int(os.environ.get("VCOMPUTER_CHECK_RANDOM_SEED", "0")))
    from . import api

    sys.argv = [str(script)]
    if str(script.parent) not in sys.path:
        sys.path.insert(0, str(script.parent))
    error, exit_code = None, 0
    namespace = {}
    function_results = {}
    observed_globals = {}
    frame_snapshots = {}
    branch_outputs = []
    stdin_cases = json.loads(os.environ.get("VCOMPUTER_CHECK_STDIN_CASES", "[]"))
    try:
        if stdin_cases:
            for case_input in stdin_cases:
                capture_out = io.StringIO()
                fake_in = io.StringIO(str(case_input))
                old_stdin = sys.stdin
                try:
                    sys.stdin = fake_in
                    with contextlib.redirect_stdout(capture_out):
                        runpy.run_path(str(script), run_name="__main__")
                finally:
                    sys.stdin = old_stdin
                branch_outputs.append(capture_out.getvalue())
        else:
            api.start(threaded=False)
            check_input = json.loads(os.environ.get("VCOMPUTER_CHECK_INPUT", '""'))
            if isinstance(check_input, str):
                api._machine.keyboard.push_text(check_input)
            elif isinstance(check_input, list) and all(isinstance(item, str) for item in check_input):
                api._machine.keyboard.push_text("".join(check_input))
            for event in json.loads(os.environ.get("VCOMPUTER_CHECK_KEY_EVENTS", "[]")):
                api._machine.keyboard.inject(int(event["code"]), bool(event["pressed"]))
            for event in json.loads(os.environ.get("VCOMPUTER_CHECK_MOUSE_EVENTS", "[]")):
                mouse = api._machine.mouse
                action = event.get("action")
                if action == "move":
                    mouse.move(int(event["x"]), int(event["y"]), bool(event.get("inside", True)))
                elif action == "button":
                    mouse.button(int(event.get("button", 1)), bool(event["pressed"]))
                elif action == "wheel":
                    mouse.wheel(int(event["steps"]))
            capture_frames = {int(frame) for frame in json.loads(os.environ.get("VCOMPUTER_CHECK_CAPTURE_FRAMES", "[]"))}
            if capture_frames:
                from .memmap import FRAME_COUNTER, PAGES, VID_MODE, VID_SHOW, VID_WIDTH, VID_HEIGHT
                from .memory import rd16, rd32
                machine = api._machine
                original_tick = machine.tick

                def tick_with_capture():
                    original_tick()
                    frame = rd32(machine.data, FRAME_COUNTER)
                    if frame in capture_frames:
                        width, height = rd16(machine.data, VID_WIDTH), rd16(machine.data, VID_HEIGHT)
                        page_no = machine.data[VID_SHOW] & 1
                        page = PAGES[page_no]
                        mode = machine.data[VID_MODE]
                        size = width * height if mode else (width // 8) * (height // 8) * 4
                        frame_snapshots[str(frame)] = {
                            "mode": mode, "width": width, "height": height, "show_page": page_no,
                            "pixels": base64.b64encode(bytes(machine.data[page:page + size])).decode("ascii"),
                        }

                machine.tick = tick_with_capture
            namespace = runpy.run_path(str(script), run_name="__main__")
            function_checks = json.loads(os.environ.get("VCOMPUTER_CHECK_FUNCTIONS", "[]"))
            for item in function_checks:
                function = namespace.get(item["name"])
                observations = []
                if callable(function):
                    for call in item.get("calls", []):
                        capture = io.StringIO()
                        try:
                            with contextlib.redirect_stdout(capture):
                                value = function(*call.get("args", []), **call.get("kwargs", {}))
                            try:
                                value = json.loads(json.dumps(value, ensure_ascii=False))
                            except (TypeError, ValueError):
                                value = repr(value)
                            observations.append({"value": value, "output": capture.getvalue()})
                        except BaseException as e:  # noqa: BLE001 — результат функции показывается в проверке
                            observations.append({"error": f"{type(e).__name__}: {e}", "output": capture.getvalue()})
                function_results[item["name"]] = observations
            for name in json.loads(os.environ.get("VCOMPUTER_CHECK_GLOBALS", "[]")):
                value = namespace.get(name)
                if isinstance(value, (str, int, float, bool, type(None))):
                    observed_globals[name] = value
                elif isinstance(value, (list, tuple)) and all(isinstance(item, (str, int, float, bool, type(None))) for item in value):
                    observed_globals[name] = list(value)
    except SystemExit as e:
        if isinstance(e.code, int) and e.code != 0:
            error, exit_code = f"Программа завершилась с кодом {e.code}.", e.code
        elif e.code not in (None, 0):
            error, exit_code = str(e.code), 1
    except BaseException as e:  # noqa: BLE001 — сохраняем ошибку ученика в отчёте
        error = f"{type(e).__name__}: {e}"
        import traceback
        error += "\n" + traceback.format_exc()
        exit_code = 1
    machine = api._machine
    report = {"error": error, "exit_code": exit_code, "frames": 0, "mode": None,
              "function_results": function_results, "observed_globals": observed_globals,
              "frame_snapshots": frame_snapshots, "branch_outputs": branch_outputs,
              "width": 0, "height": 0, "max_frames": max_frames, "max_frames_reached": False}
    if machine is not None:
        from .memmap import FRAME_COUNTER, VID_MODE, VID_HEIGHT, VID_WIDTH
        from .memory import rd32, rd16
        report.update({
            "frames": rd32(machine.data, FRAME_COUNTER),
            "mode": machine.data[VID_MODE],
            "width": rd16(machine.data, VID_WIDTH),
            "height": rd16(machine.data, VID_HEIGHT),
            "max_frames_reached": rd32(machine.data, FRAME_COUNTER) >= max_frames,
        })
        memory_path.write_bytes(bytes(machine.data))
    report_path.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    api._reset()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
