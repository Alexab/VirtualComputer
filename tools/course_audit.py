"""Проверка установленного курса из пустой учебной папки.

python -m tools.course_audit --report dist/course-audit.md
Для проверки wheel запускайте из папки с tools/ без src/ в PYTHONPATH.
"""

from __future__ import annotations

import argparse
import re
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from vcomputer import __version__
from vcomputer.checking import _check_catalog, check_task
from vcomputer.learning import LearningWorkspace

from .course_inventory import TRACKS, catalog_errors, release_012_errors
from .course_solutions import PRACTICE_SOLUTIONS, TRANSFER_SOLUTIONS
from .course_variants import variants

PROJECT_ID = "lesson_17_project"
PROJECT_SOLUTION = """import vcomputer as vc
vc.set_mode(vc.MODE_GFX)
while True:
    vc.gfx.clear(vc.BLACK)
    vc.gfx.pixel(10 + int(vc.key_down(vc.KEY_SPACE)), 10, vc.GREEN)
    vc.vsync()
"""
REVIEW = """## Как играть
Удерживайте пробел, чтобы сдвинуть точку.
## Что происходит в памяти
Клавиша определяет адрес зелёного пикселя на экране.
## Моё изменение
При отпускании пробела точка возвращается на место.
"""


def _cell(value):
    return " ".join(str(value).split()).replace("|", "&#124;").replace("<", "&lt;")


def check_view(view, errors, label):
    """Проверить поля именно того задания, которое видно на экране."""
    for key in ("first_step", "why_question", "check_prompt", "experiment_prompt", "result_location"):
        if not view.get(key, "").strip():
            errors.append(f"{label} — отсутствует {key}")
    if "main.py" not in view["first_step"] or len(view["first_step"]) > 200:
        errors.append(f"{label} — проверьте первую правку")
    if len(set(view["hints"])) != 3 or len(view["quiz"]) < 3:
        errors.append(f"{label} — проверьте подсказки и квиз")
    if re.search(r"\$[^$\n]+\$|\\(?:frac|pi|sin|approx|sqrt)\b|<abbr[^>]+<abbr", view["content_html"]):
        errors.append(f"{label} — необработанная формула или ошибка словаря")
    if view["check_level"] == "transfer" and (
        "<h2>Задание</h2>" in view["content_html"] or "<h2>Новая задача</h2>" not in view["content_html"]
    ):
        errors.append(f"{label} — после перехода осталось прежнее задание")


