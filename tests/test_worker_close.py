"""Под нагрузкой Windows может завершить процесс уже после таймаута join(2)."""

import pytest

from vcomputer.proc_tree import close_worker


@pytest.mark.parametrize("slow", [False, True])
def test_worker_reaped_before_closing_handle(slow):
    events = []

    class Process:
        running = True

        def join(self, timeout=None):
            events.append(("wait", timeout))
            if not slow or timeout is None:
                self.running = False

        def is_alive(self):
            return self.running

        def kill(self):
            events.append("kill")

        def close(self):
            assert not self.running
            events.append("close")

    close_worker(Process(), grace=.4)
    expected = [("wait", .4)]
    if slow:
        expected.extend(["kill", ("wait", None)])
    assert events == [*expected, "close"]
