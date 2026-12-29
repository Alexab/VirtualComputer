"""Опыты курса. Описание и ожидаемые ответы остаются в службе помощника."""

import time
from pathlib import Path

from . import checking
from .learning.catalog import LearningError


def _topics(unit):
    if unit.startswith("python_"):
        from . import python_experiments as topics
    else:
        from . import device_experiments as topics
        if unit not in topics.UNITS:
            from . import advanced_experiments as topics
    if unit not in topics.UNITS:
        raise LearningError("Для этого занятия нет опыта.")
    return topics


def spec(unit, track, stage, variant=0):
    return _topics(unit).spec(unit, track, stage, variant)


def _scenario(case, previous):
    check = dict(case, observe_case=True, input_case={"label": case["label"]})
    if case.get("disk_previous"):
        check["disk_seed"] = previous
    check.setdefault("kind", "function_returns" if "name" in check else "experiment")
    check.setdefault("max_frames", 120)
    return check


def execute(task, folder, timeout=15):
    """Запустить варианты на одном снимке, с новым диском и вводом для каждого."""
    module = _topics(task["unit_id"])
    deadline = time.monotonic() + timeout
    folder = Path(folder)
    relative = Path("main.py")
    digest = checking._file_digest(folder / relative)
    rows = []
    disk = None
    start = 0
    cases = task["cases"]
    while start < len(cases):
        pair = cases[start:start + 2]
        # При повторной загрузке состояние диска известно лишь после предыдущего запуска.
        if len(pair) == 2 and pair[1].get("disk_previous"):
            pair = pair[:1]
        checks = [_scenario(case, disk) for case in pair]
        with checking._prepare_pair(checks, relative, folder, deadline, digest, capture_final=True) as workers:
            if workers is None:
                return dict(checking._time_limit(checks[0]), rows=rows, details="")
            for case, check, worker in zip(pair, checks, workers):
                report = checking._check_once(check, relative, folder, deadline, digest,
                                              capture_final=True, prepared=worker)
                if report["code"]:
                    message = report["message"]
                    if report["code"] != 3:
                        message = f"{case['label']}. {message}"
                    return {"passed": False, "code": report["code"], "rows": rows,
                            "message": message, "details": report.get("details", "")[-4000:]}
                disk = report.get("disk_bytes")
                observed = module.observe(case, report)
                if not observed:
                    raise LearningError("Сценарий не вернул наблюдений.")
                for item in observed:
                    # Не передаём весь вывод или копию памяти в историю браузера.
                    rows.append({k: (v[:800] + "…" if isinstance(v, str) and len(v) > 800 else v)
                                 for k, v in item.items()})
        start += len(pair)
    passed = bool(rows) and all(row["ok"] for row in rows)
    return {"passed": passed, "code": 0 if passed else 1, "rows": rows,
            "message": "Все наблюдения совпали." if passed else "Сравните строки, отмеченные в таблице."}
