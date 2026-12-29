"""Надёжное управление деревом дочерних процессов (Windows Job Object / POSIX pgid)."""

from __future__ import annotations

import logging
import os
import signal
import subprocess

logger = logging.getLogger(__name__)


def close_worker(process, grace: float) -> None:
    """Дождаться выхода multiprocessing.Process до закрытия его дескриптора."""
    process.join(grace)
    if process.is_alive():
        process.kill()
        # На Windows завершение асинхронно. После kill ученический код уже
        # остановлен, но освобождение ресурсов ОС может занять больше двух секунд.
        process.join()
    process.close()


class ProcessJob:
    """Обёртка над Windows Job Object с JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE."""

    def __init__(self) -> None:
        self._handle = None
        if os.name == "nt":
            self._handle = _create_win_job()

    @property
    def active(self) -> bool:
        return self._handle is not None

    def assign(self, proc: subprocess.Popen) -> bool:
        if os.name != "nt" or self._handle is None:
            return False
        return _assign_win_job(self._handle, proc)

    def terminate(self, exit_code: int = 1) -> None:
        if os.name != "nt" or self._handle is None:
            return
        try:
            import ctypes
            ctypes.windll.kernel32.TerminateJobObject(self._handle, exit_code)
        except Exception:
            logger.debug("Не удалось завершить процессы Windows Job Object", exc_info=True)

    def close(self) -> None:
        if os.name != "nt" or self._handle is None:
            return
        handle = self._handle
        self._handle = None
        try:
            import ctypes
            ctypes.windll.kernel32.CloseHandle(handle)
        except Exception:
            logger.debug("Не удалось закрыть Windows Job Object", exc_info=True)


def _create_win_job():
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32
        kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_uint64),
                ("WriteOperationCount", ctypes.c_uint64),
                ("OtherOperationCount", ctypes.c_uint64),
                ("ReadTransferCount", ctypes.c_uint64),
                ("WriteTransferCount", ctypes.c_uint64),
                ("OtherTransferCount", ctypes.c_uint64),
            ]

        class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
                ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        handle = kernel32.CreateJobObjectW(None, None)
        if not handle:
            return None
        info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE (0x2000)
        info.BasicLimitInformation.LimitFlags = 0x2000
        # JobObjectExtendedLimitInformation = 9
        ok = kernel32.SetInformationJobObject(
            handle, 9, ctypes.byref(info), ctypes.sizeof(info)
        )
        if not ok:
            kernel32.CloseHandle(handle)
            return None
        return handle
    except Exception:  # noqa: BLE001
        return None


def _assign_win_job(job_handle, proc: subprocess.Popen) -> bool:
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32
        proc_handle = getattr(proc, "_handle", None)
        if not proc_handle:
            return False
        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
        return bool(kernel32.AssignProcessToJobObject(job_handle, int(proc_handle)))
    except Exception:  # noqa: BLE001
        return False


def popen_tree_kwargs() -> dict:
    """Аргументы subprocess.Popen для изоляции дерева процессов."""
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    return {"start_new_session": True}


def kill_process_tree(proc: subprocess.Popen | None, job: ProcessJob | None = None) -> None:
    """Гарантированно завершить процесс и всех его потомков."""
    if proc is None:
        if job is not None:
            job.close()
        return
    if job is not None and job.active:
        job.terminate(1)
        job.close()
    if proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                capture_output=True,
                timeout=5,
                check=False,
            )
        else:
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        try:
            proc.kill()
        except OSError:
            pass
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            proc.kill()
        except OSError:
            pass
