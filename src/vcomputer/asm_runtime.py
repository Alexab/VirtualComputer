"""Обычный запуск .asm и управление отдельным процессом отладчика."""

import multiprocessing
import os
import subprocess
import sys
import time
from pathlib import Path

from .assembly import AssemblyError, assemble
from .proc_tree import close_worker, popen_tree_kwargs
from .processor import Processor, init_cells


def launch(script, isa):
    """CLI остаётся владельцем отдельного интерпретатора ассемблера."""
    args = [sys.executable, "-m", "vcomputer.asm_runtime", str(script), str(isa)]
    try:
        return subprocess.run(args, **popen_tree_kwargs()).returncode
    except KeyboardInterrupt:
        return 1


def _start(program):
    from . import api
    api.start(threaded=False)
    machine = api._machine
    init_cells(machine.data)
    api.text_cursor(False)
    return Processor(program, machine.data, machine.tick, machine.board), machine


def run(script, isa):
    from . import api
    try:
        program = assemble(Path(script).read_text(encoding="utf-8-sig"), isa)
        cpu, machine = _start(program)
        while cpu.status == "paused" and not machine.quit:
            cpu.advance()
            machine._pace()
        if cpu.error:
            raise AssemblyError(**cpu.error)
        api._finish()
        return 0
    except (AssemblyError, OSError, UnicodeError) as exc:
        print(f"{script} — {exc}", file=sys.stderr)
        return 2
    finally:
        api._reset()


def _debug_loop(conn, folder, source, isa):
    """Управляющий канал Pipe не занимает стандартный ввод или вывод ученика."""
    from . import api
    os.chdir(folder)
    os.environ["VCOMPUTER_CONFIG"] = str(Path(folder) / "vcomputer.toml")
    os.environ["VCOMPUTER_LAUNCHED_FROM_HELPER"] = "1"
    try:
        cpu, machine = _start(assemble(source, isa))
        conn.send(cpu.snapshot())
        next_tick = time.monotonic()
        while True:
            running = cpu.status == "running"
            delay = min(.03, max(0, next_tick - time.monotonic())) if running else .03
            if conn.poll(delay):
                request = conn.recv()
                action = request["action"]
                if action == "close":
                    return
                if action != "view":
                    if request["run_id"] != cpu.run_id or request["seq"] != cpu.seq + 1:
                        conn.send({"conflict": "Команда относится к прежнему состоянию процессора."})
                        continue
                    cpu.seq += 1
                    cpu.set_keys(request["keys"])
                    if action == "reset":
                        api._reset()
                        cpu, machine = _start(cpu.program)
                    elif action == "stop":
                        cpu.status = "stopped"
                    elif cpu.status in ("paused", "running"):
                        if action == "continue":
                            cpu.status = "running"
                            next_tick = time.monotonic()
                        elif action != "keys":
                            cpu.status = "paused"
                            if action == "step":
                                cpu.step()
                            elif action == "frame":
                                cpu.advance()
                conn.send(cpu.snapshot())
                if cpu.status == "stopped":
                    return
            if not machine.quit:
                if cpu.status == "running" and time.monotonic() >= next_tick:
                    cpu.advance()
                    next_tick = time.monotonic() + 1 / machine.config.fps
                else:
                    # Окно откликается во время паузы, виртуальный кадр остаётся прежним.
                    machine.backend.poll()
            else:
                cpu.status = "stopped"
    except (EOFError, BrokenPipeError):
        pass
    except Exception as exc:
        conn.send({"failure": str(exc)})
    finally:
        api._reset()
        conn.close()


class Debugger:
    """Вызывается под блокировкой рабочей области помощника."""

    def __init__(self):
        self.proc = self.conn = None
        self.last = None

    def start(self, folder, source, isa=1):
        assemble(source, isa)
        self.close()
        ctx = multiprocessing.get_context("spawn")
        self.conn, child = ctx.Pipe()
        self.proc = ctx.Process(target=_debug_loop, args=(child, folder, source, isa), daemon=True)
        self.proc.start()
        child.close()
        self.last = None
        return self._receive()

    def _receive(self):
        if not self.conn.poll(15):
            self.close()
            raise AssemblyError("Процессор не ответил за 15 секунд.")
        try:
            state = self.conn.recv()
        except EOFError:
            self.close()
            raise AssemblyError("Процессор завершил работу.") from None
        if "conflict" in state or "failure" in state:
            raise AssemblyError(state.get("conflict") or state["failure"])
        self.last = state
        if state["status"] == "stopped":
            self.close()
        return state

    def request(self, action="view", run_id=None, seq=None, keys=None):
        if self.proc is None:
            if action == "view":
                return self.last
            raise AssemblyError("Сначала соберите программу.")
        self.conn.send(dict(action=action, run_id=run_id, seq=seq, keys=keys or []))
        return self._receive()

    def close(self):
        if self.proc is not None:
            try:
                self.conn.send({"action": "close"})
            except OSError:
                pass
            self.conn.close()
            close_worker(self.proc, grace=1)
            self.proc = self.conn = None


if __name__ == "__main__":
    raise SystemExit(run(sys.argv[1], int(sys.argv[2])))
