"""Наблюдения за независимыми запусками первых учебных программ."""

import builtins
import re
import sys
from contextlib import contextmanager


def options(check):
    """В исполняемый процесс передаются только параметры наблюдения."""
    kind = check.get("kind")
    if check.get("observe_case"):
        return {}
    if kind in ("dialog", "steps", "receipt"):
        return {"lines": check["stdin"].count("\n")}
    if kind == "guess":
        return {"guesses": check["input"].count("\n")}
    if "demo" in check:
        return {"demo": check["demo"], "name": check["name"]}
    if "items" in check:
        return {"inventory": True}
    if check.get("call_frame"):
        return {"frame": [check[key] for key in ("col", "row", "width", "height")]}
    return {}


class InputExhausted(BaseException):
    """Ученик запросил ещё одну строку после конца учебного диалога."""


@contextmanager
def observe_program(options, observations):
    """Считаем только пользовательские вызовы до дополнительных проб функций."""
    original_input = builtins.input
    observations["prompts"] = []
    observed_codes = set()

    def read(*args):
        prompts = observations["prompts"]
        prompts.append(str(args[0]) if args else "")
        if len(prompts) > options["lines"]:
            raise InputExhausted
        return original_input(*args)

    def profile(frame, event, arg):
        if event == "call" and frame.f_code.co_argcount:
            first = frame.f_locals.get(frame.f_code.co_varnames[0])
            if type(first) in (int, float) and first == options["demo"]:
                observed_codes.add(frame.f_code)

    previous = sys.getprofile()
    if "lines" in options:
        builtins.input = read
    if "demo" in options:
        sys.setprofile(profile)
    try:
        yield observed_codes
    finally:
        if "demo" in options:
            sys.setprofile(previous)
        if "lines" in options:
            builtins.input = original_input


def observe_frame(namespace, api, geometry):
    """Новый вызов рисует с чистого листа. Слева от рамки уже есть знак."""
    frame = namespace.get("frame")
    if not callable(frame):
        return "Не найдена функция frame(x, y, w, h)."
    x, y, w, h = geometry
    api.clear()
    api.put_char(x - 1, y, "#")
    try:
        frame(x, y, w, h)
    except Exception as exc:  # noqa: BLE001 — одна неудачная проба, основной запуск состоялся
        return f"Вызов frame{x, y, w, h} вызвал ошибку {type(exc).__name__}: {exc}"
    if api.char_at(x - 1, y) != "#":
        return f"Рамка {w}×{h} затёрла соседний знак # в клетке ({x - 1}, {y})."
    return ""


def exact_output(expected, stdout):
    """Разрешаем один завершающий перевод строки, значимые пробелы сохраняем."""
    actual = stdout.replace("\r\n", "\n").removesuffix("\n")
    if actual == expected:
        return ""
    index = next((i for i, (left, right) in enumerate(zip(expected, actual)) if left != right),
                 min(len(expected), len(actual)))

    def at(value):
        if index == len(value):
            return "конец вывода"
        if value[index] == "\n":
            return "перевод строки"
        return repr(value[index])

    return f"Первое различие в позиции {index + 1}. Ожидалось {at(expected)}, получено {at(actual)}."


def _lines(expected, stdout):
    # Печать только перевода строки — одна пустая строка, а не пустой вывод.
    actual = stdout.replace("\r\n", "\n").removesuffix("\n").split("\n") if stdout else []
    for line, wanted in enumerate(expected, 1):
        if line > len(actual):
            return f"Пропущена строка {line} «{wanted}»."
        if actual[line - 1] != wanted:
            return f"Строка {line}. Ожидалось «{wanted}», получено {actual[line - 1][:120]!r}."
    if len(actual) > len(expected):
        return f"Лишняя строка {len(expected) + 1} — {actual[len(expected)][:120]!r}."
    return ""


def python_error(check, report):
    kind = check["kind"]
    stdout = report["stdout"]
    values = report["observed_globals"]
    if "items" in check:
        items = values.get("items")
        wanted = check["items"]
        if not isinstance(items, list) or not report.get("items_is_list"):
            return "Создайте список items в основной программе."
        for index, name in enumerate(wanted):
            if index >= len(items):
                return f"В items отсутствует элемент с индексом {index} — «{name}»."
            if items[index] != name:
                return f"items[{index}]. Ожидалось «{name}», получено {str(items[index])[:120]!r}."
        if len(items) > len(wanted):
            return f"В items лишний элемент с индексом {len(wanted)}."
        return _lines(wanted, stdout)

    case = check["input_case"]
    prompts = report.get("prompts", [])
    count = check["stdin"].count("\n")
    if len(prompts) != count:
        return f"Ожидалось вызовов input() — {count}, выполнено — {len(prompts)}."
    if kind == "dialog":
        if check.get("allow_prompt"):
            stdout = stdout.removeprefix(prompts[0])
        if _lines([case["reply"]], stdout):
            return f"Ожидалась только реплика «{case['reply']}». Получено {stdout[:120]!r}."
        return ""
    if kind == "steps":
        return _lines([f"Шаг {i}" for i in range(case["start"], case["stop"])], stdout)
    price, count = case["price"], case["count"]
    for name, expected in (("price", price), ("count", count), ("total", price * count)):
        actual = values.get(name)
        if type(actual) not in (int, float) or actual != expected:
            return f"В {name} ожидалось число {expected}, получено {str(actual)[:120]!r}. Проверьте вычисление."
    if not stdout:
        return "Сумма вычислена. Выведите её с помощью print(total)."
    return _lines([str(price * count)], stdout)


def guess_error(case, report, screen):
    count = report.get("read_line_count", 0)
    expected = case["input"].count("\n")
    if count != expected:
        problem = "После победы не запрашивайте новый ответ." if count > expected else "Проверьте условие выхода из игры."
        return f"Ожидалось чтений vc.read_line() — {expected}, выполнено — {count}. {problem}"
    found = re.findall(r"(?<!\w)Попыток: (\d+)(?!\w)", screen)
    wanted = str(case["attempts"])
    if found != [wanted]:
        actual = ", ".join(found[:6]) if found else "счётчик не найден"
        return f"Ожидалось «Попыток: {wanted}», на экране — {actual}. Учитывайте только числовые догадки."
    return ""
