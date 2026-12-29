"""Вызовы нескольких функций ученика и сравнение наблюдений с условиями."""

import contextlib
import io
import json
from copy import deepcopy


def _arguments(call):
    args = call.get("args", [])
    # Компактное описание длинной входной серии в заданиях RLE.
    if "repeated_arg" in call:
        count, value = call["repeated_arg"]
        return [[value] * count, *args]
    return args


def requests(check):
    """В исполняемый процесс уходят входы без эталонных ответов."""
    for spec in (check, *check.get("functions", [])):
        calls = [{"args": _arguments(call), "kwargs": call.get("kwargs", {}),
                  "preserve_inputs": call.get("preserve_inputs", spec.get("preserve_inputs", False))}
                 for call in spec["calls"]]
        yield {"name": spec["name"], "calls": calls}


def _equal(left, right, *, strict=False):
    if type(left) is not type(right):
        # bool наследует int. В учебной задаче True нельзя принять за число 1.
        return not strict and type(left) in (float, int) and type(right) in (float, int) and left == right
    if isinstance(left, list):
        return len(left) == len(right) and all(_equal(x, y, strict=strict) for x, y in zip(left, right))
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(_equal(left[k], right[k], strict=strict) for k in left)
    return left == right


def observe(function, calls):
    """Зафиксировать возвращённое значение сразу, до следующего вызова ученика."""
    if not callable(function):
        return []
    results = []
    for call in calls:
        args, kwargs = call.get("args", []), call.get("kwargs", {})
        original = deepcopy([args, kwargs]) if call.get("preserve_inputs") else None
        capture = io.StringIO()
        try:
            with contextlib.redirect_stdout(capture):
                value = function(*args, **kwargs)
            kind = type(value).__name__
            if isinstance(value, (bytes, bytearray)):
                value = list(value)
            snapshot = json.loads(json.dumps(value, ensure_ascii=False, allow_nan=False))
            changed = original is not None and not _equal(original, [args, kwargs], strict=True)
            results.append({"value": snapshot, "type": kind, "changed": changed, "output": capture.getvalue()})
        except BaseException as exc:  # noqa: BLE001 — ошибка отдельного вызова видна в протоколе
            results.append({"error": f"{type(exc).__name__}: {exc}", "output": capture.getvalue()})
    return results


def _short(value):
    text = repr(value)
    return text if len(text) <= 160 else text[:157] + "…"


def _lines(text):
    return text.replace("\r\n", "\n").replace("\r", "\n")


def mismatches(check, report):
    """Единый источник причины отказа для CLI и таблицы помощника."""
    for spec in (check, *check.get("functions", [])):
        name = spec["name"]
        values = report.get("function_results", {}).get(name)
        if not isinstance(values, list) or not values:
            yield "Функция", name, f"def {name}(...)", "Не найдена функция с таким именем."
            continue
        if len(values) != len(spec["calls"]):
            yield "Число вызовов", name, len(spec["calls"]), len(values)
            continue
        for i, (actual, call) in enumerate(zip(values, spec["calls"]), 1):
            if "repeated_arg" in call:
                count, value = call["repeated_arg"]
                inputs = f"{count} повторов числа {value}, остальные аргументы {_short(call.get('args', []))}"
            else:
                inputs = _short(call.get("args", []))
            location = f"{name}, вызов {i} · {inputs}"
            if actual.get("error"):
                yield "Вызов функции", location, "без исключения", actual["error"]
                continue
            if actual.get("changed"):
                yield "Входные данные", location, "не изменять аргументы", "Функция изменила исходные данные."
            output = _lines(actual.get("output", ""))
            if "output" in call and output != _lines(call["output"]):
                yield "Вывод функции", location, _short(_lines(call["output"])), _short(output)
            elif call.get("quiet", spec.get("quiet")) and output:
                yield "Вывод функции", location, "не печатать внутри функции", _short(output)
            required = call.get("result_type", spec.get("result_type"))
            kind = actual.get("type")
            if required and kind not in (("int", "float") if required == "number" else (required,)):
                yield "Тип результата", location, required, kind
                continue
            expected, value = call.get("expected"), actual.get("value")
            if "expected" not in call or _equal(expected, value):
                continue
            if isinstance(expected, list) and isinstance(value, list):
                for pos, (x, y) in enumerate(zip(expected, value), 1):
                    if not _equal(x, y):
                        location += f" · {call.get('item', 'элемент')} {pos}"
                        expected, value = x, y
                        break
                else:
                    location += " · длина"
                    expected, value = len(expected), len(value)
            yield "Результат функции", location, _short(expected), _short(value)
