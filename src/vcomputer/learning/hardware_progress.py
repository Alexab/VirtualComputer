"""Учёт работ процессора и стенда. Маршрут, попытка и версия задания независимы."""

import secrets

from .. import asm_course, lab_course
from ..file_lock import file_lock
from .catalog import LearningError
from .experiment import ExperimentConflict, _stamp


def _credits(state):
    """Старый общий зачёт стенда мог затереть другой язык. Учитываем и сами работы."""
    for archived in state.get("past_credits", []):
        yield archived["key"], archived["record"]
    for key, result in state.get("passed", {}).items():
        yield key, result
    for track, route in state.get("routes", {}).items():
        for key, attempts in route.get("attempts", {}).items():
            for item in attempts:
                for check in (*item.get("past_checks", []), item.get("check", {})):
                    if check.get("passed"):
                        facts = item.get("evidence", {}).get(str(check.get("version", 1)), {})
                        yield key, dict(check, track=track, explained=bool(facts.get("reflection")))


def summary(data):
    """Один зачёт на язык, этап и редакцию. Без имён файлов, кода и записей ученика."""
    results = {}
    for section, source in (("assembly", "cpu"), ("laboratory", "lab")):
        for key, record in _credits(data.get(section, {})):
            if source == "cpu":
                uid = key.removesuffix("_transfer")
                if uid not in asm_course.LESSONS:
                    continue
                title, _ = asm_course.LESSONS[uid]
                stage = "practice" if key == uid else "transfer"
                language, version = "asm", asm_course.version(uid)
            else:
                # До 0.1.12 язык был только в записи passed или в имени папки попытки.
                uid, _, suffix = key.partition("_")
                stage, _, language = suffix.partition("_")
                language = language or record.get("language")
                if (
                    uid not in lab_course.LESSONS
                    or uid == "free"
                    or stage not in ("practice", "transfer")
                    or language not in ("python", "asm")
                ):
                    continue
                title, version = lab_course.LESSONS[uid], lab_course.version(uid)
            previous = record.get("version", 1) != version
            index = source, uid, language, stage, previous
            assisted = record.get("assisted")
            # Не заменяем самостоятельную работу более поздним просмотром ответа.
            previous_result = results.get(index)
            from_blank = source == "cpu" and bool(
                record.get("from_blank") or (previous_result or {}).get("from_blank")
            )
            if not previous_result or previous_result["assisted"] is None or (
                assisted is not None and (not assisted or previous_result["assisted"])
            ):
                results[index] = {
                    "id": uid,
                    "title": title,
                    "language": language,
                    "source": source,
                    "stage": stage,
                    "previous_version": previous,
                    "assisted": assisted,
                    "hints_used": record.get("hints_used"),
                    "full_solution": record.get("full_solution"),
                    "explained": record.get("explained", False),
                    "track": record.get("track"),
                }
            if source == "cpu":
                results[index]["from_blank"] = from_blank
    return list(results.values())


def active(route, task):
    attempts = route["attempts"][task]
    if not attempts:
        return {}
    key = route.get("selected", {}).get(task, attempts[-1]["key"])
    for item in reversed(attempts):
        if item["key"] == key:
            return item
    raise LearningError("Выбранная попытка отсутствует.")


def select(route, task, key):
    if not any(item["key"] == key for item in route["attempts"][task]):
        raise LearningError("Выберите попытку этого задания и языка.")
    route.setdefault("selected", {})[task] = key


def ensure_active(item, payload):
    if "attempt_id" in payload and item.get("key") != payload["attempt_id"]:
        raise ExperimentConflict(
            "В другой вкладке открыта другая попытка. Обновите страницу."
        )


def new_attempt(route, task, version):
    item = {"key": secrets.token_hex(12), "at": _stamp(), "version": version}
    route["attempts"][task].append(item)
    select(route, task, item["key"])
    return item


