"""Что именно проверено в работе ученика. Общий прогресс не служит доказательством."""

from functools import lru_cache

from .catalog import _catalog

# В каталоге skills перечислены темы для изучения. Здесь важен результат
# проверки: например, input() ничего не говорит об обработке клавиш в окне.
_SKILL = {
    "python_01_start": "python_run",
    "python_02_values": "python_values",
    "python_03_conditions": "python_conditions",
    "python_04_loops": "python_loops",
    "python_05_functions": "python_functions",
    "python_06_lists": "python_lists",
    "lesson_01_memory": "text_video",
    "lesson_02_symbols": "text_video",
    "lesson_03_console": "python_conditions",
    "lesson_04_pixel": "pixel_video",
    "lesson_05_palette": "palette_rgb",
    "lesson_06_functions": "drawing_functions",
    "lesson_07_shapes": "pixel_video",
    "lesson_08_sprites": "sprites",
    "lesson_09_animation": "animation",
    "lesson_10_pages": "double_buffer",
    "lesson_11_keyboard": "keyboard_input",
    "lesson_12_mouse": "mouse_input",
    "lesson_13_sound": "sound_registers",
    "lesson_14_game": "game_state",
    "lesson_15_font": "font_bits",
    "lesson_16_files": "disk_files",
    "lab_01_line": "graphics_algorithms",
    "lab_02_ring_buffer": "ring_buffers",
    "lab_03_rle": "binary_formats",
    "lab_04_time_step": "time_models",
    "lab_05_pcm": "audio_samples",
    "lab_06_vm": "virtual_machines",
}


def skills_for(ident, source, stage):
    """Прогноз и техническая готовность проекта не подтверждают навык."""
    if stage not in ("practice", "transfer"):
        return []
    if source == "experiment":
        return ["memory_addressing"] if ident == "lesson_01_memory" else []
    if source == "workshop":
        if ident == "lesson_17_project":
            return ["keyboard_input"]
        if ident == "lesson_06_functions":
            return ["pixel_video"]
    elif source == "lesson":
        if ident == "lesson_01_memory":
            return ["memory_bytes", "text_video"]
        if ident == "lesson_06_functions" and stage == "practice":
            return ["drawing_functions", "memory_addressing"]
        if ident == "lesson_14_game":
            return ["pixel_video"] if stage == "practice" else ["game_state", "keyboard_input"]
    else:
        return []
    return [_SKILL[ident]] if ident in _SKILL else []


def proof(ident, source, stage, attempt_id, hints):
    """Фиксировать помощь на момент проверки. Суждение о самостоятельности остаётся человеку."""
    return {
        "source": source, "stage": stage, "language": "python", "attempt_id": attempt_id,
        "skills": skills_for(ident, source, stage),
        "hints_used": hints, "assisted": bool(hints),
        "full_solution": stage == "practice" and source in ("workshop", "experiment") and hints >= 3,
    }


def _row(unit, source, stage, track, attempt, task, version, current, record):
    previous = version != current
    # У прежнего формата нет состава навыков. Не применять к старой
    # версии новые, зачастую более строгие, критерии.
    skills = record.get("skills", []) if previous else skills_for(unit["id"], source, stage)
    return {
        "id": unit["id"], "title": unit["title"], "source": source, "stage": stage,
        "language": "python", "track": track, "attempt_id": attempt, "task_id": task,
        "run_id": record.get("run_id"), "version": version, "previous_version": previous,
        "skills": list(skills), "checked_at": record.get("checked_at"),
        # Раньше hints_used учитывал подсказки всех попыток и обоих заданий.
        "assisted": record.get("assisted"), "full_solution": record.get("full_solution"),
        "hints_used": record.get("hints_used") if "assisted" in record else None,
    }


def _lessons(data, units):
    verified = data.get("verified_files", {})
    history = data.get("verification_history", {})
    for key in dict.fromkeys((*verified, *history)):
        track, _, ident = key.partition(":")
        unit = units.get(ident)
        if not unit or track not in ("junior", "adult"):
            continue
        for record in (verified.get(key), *reversed(history.get(key, []))):
            if not record or record.get("passed") is False:
                continue
            technical = unit["category"] == "project"
            task = record.get("task_id")
            stage = "technical" if technical else record.get("stage")
            if not stage:
                transfer = record.get("transfer") or (task and task == unit.get("transfer_task"))
                stage = "transfer" if transfer else "practice"
            project = record.get("project", data.get("projects", {}).get(key))
            version = record.get("course_version", 1)
            row = _row(unit, "project" if technical else "lesson", stage, track,
                       project, task, version, unit["version"], record)
            note = data.get("explanations", {}).get(f"{project}:{task}:{version}")
            row["explained"] = bool(isinstance(note, str) and note.strip())
            yield row, record


@lru_cache(maxsize=1)
def _experiments():
    return _catalog()[0]["experiments"]


def _workshops(data, units):
    for name, store in data.get("experiments", {}).items():
        if name.startswith("workshop_"):
            source = "workshop"
            unit = units.get(name.removeprefix("workshop_"))
            current = unit and unit.get("workshop_version")
        else:
            source = "experiment"
            config = _experiments().get(name, {})
            unit = units.get(config.get("unit_id"))
            current = config.get("version")
        if not current or not unit:
            continue
        for series in (store, *reversed(store.get("history", []))):
            for track, route in series.get("routes", {}).items():
                for key, attempt in route.get("attempts", {}).items():
                    if attempt.get("passed") is not True:
                        continue
                    stage = attempt["stage"]
                    version = attempt.get("version", series.get("version"))
                    # result_id может относиться к последующему неуспешному запуску.
                    for record in reversed(attempt.get("successes") or [{}]):
                        row = _row(unit, source, stage, track, key, f"{name}_{stage}",
                                   version, current, record)
                        row["variant"] = attempt.get("variant")
                        if series is not store:
                            row["previous_version"] = True
                        yield row


def _application(ident, title, source, skill, attempt, language):
    return {
        "id": ident, "title": title, "source": source, "stage": "applied",
        "skills": [skill], "language": language, "track": None, "attempt_id": attempt,
        "run_id": None, "task_id": None, "version": None, "previous_version": False,
        "assisted": None, "hints_used": None, "full_solution": None,
    }


def summary(data, units):
    """Сводка без чтения работ, исходников, ответов ученика и журналов запусков."""
    rows = []
    projects = {}
    for row, record in _lessons(data, units):
        rows.append(row)
        if row["source"] == "project" and record.get("source_sha256"):
            projects.setdefault(f"{row['attempt_id']}:{record['source_sha256']}", row)
    rows.extend(_workshops(data, units))
    for key, review in data.get("project_reviews", {}).items():
        unit = units.get("lesson_17_project")
        if not unit or not isinstance(review, dict) or review.get("source") not in ("self", "teacher"):
            continue
        row = _application(unit["id"], unit["title"], review["source"], "independent_project",
                           review.get("project"), "python")
        if key in projects:
            for field in ("version", "previous_version", "task_id"):
                row[field] = projects[key][field]
        row.update(track=review.get("track"), run_id=review.get("run_id"))
        rows.append(row)
    for review in data.get("project_assessments", []):
        key = review["project_id"]
        source = "teacher" if review.get("source") == "teacher" else "self"
        row = _application(key, review["title"], source, review["skill_id"], key, review.get("language"))
        row["changed"] = review.get("changed", False)
        rows.append(row)
    return rows
