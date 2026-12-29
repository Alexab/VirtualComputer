"""Задачи ассемблера. Проверяется поведение при разных данных."""

import hashlib
from functools import lru_cache
import json
import os
import subprocess
import sys
import time

from .assembly import AssemblyError, assemble
from .keyboard import KEY_LEFT, KEY_RIGHT, KEY_SPACE
from .memmap import KEY_STATE, USER_RAM, VIDEO0
from .proc_tree import popen_tree_kwargs
from .processor import Processor

LESSONS = {
    "asm_01_store": ("Цвет одной буквы", "lesson_01_memory"),
    "asm_02_sum": ("Сумма в памяти", "python_02_values"),
    "asm_03_branch": ("Когда остановить счётчик", "python_04_loops"),
    "asm_04_input": ("Две клавиши и два индикатора", "lesson_11_keyboard"),
}
SAMPLE = "; Число попадает в A, затем в память\nLDI RED\nSTORE VIDEO0 + 2\nHALT\n"


def version(unit):
    """Версии условий и прогнозов независимы от версии процессора."""
    return 3 if unit.removesuffix("_transfer") == "asm_03_branch" else 2


_BLUE = "LDI BLUE\nSTORE VIDEO0 + 2\nHALT\n"
_EMPTY_LOOP = "done: HALT\nN: .byte 3\nONE: .byte 1\nRESULT: .byte 0\n"


@lru_cache(maxsize=1)
def introduction():
    """Демонстрация на этой же модели, без изменения программы и истории ученика."""
    cpu = Processor(assemble(_BLUE, isa=1))
    rows = []
    for command in _BLUE.splitlines():
        cpu.step()
        step = cpu.trace[-1]
        rows.append(dict(command=command, a=cpu.a, pc=cpu.pc, colour=cpu.memory[VIDEO0 + 2],
                         bytes=step["bytes"], frame=cpu.frame))
    return rows


def _store(junior, transfer):
    if transfer:
        starter = "; Обе буквы сейчас белые\nHALT\n"
        text = ("Сохраните обе буквы и их цвет. Измените только фон Б на зелёный (GREEN). "
                "Завершите программу. Вычислите адрес самостоятельно.")
        focus = ("Нарисуйте по четыре клетки для каждой буквы. Какая из восьми отвечает за фон второй?" if junior else
                 "Отсчитайте целую клетку от VIDEO0. Проверьте остальные семь байтов по снимку памяти.")
        forecast = ("В заготовке одна HALT. Повлияет ли она сама на байт фона Б?", ["Нет", "Да"], 0,
                    "HALT заканчивает кадр и выполнение программы. Она не записывает цвет в память.")
        detail = "Для каждого знака первые два байта задают код, третий — цвет буквы, четвёртый — её фон."
    else:
        starter = _BLUE
        text = ("Соберите исходный main.asm и трижды нажмите «Шаг». Сначала проследите за синим цветом. "
                "Затем сделайте красной (RED) только букву А, сохранив её фон. Соберите заново.")
        focus = ("Регистр A хранит одно число. Буква А на экране — другой объект. "
                 "Что изменится первым, число в регистре или цвет буквы?" if junior else
                 "Укажите в трассе момент записи в память и границу кадра. "
                 "Расшифруйте адрес по трём последним байтам команды STORE.")
        forecast = ("В заготовке с BLUE какая команда первой изменит байт цвета буквы А?",
                    ["LDI", "STORE", "HALT"], 1,
                    "LDI загружает код синего цвета 12 в регистр A. STORE копирует 12 в память. "
                    "HALT заканчивает кадр. Только тогда окно получает новое изображение.")
        detail = ("VIDEO0 — адрес первой буквы. На её код уходят два байта. Цвет самой буквы занимает следующий байт. "
                  "Посмотрите на значение A до записи и после неё.")
    hints = [
        "Цвет выбирается до записи. Какое слово задаёт число в регистре A?",
        "Выполните LDI RED отдельно. В регистре A должно появиться число 8.",
        SAMPLE + "; STORE меняет третий байт первой клетки. После HALT завершён и кадр.",
    ]
    return text, focus, detail, starter, hints, forecast


