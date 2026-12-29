"""Контракт отчёта. Нагрузочный замер запускается отдельно на установленном wheel."""

import json
from itertools import count
from types import SimpleNamespace

import pytest

from tools import check_timing
from tools.course_solutions import PRACTICE_SOLUTIONS
from vcomputer.learning import LearningError


def test_timing_repeats_clean_projects_and_only_reports_measurements(monkeypatch, capsys):
    seen = []
    starts = []

    def start(args, **options):
        assert args[1:] == ["-I", "-S", "-c", "pass"]
        assert options["timeout"] == 15
        starts.append(args[0])
        return SimpleNamespace(returncode=0)

    def check(task, script, folder, *, timeout):
        assert timeout == 15 and script == folder / "main.py"
        unit = check_timing.UNITS[(len(seen) // 2) % 3]
        assert script.read_text(encoding="utf-8") == PRACTICE_SOLUTIONS[unit]
        seen.append((task, folder))
        practice = len(seen) % 2 == 1
        return {"code": 0 if practice else 1, "passed": practice,
                "details": "private output", "message": str(script)}

    monkeypatch.setattr(check_timing, "run", start)
    monkeypatch.setattr(check_timing, "check_task", check)
    # Две серии, сначала 1 с, затем 3 с на каждый замер.
    clock = iter(value for duration in (1, 3) for step in range(7)
                 for value in (step * 5, step * 5 + duration))
    monkeypatch.setattr(check_timing, "perf_counter", clock.__next__)
    assert check_timing.main(["--repeat", "2"]) == 0
    raw = capsys.readouterr().out
    result = json.loads(raw)
    assert "private output" not in raw and "main.py" not in raw
    assert len(starts) == 2 and len(seen) == 12
    assert len({folder for _, folder in seen}) == 6
    assert all(not folder.exists() for _, folder in seen)
    for (task, first), (transfer, second) in zip(seen[::2], seen[1::2], strict=True):
        assert first == second and task != transfer
    assert len(result["summary"]) == 7
    assert all(s == {"min_seconds": 1, "median_seconds": 2, "max_seconds": 3, "failed": 0}
               for s in result["summary"].values())


@pytest.mark.parametrize(("code", "passed"), [(2, False), (3, False), (1, True), (0, True)])
def test_timing_rejects_bad_transfer_or_infrastructure_failure(monkeypatch, capsys, code, passed):
    calls = count()

    def check(*args, **kwargs):
        if next(calls) % 2 == 0:
            return {"code": 0, "passed": True}
        return {"code": code, "passed": passed}

    monkeypatch.setattr(check_timing, "_interpreter", lambda: 0)
    monkeypatch.setattr(check_timing, "check_task", check)
    assert check_timing.main([]) == 1
    report = json.loads(capsys.readouterr().out)
    assert not report["ok"]
    assert [row["ok"] for row in report["samples"][0]] == [True, True, False, True, False, True, False]


def test_failures_do_not_expose_paths_or_abort_next_measurements(monkeypatch, capsys):
    def fail(*args, **kwargs):
        raise LearningError("private message")

    monkeypatch.setattr(check_timing, "_interpreter", lambda: 1)
    monkeypatch.setattr(check_timing, "check_task", fail)
    assert check_timing.main([]) == 1
    report = capsys.readouterr().out
    assert "private message" not in report
    rows = json.loads(report)["samples"][0]
    assert len(rows) == 7 and all(not row["ok"] for row in rows)
    assert all(row["error"] == "LearningError" for row in rows[1:])


def test_timing_rejects_empty_series():
    with pytest.raises(SystemExit) as exc:
        check_timing.main(["--repeat", "0"])
    assert exc.value.code == 2
