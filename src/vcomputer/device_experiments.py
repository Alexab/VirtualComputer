"""Короткие опыты с устройствами. Наблюдаем данные экрана и вход каждого запуска."""

from .keyboard import KEY_SPACE
from .learning.catalog import LearningError
from .memmap import (
    KEY_STATE, MEM_SIZE, MODE_GFX, MODE_TEXT, PALETTE, TXT_COLS, TXT_ROWS,
    TXT_FONT_H, VIDEO0, VID_HEIGHT, VID_MODE, VID_SHOW, VID_WIDTH,
)
from .memory import rd16
from .palette import BASE16, BLACK, DARK_BLUE, GREEN, RED, WHITE, YELLOW, default_palette_bytes


UNITS = ("lesson_02_symbols", "lesson_03_console", "lesson_04_pixel", "lesson_05_palette",
         "lesson_11_keyboard")
_IMPORT = "import vcomputer as vc\n\n"


def spec(unit, track, stage, variant=0):
    if (unit not in UNITS or track not in ("junior", "adult")
            or stage not in ("predict", "practice", "transfer")
            or type(variant) is not int or variant < 0):
        raise LearningError("Проверьте урок, маршрут, шаг и номер варианта опыта.")
    build = dict(zip(UNITS, (_frame, _dialog, _pixel, _palette, _keyboard)))[unit]
    data = build(stage, variant if stage == "transfer" else 0)
    intro = data.pop("intro")[int(track == "adult")]
    data["unit_id"] = unit
    data["instruction"] = intro + " " + data["instruction"]
    if stage != "practice":
        data["hints"] = []
    return data


def _row(label, before, after, ok, note):
    return dict(label=label, before=str(before), after=str(after), ok=bool(ok), note="" if ok else note)