def _sum(junior, transfer):
    starter = (("; Допишите команды перед HALT\n" if transfer else
                "LOAD X\n; Добавьте второе число\nSTORE RESULT\n")
               + "HALT\nX: .byte 9\nY: .byte 4\n" + ("Z: .byte 2\n" if transfer else "")
               + "RESULT: .byte 77\n")
    if transfer:
        text = ("Получите в RESULT сумму X, Y и Z. Сохраните все три исходных числа. "
                "В RESULT останется младший байт суммы. Завершите программу командой HALT.")
        focus = ("Попробуйте на бумаге 9, 4 и 2. Где хранится промежуточное число?" if junior else
                 "Сравните суммы 123 + 53 и 123 + 53 + 146. Определите, на каком сложении изменится старший разряд.")
        forecast = ("В регистре A число 255. Какое число останется в A после прибавления 2?",
                    ["1", "255", "257"], 0, "После 255 однобайтовый счёт начинается с 0. Ещё один шаг даёт 1.")
    else:
        text = ("В Python 9 + 4 даёт 13. Получите эту сумму в RESULT вместо старого ответа. "
                "Добавьте недостающую команду и проверьте шаги до HALT. Сохраните X и Y.")
        focus = ("Загляните в таблицу ячеек. Какая команда возьмёт первое число, а какая заменит старый ответ?" if junior else
                 "Проследите, почему LOAD X и STORE RESULT обращаются к разным адресам. "
                 "Сравните с присваиванием result = x + y в Python.")
        forecast = ("После правки проверьте также X = 255 и Y = 1. Какое число поместится в A после сложения?",
                    ["256", "0", "255"], 1,
                    "В Python 255 + 1 даёт 256. Восьмибитный регистр хранит остаток от деления на 256, здесь 0.")
    detail = ("Запись X: .byte 9 выделяет после команд один байт с числом 9. Метка X обозначает его адрес. "
              "A вмещает числа от 0 до 255. Перед проверкой меняются и слагаемые, и прежнее содержимое RESULT.")
    hints = [
        "Старый ответ не входит в новую сумму. Начните с чтения X.",
        "После LOAD X в A находится 9. Перед записью прибавьте содержимое Y командой ADD Y.",
        "LOAD X\nADD Y\nSTORE RESULT\nHALT\nX: .byte 9\nY: .byte 4\nRESULT: .byte 77\n"
        "; Сумма остаётся в A. STORE заменяет прежний ответ, не меняя слагаемые.",
    ]
    return text, focus, detail, starter, hints, forecast


