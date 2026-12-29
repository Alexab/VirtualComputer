"""Опыты с графикой, устройствами и алгоритмами. Выполнение изолирует experiment_tasks."""

import base64

from .keyboard import KEY_DOWN, KEY_LEFT, KEY_RIGHT, KEY_UP
from .learning.catalog import LearningError
from .memmap import (
    FONT8,
    MODE_GFX,
    PAGES,
    PCM_BUF,
    PCM_CTRL,
    PCM_LEN,
    PCM_RATE,
    PCM_START,
    SND_CH,
    VID_HEIGHT,
    VID_MODE,
    VID_SHOW,
    VID_WIDTH,
)
from .memory import rd16
from .palette import BLACK, BLUE, COLOR_NAMES, DARK_BLUE, GREEN, RED, WHITE, YELLOW

_IMPORT = "import vcomputer as vc\n\n"
_GFX = _IMPORT + "vc.set_mode(vc.MODE_GFX, 160, 120)\nvc.gfx.clear(vc.BLACK)\n"
_WIDTH, _HEIGHT = 160, 120
_SIZE = _WIDTH * _HEIGHT


def _lesson(stage, title, leads, question, options, answer, explanation, challenge,
            instruction, solution, starter, hints, cases):
    return {
        "title": title, "leads": leads, "instruction": instruction, "challenge": challenge,
        "question": question, "options": list(options), "answer": answer, "explanation": explanation,
        "code": solution if stage == "predict" else starter, "solution": solution, "cases": cases,
        "hints": [*hints, f"Полный пример\n\n{solution}\n{explanation}"] if stage == "practice" else [],
    }


def _row(label, before, actual, ok, reason):
    return {"label": str(label), "before": str(before), "after": str(actual),
            "ok": bool(ok), "note": "" if ok else reason}


def _canvas(label, points, *, bg=BLACK, **options):
    return {"label": label, "points": list(points), "bg": bg, **options}