def observe(case, report):
    memory = report["memory"]
    label = case["label"]
    if len(memory) != MEM_SIZE:
        return [_row(label, "Память компьютера", "Нет снимка", False, "Повторите запуск.")]
    topic = case["topic"]
    graphics = topic in ("pixel", "palette")
    width = case.get("width", 320)
    if (memory[VID_MODE] != (MODE_GFX if graphics else MODE_TEXT) or memory[VID_SHOW] != 0
            or rd16(memory, VID_WIDTH) != width or rd16(memory, VID_HEIGHT) != 240
            or (not graphics and (rd16(memory, TXT_COLS) != width // 8 or memory[TXT_FONT_H] not in (8, 16)
                                  or rd16(memory, TXT_ROWS) != 240 // memory[TXT_FONT_H]))):
        mode = "графический" if graphics else "текстовый"
        return [_row(label, f"{mode}, {width}×240, страница 0", "Другой экран", False,
                     "Верните исходный режим, размер и видимую страницу.")]
    if topic == "frame":
        return _observe_frame(case, report)
    if topic == "dialog":
        return _observe_dialog(case, report)
    if topic == "keyboard":
        return _observe_keyboard(case, report)
    return _observe_pixels(case, memory)


def _frame(stage, variant):
    transfer = stage == "transfer"
    first = (2, 1, 6, 3) if not transfer else (3 + variant % 6, 2, 7 + variant % 5, 4)
    head = _IMPORT + '''vc.clear()
vc.text_cursor(False)
vc.put_char(0, 0, "*", vc.YELLOW)

def frame(x, y, w, h):
    right = x + w - 1
    bottom = y + h - 1
    vc.put_char(x, y, "┌")
    vc.put_char(right, y, "┐")
    vc.put_char(x, bottom, "└")
    vc.put_char(right, bottom, "┘")
'''
    sides = '''    for col in range(x + 1, right):
        vc.put_char(col, y, "─")
        vc.put_char(col, bottom, "─")
    for row in range(y + 1, bottom):
        vc.put_char(x, row, "│")
        vc.put_char(right, row, "│")
'''
    end = f"\nframe{first}\n"
    solution = head + sides + end
    code = solution
    instruction = "Найдите левый верхний угол (2, 1). Отсчитайте шесть клеток вправо и три вниз, включая первую."
    cases = [dict(topic="frame", label="Рамка 6×3", rectangles=[first])]
    if stage != "predict":
        cases = []
        for index, second in enumerate(((1, 9, 2, 2), (13 + variant % 5, 8, 9, 5)), 1):
            cases.append(dict(topic="frame", name="frame", calls=[{"args": list(second)}],
                              label=f"Запуск {index} · ещё одна рамка {second[2]}×{second[3]}",
                              rectangles=[first, second]))
        if transfer:
            code = head + "    # Соедините углы двумя циклами.\n" + end
            instruction = ("Внутри frame дорисуйте между углами стороны знаками ─ и │. "
                           "У рамки 2×2 есть только углы.")
        else:
            code = solution.replace("x + w - 1", "x + w").replace("y + h - 1", "y + h")
            instruction = "Рамка шире и выше на одну клетку. Исправьте две строки с right и bottom в функции frame."
        instruction += (" Проверка вызовет функцию ещё раз с другим размером. Сохраните обе белые рамки, "
                        "жёлтую звёздочку, пустые клетки и чёрный фон.")
    return dict(
        title="Где закончится рамка?",
        intro=("Ширина w и высота h включают углы. Считаем от нуля.",
               "В frame(x, y, w, h) первые два числа задают столбец и строку, следующие два — размеры в клетках."),
        instruction=instruction, code=code, solution=solution, cases=cases,
        question="Где окажется знак ┘ у рамки 6×3 с началом (2, 1)?",
        options=["(8, 4)", "(7, 3)", "(7, 4)"], answer=1,
        explanation="Столбцы идут от 2 до 7, строки от 1 до 3. Знак ┘ оказался в (7, 3). "
                    "Каждая сторона уже включает первый угол.",
        challenge="Как нарисовать рамку 2×2 без особой ветки? Проверьте, сколько шагов сделает каждый range.",
        hints=["Первая клетка уже входит в ширину и высоту.",
               "У рамки шириной 2 правый край находится в x + 1.",
               "Запишите right = x + w - 1 и bottom = y + h - 1. До края на один шаг меньше, чем клеток."])


def _observe_frame(case, report):
    label = case["label"]
    if "name" in case:
        calls = report["function_results"].get("frame", [])
        if not calls or "error" in calls[0]:
            error = calls[0]["error"] if calls else "Нет функции frame"
            return [_row(label, "Повторный вызов frame", error, False, "Проверьте имя функции и четыре параметра.")]
    memory = report["memory"]
    expected = {}
    corners = set()
    for x, y, w, h in case["rectangles"]:
        for dy in range(h):
            line = "┌" + "─" * (w - 2) + "┐" if dy == 0 else (
                "└" + "─" * (w - 2) + "┘" if dy == h - 1 else "│" + " " * (w - 2) + "│")
            for dx, char in enumerate(line):
                if char != " ":
                    expected[x + dx, y + dy] = char
                    if char in "┌┐└┘":
                        corners.add((x + dx, y + dy))
    errors = {}
    for row in range(rd16(memory, TXT_ROWS)):
        for col in range(40):
            pos = col, row
            addr = VIDEO0 + (row * 40 + col) * 4
            char = expected.get(pos, "*" if pos == (0, 0) else " ")
            actual = chr(rd16(memory, addr))
            if actual != char or memory[addr + 2] != (YELLOW if pos == (0, 0) else WHITE):
                group = "Углы" if pos in corners else "Стороны" if pos in expected else "Соседние клетки"
                errors.setdefault(group, f"{pos} · {actual!r}, цвет {memory[addr + 2]}")
            if memory[addr + 3] != BLACK:
                errors.setdefault("Фон", f"{pos} · цвет {memory[addr + 3]}")
    bottom_right = ", ".join(f"┘ в ({x + w - 1}, {y + h - 1})" for x, y, w, h in case["rectangles"])
    rows = []
    for group, before, after, note in [
        ("Углы", "Начало и размер " + ", ".join(map(str, case["rectangles"])),
         bottom_right, "Сверьте координаты углов и белый цвет знаков."),
        ("Стороны", "Между углами", "─ и │ соединяют углы", "Проверьте границы циклов и цвет линий."),
        ("Соседние клетки", "Звёздочка и пробелы", "Без изменений", "Не стирайте соседей и первую рамку."),
        ("Фон", "Чёрный", "Чёрный", "Меняйте знак и его цвет, сохраняя фон.")]:
        rows.append(_row(f"{label} · {group}", before, errors.get(group, after), group not in errors, note))
    return rows


def _dialog(stage, variant):
    transfer = stage == "transfer"
    password = str(2 + variant % 5) if transfer else "7"
    stop = ("стоп", "выход", "назад")[variant % 3]
    question = "Какую реплику покажет программа после ввода 3?"
    if stage == "predict":
        code = solution = _IMPORT + '''text = vc.read_line("Код? ")
if text == "7":
    vc.write("Открыто")
else:
    vc.write("Ещё раз")
'''
        instruction = "Помощник введёт 3 и нажмёт Enter. Проследите, какая ветка сработает."
        inputs = [("3",)]
    else:
        start = _IMPORT + f'''while True:
    text = vc.read_line("Код? ")
    if text == "{password}":
        vc.write("Открыто")
        break
'''
        retry = '    vc.write("Ещё раз\\n")\n'
        if transfer:
            code = start + "    # Добавьте выход по команде.\n" + retry
            solution = start + f'''    if text == "{stop}":
        vc.write("Выход")
        break
''' + retry
            instruction = (f"Добавьте выход по слову «{stop}». Покажите «Выход» и завершите цикл. "
                           f"Код {password} по-прежнему открывает дверь. После пустой строки или ошибки "
                           "нужны «Ещё раз» и новый вопрос. Не спрашивайте после выхода или успеха.")
            inputs = [("0", stop), ("", "1", password), (password,)]
        else:
            solution = start + retry
            code = solution + "    break  # Нужен ли выход после ошибки?\n"
            instruction = ("Исправьте цикл. После ошибки нужны «Ещё раз» и новый вопрос «Код? ». "
                           "После кода 7 достаточно одной реплики «Открыто».")
            inputs = [("1", "7"), ("7",)]
    cases = []
    for i, answers in enumerate(inputs, 1):
        lines = []
        for value in answers:
            lines += [f"Код? {value}".rstrip(),
                      "Открыто" if value == password else "Выход" if value == stop else "Ещё раз"]
        # При лишнем запросе очередь пуста. Сохраняем незавершённый разговор для разбора.
        cases.append(dict(topic="dialog", label=f"Диалог {i}", lines=lines,
                          input="".join(value + "\n" for value in answers), max_frames=20,
                          accept_frame_limit=True))
    return dict(
        title="Дверь с кодом",
        intro=("Виртуальная клавиатура вводит ответы за вас. vc.read_line возвращает строку.",
               "vc.read_line читает символы до Enter и повторяет их на экране. Ввод для проверки уже в очереди."),
        instruction=instruction, code=code, solution=solution, cases=cases,
        question=question, options=["Открыто", "Ещё раз", "Выход"], answer=1,
        explanation="Сравниваются строки. Один вызов vc.read_line забирает одну строку вместе с Enter. "
                    "Нажатие Enter без текста даёт пустую строку.",
        challenge="Как отличить пустую строку от отсутствия ввода? Что произойдёт при лишнем вызове vc.read_line?",
        hints=["Ищите команду, которая останавливает цикл.", "После «Ещё раз» управление должно вернуться к while.",
               "Удалите последний break под строкой «Ещё раз». Оставьте break только внутри if после «Открыто»."])


def _observe_dialog(case, report):
    label, memory = case["label"], report["memory"]
    lines = []
    for y in range(rd16(memory, TXT_ROWS)):
        base = VIDEO0 + y * 40 * 4
        line = "".join(chr(rd16(memory, addr)) if memory[addr + 2] != memory[addr + 3] else " "
                       for addr in range(base, base + 40 * 4, 4))
        lines.append(line.replace("\0", " ").rstrip())
    while lines and not lines[-1]:
        lines.pop()
    count = report["read_line_count"]
    expected = case["lines"]
    questions = [line or "пустая строка" for line in case["input"].splitlines()]
    mismatch = next((i for i, pair in enumerate(zip(expected, lines), 1) if pair[0] != pair[1]),
                    min(len(lines), len(expected)) + 1)
    rows = [
        _row(f"{label} · Экран", " → ".join(questions), "\n".join(lines) or "Пусто", lines == expected,
             f"Проверьте реплику или вопрос в строке {mismatch}. Каждая фраза занимает одну строку."),
        _row(f"{label} · Вызовы vc.read_line", f"Ответов: {len(questions)}", count, count == len(questions),
             "Запрашивайте следующий ответ только после неудачной попытки."),
    ]
    if report["max_frames_reached"]:
        rows.append(_row(label, "Весь ввод уже передан", "Программа не завершилась", False,
                         "Убедитесь, что после последнего ответа цикл завершён."))
    return rows


def _pixel(stage, variant):
    transfer = stage == "transfer"
    width = 256 if transfer and variant % 2 == 0 else 320
    head = _IMPORT + f"vc.set_mode(vc.MODE_GFX, {width}, 240)\nvc.clear()\nw = vc.width()\n"
    if transfer:
        y = 8 + variant % 25
        code = head + f'''y = {y}
vc.poke(vc.VIDEO0 + (y + 1) * w, vc.YELLOW)
# Добавьте точку в конце строки y.
'''
        solution = code + "vc.poke(vc.VIDEO0 + y * w + w - 1, vc.GREEN)\n"
        instruction = (f"Поставьте зелёную точку (vc.GREEN) в последнем столбце строки {y}. "
                       f"Ширина экрана {width}. Сохраните жёлтую точку в начале следующей строки и чёрный фон.")
        points = [(width - 1, y, BLACK, GREEN), (0, y + 1, YELLOW, YELLOW)]
    else:
        solution = head + '''p = vc.VIDEO0 + 5 * w + 9
vc.poke(p, vc.RED)
vc.poke(p, vc.BLACK)
vc.poke(p + w, vc.RED)
'''
        code = solution
        instruction = "Точка в (9, 5) гаснет. Посмотрите на последнюю строку и предскажите новое место."
        if stage == "practice":
            code = solution.replace("p + w", "p + 1")
            instruction = ("Исправьте только смещение в последней строке. Передвиньте красную точку "
                           "из (9, 5) на одну строку вниз. Больше точек на чёрном фоне быть не должно.")
        points = [(9, 5, RED, BLACK), (9, 6, BLACK, RED)]
    return dict(
        title="Следующая строка",
        intro=("В графике каждая точка занимает один байт. За последней точкой строки идёт начало следующей.",
               "В MODE_GFX строки записаны подряд в VIDEO0. Шаг строки в байтах равен ширине экрана в пикселях."),
        code=code, solution=solution, instruction=instruction,
        cases=[dict(label="Точки", topic="pixel", width=width, points=points)],
        question="Где вспыхнет красная точка после прибавления w?",
        options=["(10, 5)", "(9, 6)", "(9, 5)"], answer=1,
        explanation="Сдвиг на один байт перемещает точку к следующему пикселю. "
                    "Сдвиг на ширину строки оставляет прежний столбец и увеличивает номер строки на один.",
        challenge="Какие значения x допустимы при ширине w? Почему x = w может затронуть другую строку?",
        hints=["Сколько точек помещается в строке?", "Переменная w уже хранит длину строки.",
               "Последняя строка — vc.poke(p + w, vc.RED). Прибавьте целую строку, чтобы сохранить столбец."])


def _palette(stage, variant):
    transfer = stage == "transfer"
    index = (5, 9, 11, 14)[variant % 4] if transfer else 12
    rgb = (210, 60 + variant % 100, 25) if transfer else (20, 180, 240)
    points = [(4, 3, index, index), (5, 3, RED, RED), (6, 3, index, index)]
    drawing = _IMPORT + f'''vc.set_mode(vc.MODE_GFX, 320, 240)
vc.clear()
vc.gfx.pixel(4, 3, {index})
vc.gfx.pixel(5, 3, {RED})
vc.gfx.pixel(6, 3, {index})
'''
    solution = drawing + f"vc.set_color({index}, {rgb[0]}, {rgb[1]}, {rgb[2]})\n"
    code = solution
    instruction = "Рассмотрите номера трёх точек перед изменением палитры."
    if stage != "predict":
        code = drawing + ("# Измените одну запись палитры.\n" if transfer else "vc.set_color(8, 20, 180, 240)\n")
        target = "общей краски двух крайних точек" if transfer else f"индекса {index}"
        instruction = (f"Установите RGB {rgb} для {target}. Сохраните номера точек, "
                       "чёрный фон и остальные записи палитры.")
    return dict(
        title="Три точки и палитра",
        intro=("У каждой точки есть номер краски. Сама краска записана в палитре.",
               "На странице хранится индекс. Запись RGB для индекса i начинается по адресу vc.PALETTE + 3 * i."),
        instruction=instruction, code=code, solution=solution,
        cases=[dict(topic="palette", label="Палитра", points=points, index=index, rgb=rgb)],
        question="Какие точки изменят цвет после последней команды?",
        options=["Только левая", "Только средняя", "Левая и правая", "Все три"], answer=2,
        explanation="У крайних точек одинаковый индекс. Изменение его тройки RGB влияет на обе точки, "
                    "хотя байты самой картинки остались прежними.",
        challenge="Таблица сравнивает условие и итог. Передвиньте set_color перед рисованием. "
                  "Какой результат проверки изменится? Почему? Сравните с двумя показами в уроке.",
        hints=["У каких двух точек совпадает последний аргумент vc.gfx.pixel?",
               "Первый аргумент vc.set_color задаёт номер краски. Остальные три — красный, зелёный и синий.",
               "Замените последнюю строку на vc.set_color(12, 20, 180, 240). Индекс 12 общий для крайних точек."])


def _observe_pixels(case, memory):
    width = case.get("width", 320)
    screen = bytearray(memory[VIDEO0:VIDEO0 + width * 240])
    rows = []
    for x, y, initial, target in case["points"]:
        pos = y * width + x
        actual = screen[pos]
        before = f"По условию индекс {initial}" if case["topic"] == "palette" else f"Индекс {initial}"
        rows.append(_row(f"Точка ({x}, {y})", before, f"Индекс {actual}", actual == target,
                         "Проверьте координаты и номер цвета точки."))
        screen[pos] = BLACK
    extra = next((i for i, index in enumerate(screen) if index != BLACK), None)
    rows.append(_row("Остальной экран", "Чёрный", "Чёрный" if extra is None else
                     f"Лишняя точка ({extra % width}, {extra // width})", extra is None,
                     "Не меняйте другие точки. Проверьте переход на следующую строку."))
    palette = bytearray(memory[PALETTE:PALETTE + 768])
    original = default_palette_bytes()
    if case["topic"] == "palette":
        index = case["index"]
        start = 3 * index
        actual = tuple(palette[start:start + 3])
        rows.append(_row(f"Палитра · RGB {index}", BASE16[index], actual, actual == case["rgb"],
                         "Сверьте индекс и порядок трёх составляющих RGB."))
        palette[start:start + 3] = original[start:start + 3]
    changed = next((i // 3 for i, pair in enumerate(zip(palette, original)) if pair[0] != pair[1]), None)
    rows.append(_row("Другие цвета", "Исходная палитра", "Без изменений" if changed is None else
                     f"Изменён индекс {changed}", changed is None, "Верните остальные цвета палитры."))
    return rows


def _keyboard(stage, variant):
    transfer = stage == "transfer"
    letter = "ADWS"[variant % 4]
    key, name = (ord(letter), letter) if transfer else (KEY_SPACE, "SPACE")
    other = KEY_SPACE if transfer else ord("A")
    offset = 7 if transfer else 3
    color = GREEN if transfer else DARK_BLUE
    paint = "vc.GREEN" if transfer else "vc.DARK_BLUE"
    head = _IMPORT + '''vc.text_cursor(False)
vc.write_at(0, 0, "АБ", vc.WHITE, vc.BLACK)
for frame in range(5):
'''
    solution = head + f'''    if vc.key_down(vc.KEY_{name}):
        vc.poke(vc.VIDEO0 + {offset}, {paint})
    else:
        vc.poke(vc.VIDEO0 + {offset}, vc.BLACK)
    vc.vsync()
'''
    inputs = [[[], [key], [key], [], [other]]]
    code = solution
    instruction = "На кадрах 1 и 2 удерживается пробел. На кадре 3 его отпускают, на кадре 4 нажимают A."
    if stage != "predict":
        inputs.append([[key], [], [other], [key, other], []])
        if transfer:
            code = head + "    # Выберите фон Б по состоянию клавиши.\n    vc.vsync()\n"
            instruction = (f"Пока нажата физическая клавиша {letter} (vc.KEY_{letter}), "
                           "делайте фон Б зелёным (vc.GREEN). Иначе возвращайте чёрный фон.")
        else:
            code = head + '''    if vc.key_down(vc.KEY_SPACE):
        vc.poke(vc.VIDEO0 + 3, vc.DARK_BLUE)
    # Верните чёрный фон при отпускании.
    vc.vsync()
'''
            instruction = ("Добавьте ветку, которая возвращает чёрный фон А, когда пробел отпущен. "
                           "Пока пробел удерживается, нужен тёмно-синий фон (vc.DARK_BLUE).")
        instruction += " Другие клавиши не должны влиять на результат. Сохраните обе буквы и соседнюю клетку."
    addresses = [VIDEO0 + n for n in range(8)] + [KEY_STATE + key, VID_MODE, VID_SHOW]
    return dict(
        title="Пока клавиша нажата",
        intro=("Проверка нажимает клавиши за вас. Считаем пять кадров с нуля, vc.vsync завершает кадр.",
               "vc.key_down читает байт состояния в KEY_STATE. На каждом из пяти кадров ввод задан до чтения."),
        code=code, solution=solution, instruction=instruction,
        cases=[dict(label=f"Запуск {n}", topic="keyboard", kind="frame_byte", keys=keys, addresses=addresses,
                    key=key, offset=offset, color=color, max_frames=12) for n, keys in enumerate(inputs, 1)],
        question="На каких кадрах фон А будет тёмно-синим?",
        options=["Только 1", "1 и 2", "С 1 до 4"], answer=1,
        explanation="Нажатие создаёт событие. При удержании байт состояния остаётся равным 1. "
                    "После отпускания он равен 0, и программа должна сама вернуть цвет фона.",
        challenge="При потере фокуса компьютер отпускает все клавиши. Как вернуть фон без чтения очереди? "
                  "Сравните с прыжком в уроке. Сколько прыжков должно быть за два кадра одного удержания?",
        hints=["Когда надо погасить подсветку?", "Добавьте else на уровне if, оставьте vc.vsync вне обеих веток.",
               "Перед vc.vsync() добавьте две строки с отступами 4 и 8 пробелов. "
               "Они вернут фон А, даже если нажата другая клавиша.\n    else:\n        vc.poke(vc.VIDEO0 + 3, vc.BLACK)"])


def _observe_keyboard(case, report):
    values = report["frame_values"]
    key, offset = case["key"], case["offset"]
    rows = []
    for frame, keys in enumerate(case["keys"]):
        pressed = key in keys
        expected = [16, 4, WHITE, BLACK, 17, 4, WHITE, BLACK, int(pressed), MODE_TEXT, 0]
        expected[offset] = case["color"] if pressed else BLACK
        label = f"{case['label']} · кадр {frame}"
        held = " + ".join("пробел" if k == KEY_SPACE else chr(k) for k in keys) or "нет клавиш"
        if frame >= len(values):
            rows.append(_row(label, held, "Нет кадра", False, "Завершайте каждый кадр командой vc.vsync()."))
            continue
        actual = values[frame]
        after = f"Состояние {actual[8]}, фон {actual[offset]}"
        if actual[8:] != expected[8:]:
            note = "Сохраните входные данные, текстовый режим и видимую страницу."
        elif actual[:offset] != expected[:offset] or actual[offset + 1:8] != expected[offset + 1:8]:
            note = "Изменилась другая часть пары. Проверьте адрес записи."
        else:
            note = "Сверьте фон с состоянием нужной клавиши в этом кадре."
        rows.append(_row(label, held, after, actual == expected, note))
    return rows