def _branch(junior, transfer):
    if transfer:
        starter = ""
        text = ("Напишите цикл в пустом main.asm. После команд объявите N, ONE, RESULT с помощью .byte. "
                "Их начальные значения 3, 1, 0. В каждом повторе уменьшайте N на 1, увеличивайте RESULT на 2. "
                "При N = 0 сразу завершите программу. ONE не меняйте.")
        focus = ("Разделите лист на строки N и RESULT. Как изменится вторая строка за один шаг? "
                 "Проверьте, где остановится счётчик, если первое число уже 0." if junior else
                 "Выберите собственные имена меток. В трассе найдите повторное выполнение одной команды "
                 "и две записи в разные ячейки за один оборот.")
        forecast = ("Начальные N = 3, RESULT = 0. После двух повторений по новому правилу чему равен RESULT?",
                    ["2", "4", "6"], 1, "Дважды прибавлено по 2. В этот момент ещё остался один повтор.")
    else:
        starter = "loop: LOAD N\nJZ done\n; Обновите N и RESULT\n" + _EMPTY_LOOP
        text = ("Пройдите на бумаге случаи N = 0 и N = 3. Допишите цикл. Пока N не ноль, уменьшайте N на 1 "
                "и увеличивайте RESULT на 1. В конце выполните HALT. Изначально RESULT = 0, ONE всегда равен 1.")
        focus = ("Запишите пары N и RESULT до и после каждого оборота. "
                 "Куда нужно вернуться после изменения обоих чисел?" if junior else
                 "Сравните с while n > 0. Какая команда последней меняет A перед JZ? Что случится при вычитании 1 из 0?")
        forecast = ("При N = 0 выполнены LOAD N и JZ done. Сколько раз нужно уменьшить N?",
                    ["0", "1", "255"], 0,
                    "LOAD прочитала ноль, JZ сразу перешла к done. Если всё же вычесть 1 из 0, в байте получится 255.")
    detail = ("Метка перед двоеточием даёт имя адресу. Регистр PC содержит адрес следующей команды. "
              "JZ выбирает указанный адрес, если в A ноль. JMP переходит всегда. "
              "В проверке сравниваются и изменения чисел, и повторное исполнение команд.")
    hints = [
        "Проверьте ноль перед вычитанием. Какая метка стоит у команды, читающей N?",
        "После LOAD N выполните SUB ONE и STORE N. При N = 3 в ячейке останется 2. "
        "Обновите второе число и вернитесь к условию.",
        "loop: LOAD N\nJZ done\nSUB ONE\nSTORE N\nLOAD RESULT\nADD ONE\nSTORE RESULT\nJMP loop\n"
        + _EMPTY_LOOP + "; JZ смотрит на значение N в A. Возврат к LOAD даёт проверить уже изменённый счётчик.",
    ]
    return text, focus, detail, starter, hints, forecast


def _input(junior, transfer):
    if transfer:
        starter = "; Два независимых индикатора\n"
        text = ("Пусть стрелка вправо включает фон буквы А, влево — фон Б. Проверьте обе стрелки вместе, "
                "затем отпустите одну. KEY_RIGHT и KEY_LEFT читайте в каждом кадре.")
        focus = ("Предскажите два фона сразу. Что останется включённым при отпускании правой стрелки?" if junior else
                 "Сравните две последовательности удержания. Зависит ли ответ от порядка чтения независимых клавиш?")
        forecast = ("Обе стрелки удерживались. Правую отпустили. Какими должны стать фоны А и Б?",
                    ["1 и 1", "1 и 0", "0 и 1", "0 и 0"], 2,
                    "После отпускания меняется только состояние соответствующей стрелки. Вторая остаётся нажатой.")
    else:
        starter = "loop: LOAD KEY_STATE + KEY_SPACE\n; Передайте значение в память экрана\nWAIT\nJMP loop\n"
        text = ("Управляйте фоном буквы А с помощью пробела. Читайте его в каждом кадре. "
                "После сборки нажимайте «До кадра». Сравните четыре кадра подряд.")
        focus = ("Нет нажатия → пробел → всё ещё пробел → отпустили. В какой момент изменится фон?" if junior else
                 "Отличите состояние клавиши от события нажатия. При удержании содержимое байта "
                 "одинаково в нескольких кадрах. Сверьте адрес чтения с кодом клавиши.")
        forecast = ("Клавишу пробела не отпустили между двумя кадрами. Что прочитает программа во втором кадре?",
                    ["0", "1"], 1, "KEY_STATE хранит текущее состояние. Удержание не создаёт переключения между 0 и 1.")
    text += " Фон включён при 1, выключен при 0. Остальные байты обеих букв оставьте прежними."
    detail = ("Для каждой клавиши есть отдельный байт по адресу KEY_STATE + код клавиши. "
              "Байт фона идёт четвёртым в клетке. WAIT завершает кадр, после него продолжите опрос. "
              "На стенде значения восьми контактов собраны в одном байте GPIO_IN. "
              "У одного нажатого контакта P0 значение 1, у P2 — 4. Почему различаются числа?")
    hints = [
        "Прочитайте состояние клавиши в A. Найдите последний байт первой клетки.",
        "Сравните A до и после LOAD KEY_STATE + KEY_SPACE. Перед WAIT передайте новое значение в память.",
        "loop: LOAD KEY_STATE + KEY_SPACE\nSTORE VIDEO0 + 3\nWAIT\nJMP loop\n"
        "; STORE меняет только фон первой буквы. В следующем кадре читаем клавишу заново.",
    ]
    return text, focus, detail, starter, hints, forecast


