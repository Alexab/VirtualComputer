"""Исполнитель лаборатории. Один запрос продвигает модель ровно на один такт."""

import contextlib
import json
import multiprocessing
import os
import runpy
import tempfile
import time
import traceback
from pathlib import Path

from . import api
from .assembly import ISA_VERSION, AssemblyError, assemble
from .lab import LabError
from .proc_tree import close_worker
from .processor import Processor


def project_files(language, code, circuit):
    if language not in ("python", "asm"):
        raise LabError("Выберите Python или ассемблер.")
    filename = "main.py" if language == "python" else "main.asm"
    settings = f'[run]\nmain = "{filename}"\n'
    if language == "asm":
        settings += f'isa = {ISA_VERSION}\n'
    return {filename: code, "vcomputer.toml": settings + '[lab]\nprofile = 3\ncircuit = "circuit.json"\n',
            "circuit.json": json.dumps(circuit, ensure_ascii=False, indent=2) + "\n"}


def _send(pipe, payload):
    pipe.send_bytes(json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8"))


def _receive(pipe):
    return json.loads(pipe.recv_bytes(2 * 1024 * 1024))


def _worker(pipe, folder, language):
    os.chdir(folder)
    for name in list(os.environ):
        if name.startswith("VCOMPUTER_"):
            del os.environ[name]
    os.environ.update(VCOMPUTER_CHECK_MODE="1", VCOMPUTER_EXIT="1", SDL_VIDEODRIVER="dummy",
                      SDL_AUDIODRIVER="dummy", PYGAME_HIDE_SUPPORT_PROMPT="1")
    filename = "main.asm" if language == "asm" else "main.py"
    source = Path(filename).read_text(encoding="utf-8")
    try:
        # Ввод и вывод ученика не входят в протокол отладчика.
        with open(os.devnull, "w", encoding="utf-8") as output, contextlib.redirect_stdout(output):
            program = assemble(source) if language == "asm" else None
            api.start(threaded=False)
            machine = api._machine
            board = machine.board
            cpu = Processor(program, machine.data, machine.tick, board) if program else None

            single = False

            def checkpoint(done=False, initial=False):
                nonlocal single
                state = board.snapshot()
                if cpu:
                    state["cpu"] = dict(a=cpu.a, pc=cpu.pc, steps=cpu.steps,
                                        context=cpu.context, line=cpu.program.lines.get(cpu.pc, 0),
                                        used=cpu.used, interrupt=cpu.interrupt.copy(),
                                        trace=list(cpu.trace)[-12:])
                stopped = done or bool(cpu and cpu.status == "halted")
                _send(pipe, {"state": state, "halted": stopped, "initial": initial})
                if not stopped:
                    request = _receive(pipe)
                    single = request["single"]
                    board.apply(request["changes"])

            checkpoint(initial=True)
            machine.on_tick = checkpoint
            if cpu:
                while cpu.status == "paused":
                    if single:
                        if not cpu.step() and not cpu.error:
                            checkpoint()
                    else:
                        cpu.advance()
                if cpu.error:
                    raise AssemblyError(**cpu.error)
            else:
                try:
                    runpy.run_path(filename, run_name="__main__")
                except SystemExit as exc:
                    if exc.code not in (0, None):
                        raise LabError(f"Программа завершилась с кодом {exc.code}.") from None
                # Окончание без vsync тоже делает последнее состояние наблюдаемым.
                machine.on_tick = None
                board.tick()
                checkpoint(done=True)
    except (BrokenPipeError, EOFError):
        pass
    except BaseException as exc:
        error = dict(message=str(exc), line=1, column=1)
        if isinstance(exc, AssemblyError):
            error = exc.detail
        elif isinstance(exc, SyntaxError):
            error.update(line=exc.lineno or 1, column=exc.offset or 1, message=exc.msg)
        else:
            for item in traceback.extract_tb(exc.__traceback__):
                if Path(item.filename).name == filename:
                    error["line"] = item.lineno
            error["message"] = f"{type(exc).__name__}. {exc}"
        _send(pipe, {"error": error})
    finally:
        api._reset()
        pipe.close()


class DeviceRun:
    """Изолированная копия файлов. За предел времени отвечает родитель."""

    def __init__(self, language, code, circuit, timeout=15):
        self.temp = tempfile.TemporaryDirectory(prefix="vc-board-")
        self.proc = self.pipe = None
        self.halted = False
        self.error = None
        try:
            for name, value in project_files(language, code, circuit).items():
                (Path(self.temp.name) / name).write_text(value, encoding="utf-8")
            ctx = multiprocessing.get_context("spawn")
            self.pipe, child = ctx.Pipe()
            self.proc = ctx.Process(target=_worker, args=(child, self.temp.name, language), daemon=True)
            self.proc.start()
            child.close()
            self.current = self._fetch(timeout)
        except BaseException:
            self.close()
            raise

    def _fetch(self, timeout):
        if not self.pipe.poll(max(0, timeout)):
            raise TimeoutError("Нет ответа от программы. Проверьте цикл и вызов vc.vsync().")
        try:
            packet = _receive(self.pipe)
        except (ValueError, EOFError, OSError):
            raise LabError("Процесс лаборатории завершился без снимка.") from None
        if "error" in packet:
            self.error = packet["error"]
            error = LabError(f"Строка {self.error['line']}. {self.error['message']}")
            error.detail = self.error
            raise error
        self.halted = packet["halted"]
        return packet["state"]

    def step(self, changes, timeout=15, *, single=False):
        if self.halted:
            raise LabError("Программа уже завершилась.")
        _send(self.pipe, dict(changes=changes, single=single))
        self.current = self._fetch(timeout)
        return self.current

    def close(self):
        if self.pipe:
            self.pipe.close()
        if self.proc and self.proc.pid is not None:
            close_worker(self.proc, grace=.4)
        self.pipe = self.proc = None
        self.temp.cleanup()


def simulate(language, code, circuit, inputs, timeout=15):
    deadline = time.monotonic() + timeout
    run = DeviceRun(language, code, circuit, timeout)
    try:
        history = []
        for changes in inputs:
            if run.halted:
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Истекло время проверки схемы.")
            history.append(run.step(changes, remaining))
        return history
    finally:
        run.close()
