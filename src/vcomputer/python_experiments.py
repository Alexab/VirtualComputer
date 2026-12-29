"""Шесть опытов Python. Описание и сравнение наблюдений без исполнения ученического кода."""

from .learning import LearningError

UNITS = (
    "python_01_start", "python_02_values", "python_03_conditions",
    "python_04_loops", "python_05_functions", "python_06_lists",
)


def _text(label, before, expected, note, **data):
    return {"label": label, "before": before, "expected": expected + "\n", "note": note, **data}


def _calls(name, pairs):
    return {
        "label": f"Вызов {name}", "name": name,
        "calls": [{"args": args} for args, _ in pairs],
        "expected": [value for _, value in pairs],
    }


def _step(instruction, code, cases, solution=None, hints=()):
    return {
        "instruction": instruction, "code": code, "solution": solution or code,
        "cases": cases, "hints": list(hints),
    }


def _message(stage, junior, variant):
    first = 'print("Связь есть")\n'
    second = 'print("Старт!")\n'
    prompt = {
        "title": "Сообщение робота" if junior else "От файла к выводу print",
        "question": "Вместо «Старт» написали «Старт!». Что появится на второй строке вывода?",
        "options": ["Старт", "Старт!", '"Старт!"'], "answer": 1,
        "explanation": (
            "Python идёт по строкам сверху вниз. Каждый print здесь выводит текст внутри кавычек "
            "и переходит на новую строку. Кавычки в сообщение не входят."
            if junior else
            "При запуске Python читает сохранённый файл main.py. Два вызова print записывают две "
            "строки в стандартный вывод. Кавычки ограничивают строку в коде."
        ),
        "challenge": "Посмотрите, в какой строке Python заметит пропущенную закрывающую кавычку. "
                     "Верните её и запустите файл снова. Что сохранилось на диске?",
    }

    def case(before, expected):
        return [_text("Вывод print", before, expected, "Сверьте регистр, пробелы и знаки.", exact=True)]

    if stage == "predict":
        step = _step(
            "Найдите в редакторе вторую команду print. Представьте, что прочитает робот."
            if junior else "Найдите правку во второй строке main.py. Предскажите результат запуска файла.",
            first + second, case("Вторая строка теперь со знаком !", "Связь есть\nСтарт!"),
        )
    elif stage == "practice":
        step = _step(
            ("Переименуйте сигнал робота. " if junior else "Отредактируйте сообщение в main.py. ")
            + "Во второй строке замените «Старт!» на «Пуск!». Первая строка должна остаться прежней.",
            first + second, case("Связь есть\nСтарт!", "Связь есть\nПуск!"),
            first + 'print("Пуск!")\n',
            ("Посмотрите на текст в кавычках у второго print.",
             "Внутри кавычек напишите слово «Пуск» и восклицательный знак без пробела."),
        )
    else:
        number = variant % 97 + 2
        line = f"Канал {number} открыт."
        step = _step(
            ("Настройте другой канал. " if junior else "Измените первую строку нового файла. ")
            + f"Выведите сначала «{line}», затем «Старт!». Сохраните точку и пробелы.",
            first + second, case("Связь есть\nСтарт!", f"{line}\nСтарт!"),
            f'print("{line}")\n' + second,
        )
    return prompt | step


