"""Проверка обновления pip на отдельной учебной папке.

Запускайте python -I tools/verify_learning_upgrade.py before <новая папка>
на предыдущей версии, затем after <та же папка> на обновлённой.
"""

import argparse
import hashlib
import json
from pathlib import Path

from vcomputer import __version__
from vcomputer.checking import check_task
from vcomputer.learning import LearningWorkspace


UNIT = "python_01_start"
OTHER_UNIT = "python_05_functions"
TRACK = "junior"
KEY = f"{TRACK}:{UNIT}"
GREETING = 'print("Привет, Виртуальный компьютер!")\n'
PROGRESS_FIELDS = ("completed", "mastered", "practiced_skills", "mastered_skills", "achievements")


def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_and_record(workspace, ident, folder, task="task"):
    script = folder / "main.py"
    result = check_task(workspace.units[ident][task], script, folder)
    if not result["passed"]:
        raise ValueError(f"Контрольная программа {ident} не прошла проверку — {result}")
    workspace.record_check(ident, result, TRACK, script)
    return result


def prepare(root):
    root.mkdir(exist_ok=False)
    workspace = LearningWorkspace(root)
    first, _ = workspace.create_project(UNIT, TRACK)
    (first / "main.py").write_text("# Первая попытка\n", encoding="utf-8")
    second, _ = workspace.create_project(UNIT, TRACK, fresh=True)
    script = second / "main.py"
    script.write_text(GREETING, encoding="utf-8")
    (second / "disk" / "рекорд.txt").write_text("12", encoding="utf-8")
    check_and_record(workspace, UNIT, second)

    # Другой блок даёт независимый зачёт и подтверждённый навык. В 0.1.1
    # перенос проверял double на новых числах, в 0.1.2 — новую функцию triple.
    other, _ = workspace.create_project(OTHER_UNIT, TRACK)
    (other / "main.py").write_text(
        "def double(n):\n    return n * 2\n\ndef triple(n):\n    return n * 3\n\nprint(double(12))\n",
        encoding="utf-8")
    check_and_record(workspace, OTHER_UNIT, other)
    check_and_record(workspace, OTHER_UNIT, other, "transfer_task")
    progress = workspace.load_progress()
    if OTHER_UNIT not in progress["mastered"] or len(progress["achievements"]) < 2:
        raise ValueError("Исходная версия не записала подтверждение навыка и достижения.")
    paths = [p for folder in (first, second, other) for p in folder.rglob("*") if p.is_file()]
    state = {"version": __version__, "project": second.relative_to(root).as_posix(),
             "files": {p.relative_to(root).as_posix(): fingerprint(p) for p in paths},
             "projects": progress["projects"], "verified_files": progress["verified_files"],
             **{field: progress[field] for field in PROGRESS_FIELDS}}
    (root / "before.json").write_text(json.dumps(state), encoding="utf-8")
    print(__version__, "prepared", len(paths), "files")


def verify_preserved(workspace, state, *, rechecked=False):
    progress = workspace.load_progress()
    folder = workspace.project_dir(UNIT, TRACK)
    if not folder or folder.relative_to(workspace.root).as_posix() != state["project"]:
        raise ValueError("Изменилась активная попытка.")
    for key, path in state.get("projects", {}).items():
        if progress["projects"].get(key) != path:
            raise ValueError(f"Изменилась ссылка на проект {key}.")
    for field in PROGRESS_FIELDS:
        if not set(state.get(field, [])).issubset(progress[field]):
            raise ValueError(f"Утеряны результаты обучения — {field}.")
    for key, record in state.get("verified_files", {}).items():
        if key == KEY and rechecked:
            continue
        if progress["verified_files"].get(key) != record:
            raise ValueError(f"Изменился прежний зачёт {key}.")
    if UNIT not in progress["completed"] or "first_edit" not in progress["achievements"]:
        raise ValueError("Утеряны результаты первого задания.")
    for path, digest in state["files"].items():
        file = workspace.root / path
        if not file.is_file() or fingerprint(file) != digest:
            raise ValueError(f"Файл изменился или исчез после обновления — {path}")
    return folder


def verify(root):
    state = json.loads((root / "before.json").read_text(encoding="utf-8"))
    if state["version"] == __version__:
        raise ValueError("Для проверки обновления нужны две разные версии.")
    workspace = LearningWorkspace(root)
    folder = verify_preserved(workspace, state)
    script = folder / "main.py"
    if script.read_text(encoding="utf-8") != GREETING:
        raise ValueError("Проверка предназначена для контрольной программы.")
    result = check_and_record(workspace, UNIT, folder)

    reopened = LearningWorkspace(root)
    verify_preserved(reopened, state, rechecked=True)
    view = reopened.unit_view(UNIT, TRACK)
    unit = reopened.units[UNIT]
    record = reopened.load_progress()["verified_files"].get(KEY, {})
    if (view["previous_version"] is not False or view["changed_after_check"]
            or view["verified_sha256"] != fingerprint(script)
            or view["task"] != unit["transfer_task"]
            or record.get("task_id") != unit["task"]
            or record.get("course_version") != unit.get("version", 1)
            or record.get("project", state["project"]) != state["project"]):
        raise ValueError("После повторного открытия нет зачёта текущей версии задания.")
    # В 0.2 версия условий может не измениться. Сверяем именно новый запуск,
    # а не оставшийся на диске зачёт той же программы из предыдущего выпуска.
    for key in ("run_id", "source_sha256"):
        if key in result and record.get(key) != result[key]:
            raise ValueError(f"Нет записи повторной проверки — {key}.")
    print(state["version"], "->", __version__, "attempts, disk, config, progress, achievements and recheck OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("before", "after"))
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    (prepare if args.step == "before" else verify)(args.root.resolve())