def _picture(case, pixels, base):
    """Проверить рисунок целиком, включая прозрачные участки и обрезку за краем."""
    reference = bytearray([case["bg"]]) * _SIZE
    for x, y, color in case["points"]:
        if 0 <= x < _WIDTH and 0 <= y < _HEIGHT:
            reference[y * _WIDTH + x] = color
    changed = [i for i, (actual, wanted) in enumerate(zip(pixels, reference)) if actual != wanted]
    count = _SIZE - pixels.count(case["bg"])
    label = case["label"]
    if not changed:
        if count:
            i = next(i for i, pixel in enumerate(pixels) if pixel != case["bg"])
            return [_row(label, f"Первая точка ({i % _WIDTH}, {i // _WIDTH}), 0x{base + i:06X}",
                         f"Индекс {pixels[i]}, всего точек {count}", True, "")]
        return [_row(label, f"Начало страницы 0x{base:06X}", f"Точек на фоне {count}", True, "")]
    i = changed[0]
    if "star" in case and reference[i] in (case["bg"], WHITE):
        x, y = case["star"]
        inside = abs(i % _WIDTH - x) <= 1 and abs(i // _WIDTH - y) <= 1
        note = ("Сохраните исходный цвет под просветом." if inside else
                "За пределами знака должен остаться фон. Проверьте отсечение.")
        note += f" Ожидался индекс {reference[i]}, получен {pixels[i]}."
    else:
        note = ("Сохраните фон. Проверьте отсечение, прозрачность или след прошлого положения."
                if reference[i] == case["bg"] else "Сверьте границы фигуры и цвет в этой точке.")
    return [_row(label, f"({i % _WIDTH}, {i // _WIDTH}), адрес 0x{base + i:06X}",
                 f"Индекс {pixels[i]}, несовпадений {len(changed)}", False, note)]


def _graphics(case, report):
    memory = report["memory"]
    if (memory[VID_MODE] != MODE_GFX or rd16(memory, VID_WIDTH) != _WIDTH
            or rd16(memory, VID_HEIGHT) != _HEIGHT):
        return [_row(case["label"], "Графика 160×120", "Другой режим", False, "Верните исходный видеорежим.")]
    if "shots" not in case:
        if memory[VID_SHOW] != 0:
            return [_row(case["label"], "Страница 0", "Сменена страница", False, "Покажите первую страницу.")]
        return _picture(case, memory[PAGES[0]:PAGES[0] + _SIZE], PAGES[0])
    rows = []
    for frame, visible, pages in case["shots"]:
        shot = report.get("frame_snapshots", {}).get(str(frame))
        label = f"Кадр {frame}"
        if not shot or (shot["mode"], shot["width"], shot["height"]) != (MODE_GFX, _WIDTH, _HEIGHT):
            rows.append(_row(label, "Графика 160×120", "Нет подходящего кадра", False,
                             "Проверьте режим и число вызовов vsync или flip."))
            continue
        rows.append(_row(label, "Показ", f"Страница {shot['show_page']}", shot["show_page"] == visible,
                         "Проверьте, когда Вы меняете видимую страницу."))
        for index, picture in enumerate(pages):
            raw = shot["pages"][index] if len(pages) == 2 else shot["pixels"]
            rows += _picture(picture, base64.b64decode(raw), PAGES[index])
    return rows


def _line(stage, v):
    x1, x2, y = {"predict": (4, 8, 6), "practice": (13, 7, 9),
                 "transfer": (8 + v % 19, -3, 10 + v % 53)}[stage]
    step = 1 if x1 < x2 else -1
    color = YELLOW if stage == "transfer" else GREEN
    solution = (_GFX + f"x1, x2 = {x1}, {x2}\n"
                f"for x in range(x1, x2 + ({step}), {step}):\n"
                f"    vc.gfx.pixel(x, {y}, vc.{COLOR_NAMES[color]})\n")
    action = {
        "predict": "Проведите пальцем по координатам от 4 до 8 включительно.",
        "practice": "Проведите зелёную линию справа налево от x = 13 до x = 7 на высоте y = 9. Включите оба конца.",
        "transfer": f"На y = {y} проведите жёлтый отрезок от x = {x1} до x = −3. "
                    "Дойдите до самого левого пикселя. За краем ничего рисовать нельзя.",
    }[stage]
    return _lesson(
        stage, "Оба конца линии", ("Соедините две точки дорожкой.", "Проверьте направление шага и границу range."),
        "Сколько точек загорится на отрезке от 4 до 8?", ("4", "5", "8"), 1,
        "Обе крайние точки входят в рисунок. range останавливается перед указанной границей. "
        "Для движения влево нужен отрицательный шаг.",
        "Как выбрать шаг по двум координатам? Проверьте также отрезок из одной точки.",
        action, solution, solution.replace(f"x2 + ({step})", "1" if stage == "transfer" else "x2"),
        ("Сравните шаг с направлением движения.", "Поставьте границу range на единицу левее x2."),
        [_canvas("Отрезок", [(x, y, color) for x in range(x1, x2 + step, step)])],
    )


def _rectangle(stage, v):
    x, y, w, h = {"predict": (4, 6, 5, 3), "practice": (7, 9, 8, 5),
                  "transfer": (156, 20 + v % 49, 8, 6 + v % 7)}[stage]
    points = [(a, b, BLUE) for b in range(y, y + h) for a in range(x, x + w)
              if a in (x, x + w - 1) or b in (y, y + h - 1)]
    solution = _GFX + f"vc.gfx.rect({x}, {y}, {w}, {h}, vc.BLUE)\n"
    action = {
        "predict": "Посмотрите на ширину и координату левого края.",
        "practice": "Подберите размеры синего контура с углами (7, 9) и (14, 13). Оставьте центр чёрным.",
        "transfer": f"Начните с ({x}, {y}). Нарисуйте синий контур шириной {w} и высотой {h}. "
                    "Пусть правая стенка выйдет за экран. Внутренность и соседние строки оставьте чёрными.",
    }[stage]
    return _lesson(
        stage, "Размер рамки", ("Соберите рамку окна.", "Отличите размер фигуры от координаты её конца."),
        "Где правая стенка, если x = 4 и ширина 5?", ("x = 5", "x = 9", "x = 8"), 2,
        "Первая точка уже занимает одно место. Координата правой стенки равна x + ширина − 1. "
        "У рамки окрашены только края.",
        "Углы общие для двух сторон. Если соединить противоположные углы, где окажется последний пиксель диагонали?",
        action, solution, _GFX + f"vc.gfx.rect({x}, {y}, 4, 3, vc.BLUE)\n",
        ("Каждый угол тоже принадлежит стороне.", "Вычтите начальную координату из конечной и прибавьте 1."),
        [_canvas("Рамка и фон", points)],
    )


def _sprite(stage, v):
    x, y = {"predict": (5, 4), "practice": (12, 8),
            "transfer": (-1 if v % 2 == 0 else 158, 20 + v % 70)}[stage]
    solution = (
        _GFX + f"x, y = {x}, {y}\n"
        "vc.gfx.clear(vc.DARK_BLUE)\nvc.gfx.pixel(x + 1, y + 1, vc.WHITE)\n"
        'rows = [".#.", "#.#", ".#."]\ncolors = {"#": vc.YELLOW, ".": vc.BLACK}\n'
        'vc.gfx.sprite(x, y, rows, colors, transparent=".")\n'
    )
    points = [(x + 1, y + 1, WHITE), (x + 1, y, YELLOW), (x, y + 1, YELLOW),
              (x + 2, y + 1, YELLOW), (x + 1, y + 2, YELLOW)]
    action = {
        "predict": "До рисования середина фигурки белая. Посмотрите на символ в центре rows.",
        "practice": "Оставьте белую точку в центре. Рисуйте жёлтым только #, фон под точками не меняйте.",
        "transfer": f"Поставьте начало значка в ({x}, {y}). Сохраните белую середину и прозрачность точек. "
                    "Видимую часть нарисуйте жёлтым, а за границей пропускайте пиксели.",
    }[stage]
    starter = solution.replace('transparent="."', 'transparent="?"')
    if stage == "transfer":
        starter = starter.replace(f"x, y = {x}, {y}", "x, y = 12, 8")
    return _lesson(
        stage, "Просвет в спрайте", ("Сохраните звезду за знаком.", "Проверьте прозрачность и обрезку спрайта."),
        "Какой станет белая середина?", ("Останется белой", "Станет чёрной", "Станет жёлтой"), 0,
        "Значение transparent пропускается ещё до выбора цвета. Под прозрачной точкой остаётся старый байт.",
        "У корабля из урока просвет был внизу, здесь он в центре. Почему один знак сохраняет разные цвета фона?",
        action, solution, starter,
        ("Проверьте, какой символ стоит над белой точкой.", "Передайте строку с этим символом в transparent."),
        [_canvas("Спрайт и фон", points, bg=DARK_BLUE, star=(x + 1, y + 1))],
    )


def _motion(stage, v):
    x, y, dx = (24 + v % 77, 12, -2 - v % 3) if stage == "transfer" else (5, 6, 2)
    solution = (
        _GFX + f"x = {x}\nfor i in range(3):\n    vc.gfx.clear(vc.BLACK)\n"
        f"    vc.gfx.pixel(x, {y}, vc.GREEN)\n    vc.vsync()\n    x += {dx}\n"
    )
    shots = [(2 + i, 0, [_canvas(f"Положение {i + 1}", [(x + dx * i, y, GREEN)])]) for i in range(3)]
    action = {
        "predict": "Следите за x на трёх вызовах vsync после смены режима.",
        "practice": "Покажите ровно одну зелёную точку на y = 6. Координаты x по кадрам — 5, 7 и 9. Уберите след.",
        "transfer": f"Начните в ({x}, {y}). На каждом из двух следующих кадров сдвиньте точку "
                    f"влево на {-dx} пикселя. Сохраните зелёный цвет и чёрный фон без следа.",
    }[stage]
    starter = solution.replace("    vc.gfx.clear(vc.BLACK)\n", "").replace(f"x += {dx}", "x += 2")
    return _lesson(
        stage, "Движение без следа", ("Поймайте три положения точки.", "Сравните три последовательных снимка."),
        "Какие x попадут в три кадра?", ("5, 7, 9", "7, 9, 11", "5, 6, 7"), 0,
        "Координата меняется после показа. Новое значение x само по себе не стирает старый пиксель. "
        "Смена режима занимает первый кадр.",
        "Попробуйте стирать только прошлую точку. Как изменится количество записей в память?",
        action, solution, starter,
        ("Проверьте, что было на экране до второй точки.",
         "Поместите vc.gfx.clear(vc.BLACK) внутри цикла перед рисованием."),
        [{"label": "Анимация", "shots": shots, "capture_frames": [2, 3, 4]}],
    )


def _pages(stage, v):
    x = 7 + v % 101 if stage == "transfer" else 10
    front = int(stage == "transfer")
    back = 1 - front
    solution = (
        _GFX + f"vc.mem[vc.VID_SHOW] = {front}\nvc.mem[vc.VID_DRAW] = {front}\n"
        f"vc.gfx.pixel({x}, 8, vc.RED)\nvc.mem[vc.VID_DRAW] = {back}\n"
        f"vc.gfx.pixel({x}, 8, vc.BLUE)\nvc.vsync()\nvc.flip()\n"
    )
    snapshots = []
    for frame, visible in ((2, front), (3, back)):
        pictures = [_canvas(f"Кадр {frame}, стр. {page}", [(x, 8, RED if page == front else BLUE)])
                    for page in (0, 1)]
        snapshots.append((frame, visible, pictures))
    action = {
        "predict": "Красная точка видна сразу. Проследите, где появляется синяя точка до flip.",
        "practice": "Не стирая красную точку на странице 0, подготовьте синюю на странице 1 в (10, 8). "
                    "Покажите её только после первого vsync с помощью flip.",
        "transfer": f"Начните с показа страницы 1. В точке ({x}, 8) на ней должен остаться красный цвет. "
                    "До flip подготовьте синий цвет на странице 0. Затем покажите эту страницу.",
    }[stage]
    starter = solution.replace(f"vc.mem[vc.VID_DRAW] = {back}\n", "")
    return _lesson(
        stage, "Две страницы", ("Подготовьте следующую картинку за кулисами.",
                                "Разделите страницу вывода и страницу для рисования."),
        "Где находится синий пиксель сразу перед flip?", ("На странице 0", "На странице 1", "На обеих"), 1,
        "VID_DRAW выбирает, куда попадёт следующая запись. VID_SHOW определяет, что видит зритель. "
        "Когда номера различаются, flip меняет роли страниц без копирования картинки.",
        "Зачем перед flip нужен отдельный vsync в этом опыте? Проверьте, где лежат обе точки к моменту первого снимка.",
        action, solution, starter,
        ("Найдите запись, которая испортила красный пиксель.",
         "Перед второй точкой измените номер в vc.mem[vc.VID_DRAW]."),
        [{"label": "Переключение", "shots": snapshots, "capture_frames": [2, 3], "capture_pages": True}],
    )


def _mouse(stage, v):
    x, y = (0, 25 + v % 76) if stage == "transfer" else (159, 12)
    color = YELLOW if stage == "transfer" else GREEN
    solution = (
        _GFX + "x, y = vc.mouse_pos()\nif vc.mouse_inside() and vc.mouse_down(vc.BTN_LEFT):\n"
        f"    vc.gfx.pixel(x, y, vc.{COLOR_NAMES[color]})\n"
    )
    cases = []
    for label, click, inside, release, px in (
        ("У края", True, True, False, x), ("Отпускание", True, True, True, x),
        ("За границей", True, False, False, x), ("Без кнопки", False, True, False, x),
        ("Другое место", True, True, False, 81),
    ):
        events = [{"action": "move", "x": 80, "y": y}]
        if click:
            events.append({"action": "button", "button": 1, "pressed": True})
        events.append({"action": "move", "x": px, "y": y, "inside": inside})
        if release:
            events.append({"action": "button", "button": 1, "pressed": False})
        points = [(px, y, color)] if click and not release and inside else []
        cases.append(_canvas(f"{label} ({px}, {y})", points, mouse_events=events))
    action = {
        "predict": "Мышь пришла к правому краю с нажатой кнопкой. Во втором запуске её отпустили до проверки.",
        "practice": "Зажатая левая кнопка рисует одну зелёную точку в текущей позиции. "
                    "При отпускании и за пределами экрана оставьте экран чёрным.",
        "transfer": f"Проверьте теперь левую границу около (0, {y}). Рисуйте жёлтым в текущей позиции "
                    "только при удержании левой кнопки внутри экрана. Проверьте и другие координаты.",
    }[stage]
    starter = solution.replace("vc.mouse_inside() and ", "").replace("vc.YELLOW", "vc.GREEN")
    return _lesson(
        stage, "Кисть у края", ("Удерживайте кисть внутри холста.", "Отделите координаты от признака попадания в окно."),
        "В каком запуске останется точка?", ("В обоих", "Только после отпускания", "Только при удержании"), 2,
        "Каждый случай запускается с пустым экраном. Сравнивается конечное состояние мыши. "
        "При выходе за край координаты могут остаться прежними. Проверьте и положение, и состояние кнопки.",
        "Какие движения можно пропустить, если читать только конечное состояние вместо очереди событий?",
        action, solution, starter,
        ("Сравните два случая с одинаковыми координатами, но разным положением относительно окна.",
         "Объедините вызов vc.mouse_inside() и условие кнопки через and."),
        cases[:2] if stage == "predict" else cases,
    )


def _tone(stage, v):
    channel, hz, ms = {
        "predict": (1, 440, 150), "practice": (1, 660, 200),
        "transfer": (2 + v % 2, 480 + v % 41 * 10, 80 + v % 6 * 20),
    }[stage]
    initial = _IMPORT + "vc.tone(0, 330, 100, wave=vc.SINE)\n"
    solution = initial + f"vc.tone({channel}, {hz}, {ms}, wave=vc.SINE)\n"
    starter = initial + "vc.tone(1, 440, 150, wave=vc.SINE)\n"
    instruction = (
        "Прочитайте аргументы двух команд. Снимок будет сделан до первого кадра."
        if stage == "predict" else
        f"Сохраните сигнал на канале 0. На канале {channel} задайте синусоидальный сигнал "
        f"{hz} Гц на {ms} мс. Другие каналы оставьте выключенными. Не вызывайте vsync."
    )
    return _lesson(
        stage, "Два сигнала", ("Сравните два коротких сигнала без динамиков.",
                               "Считайте частоту и длительность прямо из регистров каналов."),
        "Какой канал получил более длинный сигнал?", ("0", "1", "Длительность одинаковая"), 1,
        f"Сигнал на канале {channel} задан на {ms} мс, на канале 0 — на 100 мс. Частота определяет высоту. "
        "Каждому каналу отведено 16 байт, длительность лежит по смещению 6.",
        "Проверьте, что изменит удвоение частоты при прежней длительности.",
        instruction, solution, starter,
        ("Меняйте только вторую команду.", "В vc.tone после номера идут частота в герцах и длительность в миллисекундах."),
        [{"label": "Каналы", "tones": {0: (330, 100), channel: (hz, ms)}}],
    )


def _sound_rows(case, memory):
    rows = []
    for channel in range(4):
        base = SND_CH + channel * 16
        active = bool(memory[base + 5] & 1)
        hz, ms = rd16(memory, base), rd16(memory, base + 6)
        pair = case["tones"].get(channel)
        ok = not active if pair is None else (
            active and (hz, ms) == pair and memory[base + 3] == 3 and memory[base + 2] > 0
        )
        output = (f"{hz} Гц, {ms} мс, форма {memory[base + 3]}, громкость {memory[base + 2]}"
                  if active else "Выключен")
        if pair is None:
            note = "Здесь не должно быть сигнала. Сверьте номер канала."
        elif not active:
            note = "Канал не запущен. Сверьте номер в первом аргументе tone."
        elif memory[base + 2] == 0:
            note = "При нулевой громкости сигнал не слышен. Проверьте volume."
        elif memory[base + 3] != 3:
            note = "Нужна синусоида. Проверьте форму волны в аргументе wave."
        else:
            note = f"Сверьте частоту {pair[0]} Гц и длительность {pair[1]} мс. Снимок нужен до первого кадра."
        rows.append(_row(f"Канал {channel}", f"0x{base:06X}", output, ok, note))
    return rows


def _calls(name, pairs):
    return [{"label": f"Вызов {name}", "name": name,
             "calls": [{"args": args} for args, _ in pairs],
             "expected": [value for _, value in pairs]}]


def _same(actual, expected):
    if type(actual) is not type(expected):
        return False
    if isinstance(expected, list):
        return len(actual) == len(expected) and all(_same(a, b) for a, b in zip(actual, expected))
    if isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(_same(actual[k], v) for k, v in expected.items())
    return actual == expected


def _call_rows(case, report):
    name = case["name"]
    values = report["function_results"].get(name, [])
    rows = []
    for i, (call, expected) in enumerate(zip(case["calls"], case["expected"], strict=True)):
        label = f"{name}, вызов {i + 1}"
        args = ", ".join(map(str, call["args"]))
        if i >= len(values):
            rows.append(_row(label, args, "Нет вызова", False, f"Проверьте имя функции {name}."))
            continue
        item = values[i]
        if "error" in item:
            rows.append(_row(label, args, item["error"], False, "Проверьте аргументы и работу на этом входе."))
            continue
        value = item["value"]
        if name == "distance":
            ok = type(value) in (float, int) and abs(value - expected) < 1e-6
            rows.append(_row("Координата", args, value, ok, "Переведите число кадров в секунды с учётом FPS."))
        elif name == "step":
            rows.append(_row("Позиция, очки, конец", args, value, _same(value, expected),
                             "Проверьте приоритет перезапуска, границу и начисление очков."))
        elif name == "queue":
            history = value if isinstance(value, list) else []
            for j, op in enumerate(call["args"][1]):
                state = history[j] if j < len(history) else None
                rows.append(_row(f"Вызов {i + 1}, шаг {j + 1}", f"Ёмкость {call['args'][0]}, команда {op}", state,
                                 _same(state, expected[j]), "Сверьте ответ, голову и размер после команды."))
            if len(history) > len(expected):
                rows.append(_row(label, "Конец команд", "Лишние шаги", False, "Запишите один шаг на команду."))
        elif name == "run":
            for key, target in expected.items():
                state = value.get(key) if isinstance(value, dict) else None
                rows.append(_row(f"Вызов {i + 1}, {key}", args, state, _same(state, target),
                                 "Сверьте адрес перехода и увеличение pc при чтении команды."))
    return rows


def _game(stage, v):
    goal = 4 + v % 7 if stage == "transfer" else 3
    bonus = 2 + v % 5 if stage == "transfer" else 1
    wall = goal + 2
    solution = (
        "def step(x, score, done, restart):\n"
        "    if restart:\n        return [0, 0, False]\n"
        "    if done:\n        return [x, score, True]\n"
        "    x += 1\n"
        f"    if x == {goal}:\n        score += {bonus}\n"
        f"    return [x, score, x >= {wall}]\n"
    )
    pairs = [
        ([goal - 1, 2, False, False], [goal, 2 + bonus, False]),
        ([wall - 1, 3, False, False], [wall, 3, True]),
        ([wall, 3, True, False], [wall, 3, True]),
        ([wall, 3, True, True], [0, 0, False]),
        ([0, 0, False, False], [1, 0, False]),
    ]
    starter = solution.replace(f"score += {bonus}", "score += 0").replace("if restart:", "if False:")
    if stage == "transfer":
        starter = solution.replace(f"score += {bonus}", "score += 1").replace("x >= ", "x > ")
    action = (
        "Рассмотрите в функции step ход из x = 2 с двумя очками, без проигрыша и перезапуска."
        if stage == "predict" else
        f"В step обработайте ход вправо на 1. В точке {goal} добавьте {bonus} к счёту. "
        f"Начиная с x = {wall} игра окончена. После столкновения всё стоит. "
        "Перезапуск имеет приоритет и возвращает [0, 0, False]. Возвращайте [x, score, done]."
    )
    return _lesson(
        stage, "Очки, стена и новая игра", ("Проверьте правила одноклеточной игры.",
        "Задайте переход между двумя состояниями без привязки к графике."),
        "Каким станет счёт после хода из x = 2, если было 2 очка?", ("0", "2", "3"), 2,
        "Сначала проверяем перезапуск, затем завершённость игры. Очки появляются при входе на клетку цели. "
        "После столкновения следующие ходы сохраняют состояние до нового старта.",
        "Как начать игру заново при done = True? Найдите ту же развилку в уроке о змейке, где ещё есть хвост.",
        action, solution, starter,
        ("Проверьте, почему старая игра не сбрасывается.", "В первом if проверьте restart. На цели прибавьте одно очко."),
        _calls("step", pairs),
    )


def _glyph(stage, v):
    row, bit = {"predict": (0, 7), "practice": (2, 4), "transfer": (3 + v % 5, v % 8)}[stage]
    start = [24, 36, 66, 126, 66, 66, 66, 0, 124, 66, 66, 124, 66, 66, 124, 0]
    target = start.copy()
    target[row] ^= 1 << bit
    setup = (_IMPORT + 'addr = vc.FONT8 + ord("A") * 8\n'
             f"vc.mem[addr:addr + 16] = bytes({start})\n")
    solution = setup + f"vc.mem[addr + {row}] ^= 1 << {bit}\n"
    action = (
        "В начале верхней строки латинской A записано 00011000. Проследите за её старшим битом."
        if stage == "predict" else
        f"В латинской A измените на противоположный только бит {bit} строки {row}. "
        "Нумерация с нуля, строки считаются сверху, биты справа. Сохраните все остальные биты и соседнюю B."
    )
    return _lesson(
        stage, "Один бит буквы", ("Включите или погасите одну точку знака.",
                                   "Измените бит в таблице глифов FONT8, проверив соседние байты."),
        "Как выглядит верхняя строка после изменения бита 7?", ("10011000", "00011001", "10000000"), 0,
        "У знака восемь байтов. Единица, сдвинутая на номер бита, задаёт маску. "
        "Операция ^= переключает только биты, отмеченные маской.",
        "Примените ту же маску ещё раз и предскажите результат. Где начинается второй знак?",
        action, solution, setup + "vc.mem[addr + 8] ^= 1\n",
        ("Первые восемь байтов от addr отведены A, следующие восемь — B.",
         "После addr прибавьте номер строки, а в маске 1 << n укажите номер бита вместо n."),
        [{"label": "Знаки A и B", "glyph": target, "start": start, "line": row}],
    )


def _glyph_rows(case, memory):
    base = FONT8 + ord("A") * 8
    index = case["line"]
    old, wanted = case["start"], case["glyph"]
    actual = list(memory[base:base + 16])
    return [
        _row(f"A, строка {index}", f"{old[index]:08b}", f"{actual[index]:08b}",
             actual[index] == wanted[index], "Сверьте номер бита с направлением сдвига."),
        _row("Остальные строки A", f"0x{base:06X}", actual[:8],
             all(actual[i] == old[i] for i in range(8) if i != index), "Изменилась другая строка A."),
        _row("Соседняя B", old[8:], actual[8:], actual[8:] == old[8:], "Запись попала в соседний знак."),
    ]


def _file_case(label, seed, final, output, *, again=False, stdin="", filename="score.txt"):
    return {"label": label, "disk_file": filename, "disk_seed": seed, "disk_previous": again,
            "want_disk": final, "expected_output": output, "stdin": stdin}


def _record(stage, v):
    fallback = 3 + v % 23 if stage == "transfer" else 0
    solution = (
        _IMPORT + 'name = "score.txt"\nscore = int(input())\n'
        'text = vc.disk.load_text(name) if vc.disk.exists(name) else ""\n'
        f'old = int(text) if text.isdecimal() else {fallback}\n'
        'best = max(old, score)\nvc.disk.save_text(name, str(best))\nprint(old, best)\n'
    )
    starter = solution.replace("max(old, score)", "score").replace(f"else {fallback}", "else 0")
    top = fallback + 7

    def case(label, text, n, old, again=False):
        best = max(old, n)
        seed = list(text.encode()) if text is not None else None
        return _file_case(label, seed, list(str(best).encode()), f"{old} {best}", again=again, stdin=f"{n}\n")

    cases = [
        case("Нет файла", None, top, fallback),
        case("Второй запуск", None, 1, top, True),
        case("Файл с числом", "12", 23, 12),
        case("Повреждённая запись", "7?", 1, fallback),
    ]
    action = (
        "Заработано 7 очков, затем в новой игре 1. На втором запуске файл остаётся от первого."
        if stage == "predict" else
        f"Прочтите score.txt. Если файла нет или запись не состоит из цифр, примите прежний рекорд за {fallback}. "
        "Сравните его с очками из input. Сохраните большее число без лишних знаков. "
        "Напечатайте прежний и новый рекорды через пробел."
    )
    return _lesson(
        stage, "Рекорд после перезапуска", ("Сохраните лучший результат между играми.",
        "Отделите данные процесса от файла на тестовом диске."),
        "Что напечатает второй запуск?", ("0 1", "7 1", "7 7"), 2,
        "Переменные создаются заново, но файл сохраняется. Сначала считываем старое значение, "
        "затем выбираем большее и записываем его на диск.",
        "Что произойдёт при запуске с пустой строкой в файле? Чем этот случай отличается от отсутствия файла?",
        action, solution, starter,
        ("Сравните результат двух игр. Защитите прежний рекорд от меньшего счёта.",
         "Функция max(a, b) выбирает большее из двух чисел. Передайте ей старый и текущий результаты."),
        cases[:2] if stage == "predict" else cases,
    )


def _score_text(data):
    """Одновременно показать короткую текстовую запись и её байты."""
    if data is None:
        return "Нет файла"
    prefix = bytes(data[:24])
    text = prefix.decode("utf-8", errors="backslashreplace")
    suffix = "…" if len(data) > len(prefix) else ""
    return f"{text!r} · {list(prefix)}{suffix}"


def _file_rows(case, report):
    data = report.get("disk_bytes")
    label = case["label"]
    output = report["stdout"].removesuffix("\n")
    initial = "Прошлый запуск" if case["disk_previous"] else case["disk_seed"]
    actual = data if data is not None else "Нет файла"
    if case["disk_file"] == "score.txt":
        if not case["disk_previous"]:
            initial = _score_text(initial)
        actual = _score_text(data)
    if initial is None:
        initial = "Файл отсутствует"
    seed = case["stdin"].strip()
    return [
        _row(label, f"Очки {seed}" if seed else "Восстановленные данные", output or "Нет вывода",
             output == case["expected_output"], "Сверьте прочитанные значения и порядок вывода."),
        _row(case["disk_file"], initial, actual,
             data == case["want_disk"], "Сравните записанные байты с требуемым форматом."),
    ]


def _project(stage, v):
    name, key, dx, dy = ("RIGHT", KEY_RIGHT, 1, 0)
    if stage == "transfer":
        name, key, dx, dy = (("LEFT", KEY_LEFT, -1, 0), ("UP", KEY_UP, 0, -1),
                             ("DOWN", KEY_DOWN, 0, 1))[v % 3]
    x = 20 + v % 37
    solution = (
        _GFX + f"x, y = {x}, 20\nif vc.key_down(vc.KEY_{name}):\n"
        f"    x += {dx}\n    y += {dy}\nvc.gfx.pixel(x, y, vc.YELLOW)\nvc.vsync()\n"
    )
    starter = solution.replace(f"if vc.key_down(vc.KEY_{name}):", "if True:")
    cases = []
    for label, code, pressed in (
        ("Удержание", key, True), ("Отпускание", key, False),
        ("Другая клавиша", KEY_RIGHT if key != KEY_RIGHT else KEY_UP, True),
    ):
        go = code == key and pressed
        cases.append(_canvas(label, [(x + dx * go, 20 + dy * go, YELLOW)],
                             key_events=[{"code": code, "pressed": pressed}]))
    action = (
        "Сравните два запуска. Сначала стрелка вправо нажата, затем отпущена."
        if stage == "predict" else
        f"Начните с жёлтой точки в ({x}, 20). При удержании KEY_{name} сдвиньте её на один пиксель "
        "по стрелке. В остальных случаях оставьте на месте. После показа сохраните только одну точку на чёрном фоне."
    )
    return _lesson(
        stage, "Проверка управления", ("Протестируйте один ход героя перед сборкой игры.",
        "Сравните положения точки при разных состояниях клавиши в отдельной программе."),
        "Какое значение x увидим при отпускании?", ("19", "20", "21"), 1,
        "Состояние клавиши определяет, какая ветка изменит координаты. Проверка сравнивает только видимый результат "
        "запуска. Устройство кода и собственную идею оцениваете Вы вместе с преподавателем.",
        "Испытайте так же игру из main.py. В уроке заполните три поля project.md и отдельно проверьте свои правила. "
        "Что будет видно при удержании и отпускании клавиши?",
        action, solution, starter,
        ("Сейчас движение происходит даже без нужной клавиши.", "Вместо True проверьте vc.key_down(vc.KEY_RIGHT)."),
        cases[:2] if stage == "predict" else cases,
    )


def _clip(stage, v):
    x = 159 if stage == "transfer" else 0
    y = 12 + v % 63 if stage == "transfer" else 10
    offsets = [(dx, dy) for dy in range(-2, 3) for dx in range(-2, 3) if dx * dx + dy * dy in (4, 5)]
    points = [(x + dx, y + dy, GREEN) for dx, dy in offsets]
    points += [(a, y + 6, YELLOW) for a in range(x - 3, x + 4)]
    solution = (
        _GFX + "\ndef plot(x, y, color):\n"
        "    if 0 <= x < 160 and 0 <= y < 120:\n"
        "        vc.mem[vc.VIDEO0 + y * 160 + x] = color\n\n"
        f"cx, cy = {x}, {y}\n"
        "for dy in range(-2, 3):\n"
        "    for dx in range(-2, 3):\n"
        "        if dx*dx + dy*dy in (4, 5):\n"
        "            plot(cx + dx, cy + dy, vc.GREEN)\n"
        "for x in range(cx - 3, cx + 4):\n"
        "    plot(x, cy + 6, vc.YELLOW)\n"
    )
    action = (
        "Из семи точек жёлтой линии выберите те, которые попали на экран. Отдельно посчитайте зелёные точки."
        if stage == "predict" else
        f"Центр зелёной окружности в ({x}, {y}), ниже жёлтая линия из семи точек. Исправьте plot, "
        "чтобы точки за границей исчезли и соседние строки остались чёрными. Видимую часть фигур сохраните."
    )
    return _lesson(
        stage, "Фигуры на краю экрана", ("Половина рисунка вышла за рамку экрана.",
        "Проверьте отсечение координат перед вычислением линейного адреса."),
        "Сколько жёлтых точек и сколько зелёных будет видно?", ("4 и 7", "3 и 6", "7 и 12"), 0,
        "Край входит в экран. У окружности на нём две точки, ещё пять лежат внутри. "
        "В памяти строки лежат подряд. При x = 160 на экране шириной 160 адрес попадёт в следующую строку.",
        "Как убрать лишние итерации у длинной горизонтальной линии? Сравните с отсечением точек окружности.",
        action, solution, solution.replace("0 <= x < 160 and ", ""),
        ("Обе фигуры используют одну функцию plot.", "Проверьте 0 ≤ x < 160 до записи байта."),
        [_canvas("Окружность, отрезок и фон", points)],
    )


def _queue(stage, v):
    replace = stage == "transfer"
    overflow = (
        "            if size == cap:\n"
        "                head = (head + 1) % cap\n"
        "                size -= 1\n" if replace else ""
    )
    solution = (
        "def queue(cap, ops):\n"
        "    buf = [None] * cap\n"
        "    head = size = 0\n"
        "    trace = []\n"
        "    for op in ops:\n"
        "        answer = None\n"
        '        if op == "get":\n'
        "            if size:\n"
        "                answer = buf[head]\n"
        "                head = (head + 1) % cap\n"
        "                size -= 1\n"
        + ("" if replace else "        elif size == cap:\n            answer = False\n") +
        "        else:\n" + overflow +
        "            buf[(head + size) % cap] = op\n"
        "            size += 1\n"
        "            answer = True\n"
        "        trace.append([answer, head, size])\n"
        "    return trace\n"
    )
    starter = (solution.replace(overflow, "            if size == cap:\n                size -= 1\n") if replace
               else solution.replace("(head + size) % cap", "size"))
    cap = 2 + v % 3 if replace else 2
    inputs = list(range(7 + v % 13, 7 + v % 13 + cap))
    get = "get"
    pairs = []
    for n, ops in ((cap, [*inputs, get, 9 + cap, *[get] * (cap + 1)]),
                   (cap, [*inputs, 99, *[get] * cap]), (1, [get, 5, 6, get, get])):
        # Независимая модель на списке. В опыте реализуется кольцо.
        items, trace, head = [], [], 0
        for op in ops:
            if op == get:
                answer = None
                if items:
                    answer = items.pop(0)
                    head = (head + 1) % n
            else:
                answer = replace or len(items) < n
                if answer:
                    if len(items) == n:
                        items.pop(0)
                        head = (head + 1) % n
                    items.append(op)
            trace.append([answer, head, len(items)])
        pairs.append(([n, ops], trace))
    action = (
        "В очереди два места. Добавьте мысленно 7 и 8, заберите первое число и добавьте 11."
        if stage == "predict" else
        "Команда get забирает старейшее число или возвращает None. Число добавляется с ответом True. "
        + ("При заполнении очереди вытесните старейшее число и примите новое. "
           f"Проверьте это для {cap} мест и одного места. " if replace else
           "При переполнении откажите с ответом False. Исправьте индекс вставки после чтения. ")
        + "После каждой команды добавляйте в trace тройку [ответ, индекс головы, размер]."
    )
    return _lesson(
        stage, "Очередь по кругу", ("Места в очереди заканчиваются. Вернитесь в её начало.",
        "Проследите за головой и размером кольцевого буфера при переполнении."),
        "Какие числа выйдут после добавления 11?", ("11 и 8", "8 и 11", "7 и 8"), 1,
        "Голова указывает на старейший элемент. Следующее свободное место отстоит от головы на размер очереди. "
        "Остаток от деления на ёмкость возвращает индекс в пределы массива.",
        "Сравните потерю нового события и вытеснение старого. Какая политика полезнее для координат мыши?",
        action, solution, starter,
        ("После чтения одного числа голова может быть не в начале списка.",
         "Для записи сложите head и size. Возьмите остаток от деления суммы на cap."),
        _calls("queue", pairs[:1] if stage == "predict" else pairs),
    )


def _binary(stage, v):
    packed = stage == "transfer"
    color = 3 + v % 10 if packed else 2
    pixels = [color] * 4 + [15, 15]
    pack = (
        "    body = []\n"
        "    for color in pixels:\n"
        "        if body and body[-1] == color:\n"
        "            body[-2] += 1\n"
        "        else:\n"
        "            body.extend([1, color])\n" if packed else
        "    body = pixels\n"
    )
    unpack = (
        "    pixels = []\n"
        "    for i in range(2, len(data), 2):\n"
        "        pixels.extend([data[i + 1]] * data[i])\n" if packed else
        "    pixels = data[2:]\n"
    )
    solution = (
        _IMPORT + 'name = "tile.bin"\n'
        "if vc.disk.exists(name):\n"
        "    data = vc.disk.load_bytes(name)\n"
        "    w, h = data[:2]\n" + unpack +
        "else:\n"
        "    w, h = 3, 2\n"
        f"    pixels = {pixels}\n" + pack +
        "    vc.disk.save_bytes(name, bytes([w, h, *body]))\n"
        "print(w, h, *pixels)\n"
    )
    starter = (solution.replace(unpack, "    pixels = data[2:]\n").replace(pack, "    body = pixels\n")
               if packed else solution.replace("[w, h, *body]", "[h, w, *body]"))
    disk = [3, 2, 4, color, 2, 15] if packed else [3, 2, *pixels]
    printed = " ".join(map(str, [3, 2, *pixels]))
    other = [2, 2, 1, 8, 2, 7, 1, 8] if packed else [2, 2, 8, 7, 7, 8]
    cases = [
        _file_case("Запись", None, disk, printed, filename="tile.bin"),
        _file_case("Чтение после записи", None, disk, printed, again=True, filename="tile.bin"),
        _file_case("Другой рисунок", other, other, "2 2 8 7 7 8", filename="tile.bin"),
    ]
    action = (
        "Прочитайте первые два байта файла и посчитайте, сколько цветов нужно восстановить."
        if stage == "predict" else
        "Создайте tile.bin только при отсутствии файла. Первые байты — ширина и высота. "
        + (f"Закодируйте рисунок {pixels} парами [длина серии, цвет], объединяя соседей даже через край строки. "
           "При чтении раскройте каждую пару. Все серии короче 256 точек. " if packed else
           "За размерами запишите по одному байту на цвет слева направо по строкам. ")
        + "При повторном запуске прочитайте файл. Всегда выводите размеры и все цвета через пробел."
    )
    return _lesson(
        stage, "Спрайт в файле", ("Упакуйте маленький рисунок и откройте его снова.",
        "Сопоставьте заголовок двоичного файла и порядок пикселей при чтении."),
        "Сколько байтов займёт рисунок 3 × 2 вместе с размерами, если на цвет нужна одна ячейка?",
        ("5", "6", "8"), 2,
        "Ширина и высота занимают два байта. В несжатом файле число следующих байтов равно площади. "
        "Сжатие RLE хранит длину серии и цвет. Декодер должен вернуть исходные пиксели.",
        "Посчитайте, когда серии занимают больше места, чем сами пиксели. Предложите признак формата файла.",
        action, solution, starter,
        ("Порядок чисел при записи и чтении должен совпадать.",
         "При чтении w, h = data[:2], значит первым при записи тоже должен быть w."),
        cases[:2] if stage == "predict" else cases,
    )


def _time_step(stage, v):
    start = 4 + v % 43 if stage == "transfer" else 0
    args = [(12, 15, 30), (12, 30, 60), (12, 60, 120), (7, 0, 60), (-9, 15, 60)]
    solution = (
        "def distance(speed, frames, fps):\n"
        f"    start = {start}\n"
        "    return start + speed * (frames / fps)\n"
    )
    starter = solution.replace("frames / fps", "frames / 60")
    action = (
        "Скорость 12 точек в секунду. Сравните 15 кадров при 30 FPS с 30 кадрами при 60 FPS."
        if stage == "predict" else
        f"Начальная координата {start}. Верните конечную координату по скорости в точках в секунду, "
        "числу кадров и FPS. Учитывайте движение назад и ноль кадров. Не округляйте координату."
    )
    return _lesson(
        stage, "Путь за полсекунды", ("Сравните движение героя на быстром и медленном компьютерах.",
        "Отделите скорость в единицах за секунду от приращения за кадр."),
        "На каких координатах окажется герой, стартовав из нуля?", ("6 и 6", "6 и 12", "15 и 30"), 0,
        "FPS показывает число кадров за секунду. Время в секундах равно frames / fps. "
        "За одинаковое время при одинаковой скорости изменение координаты одинаково.",
        "Что произойдёт при округлении малого шага в каждом кадре? Предложите момент для округления.",
        action, solution, starter,
        ("В разных запусках за секунду проходит разное число кадров.",
         "Вместо деления на постоянное число используйте параметр fps."),
        _calls("distance", [(list(a), start + a[0] * a[1] / a[2]) for a in args[:2 if stage == "predict" else None]]),
    )


def _pcm(stage, v):
    rate, ms = {"predict": (8000, 10), "practice": (8000, 25),
                "transfer": (12000 + 4000 * (v % 3), 15 + v % 21)}[stage]
    solution = (
        _IMPORT + f"rate, ms = {rate}, {ms}\n"
        "count = rate * ms // 1000\n"
        "samples = bytes([64, 192]) * (count // 2)\n"
        "vc.mem[vc.PCM_BUF:vc.PCM_BUF + count] = samples\n"
        "vc.play_pcm(length=count, rate=rate)\n"
    )
    action = (
        "Байт 128 означает тишину. Амплитудам −64 и +64 соответствуют байты 64 и 192. Они чередуются в буфере."
        if stage == "predict" else
        f"Запишите с начала PCM_BUF чередующиеся отсчёты 64 и 192 на {ms} мс при {rate} отсчётах в секунду. "
        "Запустите однократное воспроизведение без паузы и vsync. Длина задаётся в байтах."
    )
    return _lesson(
        stage, "Длина звука в байтах", ("Узнайте, сколько места нужно короткому сигналу.",
        "Сопоставьте разрядность PCM, частоту дискретизации и длительность буфера."),
        "Сколько байтов нужно на 10 мс при 8000 отсчётов в секунду?", ("8", "80", "800"), 1,
        "За миллисекунду считывается rate / 1000 отсчётов. Для одноканального 8-битного PCM "
        "байт хранит один отсчёт. Длину и частоту можно прочитать даже без динамиков.",
        "Во сколько раз вырастет буфер для двух каналов по 16 бит при той же длительности?",
        action, solution, solution.replace("// 1000", "// 100"),
        ("Сначала переведите миллисекунды в секунды.", "Умножьте rate на ms и разделите на 1000 нацело."),
        [{"label": "Буфер PCM", "pcm": (rate, ms)}],
    )


def _pcm_rows(case, memory):
    rate, ms = case["pcm"]
    size = rate * ms // 1000
    count, hz, start = (rd16(memory, reg) for reg in (PCM_LEN, PCM_RATE, PCM_START))
    data = bytes(memory[PCM_BUF:PCM_BUF + size])
    duration = f"{count * 1000 / hz:g} мс" if hz else "Частота равна нулю"
    return [
        _row("Отсчёты", f"0x{PCM_BUF:06X}", list(data[:8]), data == bytes([64, 192]) * (size // 2),
             "Проверьте порядок и количество отсчётов во всём буфере."),
        _row("Частота и длина", f"{rate} отсчётов/с", f"{hz} отсчётов/с, {count} байт",
             (hz, count) == (rate, size), "Сверьте единицы времени и число байтов в одном отсчёте."),
        _row("Длительность", f"{ms} мс от начала буфера", f"Смещение {start}, {duration}",
             start == 0 and memory[PCM_CTRL] & 3 == 1 and hz and count * 1000 == ms * hz,
             "Включите однократное воспроизведение с нулевого смещения и проверьте длительность."),
    ]


def _vm(stage, v):
    transfer = stage == "transfer"
    operand = 5 + v % 27
    extra = '        elif op == "SUB":\n            acc -= mem[cmd[1]]\n' if transfer else ""
    solution = (
        "def run(program, memory):\n"
        "    mem = memory.copy()\n"
        "    pc = acc = 0\n"
        "    halted = False\n"
        "    for _ in range(100):\n"
        "        if not 0 <= pc < len(program):\n"
        "            break\n"
        "        cmd = program[pc]\n"
        "        pc += 1\n"
        "        op = cmd[0]\n"
        '        if op == "LOAD":\n'
        "            acc = mem[cmd[1]]\n"
        '        elif op == "STORE":\n'
        "            mem[cmd[1]] = acc\n"
        '        elif op == "ADD":\n'
        "            acc += mem[cmd[1]]\n"
        + extra +
        '        elif op == "JMP" or (op == "JZ" and acc == 0):\n'
        "            pc = cmd[1]\n"
        '        elif op == "HALT":\n'
        "            halted = True\n"
        "            break\n"
        '    return {"acc": acc, "memory": mem, "pc": pc, "halted": halted}\n'
    )
    starter = solution.replace(extra, "") if transfer else solution.replace("acc == 0", "acc != 0")
    prefix = [["LOAD", 0], ["SUB", 1]] if transfer else [["LOAD", 0]]
    program = prefix + [["JZ", len(prefix) + 3], ["ADD", 1], ["JMP", len(prefix) + 4],
                        ["LOAD", 2], ["STORE", 3], ["HALT"], ["ADD", 1]]
    pairs = []
    for initial, result in ((operand if transfer else 0, 9), (operand + 2 if transfer else 2, operand + 2)):
        data = [initial, operand, 9, 0]
        pairs.append(([program, data], {"acc": result, "memory": [initial, operand, 9, result],
                                        "pc": len(program) - 1, "halted": True}))
    pairs.append(([[["HALT"]], [0]], {"acc": 0, "memory": [0], "pc": 1, "halted": True}))
    action = (
        "Память [0, 5, 9, 0]. Команды по порядку — LOAD 0, JZ 4, ADD 1, JMP 5, LOAD 2, STORE 3, HALT, ADD 1."
        if stage == "predict" else
        (f"Добавьте SUB. Она вычитает из acc число по адресу из команды. Проверьте переход JZ после вычитания "
         f"{operand} из {operand} и из {operand + 2}. " if transfer else
         "Исправьте JZ, чтобы при нуле программа переходила на указанный номер, а при другом числе продолжала путь. ")
        + "Сохраните остановку сразу после выборки HALT и ограничение в 100 шагов."
    )
    return _lesson(
        stage, "Развилка в программе", ("Отправьте робота по одной из двух веток команд.",
        "Проследите за аккумулятором, памятью и счётчиком pc интерпретатора на Python."),
        "Что останется в ячейке 3 и в pc после остановки?", ("5 и 6", "9 и 6", "9 и 7"), 2,
        "JZ проверяет ноль и при успехе меняет pc. Номер команды увеличивается при её чтении, включая HALT. "
        "Здесь команда занимает один элемент списка. В учебном процессоре с четырёхбайтовыми командами "
        "обычный шаг счётчика равен четырём байтам.",
        "Подготовьте трассу из номеров выполненных команд. Где разойдутся пути при разных входных данных?",
        action, solution, starter,
        ("Проверьте, когда именно JZ должен сработать.", "Условие перехода по нулю записывается как acc == 0."),
        _calls("run", pairs[:1] if stage == "predict" else pairs),
    )


_BUILDERS = {
    "lesson_06_functions": _line, "lesson_07_shapes": _rectangle, "lesson_08_sprites": _sprite,
    "lesson_09_animation": _motion, "lesson_10_pages": _pages, "lesson_12_mouse": _mouse,
    "lesson_13_sound": _tone, "lesson_14_game": _game, "lesson_15_font": _glyph,
    "lesson_16_files": _record, "lesson_17_project": _project, "lab_01_line": _clip,
    "lab_02_ring_buffer": _queue, "lab_03_rle": _binary, "lab_04_time_step": _time_step,
    "lab_05_pcm": _pcm, "lab_06_vm": _vm,
}
UNITS = tuple(_BUILDERS)

# Взрослый маршрут дополняет наглядное объяснение техническим разбором.
_DETAILS = {
    _line: ("Знак шага и граница range", "Приращение x на единицу сдвигает адрес на один байт."),
    _rectangle: ("Границы прямоугольника", "Строка изображения занимает 160 байтов. Шаг по y равен 160."),
    _sprite: ("Отсечение и прозрачность", "Отсечение проверяет координаты, прозрачность задаёт символ transparent."),
    _motion: ("Состояние между кадрами", "Снимки на vsync позволяют обнаружить байты, оставшиеся от прошлого кадра."),
    _pages: ("Буферизация и вывод", "Переключение номера страницы меняет адрес начала отображаемых данных."),
    _mouse: ("Состояние мыши", "По текущему значению кнопки нельзя восстановить все действия между кадрами."),
    _tone: ("Регистры звукового канала", "Частота и длительность хранятся как два двухбайтовых целых числа."),
    _game: ("Шаг игровой модели", "Отдельную функцию перехода можно проверить без окна и генератора событий."),
    _glyph: ("Маска в FONT8", "Адрес строки равен FONT8 + 8 × индекс в таблице шрифта + номер строки. Для латинской A индекс равен 65."),
    _record: ("Файл между процессами", "Для численного сравнения строку с диска надо преобразовать в число."),
    _project: ("Поведение проекта", "Один и тот же кадр с разными входными данными проверяет причинную связь."),
    _clip: ("Границы видеопамяти", "Допустимый адрес ещё не гарантирует, что исходная пара координат допустима."),
    _queue: ("Кольцевой буфер", "Размер отличает полное кольцо от пустого при совпадении индексов чтения и записи."),
    _binary: ("Двоичный формат и RLE", "Сумма длин серий должна совпадать с произведением ширины на высоту."),
    _time_step: ("Дискретный шаг времени", "Деление на FPS задаёт длительность шага при постоянной частоте кадров."),
    _pcm: ("Частота дискретизации PCM", "Частота считывания отсчётов отличается от частоты повторения сигнала."),
    _vm: ("Ветвление и остановка", "Переход заменяет уже увеличенный pc абсолютным номером команды."),
}


def spec(unit, track, stage, variant=0):
    """Сформировать задание и проверку без чтения пользовательских файлов."""
    if unit not in UNITS or track not in ("junior", "adult"):
        raise LearningError("Неизвестный опыт или маршрут.")
    if stage not in ("predict", "practice", "transfer"):
        raise LearningError("Неизвестный шаг опыта.")
    if type(variant) is not int or variant < 0:
        raise LearningError("Неверный номер варианта опыта.")
    data = _BUILDERS[unit](stage, variant if stage == "transfer" else 0)
    data["unit_id"] = unit
    data["instruction"] = data.pop("leads")[int(track == "adult")] + " " + data["instruction"]
    if track == "adult":
        data["title"], detail = _DETAILS[_BUILDERS[unit]]
        data["explanation"] += " " + detail
        if data["hints"]:
            data["hints"][-1] += " " + detail
    return data


def observe(case, report):
    """Сравнить наблюдаемое поведение. Текст программы и ответ на прогноз не оцениваются."""
    if "points" in case or "shots" in case:
        return _graphics(case, report)
    if "tones" in case:
        return _sound_rows(case, report["memory"])
    if "glyph" in case:
        return _glyph_rows(case, report["memory"])
    if "pcm" in case:
        return _pcm_rows(case, report["memory"])
    if "disk_file" in case:
        return _file_rows(case, report)
    if "name" in case:
        return _call_rows(case, report)
    raise LearningError("Неизвестный вид наблюдения в опыте.")