def _card(stage, junior, variant):
    prompt = {
        "title": "Цена набора" if junior else "Числа, имена и выражения",
        "question": "На карточке цену поменяли с 4 на 6. Что теперь напечатает программа?",
        "options": ["12", "666", "18"], "answer": 2,
        "explanation": (
            "Сначала у цены и количества появляются имена price и count. Звёздочка умножает два "
            "числа. Если взять «6» в кавычки, Python повторит текст три раза."
            if junior else
            "Справа от = вычисляется выражение, результат связывается с именем total. Число 6 "
            "умножается на 3, а строка «6» при умножении повторяется три раза."
        ),
        "challenge": "Перенесите изменение цены ниже вычисления total. Пересчитается ли сумма? "
                     "Имя price в Python само по себе не задаёт адрес байта в vc.mem.",
    }

    def card(price, count, delivery=0, inputs=""):
        total = price * count + delivery
        fields = {"price": price, "count": count, "total": total}
        return _text("Карточка", f"Цена {price}, штук {count}, доставка {delivery}", str(total),
                     "Проверьте, что print выводит только итог.", stdin=inputs,
                     globals=list(fields), fields=fields)

    if stage == "predict":
        step = _step(
            "Найдите новую цену и строку, где она пригодится." if junior
            else "Проследите, где используется новое значение price и в какой момент вычисляется total.",
            "price = 6\ncount = 3\ntotal = price * count\nprint(total)\n", [card(6, 3)],
        )
    elif stage == "practice":
        code = ("price = int(input())  # Готовая строка читает цену как число\n"
                "count = 3\ntotal = price * count\nprint(total)\n")
        step = _step(
            ("Соберите набор из четырёх предметов. " if junior else "Измените количество в карточке. ")
            + "В count запишите 4. Оставьте готовое чтение цены и вычисление total. "
              "Компьютер подставит разные цены сам.",
            code, [card(price, 4, inputs=f"{price}\n") for price in (6, 2, 0)],
            code.replace("count = 3", "count = 4"),
            ("Цена приходит извне. Найдите имя для количества.",
             "Поменяйте число после count =. Числа записываются без кавычек."),
        )
    else:
        delivery = 1 + variant % 19
        code = ("price = int(input())  # Цена одной вещи\ncount = int(input())  # Сколько вещей\n"
                "total = price * count\nprint(total)\n")
        step = _step(
            ("Добавьте доставку набора. " if junior else "Рассчитайте стоимость заказа с доставкой. ")
            + f"Две готовые строки получают цену и количество. Стоимость доставки в монетах — {delivery}. "
              "Учтите её один раз в числе total и выведите это число. Сохраните исходные price и count.",
            code, [card(p, c, delivery, f"{p}\n{c}\n") for p, c in ((4, 2), (3, 5), (9, 1))],
            code.replace("price * count", f"price * count + {delivery}"),
        )
    return prompt | step


def _dialog(stage, junior, variant):
    prompt = {
        "title": "Пропуск на станцию" if junior else "Ввод и граница условия",
        "question": "Если набрано 9 очков, а затем в другом запуске 10, какие ответы появятся?",
        "options": ["Ждите, затем Вход", "Ждите оба раза", "Вход оба раза"], "answer": 0,
        "explanation": (
            "input получает текст. int превращает запись числа в число. Знак >= означает "
            "«больше или равно», поэтому ровно 10 очков уже хватает."
            if junior else
            "input возвращает строку. После преобразования int сравниваются числа. При >= "
            "граница входит в подходящий диапазон. Остальные значения попадают в ветку else."
        ),
        "challenge": "Предскажите результат для пустой строки и для «7а». "
                     "Как избежать вызова int, если ввод содержит посторонние символы?",
    }

    def case(value, expected, note):
        return _text("Ответ", f"Ввод «{value}»", expected, note, stdin=f"{value}\n")

    if stage == "predict":
        step = _step(
            "Прочитайте правило у входа. Программа два раза получит разное число очков." if junior
            else "Предскажите ветку для двух независимых запусков. Ввод подставляется автоматически.",
            'points = int(input())\nif points >= 10:\n    print("Вход")\nelse:\n    print("Ждите")\n',
            [case(9, "Ждите", "Девять меньше десяти."), case(10, "Вход", "Проверьте случай равенства.")],
        )
    else:
        practice = stage == "practice"
        limit = 10 if practice else 12 + variant % 39
        rule = f"от {limit} включительно" if practice else f"строго больше {limit}"
        old = "> 10" if practice else ">= 10"
        new = f">= {limit}" if practice else f"> {limit}"
        code = (
            'text = input()\nif not text.isdecimal():  # В строке нет цифр или есть другие знаки\n'
            '    print("Нужно число")\nelif int(text) ' + old + ':\n    print("Вход")\n'
            'else:\n    print("Ждите")\n'
        )
        cases = [
            case(limit - 1, "Ждите", "Проверьте значение ниже границы."),
            case(limit, "Вход" if practice else "Ждите", "Разрешено ли ровно столько очков?"),
            case(limit + 1, "Вход", "Проверьте значение выше границы."),
            case("пять", "Нужно число", "Сначала проверьте, что ввод состоит из цифр."),
        ]
        step = _step(
            ("Поменяйте правило прохода. " if junior else "Исправьте условие в строке с elif. ")
            + f"Ответ «Вход» нужен, если очков {rule}. Для остальных чисел выведите «Ждите». "
              "Оставьте готовую защиту ввода. Всё, кроме непустой строки цифр, даёт «Нужно число».",
            code, cases, code.replace(old, new),
            ("Проверьте, попадёт ли игрок с десятью очками внутрь.",
             "Оператор > пропускает только большие значения. Добавьте знак равенства справа.")
            if practice else (),
        )
    return prompt | step


