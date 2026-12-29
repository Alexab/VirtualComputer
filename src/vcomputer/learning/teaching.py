"""Короткие инструкции для текущего задания. Материалы не зависят от прогресса."""

import html
import re

from .catalog import LearningError, _steps


def current_assignment(source, prompt):
    """Заменить только раздел практики до следующего заголовка того же уровня."""
    assignment = re.compile(r"^## Задани[ея][ \t]*$.*?(?=^#{1,2} |\Z)", re.MULTILINE | re.DOTALL)
    updated, count = assignment.subn(lambda _: f"## Новая задача\n\n<p>{html.escape(prompt)}</p>\n\n", source)
    if count != 1:
        raise LearningError("В материале должен быть один раздел «Задание».")
    return updated


def presentation(unit, track, in_transfer):
    """Вернуть новую копию подсказок именно для выбранного этапа и маршрута."""
    if track not in ("junior", "adult"):
        raise LearningError("Выберите детский или взрослый маршрут.")
    ident = unit["id"]
    stage = "transfer" if in_transfer and unit.get("transfer_task") else "practice"
    try:
        lesson = _steps()[ident]
        block = lesson[stage]
        hints = block[f"{track}_hints"]
        result = {
            "first_step": block[f"{track}_step"],
            "result_location": block["location"],
            "experiment_prompt": lesson["experiment"],
            "why_question": block[f"{track}_why"],
        }
        prerequisites = lesson["prerequisites"]
    except (KeyError, TypeError) as exc:
        raise LearningError(f"В steps.toml не хватает данных для {ident} ({track}, {stage}).") from exc
    if (not isinstance(hints, list) or len(hints) != 3 or not isinstance(prerequisites, list)
            or not all(isinstance(s, str) and s.strip() for s in (*result.values(), *hints, *prerequisites))):
        raise LearningError(f"Проверьте шаги и три подсказки для {ident} ({track}, {stage}).")
    return dict(result, hints=hints.copy(), prerequisites=prerequisites.copy())