_BUILDERS = {"asm_01_store": _store, "asm_02_sum": _sum, "asm_03_branch": _branch, "asm_04_input": _input}


def lesson(unit, track, stage):
    junior = track == "junior"
    transfer = stage == "transfer"
    if unit == "free":
        title = "Своя программа"
        text = ("Создайте двухцветный знак. Покажите его до и после нажатия выбранной клавиши. "
                "Оставьте по записи из трассы для обоих случаев." if junior else
                "Объявите байт данных, добавьте условие и выберите две разные реакции. "
                "Сравните два входа. Приведите строку трассы, которая объясняет расхождение.")
        focus = "Запишите вход, ожидаемое и фактическое состояние, изменённый адрес. Это самооценка, без автопроверки."
        detail = ("Начните с чистого файла или откройте пример в отдельной попытке. "
                  "Для одиночного запуска используйте HALT, для многократного опроса — WAIT и переход.")
        starter, hints, forecast = "", [], ("", [], None, "")
    elif unit in _BUILDERS:
        title = LESSONS[unit][0]
        text, focus, detail, starter, hints, forecast = _BUILDERS[unit](junior, transfer)
    else:
        raise AssemblyError("Такого задания нет в курсе.")
    question, options, answer, debrief = forecast
    return {"title": title, "instruction": text, "focus": focus, "starter": starter, "explanation": detail,
            "version": version(unit), "question": question, "options": options, "answer": answer,
            "debrief": debrief, "hints": [] if transfer else hints}


def _row(label, before, actual, expected):
    ok = expected == actual
    return {"label": label, "before": str(before), "after": str(actual), "ok": ok,
                "note": "" if ok else f"Ожидалось {expected}, получено {actual}."}


def _data(program, *keys):
    addresses = []
    for key in keys:
        addr = program.labels.get(key, 0)
        if not program.end <= addr < USER_RAM + len(program.image) or addr in addresses:
            raise AssemblyError(f"Объявите отдельный байт {key}: .byte 0 после команд.")
        addresses.append(addr)
    return addresses


def _finish(cpu, allowed, budget=4096, *, trace=None):
    for _ in range(budget):
        cpu.step()
        if cpu.error:
            raise AssemblyError(**cpu.error)
        last = cpu.trace[-1]
        if trace is not None:
            trace.append(last)
        if last["write"] is not None and last["address"] not in allowed:
            return f"Строка {last['line']}. Изменён посторонний адрес 0x{last['address']:06X}."
        if cpu.status == "halted":
            return ""
    return f"Не встретилась HALT за {budget} команд. Проверьте условие перехода."