def record(item, content, payload, *, predict=False):
    facts = item.setdefault("evidence", {}).setdefault(str(content["version"]), {})
    if payload["action"] == "hint":
        hints = facts.setdefault("hints", [])
        if len(hints) >= len(content["hints"]):
            raise LearningError("Больше подсказок нет.")
        if payload.get("level", len(hints) + 1) != len(hints) + 1:
            raise ExperimentConflict("Подсказки изменились. Обновите страницу.")
        hints.append(_stamp())
        if len(hints) == len(content["hints"]):
            facts["solution_at"] = hints[-1]
    if "reflection" in payload:
        text = payload["reflection"]
        if not isinstance(text, str) or len(text) > 600:
            raise LearningError("Объяснение должно занимать до 600 символов.")
        if "previous_reflection" in payload and payload[
            "previous_reflection"
        ] != facts.get("reflection", ""):
            raise ExperimentConflict(
                "Объяснение уже изменено. Скопируйте свой текст и обновите страницу."
            )
        if text.strip() != facts.get("reflection", ""):
            facts.update(reflection=text.strip(), reflection_at=_stamp())
    if predict and content["options"]:
        choice = payload.get("prediction", facts.get("prediction"))
        if choice not in ["unknown", *map(str, range(len(content["options"])))]:
            raise LearningError("Выберите прогноз или «Пока не знаю».")
        # Первый ответ нельзя исправить задним числом после разбора.
        facts.setdefault(
            "forecast",
            {
                "at": _stamp(),
                "choice": choice,
                "correct": None
                if choice == "unknown"
                else choice == str(content["answer"]),
            },
        )
        facts["prediction"] = choice
    return facts


def observe(ws, section, track, task, item, version, observation):
    """Один раз сохраняем первый фактический шаг или такт. Опрос не пишет каждый кадр."""
    key = str(version)
    if item.get("evidence", {}).get(key, {}).get("observation"):
        return
    with ws.lock, file_lock(ws.progress_path):
        data = ws.load_progress()
        saved = active(data[section]["routes"][track], task)
        if saved["key"] != item["key"]:
            raise ExperimentConflict("Выбрана другая попытка.")
        facts = saved.setdefault("evidence", {}).setdefault(key, {})
        if "observation" not in facts:
            facts["observation"] = dict(observation, at=_stamp())
            ws.save_progress(data)
        item.update(saved)


def checked(state, task, track, item, result, facts):
    old = item.get("check")
    if old:
        # Не дублируем в прогрессе длинные таблицы. Файлы уже сохранены по хешу.
        item.setdefault("past_checks", []).append(
            {k: v for k, v in old.items() if k not in ("rows", "error")}
        )
    count = len(facts.get("hints", []))
    result["assisted"] = bool(count) if "version" in item or count else None
    result["hints_used"] = count if "version" in item or count else None
    result["full_solution"] = bool(facts.get("solution_at")) if "version" in item or facts.get("solution_at") else None
    item["check"] = result
    if not result["passed"]:
        return
    # В прежних профилях положительный результат мог сохраниться только в passed,
    # если последняя проверка той же попытки закончилась ошибкой.
    old_credit = state["passed"].get(task)
    if old_credit and old_credit.get("version", 1) != result["version"]:
        state.setdefault("past_credits", []).append({"key": task, "record": old_credit})
    state["passed"][task] = {
        "track": track,
        "attempt": item["key"],
        "source": result.get("source", result.get("checked_sha256")),
        **{key: result[key] for key in ("at", "version", "language", "assisted", "hints_used", "full_solution")},
    }


def details(route, task, content, matches):
    item = active(route, task)
    version = content["version"]
    facts = item.get("evidence", {}).get(str(version), {})
    count = len(facts.get("hints", []))
    history = []
    for i, other in enumerate(route["attempts"][task], 1):
        checks = [*other.get("past_checks", []), other.get("check", {})]
        history.append(
            {
                "id": other["key"],
                "number": i,
                "version": other.get("version", 1),
                "passed": any(
                    c.get("passed") and c.get("version", 1) == version for c in checks
                ),
                "previous_version": any(
                    c.get("passed") and c.get("version", 1) != version for c in checks
                ),
            }
        )
    last = item.get("check")
    current = last and last.get("version", 1) == version
    forecast = facts.get("forecast")
    observed = facts.get("observation")
    view = {
        "attempt_id": item.get("key"),
        "attempts": len(history),
        "history": history,
        "version": version,
        "attempt_no": next(
            (x["number"] for x in history if x["id"] == item.get("key")), 1
        ),
        "check": last if current and matches else None,
        "file_changed": bool(current and not matches),
        "previous_version": bool(last and not current),
        "hints": content["hints"][:count],
        "hint_total": len(content["hints"]),
        "assisted": bool(count),
        "full_solution": bool(facts.get("solution_at")),
        "forecast": forecast,
        "prediction": facts.get("prediction"),
        "observation": observed,
        "reflection": facts.get("reflection", ""),
        "project_id": item.get("project_id"),
    }
    if forecast:
        if observed or (current and last.get("rows")):
            view["answer"] = content["answer"]
        else:
            view["forecast"] = {k: v for k, v in forecast.items() if k != "correct"}
    return view
