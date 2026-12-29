"""Подготовка кадров и сравнение наблюдений для checking.check_frame_scenario."""

from collections.abc import Mapping

from .keyboard import KEY_SPACE
from .learning import LearningError
from .memmap import MEM_SIZE


def _byte(value):
    return type(value) is int and 0 <= value <= 255


def prepare(frames, address, limit, *, preserve=None):
    if type(address) is not int or not 0 <= address < MEM_SIZE:
        raise LearningError("Адрес наблюдения должен быть внутри памяти компьютера.")
    if preserve is None:
        preserve = {}
    if not isinstance(preserve, Mapping):
        raise LearningError("Для соседних байтов укажите словарь адресов и значений.")
    for neighbor, value in preserve.items():
        if type(neighbor) is not int or not 0 <= neighbor < MEM_SIZE:
            raise LearningError("Адрес соседнего байта должен быть внутри памяти компьютера.")
        if neighbor == address:
            raise LearningError("Основной адрес уже проверяется по кадрам.")
        if not _byte(value):
            raise LearningError(f"Адрес 0x{neighbor:06X}. Ожидается байт от 0 до 255.")
    neighbors = sorted(preserve)
    if not isinstance(frames, (list, tuple)) or not 1 <= len(frames) <= limit:
        raise LearningError(f"Сценарий должен содержать от 1 до {limit} кадров.")
    keys, expected = [], []
    for index, frame in enumerate(frames):
        if not isinstance(frame, dict) or not _byte(frame.get("expected")):
            raise LearningError(f"Кадр {index}. Ожидается байт от 0 до 255.")
        held = frame.get("keys")
        if not isinstance(held, (list, tuple)) or not all(_byte(key) for key in held):
            raise LearningError(f"Кадр {index}. Укажите список кодов клавиш от 0 до 255.")
        if len(set(held)) != len(held):
            raise LearningError(f"Кадр {index}. Код клавиши указан дважды.")
        endpoint = frame.get("endpoint", "vsync")
        if endpoint not in ("vsync", "end") or (endpoint == "end" and index != len(frames) - 1):
            raise LearningError(f"Кадр {index}. Конец программы допустим только на последнем шаге.")
        keys.append(sorted(held))
        expected.append(frame["expected"])
    return {
        "kind": "frame_byte", "keys": keys, "expected": expected,
        "addresses": [address, *neighbors], "preserved": [preserve[a] for a in neighbors],
        "max_frames": len(frames), "accept_frame_limit": True,
        "last_endpoint": frames[-1].get("endpoint", "either" if len(frames) == 1 else "vsync"),
    }


def _key_name(code):
    if code == KEY_SPACE:
        return "пробел"
    if 65 <= code <= 90 or 48 <= code <= 57:
        return chr(code)
    return f"клавиша с кодом {code}"


def _input_text(keys, index):
    previous = set(keys[index - 1]) if index else set()
    current = set(keys[index])
    parts = [f"отпускание: {_key_name(code)}" for code in sorted(previous - current)]
    parts.extend(f"нажатие: {_key_name(code)}" for code in sorted(current - previous))
    parts.extend(f"удержание: {_key_name(code)}" for code in sorted(current & previous))
    return ", ".join(parts) or "клавиши не нажаты"


def _mismatch(row, endpoint, group):
    location = f"Кадр {row['frame']}, {row['input']}, адрес 0x{row['address']:06X}"
    if row["source"] is None:
        reason = "нет снимка при завершении" if endpoint == "end" else "кадр пропущен"
    else:
        reason = "нет наблюдения" if row["actual"] is None else str(row["actual"])
    return {
        **row, "group": group, "location": location,
        "detail": f"{location}. Ожидалось {row['expected']}, получено: {reason}.",
    }


def compare(check, report, memory):
    """Конечные байты не заменяют пропущенные вызовы vsync, даже при совпадении."""
    addresses, keys = check["addresses"], check["keys"]
    values = report["frame_values"]
    final = [memory[a] if a < len(memory) else None for a in addresses]
    observations, errors = [], []
    for index, expected in enumerate(check["expected"]):
        endpoint = check["last_endpoint"] if index == len(keys) - 1 else "vsync"
        observed, source = [None] * len(addresses), None
        if index < len(values) and endpoint != "end":
            observed, source = values[index], "vsync"
        elif index == len(values) and endpoint != "vsync":
            observed, source = final, "end"
        context = {
            "frame": index, "input": _input_text(keys, index), "keys": keys[index],
            "source": source,
        }
        row = {**context, "address": addresses[0], "expected": expected, "actual": observed[0]}
        observations.append(row)
        if observed[0] != expected:
            errors.append(_mismatch(row, endpoint, "Ввод по кадрам"))
        if check["preserved"]:
            row["preserved"] = []
            for position, wanted in enumerate(check["preserved"], 1):
                byte = {"address": addresses[position], "expected": wanted, "actual": observed[position]}
                row["preserved"].append(byte)
                if byte["actual"] != wanted:
                    errors.append(_mismatch({**context, **byte}, endpoint, "Сохранность соседнего байта"))
    success = "Все байты совпали на всех шагах." if check["preserved"] else "Значение байта совпало на всех шагах."
    return {
        "passed": not errors, "code": 1 if errors else 0,
        "message": errors[0]["detail"] if errors else success,
        "details": "\n".join(error["detail"] for error in errors[:50]),
        "observations": observations, "diagnostics": errors[:50], "total_mismatches": len(errors),
        "frames": report["frames"], "final": {"frame": report["frames"], "address": addresses[0], "actual": final[0]},
    }