def _counter_path(trace, n, target, initial, factor):
    """Проверяем изменённые значения, независимо от меток и порядка двух записей."""
    remaining, total = initial, 0
    visits = set()
    repeated = False
    for step in trace:
        value = step["write"]
        address = step["address"]
        if address not in (n, target) or value is None:
            continue
        where = f"Шаг {step['step']}, строка {step['line']}."
        if address == n and value != remaining:
            if value != remaining - 1:
                return f"{where} N изменилось с {remaining} на {value}. Уменьшайте N на один, пока оно не ноль."
            remaining = value
        elif address == target and value != total:
            # При удвоении допустимы две отдельные прибавки.
            if not total < value <= min(initial, total // factor + 1) * factor:
                return (f"{where} При N = {remaining} RESULT изменился с {total} на {value}. "
                        f"Увеличивайте ответ на {factor} за оборот.")
            total = value
        else:
            continue
        if abs(total - (initial - remaining) * factor) > factor:
            return f"{where} N = {remaining}, RESULT = {total}. Обновите оба числа в одном обороте."
        if step["pc"] in visits:
            repeated = True
        visits.add(step["pc"])
    if remaining:
        return f"Программа остановилась при N = {remaining}. Пока N не ноль, продолжайте уменьшать счётчик."
    if initial > 1 and not repeated:
        return "При ненулевом N команды изменения счётчика и результата должны повторяться."
    return ""


_KEY_NAMES = {KEY_LEFT: "Влево", KEY_RIGHT: "Вправо", KEY_SPACE: "Пробел", 65: "A"}


def _lamps(program, transfer, rows):
    streams = ([(), (KEY_LEFT,), (KEY_LEFT, KEY_RIGHT), (KEY_RIGHT,), ()],
               [(KEY_RIGHT,), (KEY_RIGHT,), (65,), (KEY_LEFT,), (), (KEY_RIGHT,), ()]) if transfer else (
               [(), (KEY_SPACE,), (KEY_SPACE,), (), (65,)], [(KEY_SPACE,), (), (KEY_LEFT,), (KEY_SPACE,), ()])
    required = (KEY_LEFT, KEY_RIGHT) if transfer else (KEY_SPACE,)
    for index, events in enumerate(streams, 1):
        cpu = Processor(program)
        expected = bytearray(cpu.memory[VIDEO0:VIDEO0 + 8])
        for frame, keys in enumerate(events, start=1):
            cpu.set_keys(keys)
            cpu.advance()
            if cpu.error:
                raise AssemblyError(**cpu.error)
            expected[3] = int((KEY_RIGHT if transfer else KEY_SPACE) in keys)
            expected[7] = int(transfer and KEY_LEFT in keys)
            current = cpu.memory[VIDEO0:VIDEO0 + 8]
            names = ", ".join(f"{_KEY_NAMES[k]} ({k})" for k in keys) or "Нет нажатий"
            row = _row(f"Опыт {index}, кадр {frame} · фон А, Б", names, [current[3], current[7]],
                       [expected[3], expected[7]])
            rows.append(row)
            # В trace попадает весь кадр (максимум 256 команд), иногда ещё и конец предыдущего.
            reads = {step["address"] for step in cpu.trace if step["frame"] == frame - 1
                     and step["read"] is not None and step["write"] is None}
            if cpu.status == "halted":
                row.update(ok=False, note="Программа остановилась. Для индикатора нужен цикл.")
            elif missing := [key for key in required if KEY_STATE + key not in reads]:
                row.update(ok=False, note=f"Не прочитано состояние клавиши «{_KEY_NAMES[missing[0]]}» в этом кадре.")
            elif current != expected:
                at = next(i for i, value in enumerate(expected) if current[i] != value)
                if at not in (3, 7):
                    row.update(ok=False, note="Изменился знак или его цвет. Проверьте адрес записи для фона.")
            if not row["ok"]:
                return f"{row['label']}. {row['note']}"
    return ""


def _check_colours(cpu, transfer):
    offset, colour = (7, 11) if transfer else (2, 8)
    start = list(cpu.memory[VIDEO0:VIDEO0 + 8])
    expected = start.copy()
    expected[offset] = colour
    reason = _finish(cpu, {VIDEO0 + offset})
    actual = list(cpu.memory[VIDEO0:VIDEO0 + 8])
    if not transfer:
        return reason, [_row(f"VIDEO0 + {pos}", start[pos], actual[pos], value)
                        for pos, value in enumerate(expected)]
    # Не указываем, какой именно байт и какое число надо подставить в контрольной программе.
    row = _row("Байты А и Б", start, actual, expected)
    if reason or not row["ok"]:
        row.update(ok=False, note=reason or "Сверьте фон правой буквы и убедитесь, что прочие семь байтов не изменены.")
    return reason, [row]


def grade(task, source):
    transfer = task.endswith("_transfer")
    unit = task.removesuffix("_transfer")
    rows = []
    try:
        program = assemble(source, isa=1)
        if unit == "asm_01_store":
            reason, rows = _check_colours(Processor(program), transfer)
        elif unit == "asm_02_sum":
            keys = ["X", "Y", "Z"] if transfer else ["X", "Y"]
            *inputs, target = _data(program, *keys, "RESULT")
            for numbers, old in [((9, 4, 2), 77), ((9, 4, 2), 0), ((255, 1, 0), 19),
                                 ((0, 0, 0), 255), ((123, 53, 146), 77)]:
                numbers = numbers[:len(keys)]
                cpu = Processor(program)
                for addr, value in zip(inputs, numbers):
                    cpu.memory[addr] = value
                cpu.memory[target] = old
                reason = _finish(cpu, {target})
                total = sum(numbers)
                row = _row(f"RESULT (было {old})", " + ".join(map(str, numbers)), cpu.memory[target], total % 256)
                if reason:
                    row.update(ok=False, note=reason)
                elif total > 255 and row["ok"]:
                    row["note"] = (f"Сумма {total} больше 255. В одном байте остаётся "
                                   f"{total} − 256 = {total % 256}.")
                elif total > 255:
                    row["note"] += f" Сумма {total} не помещается в байт. Найдите остаток от деления на 256."
                rows.append(row)
                if reason:
                    break
        elif unit == "asm_03_branch":
            n, one, target = _data(program, "N", "ONE", "RESULT")
            factor = 2 if transfer else 1
            for value in (0, 1, 3, 7, 13):
                cpu = Processor(program)
                cpu.memory[n], cpu.memory[one], cpu.memory[target] = value, 1, 0
                trace = []
                stopped = _finish(cpu, {n, target}, trace=trace)
                reason = _counter_path(trace, n, target, value, factor) or stopped
                row = _row("N, RESULT", value, [cpu.memory[n], cpu.memory[target]], [0, value * factor])
                if reason:
                    row.update(ok=False, note=reason)
                elif row["ok"] and value <= 3:
                    sequence = [value] + [step["write"] for step in trace
                                          if step["address"] == n and step["write"] is not None]
                    row["note"] = "N: " + " → ".join(map(str, sequence))
                rows.append(row)
                if reason:
                    break
        elif unit == "asm_04_input":
            reason = _lamps(program, transfer, rows)
        else:
            raise AssemblyError("Задание на ассемблере не найдено.")
        passed = not reason and all(row["ok"] for row in rows)
        return {"code": 0 if passed else 1, "passed": passed, "rows": rows,
                "message": reason or ("Все условия выполнены." if passed else "Сравните результаты в таблице.")}
    except AssemblyError as exc:
        return {"code": 2, "passed": False, "message": str(exc), "error": exc.detail, "rows": rows}


def check_source(task, source, timeout=15):
    """Отдельный процесс для проверки, без окна и доступа к текущему состоянию отладки."""
    if not isinstance(timeout, (int, float)) or not 0.1 <= timeout <= 120:
        raise AssemblyError("Задайте предел времени от 0,1 до 120 секунд.")
    start = time.monotonic()
    try:
        process = subprocess.run([sys.executable, "-m", "vcomputer.asm_course", task],
                                 env=dict(os.environ, PYGAME_HIDE_SUPPORT_PROMPT="1"), input=source.encode("utf-8"),
                                 capture_output=True, check=False, timeout=timeout, **popen_tree_kwargs())
        if process.returncode:
            raise ValueError(process.stderr.decode("utf-8", "replace")[-600:])
        result = json.loads(process.stdout)
    except subprocess.TimeoutExpired:
        result = {"code": 3, "passed": False, "message": "Истекло время проверки.", "rows": []}
    except (OSError, ValueError) as exc:
        result = {"code": 2, "passed": False, "message": f"Ошибка запуска проверки. {exc}", "rows": []}
    result.update(task_id=task, language="asm", isa_version=1, version=version(task),
                  checked_sha256=hashlib.sha256(source.encode("utf-8")).hexdigest(),
                  elapsed=round(time.monotonic() - start, 3))
    return result


if __name__ == "__main__":
    print(json.dumps(grade(sys.argv[1], sys.stdin.buffer.read().decode("utf-8"))))
