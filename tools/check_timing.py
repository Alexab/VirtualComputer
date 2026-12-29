"""Замер установленных проверок и запуска Python, без файлов ученика.

python -I tools/check_timing.py --repeat 3

На каждый повтор создаются новые временные проекты. Учитывается полное время
check_task, включая подготовку и очистку. Запуск Python с -I -S измеряется
отдельно и не вычитается из результата. Код выхода 1 означает расхождение
с ожидаемым результатом хотя бы одной проверки или ошибку запуска.
"""

import argparse
import json
import runpy
import sys
from pathlib import Path
from statistics import median
from subprocess import DEVNULL, SubprocessError, run
from tempfile import TemporaryDirectory
from time import perf_counter

from vcomputer import __version__
from vcomputer.checking import check_task
from vcomputer.learning import LearningError, LearningWorkspace

UNITS = ("lesson_11_keyboard", "lesson_12_mouse", "python_03_conditions")
TIMEOUT = 15


def _interpreter():
    return run([sys.executable, "-I", "-S", "-c", "pass"], check=False, timeout=TIMEOUT,
               stdin=DEVNULL, stdout=DEVNULL, stderr=DEVNULL).returncode


def _sample():
    # При -I путь к инструментам отсутствует в sys.path. Берём эталоны рядом со скриптом.
    solutions = runpy.run_path(str(Path(__file__).with_name("course_solutions.py")))["PRACTICE_SOLUTIONS"]
    rows = []
    start = perf_counter()
    try:
        code = _interpreter()
        row = {"code": code, "ok": code == 0}
    except (OSError, SubprocessError) as exc:
        row = {"error": type(exc).__name__, "ok": False}
    rows.append({"task": "python -I -S -c pass", "seconds": round(perf_counter() - start, 6), **row})

    with TemporaryDirectory(prefix="vc-timing-") as root:
        for unit_id in UNITS:
            workspace = LearningWorkspace(Path(root) / unit_id)
            unit = workspace.units[unit_id]
            folder, _ = workspace.create_project(unit_id, "adult")
            script = folder / "main.py"
            script.write_text(solutions[unit_id], encoding="utf-8")
            for key, expected in (("task", 0), ("transfer_task", 1)):
                task = unit[key]
                start = perf_counter()
                try:
                    result = check_task(task, script, folder, timeout=TIMEOUT)
                    # Отказ должен быть содержательным. Зависание или исключение не засчитываются.
                    code = result["code"]
                    passed = result["passed"]
                    ok = type(code) is int and code == expected and passed is (expected == 0)
                    row = {"code": code, "passed": passed, "ok": ok}
                except (LearningError, OSError, SubprocessError) as exc:
                    row = {"error": type(exc).__name__, "ok": False}
                rows.append({"unit": unit_id, "task": task, "expected_code": expected,
                             "seconds": round(perf_counter() - start, 6), **row})
    return rows


def measure(repeat):
    samples = [_sample() for _ in range(repeat)]
    summary = {}
    for group in zip(*samples, strict=True):
        times = [row["seconds"] for row in group]
        summary[group[0]["task"]] = {
            "min_seconds": min(times), "median_seconds": round(median(times), 6),
            "max_seconds": max(times), "failed": sum(not row["ok"] for row in group),
        }
    return {
        "version": __version__, "platform": sys.platform, "python": sys.version.split()[0],
        "timeout_seconds": TIMEOUT, "samples": samples, "summary": summary,
        "ok": all(row["ok"] for sample in samples for row in sample),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat", type=int, default=1, help="сколько раз выполнить всю последовательность")
    args = parser.parse_args(argv)
    if args.repeat < 1:
        parser.error("--repeat должен быть положительным")
    report = measure(args.repeat)
    print(json.dumps(report, indent=2))
    return int(not report["ok"])


if __name__ == "__main__":
    raise SystemExit(main())