def _pattern(stage, junior, variant):
    prompt = {
        "title": "Лесенка из звёзд" if junior else "Итерации и выход из цикла",
        "question": "Сколько строк узора появится и сколько звёзд будет в последней?",
        "options": ["3 строки, 3 звезды", "3 строки, 5 звёзд", "4 строки, 7 звёзд"], "answer": 1,
        "explanation": (
            "Счётчик i успевает стать 0, 1, 2. Поэтому сначала печатается одна звезда, "
            "затем три и пять. Умножение строки повторяет её."
            if junior else
            "range(3) выдаёт индексы 0, 1 и 2. Выражение 1 + 2 * i задаёт длину очередной "
            "строки. При нуле повторений тело цикла не выполняется."
        ),
        "challenge": "Запишите значения i и ширину строки перед каждой печатью. "
                     "Что изменится, если остановить цикл перед первой печатью?",
    }

    def case(count, start, step, stop="", at=None):
        commands = [stop if i == at else "ещё" for i in range(count)] if stop else []
        inputs = [str(count), *commands]
        lines = count if at is None else at
        return {
            "label": f"Лимит {count}", "stdin": "\n".join(inputs) + "\n", "commands": commands,
            "expected_lines": ["*" * (start + step * i) for i in range(lines)],
        }

    if stage == "predict":
        example = case(3, 1, 2)
        del example["stdin"]
        step = _step(
            "Мысленно нарисуйте лесенку. На каждом круге появится ещё одна строка." if junior
            else "Подставьте все значения i из range(3) в выражение для ширины.",
            'for i in range(3):\n    print("*" * (1 + 2 * i))\n', [example],
        )
    elif stage == "practice":
        code = 'count = int(input())\nfor i in range(count):\n    print("*" * (1 + i))\n'
        step = _step(
            ("Сделайте лесенку шире. " if junior else "Измените шаг роста строки. ")
            + "При count повторах выведите столько же строк. В первой одна звезда, "
              "в каждой следующей на две больше. При count = 0 вывод пуст.",
            code, [case(n, 1, 2) for n in (4, 1, 0)], code.replace("1 + i", "1 + 2 * i"),
            ("Найдите выражение, которое определяет число звёзд.",
             "Умножьте i на шаг. Для первого i = 0 ширина всё равно останется равной 1."),
        )
    else:
        stride = 3 + variant % 5
        stop = ("стоп", "конец", "выход")[variant % 3]
        code = (
            'count = int(input())\nfor i in range(count):\n    command = input()\n'
            '    if command == "пауза":\n        break  # Выход из цикла до печати\n'
            '    print("*" * (2 + 2 * i))\n'
        )
        step = _step(
            ("Управляйте узором из меню. " if junior else "Настройте шаг и досрочное завершение. ")
            + f"На «ещё» печатайте строку. Начните с двух звёзд и каждый раз добавляйте по {stride}. "
              f"На «{stop}» завершите цикл сразу, без печати. Команд не больше count, при нуле их нет.",
            code, [case(4, 2, stride, stop), case(0, 2, stride, stop),
                   case(4, 2, stride, stop, 2), case(2, 2, stride, stop, 0)],
            code.replace("пауза", stop).replace("2 * i", f"{stride} * i"),
        )
    return prompt | step


