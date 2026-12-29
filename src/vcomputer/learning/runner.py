"""Запуск и остановка учебных скриптов с защитой дерева процессов (Job Object / pgid)."""

from __future__ import annotations

import os
import secrets
import subprocess
import sys
import threading
from pathlib import Path

from ..proc_tree import ProcessJob, kill_process_tree, popen_tree_kwargs
from .catalog import _MAX_OUTPUT, LearningError


def _kill_process_tree(proc, job=None):
    kill_process_tree(proc, job=job)


class RunSession:
    def __init__(self, trace_path=None):
        self.process = None
        self.job = None
        self.output = bytearray()
        self.output_truncated = False
        self.error = None
        self.folder = None
        self.script = None
        self.stopped_by_user = False
        self.lock = threading.Lock()
        self.reader = None
        self.trace_path = Path(trace_path) if trace_path else None
        self.trace_run_id = None

    def start(self, folder, inspector=False, *, entry="main.py"):
        if self.process is not None and self.process.poll() is None:
            raise LearningError("Программа уже запущена. Остановите её перед новым запуском.")
        if self.reader is not None and self.reader.is_alive():
            self.reader.join(timeout=1)
            if self.reader.is_alive():
                raise LearningError("Предыдущий вывод программы ещё обрабатывается. Подождите немного и повторите запуск.")
        if self.job is not None:
            self.job.close()
            self.job = None
        script = Path(folder) / entry
        if not script.resolve().is_relative_to(Path(folder).resolve()):
            raise LearningError("Файл запуска должен находиться в папке проекта.")
        if not script.is_file():
            raise LearningError(f"Файл {entry} не найден. Сначала создайте учебный проект.")
        self.output = bytearray()
        self.output_truncated = False
        self.error = None
        self.stopped_by_user = False
        env = dict(os.environ)
        env.pop("VCOMPUTER_EXIT", None)
        env.pop("VCOMPUTER_CHECK_MODE", None)
        env.pop("VCOMPUTER_INSPECTOR_PATH", None)
        env.pop("VCOMPUTER_INSPECTOR_RUN_ID", None)
        env.pop("VCOMPUTER_INSPECTOR_SCRIPT", None)
        if self.trace_path is not None:
            self.trace_path.parent.mkdir(parents=True, exist_ok=True)
            self.trace_path.unlink(missing_ok=True)
            if inspector:
                self.trace_run_id = secrets.token_urlsafe(8)
                env["VCOMPUTER_INSPECTOR_PATH"] = str(self.trace_path)
                env["VCOMPUTER_INSPECTOR_RUN_ID"] = self.trace_run_id
                env["VCOMPUTER_INSPECTOR_SCRIPT"] = str(script.resolve())
            else:
                self.trace_run_id = None
        else:
            self.trace_run_id = None
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        env["VCOMPUTER_LAUNCHED_FROM_HELPER"] = "1"
        kwargs = popen_tree_kwargs()
        if os.name == "nt":
            kwargs["creationflags"] = (
                kwargs.get("creationflags", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            )
        self.process = subprocess.Popen(
            [sys.executable, "-m", "vcomputer", "run", "--", str(entry)],
            cwd=str(folder),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.PIPE,
            bufsize=0,
            **kwargs,
        )
        self.job = ProcessJob()
        self.job.assign(self.process)
        proc = self.process
        self.folder = Path(folder).resolve()
        self.script = script.resolve()
        self.reader = threading.Thread(target=self._read_output, args=(proc,), daemon=True)
        self.reader.start()
        return self.process.pid

    def send_input(self, value):
        proc = self.process
        if proc is None or proc.poll() is not None:
            raise LearningError("Программа уже завершилась и не может принять ввод.")
        if not isinstance(value, str) or len(value) > 4096:
            raise LearningError("Ответ должен содержать не более 4096 символов.")
        try:
            proc.stdin.write((value + "\n").encode("utf-8"))
            proc.stdin.flush()
        except (BrokenPipeError, OSError, ValueError):
            raise LearningError("Программа уже завершилась и не может принять ввод.") from None

    def _read_output(self, proc):
        try:
            while True:
                chunk = proc.stdout.read(8192)
                if not chunk:
                    break
                with self.lock:
                    self.output.extend(chunk)
                    if len(self.output) > _MAX_OUTPUT:
                        del self.output[:-_MAX_OUTPUT]
                        self.output_truncated = True
        except (OSError, ValueError) as e:
            self.error = str(e)

    def stop(self):
        proc = self.process
        job = self.job
        if proc is None or proc.poll() is not None:
            if job is not None:
                job.close()
                self.job = None
            return False
        _kill_process_tree(proc, job=job)
        self.job = None
        self.stopped_by_user = True
        return True

    def status(self):
        if self.process is not None and self.process.poll() is not None and self.reader is not None:
            self.reader.join(timeout=0.1)
            if self.job is not None:
                self.job.close()
                self.job = None
        with self.lock:
            output = bytes(self.output[-16000:]).decode("utf-8", errors="replace")
            truncated = self.output_truncated
        return {
            "running": bool(self.process and self.process.poll() is None),
            "returncode": self.process.poll() if self.process else None,
            "stopped_by_user": self.stopped_by_user,
            "output": output,
            "truncated": truncated,
            "error": self.error,
            "script": str(self.script) if self.script else None,
            "inspector_available": bool(self.trace_path and self.trace_path.is_file()),
            "inspector_run_id": self.trace_run_id,
        }
