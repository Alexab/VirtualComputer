"""Подготовка интерпретаторов не должна запускать сценарии досрочно."""

from contextlib import contextmanager

import pytest

from vcomputer import checking


@pytest.fixture
def workers(monkeypatch):
    active = []
    start = checking._start_case

    @contextmanager
    def observe(*args, **kwargs):
        with start(*args, **kwargs) as worker:
            proc, _, _, report, _ = worker
            active.append((proc, report.parent))
            yield worker

    monkeypatch.setattr(checking, "_start_case", observe)
    yield active
    for proc, temp in active:
        assert proc.poll() is not None
        assert proc.stdin.closed and proc.stdout.closed and proc.stderr.closed
        assert not temp.exists()


def _program(root, code):
    project = root / "Проект ученика"
    project.mkdir()
    trace = root / "started.txt"
    script = project / "main.py"
    script.write_text(
        "from pathlib import Path\n"
        f"trace = Path({str(trace)!r})\n"
        "def log(value):\n"
        "    with trace.open('a', encoding='utf-8') as out:\n"
        "        print(value, file=out)\n"
        + code, encoding="utf-8",
    )
    return script, trace


def test_inputs_are_sequential_and_unmodified(tmp_path, workers):
    script, trace = _program(tmp_path, """
import time
answer = input()
log(answer)
if answer == 'да':
    time.sleep(0.15)
print({'да': 'Продолжаем', 'может быть': 'Подумаем ещё немного'}.get(answer, 'Попробуйте ещё раз'))
log('готово')
""")
    result = checking.check_task("python_03_branch", script, script.parent)
    assert result["code"] == 0, result
    assert trace.read_text(encoding="utf-8").splitlines() == [
        "да", "готово", "нет", "готово", "может быть", "готово", "не знаю", "готово",
    ]
    assert len(workers) == 4


@pytest.mark.parametrize("task,code,expected", [
    ("python_03_branch", "log(input())\nraise RuntimeError('ошибка')", 2),
    ("lesson_11_space", "log('пуск')", 1),
])
def test_failure_cancels_the_waiting_interpreter(tmp_path, workers, task, code, expected):
    script, trace = _program(tmp_path, code)
    result = checking.check_task(task, script, script.parent)
    assert result["code"] == expected, result
    assert len(workers) == 2
    assert trace.read_text(encoding="utf-8").splitlines() == ["да" if expected == 2 else "пуск"]


def test_timeout_never_releases_the_next_scenario(tmp_path, workers):
    script, trace = _program(tmp_path, "import time\nlog(input())\ntime.sleep(60)")
    result = checking.check_task("python_03_branch", script, script.parent, timeout=1)
    assert result["code"] == 3 and "«да»" in result["message"], result
    if trace.exists():
        assert trace.read_text(encoding="utf-8").splitlines() == ["да"]


def test_experiment_failure_cancels_waiting_case(tmp_path, workers):
    from vcomputer.experiment_tasks import execute, spec
    script, trace = _program(tmp_path, "log('пуск')\nraise RuntimeError('ошибка')")
    task = spec("lesson_12_mouse", "junior", "practice")
    result = execute(task, script.parent)
    assert result["code"] == 2 and result["rows"] == []
    assert len(workers) == 2
    assert trace.read_text(encoding="utf-8").splitlines() == ["пуск"]


def test_experiment_shared_deadline_expired_before_preparation(tmp_path, workers):
    from vcomputer.experiment_tasks import execute, spec
    script, trace = _program(tmp_path, "log('пуск')")
    task = spec("lesson_12_mouse", "junior", "practice")
    result = execute(task, script.parent, timeout=0)
    assert result["code"] == 3 and result["message"].count(task["cases"][0]["label"]) == 1
    assert not workers and not trace.exists()


def test_prefetched_keyboard_passes_timeline_before_start_flag(tmp_path, workers):
    from vcomputer.experiment_tasks import execute, spec
    task = spec("lesson_11_keyboard", "adult", "practice")
    (tmp_path / "main.py").write_text(task["solution"], encoding="utf-8")
    result = execute(task, tmp_path)
    assert result["code"] == 0, result
    assert len(workers) == len(task["cases"]) >= 2
    command = workers[0][0].args
    assert command[-2].endswith("timeline.json") and command[-1] == "--await-start"
