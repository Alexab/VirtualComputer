"""Подтверждённые решения по попыткам. Старый формат хранит только хеш main.py."""

import stat
import time
from pathlib import Path

from . import evidence, hint_history
from .catalog import LearningError, _file_digest


def select_project(data, key, relative):
    # При первом переключении закрепляем старую проверку за ПРЕЖНЕЙ папкой.
    record = data["verified_files"].get(key)
    if record and data["projects"].get(key):
        record.setdefault("project", data["projects"][key])
    data["projects"][key] = relative


def records(data, key):
    current = data["projects"].get(key)
    latest = data["verified_files"].get(key)
    if latest and latest.get("project", current) == current:
        yield latest
    for row in reversed(data.get("verification_history", {}).get(key, [])):
        if row.get("project") == current:
            yield row


def remember(data, root, key, unit, task_id, transfer, script, result):
    entry = result.get("source_script") or Path(script).name
    # Смена попытки во время проверки не переносит результат на другую папку.
    directory = Path(script).resolve().parents[len(Path(entry).parts) - 1]
    project = directory.relative_to(root).as_posix()
    previous = data["verified_files"].get(key)
    selected = {**data, "projects": {**data["projects"], key: project}}
    hints = hint_history.used(selected, key, unit, transfer)
    technical = unit.get("category") == "project"
    stage = "technical" if technical else "transfer" if transfer else "practice"
    record = {
        **evidence.proof(unit["id"], "project" if technical else "lesson", stage, project, hints),
        "sha256": result.get("checked_sha256") or _file_digest(script),
        "source_sha256": result.get("source_sha256"), "source_script": entry,
        "project": project, "task_id": task_id, "run_id": result.get("run_id"),
        "course_version": result.get("version", unit.get("version", 1)),
        "checked_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "message": result.get("message", ""), "transfer": transfer,
        "assessment": "technical" if technical else "automatic",
        "prompt": unit.get("transfer_prompt" if transfer else "check_prompt") or unit.get("check_prompt", ""),
    }
    if previous:
        previous.setdefault("project", data["projects"].get(key))
        # Повтор той же программы без изменений обновляет дату, без лишних дублей.
        fields = ("project", "task_id", "course_version", "source_sha256", "sha256", "source_script",
                  "skills", "hints_used", "assisted", "full_solution")
        if any(previous.get(k) != record.get(k) for k in fields):
            data.setdefault("verification_history", {}).setdefault(key, []).append(previous)
    data["verified_files"][key] = record


def status(data, key, unit, folder, *, history=False):
    rows = records(data, key)
    record = next(rows, None)
    previous = bool(record and record.get("course_version", 1) != unit.get("version", 1))
    digest = record.get("sha256") if record else None
    other_script = bool(record and record.get("source_script", "main.py") != "main.py")
    file_changed = bool(digest and (not folder or other_script))
    project_changed = False
    if folder and digest and not other_script:
        script = folder / "main.py"
        try:
            if record.get("source_sha256"):
                from ..checking import source_digests
                script_now, project_now = source_digests(folder, record["task_id"], record["course_version"])
                file_changed = script_now != digest
                project_changed = not file_changed and project_now != record["source_sha256"]
            else:
                # Для прежних проверок известен только отпечаток main.py.
                info = script.lstat()
                file_changed = bool(not stat.S_ISREG(info.st_mode)
                                    or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                                    or _file_digest(script) != digest)
        except (OSError, LearningError):
            file_changed = True
    view = {"changed_after_check": previous or file_changed or project_changed,
            "previous_version": previous, "file_changed": file_changed,
            "project_changed": project_changed, "other_script": other_script,
            "verified_sha256": digest, "verified_run_id": record.get("run_id") if record else None}
    if history:
        view["checks"] = [record, *rows] if record else []
    return view