def _function(stage, junior, variant):
    prompt = {
        "title": "Два коврика" if junior else "Два независимых вызова",
        "question": "Что вернут вызовы для квадратов со стороной 2 и 4 клетки?",
        "options": ["2 и 4", "4 и 4", "4 и 16"], "answer": 2,
        "explanation": (
            "Каждый вызов получает свой размер. Для первого коврика Python умножает 2 на 2, "
            "для следующего 4 на 4. return отдаёт число вызвавшему коду."
            if junior else
            "Параметр size — локальное имя, которое при каждом вызове получает новый аргумент. "
            "return передаёт значение вызывающему коду, а печатают его два внешних вызова print."
        ),
        "challenge": "Вызовите функцию дважды с одинаковыми аргументами. "
                     "Как на ответ повлияет сохранение итога в общей переменной между вызовами?",
    }
    if stage == "predict":
        step = _step(
            "У двух квадратных ковриков разные размеры. Посчитайте клетки в каждом." if junior
            else "Проследите, какое значение получит локальный параметр size при каждом вызове.",
            "def tiles(size):\n    return size * size\n\nprint(tiles(2))\nprint(tiles(4))\n",
            [_text("Площадь", "Стороны 2 и 4", "4\n16", "Посчитайте клетки в каждом квадрате.")],
        )
    else:
        practice = stage == "practice"
        gate = 1 + variant % 4
        if practice:
            action = ("Прямоугольному коврику нужны квадратные плитки. " if junior
                      else "Вычислите площадь прямоугольника. ")
            goal = "Верните число плиток, если в каждом ряду width плиток, а рядов height."
            formula, initial = "width * height", "width + height"
            sizes = [(2, 3), (4, 1), (1, 1), (2, 3)]
        else:
            action = ("Огородите площадку, оставив вход. " if junior
                      else "Вычислите длину ограды с проходом. ")
            goal = (f"Сложите длины всех четырёх сторон прямоугольника и оставьте один проём "
                    f"длиной {gate} м. Верните длину ограды в метрах.")
            formula, initial = f"2 * (width + height) - {gate}", "width * height"
            sizes = [(6 + variant % 17, 4), (5, 7), (8, 8), (6 + variant % 17, 4)]
        pairs = [([w, h], w * h if practice else 2 * (w + h) - gate) for w, h in sizes]
        header = "def measure(width, height):\n    return "
        step = _step(
            action + goal + " Функцию measure(width, height) вызовет помощник несколько раз. "
            "Каждый ответ должен быть целым числом. Верните его без печати.",
            header + initial + "\n", [_calls("measure", pairs)], header + formula + "\n",
            ("Сколько плиток нужно для двух рядов по три плитки?",
             "Используйте оба параметра в выражении после return. Знак умножения — *.") if practice else (),
        )
    return prompt | step


