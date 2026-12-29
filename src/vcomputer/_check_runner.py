"""Внутренний процесс для запуска программы в ускоренном headless-режиме."""

import base64
import json
import os
import random
import runpy
import sys
from pathlib import Path


def _replay_keyboard(machine, timeline):
    """Кадр 0 начинается до запуска main.py. Удержание не создаёт повторных нажатий."""
    addresses, keys = timeline["addresses"], timeline["keys"]
    values = []
    original_tick = machine.tick

    def apply_input(index):
        previous = set(keys[index - 1]) if index else set()
        current = set(keys[index])
        for code in sorted(previous - current):
            machine.keyboard.inject(code, False)
        for code in sorted(current - previous):
            machine.keyboard.inject(code, True)

    def tick():
        frame = len(values)
        if frame < len(keys):
            # Код уже отработал для этого ввода, следующий ещё не подан.
            values.append([machine.data[a] if a < len(machine.data) else None for a in addresses])
        original_tick()
        if frame + 1 < len(keys):
            apply_input(frame + 1)

    apply_input(0)
    machine.tick = tick
    return values


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) in (5, 6) and argv[-1] == "--await-start":
        from . import backend_pygame, video  # noqa: F401

        # Импортируем оборудование до старта проверки. Программа, её настройки
        # и диск открываются только после команды родителя. Читаем один байт
        # без буферизации, чтобы input() получил исходную строку без изменений.
        if os.read(sys.stdin.fileno(), 1) != b"\x01":
            return 2
        os.chdir("project")
        sys.path.insert(0, os.getcwd())
        argv = argv[:-1]
    if len(argv) not in (4, 5):
        return 2
    script, report_name, memory_name, max_frames = argv[:4]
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
    frame_values = None
    observation = None
    read_line_count = 0
    from . import foundation_checks
    observe_options = json.loads(os.environ.get("VCOMPUTER_CHECK_FOUNDATION", "{}"))
    observations = {}
    try:
        # __main__ здесь — проверяющий модуль, а не файл ученика. Всегда
        # используем диск временной копии, даже при абсолютном [disk].root.
        api.start(threaded=False, disk=Path.cwd() / "disk")
        if os.environ.get("VCOMPUTER_CHECK_COUNT_LINES") == "1":
            import vcomputer
            original_read_line = api.read_line

            def counted_read_line(prompt=""):
                nonlocal read_line_count
                read_line_count += 1
                if "guesses" in observe_options and read_line_count > observe_options["guesses"]:
                    raise foundation_checks.InputExhausted
                return original_read_line(prompt)

            vcomputer.read_line = api.read_line = counted_read_line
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
            from .memmap import (
                FRAME_COUNTER,
                PAGES,
                VID_HEIGHT,
                VID_MODE,
                VID_SHOW,
                VID_WIDTH,
            )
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
                    if os.environ.get("VCOMPUTER_CHECK_PAGES") == "1":
                        frame_snapshots[str(frame)]["pages"] = [
                            base64.b64encode(machine.data[p:p + size]).decode("ascii") for p in PAGES
                        ]

            machine.tick = tick_with_capture
        if len(argv) == 5:
            timeline = json.loads(Path(argv[4]).read_text(encoding="utf-8"))
            frame_values = _replay_keyboard(api._machine, timeline)
        if os.environ.get("VCOMPUTER_CHECK_DEVICE"):
            from .course_devices import Observation
            observation = Observation(api._machine, json.loads(os.environ["VCOMPUTER_CHECK_DEVICE"]))
        if observe_options:
            with foundation_checks.observe_program(observe_options, observations) as called:
                namespace = runpy.run_path(str(script), run_name="__main__")
            if "demo" in observe_options:
                function = namespace.get(observe_options["name"])
                observations["demo_called"] = getattr(function, "__code__", None) in called
            if "frame" in observe_options:
                observations["frame_error"] = foundation_checks.observe_frame(namespace, api, observe_options["frame"])
            if observe_options.get("inventory"):
                observations["items_is_list"] = isinstance(namespace.get("items"), list)
        else:
            namespace = runpy.run_path(str(script), run_name="__main__")
        function_checks = json.loads(os.environ.get("VCOMPUTER_CHECK_FUNCTIONS", "[]"))
        if function_checks:
            from .function_checks import observe
            for item in function_checks:
                function_results[item["name"]] = observe(namespace.get(item["name"]), item["calls"])
        for name in json.loads(os.environ.get("VCOMPUTER_CHECK_GLOBALS", "[]")):
            value = namespace.get(name)
            if isinstance(value, (str, int, float, bool, type(None))):
                observed_globals[name] = value
            elif isinstance(value, (list, tuple)) and all(isinstance(item, (str, int, float, bool, type(None))) for item in value):
                observed_globals[name] = list(value)
    except foundation_checks.InputExhausted:
        # Избыток чтений показываем как невыполненное условие, не зависание.
        pass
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
    report = {"error": error, "exit_code": exit_code, "frames": 0, "mode": None, "read_line_count": read_line_count,
              "function_results": function_results, "observed_globals": observed_globals,
              "frame_snapshots": frame_snapshots,
              "width": 0, "height": 0, "max_frames": max_frames, "max_frames_reached": False}
    report.update(observations)
    if frame_values is not None:
        report["frame_values"] = frame_values
    if observation is not None and not error:
        report["device_rows"] = observation.finish()
    if machine is not None:
        from .memmap import FRAME_COUNTER, VID_HEIGHT, VID_MODE, VID_WIDTH
        from .memory import rd16, rd32
        report.update({
            "frames": rd32(machine.data, FRAME_COUNTER),
            "mode": machine.data[VID_MODE],
            "width": rd16(machine.data, VID_WIDTH),
            "height": rd16(machine.data, VID_HEIGHT),
            "max_frames_reached": rd32(machine.data, FRAME_COUNTER) >= max_frames,
        })
        memory_path.write_bytes(memoryview(machine.data))
    report_path.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    api._reset()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
