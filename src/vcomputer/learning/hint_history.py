"""Подсказки принадлежат конкретной попытке и версии задания."""


def slot(data, key, unit, transfer):
    track, ident = key.split(":", 1)
    project = data.get("projects", {}).get(key, f"work/{track}/{ident}")
    task = unit["transfer_task" if transfer else "task"]
    return f"{project}:{task}:{unit.get('version', 1)}"


def used(data, key, unit, transfer):
    history = data.get("hint_history", {})
    current = slot(data, key, unit, transfer)
    if current in history:
        return history[current]
    # У прежнего формата одна запись на маршрут. Не переносим её на новую
    # задачу, новую попытку или новую версию задания.
    previous = data.get("verified_files", {}).get(key, {})
    same = previous.get("course_version", unit.get("version")) == unit.get("version")
    track, ident = key.split(":", 1)
    if (not transfer and same and key not in data.get("hint_migrations", {})
            and data.get("projects", {}).get(key, f"work/{track}/{ident}") == f"work/{track}/{ident}"):
        return min(3, max(0, int(data.get("hints_used", {}).get(key, 0))))
    return 0


def advance(data, key, unit, transfer):
    count = used(data, key, unit, transfer) + 1
    history = data.setdefault("hint_history", {})
    if key not in data.setdefault("hint_migrations", {}):
        track, ident = key.split(":", 1)
        original = f"work/{track}/{ident}:{unit['task']}:{unit.get('version', 1)}"
        previous = data.get("verified_files", {}).get(key, {})
        if previous.get("course_version", unit.get("version")) == unit.get("version"):
            history.setdefault(original, data["hints_used"].get(key, 0))
        data["hint_migrations"][key] = True
    history[slot(data, key, unit, transfer)] = count
    data["hints_used"][key] = max(count, data["hints_used"].get(key, 0))
    return count