def _list(stage, junior, variant):
    prompt = {
        "title": "Ряд цветных плиток" if junior else "Индекс и длина списка",
        "question": "Какой номер цвета напечатает программа для row[2]?",
        "options": ["4", "8", "2"], "answer": 0,
        "explanation": (
            "Счёт мест начинается с нуля. У плиток с индексами 0, 1 и 2 цвета 2, 8 и 4."
            if junior else
            "Индекс 2 обозначает третий элемент. У списка длины len(row) допустимые неотрицательные "
            "индексы идут от 0 до len(row) − 1."
        ),
        "challenge": "Что вернёт row[-1] для ряда из одной плитки? "
                     "Список Python хранит ссылки на объекты. На экране индекс цвета пикселя "
                     "хранится в байте видеопамяти. Как перенести туда целый ряд?",
    }
    if stage == "predict":
        step = _step(
            "Цвет каждой плитки записан числом. Найдите плитку по индексу." if junior
            else "Свяжите порядковый номер плитки с индексом в списке.",
            "row = [2, 8, 4, 6]\nprint(row[2])\n",
            [_text("Цвет плитки", "[2, 8, 4, 6], индекс 2", "4", "Отсчитайте индекс с нуля.")],
        )
    elif stage == "practice":
        code = "def color_at(row, number):\n    return row[number]\n"
        pairs = [([[2, 8, 4], 1], 2), ([[3, 5, 7, 9], 3], 7), ([[4, 6], 2], 6), ([[8], 1], 8)]
        step = _step(
            ("Покупатель называет номер плитки, начиная с 1. " if junior
             else "Переведите порядковый номер, начинающийся с 1, в индекс. ")
            + "Исправьте color_at(row, number). Верните число из списка на месте number без печати. "
              "Номер всегда допустим, длина ряда меняется.",
            code, [_calls("color_at", pairs)], code.replace("[number]", "[number - 1]"),
            ("Какой индекс у самой первой плитки?", "От порядкового номера отнимите единицу внутри скобок []."),
        )
    else:
        last = variant % 2 == 0
        color = 10 + variant % 6
        edge = "последней" if last else "первой"
        code = "def paint(row):\n    row[0] = 0\n    return row\n"
        rows = [[1, 2, 3, 4], [6], [8, 7, 2, 9, 3], [9, 9]]
        pairs = [([row], row[:-1] + [color] if last else [color, *row[1:]]) for row in rows]
        index = "len(row) - 1" if last else "0"
        step = _step(
            ("Перекрасьте край ряда. " if junior else "Обработайте крайний элемент списка любой длины. ")
            + f"В paint(row) замените цвет только {edge} плитки на {color}. "
              "Верните весь ряд без печати. Длина, порядок и остальные цвета должны сохраниться. "
              "В ряду есть хотя бы одна плитка.",
            code, [_calls("paint", pairs)], code.replace("row[0] = 0", f"row[{index}] = {color}"),
        )
    return prompt | step


_BUILDERS = dict(zip(UNITS, (_message, _card, _dialog, _pattern, _function, _list), strict=True))


def spec(unit, track, stage, variant=0):
    """Вернуть новый набор данных. Эталоны и ожидания остаются на стороне проверяющего."""
    if unit not in UNITS or track not in ("junior", "adult"):
        raise LearningError("Неизвестный вводный опыт или маршрут.")
    if stage not in ("predict", "practice", "transfer"):
        raise LearningError("Неизвестный шаг опыта Python.")
    if type(variant) is not int or variant < 0:
        raise LearningError("Неверный номер варианта опыта Python.")
    data = _BUILDERS[unit](stage, track == "junior", variant)
    if stage == "practice":
        reason = {
            "python_01_start": "Второй print меняет вторую строку вывода. Первая строка остаётся прежней.",
            "python_02_values": "Количество постоянно, цена меняется. При каждой новой цене Python снова вычисляет произведение.",
            "python_03_conditions": "При >= граница 10 включена. Слова не попадут в int благодаря проверке выше.",
            "python_04_loops": "При i = 0 ширина равна 1. Каждый следующий i увеличивает её на две звезды.",
            "python_05_functions": "В каждом ряду width плиток, рядов height. Их произведение даёт число плиток.",
            "python_06_lists": "У первого места индекс 0, у второго 1. Поэтому от номера отнимаем единицу.",
        }
        data["hints"].append("Полный пример\n\n" + data["solution"] + "\n" + reason[unit])
    return {"unit_id": unit, **data}


def _row(label, before, after, ok, note):
    return {"label": label, "before": before, "after": after, "ok": ok, "note": "" if ok else note}


def _symbol(text, index):
    if index == len(text):
        return "Конец вывода"
    char = text[index]
    return {" ": "Пробел", "\n": "Перевод строки", "\t": "Табуляция"}.get(char, f"«{char}»")


def _difference(expected, actual):
    index = next((i for i, (a, b) in enumerate(zip(expected, actual)) if a != b),
                 min(len(expected), len(actual)))
    number = 1 + expected.count("\n", 0, index)
    column = index - expected.rfind("\n", 0, index)
    return _row(f"Строка {number}, знак {column}", _symbol(expected, index), _symbol(actual, index),
                False, "Первая разница. Слева ожидаемый знак, справа полученный.")