def audit(workspace, *, extended=False):
    checks = _check_catalog()
    errors = catalog_errors(workspace.units.values())
    seen = set()
    rows = []
    if __version__ == "0.1.2":
        errors.extend(release_012_errors(
            workspace.units.values(), checks.keys(),
            ((key, len(questions)) for key, questions in workspace._quizzes.items()),
        ))
    for track in TRACKS:
        listed = [row["id"] for row in workspace.list_units(track)]
        if sorted(listed) != sorted(workspace.units):
            errors.append(f"{track} — маршрут не совпадает с активным каталогом: {listed}")

    def run(task, script, folder):
        try:
            return check_task(task, script, folder)
        except Exception as exc:
            # Нужен отчёт обо всех заданиях, даже при поломке одного обработчика.
            message = f"{type(exc).__name__} — {exc}"
            errors.append(f"{task} — исключение при проверке: {message}")
            return {"code": 2, "passed": False, "message": message}

    for ident, unit in workspace.units.items():
        views = {}
        for track in TRACKS:
            view = workspace.unit_view(ident, track)
            views[track] = view
        if not all(view["content_html"] for view in views.values()) or (
            views["junior"]["content_html"] == views["adult"]["content_html"]
        ):
            errors.append(f"{ident} — отсутствует текст или различия маршрутов")
        folder, _ = workspace.create_project(ident, "adult")
        script = folder / "main.py"
        starter = script.read_bytes()
        for key, solutions in (("task", PRACTICE_SOLUTIONS), ("transfer_task", TRANSFER_SOLUTIONS)):
            task = unit.get(key)
            if not task:
                continue
            if task in seen:
                errors.append(f"{task} — повторное назначение проверки")
            seen.add(task)
            control = key == "transfer_task" or unit.get("check_level") == "transfer"
            step = "Техническая проверка" if ident == PROJECT_ID else "Контроль" if control else "Практика"
            for track in TRACKS:
                if key == "transfer_task":
                    attempt, _ = workspace.create_project(ident, track)
                    workspace.update_study({"id": ident, "track": track, "action": "stage", "stage": "transfer",
                                                "task": views[track]["task"], "script": str(attempt / "main.py")})
                    views[track] = workspace.unit_view(ident, track)
                check_view(views[track], errors, f"{task} / {track}")
                if views[track]["task"] != task:
                    errors.append(f"{task} / {track} — показано другое задание")
            for field in ("why_question", "first_step", "hints"):
                if views["junior"][field] == views["adult"][field]:
                    errors.append(f"{task} — не различается {field}")
            if task not in checks or (ident not in solutions and ident != PROJECT_ID):
                errors.append(f"{task} — нет проверки или эталонной программы")
                continue

            script.write_bytes(starter)
            negative = run(task, script, folder)
            if negative["code"] != 1 or negative["passed"]:
                errors.append(f"{task} — заготовка должна завершиться с невыполненным условием: {negative}")
            if key == "transfer_task" and ident in PRACTICE_SOLUTIONS:
                script.write_text(PRACTICE_SOLUTIONS[ident], encoding="utf-8")
                old = run(task, script, folder)
                if old["code"] != 1 or old["passed"]:
                    errors.append(f"{task} — для эталона практики ожидалось невыполненное условие: {old}")
            if ident == PROJECT_ID:
                (folder / "project.md").write_text(REVIEW, encoding="utf-8")
                solution = PROJECT_SOLUTION
            else:
                solution = solutions[ident]
            script.write_text(solution, encoding="utf-8")
            positive = run(task, script, folder)
            if not positive["passed"] or positive["code"] != 0:
                errors.append(f"{task} — эталон отклонён: {positive}")
            extra = []
            if extended:
                for case in variants(ident, key == "transfer_task"):
                    script.write_text(case.code, encoding="utf-8")
                    observed = run(task, script, folder)
                    expected = 0 if case.passed else 1
                    good = observed["code"] == expected and observed["passed"] == case.passed
                    extra.append(f"{case.name} — {'OK' if good else 'ошибка'}")
                    if not good:
                        reason = observed.get("details") or observed["message"]
                        errors.append(f"{task} / {case.name} — ожидался код {expected}, "
                                      f"получен {observed['code']}. {reason}")
            row = (ident, unit["starter"], step, task, views["junior"]["check_prompt"], checks[task]["success"],
                   views["junior"]["why_question"], views["adult"]["why_question"],
                   negative.get("details") or negative["message"])
            rows.append(row + ((", ".join(extra),) if extended else ()))
            print(f"{task}  starter={negative['code']}  solution={positive['code']}",
                  *extra, flush=True)

    for task in sorted(set(checks) - seen):
        errors.append(f"{task} — проверка не включена в курс")
    return rows, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, help="Сохранить таблицу проверок в Markdown")
    parser.add_argument("--extended", action="store_true",
                        help="Для каждого задания проверить также второе решение и две ошибки")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="vc-course-") as directory:
        ws = LearningWorkspace(Path(directory) / "Учебная папка")
        rows, errors = audit(ws, extended=args.extended)
        positions = Counter(q["correct"] for questions in ws._quizzes.values() for q in questions)
        distribution = ", ".join(f"№ {i + 1} — {positions[i]}" for i in range(4))
        summary = f"Блоков {len(ws.units)}, заданий {len(rows)}, ошибок {len(errors)}."
    print(summary)
    if args.report:
        lines = [f"# Аудит заданий Virtual Computer {__version__}", "", summary, "",
                 f"Самопроверка включает {sum(positions.values())} вопросов. Позиции верных ответов — {distribution}.",
                 "Объяснения обсуждаются с человеком и не оцениваются автоматически.",
                 "Проверка проекта охватывает запуск и записку. Демонстрация и самооценка проводятся отдельно.",
                 "Эталонные программы и условия переноса проверяются отдельно. Ошибки перечислены под таблицей.",
                 "", ("| Блок | Заготовка | Этап | Задание | Инструкция | Что проверяет программа | "
                 "Вопрос для школьника | Вопрос для взрослого | Ответ на заготовку |"),
                 "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
        if args.extended:
            lines[-2] += " Дополнительные варианты |"
            lines[-1] += " --- |"
        lines.extend("| " + " | ".join(map(_cell, row)) + " |" for row in rows)
        if errors:
            lines.extend(["", "## Ошибки", ""] + ["- " + _cell(error) for error in errors])
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    for error in errors:
        print(error)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