def _pattern_rows(case, output):
    expected = case["expected_lines"]
    lines = output.removesuffix("\n").split("\n", len(expected) + 1) if output else []
    commands = case["commands"]
    rows = []
    for i, line in enumerate(expected):
        command = f", «{commands[i]}»" if commands else ""
        actual = lines[i] if i < len(lines) else None
        rows.append(_row(case["label"], f"i = {i}{command}",
                         "Нет строки" if actual is None else actual or "Пустая строка",
                         actual == line, "Проверьте начальную ширину и прибавку звёзд в каждой строке."))
    end = len(expected)
    if not end or len(commands) > end or len(lines) > end:
        before = f"i = {end}, «{commands[end]}»" if len(commands) > end else "Лимит исчерпан"
        rows.append(_row(case["label"], before,
                         "Нет строки" if len(lines) <= end else lines[end] or "Пустая строка",
                         len(lines) <= end, "После выхода или при нуле повторений вывод должен быть пуст."))
    return rows


def _function_rows(case, report):
    name = case["name"]
    observed = report.get("function_results", {}).get(name, [])
    rows = []
    for i, (call, expected) in enumerate(zip(case["calls"], case["expected"], strict=True)):
        args = ", ".join(map(str, call["args"]))
        before = f"{name}({args})"
        if i >= len(observed):
            rows.append(_row(case["label"], before, "Нет вызова", False, f"Проверьте имя функции {name}."))
            continue
        item = observed[i]
        if "error" in item:
            error = item["error"].split(":", 1)[0]
            note = ("Выход за край списка. Проверьте индекс." if error == "IndexError"
                    else "Проверьте параметры функции и вычисление с этим набором значений.")
            rows.append(_row(case["label"], before, error, False, note))
            continue
        value = item.get("value")
        correct = type(value) is type(expected) and value == expected
        if isinstance(expected, list):
            correct = correct and all(type(color) is int for color in value)
            note = "Сравните длину, цвет нужной плитки и все остальные элементы."
        elif name == "color_at":
            note = "Сравните порядковый номер плитки с индексом."
        else:
            note = "Проверьте вычисление для этой пары размеров. Используйте данные текущего вызова."
        after = repr(value)
        if value is None:
            note = "Нет возвращённого значения. Проверьте строку с return."
        if item.get("output"):
            after += f"\nНапечатано {item['output']!r}"
            note = "Функция печатает текст. Верните результат через return без вызова print."
            correct = False
        rows.append(_row(f"Вызов {i + 1}", before, after, correct, note))
    if report.get("stdout"):
        rows.append(_row("Печать", "Запуск файла", report["stdout"], False,
                         "Уберите внешнюю печать. Функцию вызовет помощник."))
    return rows


def observe(case, report):
    """Сравнить конкретные результаты запуска. Прогноз не влияет на зачёт."""
    if "name" in case:
        return _function_rows(case, report)
    output = report["stdout"].replace("\r\n", "\n")
    if "expected_lines" in case:
        return _pattern_rows(case, output)
    expected = case["expected"]
    actual = output.removesuffix("\n")
    ok = output == expected if case.get("exact") else actual == expected.removesuffix("\n")
    after = actual or ("Пустая строка" if output else "Нет вывода")
    note = case["note"]
    if "fields" in case:
        fields = case["fields"]
        values = report.get("observed_globals", {})
        after = ", ".join(f"{key} = {values.get(key)!r}" for key in fields) + "\nВывод " + after
        for key, wanted in fields.items():
            if type(values.get(key)) is not int:
                ok, note = False, f"В {key} нужно целое число. Проверьте имя и кавычки."
                break
            if values[key] != wanted:
                ok = False
                note = ("Проверьте выражение для total." if key == "total"
                        else f"Сверьте {key} с данными карточки.")
                break
    rows = [_row(case["label"], case["before"], after, ok, note)]
    if case.get("exact") and not ok:
        rows.append(_difference(expected, output))
    return rows
