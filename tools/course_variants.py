"""Альтернативные решения и содержательные ошибки для аудита курса.

Данные заданы независимо от checks.toml. Каждая пара ошибок меняет один
наблюдаемый аспект программы. Исключение или тайм-аут не считаются отказом
по условию задания.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Variant:
    name: str
    code: str
    passed: bool


VC = "import vcomputer as vc\n"
GFX = VC + "vc.set_mode(vc.MODE_GFX)\n"


def _cases(correct, first, second):
    """Мутации с проверкой исходного фрагмента, чтобы не пропустить смену текста."""
    result = [Variant("другой способ", correct, True)]
    for label, before, after in (first, second):
        if before not in correct or before == after:
            raise ValueError(f"{label} — в примере нет фрагмента {before!r}")
        result.append(Variant(label, correct.replace(before, after), False))
    return result


def variants(ident, transfer=False):
    """Два вида задания одного блока могут иметь разные интерфейсы."""
    if ident == "python_01_start":
        phrase = "Сегодня я написал свою программу" if transfer else "Привет, Виртуальный компьютер"
        return _cases(f"message = {phrase!r}\nprint(message + '!')\n",
                      ("пунктуация", "'!'", "'.'"), ("лишняя строка", "print(", "print(0)\nprint("))
    if ident == "python_02_values":
        count = "int(input())" if transfer else "2 + 2"
        return _cases(f"price, count = int(input()), {count}\ntotal = count * price\nprint(total)\n",
                      ("сложение", " * ", " + "), ("готовый ответ", "count * price", "42" if transfer else "24"))
    if ident == "python_03_conditions":
        if transfer:
            return _cases("replies = {'да': 'Запускаем игру', 'нет': 'Выход'}\n"
                          "print(replies.get(input(), 'Повторите ответ'))\n",
                          ("любой ответ принимается", "Повторите ответ", "Запускаем игру"),
                          ("отказ запускает игру", "Выход", "Запускаем игру"))
        return _cases("replies = {'да': 'Продолжаем', 'может быть': 'Подумаем ещё немного'}\n"
                      "print(replies.get(input(), 'Попробуйте ещё раз'))\n",
                      ("эхо", "replies.get(input(), 'Попробуйте ещё раз')", "input()"),
                      ("две одинаковые ветви", "Подумаем ещё немного", "Продолжаем"))
    if ident == "python_04_loops":
        start = "int(input())" if transfer else "0"
        return _cases(f"i = {start}\nstop = int(input())\nwhile i < stop:\n    print(f'Шаг {{i}}')\n    i += 1\n",
                      ("лишний шаг", "i <", "i <="), ("пропуск", "i += 1", "i += 2"))
    if ident == "python_05_functions":
        name, expression = ("triple", "n+n+n") if transfer else ("double", "n+n")
        demo = "" if transfer else "value = double(6+6)\nprint(value)\n"
        return _cases(f"def {name}(n):\n    return {expression}\n" + demo,
                      ("постоянное значение", expression, "21" if transfer else "24"),
                      ("побочная печать", "    return", "    print(n)\n    return"))
    if ident == "python_06_lists":
        if transfer:
            return _cases("items = ['ключ', 'карта', 'фонарик', 'компас', 'фонарь']\n"
                          "def show(row):\n    for i in range(len(row)):\n        print(row[i])\nshow(items)\n",
                          ("всегда исходный ряд", "len(row)", "len(items)"),
                          ("перестановка", "'ключ', 'карта'", "'карта', 'ключ'"))
        return _cases("items = ['ключ', 'карта', 'фонарик']\nitems.append('компас')\nprint(*items, sep='\\n')\n",
                      ("в одну строку", ", sep='\\n'", ""), ("потерян предмет", "'карта', ", ""))
    if ident == "lesson_01_memory":
        x, y, letter, color = (4, 3, "К", 10) if transfer else (0, 0, "Ж", 11)
        return _cases(VC + f"p = vc.VIDEO0 + ({y} * vc.cols() + {x}) * 4\n"
                      f"vc.poke16(p, ord('{letter}'))\nvc.mem[p + 2] = {color}\n",
                      ("соседняя клетка", "vc.VIDEO0 +", "vc.VIDEO0 + 4 +"),
                      ("фон вместо цвета", "p + 2", "p + 3"))
    if ident == "lesson_02_symbols":
        body = """for i in range(h):
    row = '│' + ' ' * (w - 2) + '│'
    if i == 0:
        row = '┌' + '─' * (w - 2) + '┐'
    if i == h - 1:
        row = '└' + '─' * (w - 2) + '┘'
    for j, ch in enumerate(row):
        vc.put_char(x + j, y + i, ch)
"""
        if transfer:
            body = ("def frame(x,y,w,h):\n    " + body.rstrip().replace("\n", "\n    ")
                    + "\nframe(5,3,8,6)\n")
        else:
            body = "x, y, w, h = 2, 2, 12, 5\n" + body
        return _cases(VC + body, ("неверный угол", "┘", "┐"), ("не хватает стороны", "│", " "))
    if ident == "lesson_03_console":
        return _cases(VC + """from random import randint
number = randint(1, 100)
attempts = 0
for _ in range(10):
    line = vc.read_line()
    if line.isdecimal():
        attempts += 1
        if int(line) == number:
            vc.write('Попыток: ' + str(attempts))
            break
""", ("счёт с нуля", "attempts = 0", "attempts = -1"), ("нет числа", " + str(attempts)", ""))
    if ident == "lesson_04_pixel":
        x, y, color, width = (25, 19, 8, 256) if transfer else (10, 12, 11, 320)
        return _cases(VC + f"vc.set_mode(vc.MODE_GFX, {width}, 240)\n"
                      "w = vc.width()\nvc.mem[vc.VIDEO0 + 120*w + w//2] = vc.RED\n"
                      "vc.mem[vc.VIDEO0 + 100*w:vc.VIDEO0 + 101*w] = bytes([vc.YELLOW])*w\n"
                      f"p = vc.VIDEO0 + {y} * w + {x}\nvc.poke(p, {color})\n",
                      ("сдвиг на байт", "poke(p,", "poke(p + 1,"),
                      ("неверный цвет", f"p, {color}", "p, 2"))
    if ident == "lesson_05_palette":
        values, rgb = ([5, 11, 5], [240, 80, 40]) if transfer else ([12, 8, 12], [20, 180, 240])
        return _cases(GFX + f"points = {values}\nfor x in range(3):\n    vc.gfx.pixel(x+10,10,points[x])\n"
                      f"p = vc.PALETTE + 3 * points[0]\nvc.mem[p:p+3] = bytes({rgb})\n",
                      ("другой индекс рисунка", "points[x]", "2"),
                      ("перепутаны каналы", repr(rgb), repr(rgb[::-1])))
    if ident == "lesson_06_functions":
        if transfer:
            return _cases("def in_bounds(x,y,w,h):\n    return x in range(w) and y in range(h)\n",
                          ("правая граница", "range(w)", "range(w+1)"),
                          ("достаточно одной координаты", "and", "or"))
        return _cases(GFX + "def pixel_address(x,y,width):\n    row = width*y\n    return row+x\n"
                      "for x in range(10,13):\n    vc.gfx.pixel(x,10,x-2)\n",
                      ("потеря строки", "row+x", "x"), ("счёт с единицы", "row+x", "row+x+1"))
    if ident == "lesson_07_shapes":
        if transfer:
            return _cases(GFX + "for i in range(6):\n    vc.gfx.pixel(8-round(i*2/5),5+i,vc.RED)\n"
                          "vc.gfx.circle(100,60,20,vc.YELLOW)\n",
                          ("нет последней точки", "range(6)", "range(5)"),
                          ("закрашенный центр", "vc.YELLOW)", "vc.YELLOW,fill=True)"))
        return _cases(GFX + "for i in range(5):\n    vc.gfx.pixel(10+i,10+(i+1)//2,vc.RED)\n",
                      ("нет последней точки", "range(5)", "range(4)"),
                      ("округление вниз", "(i+1)", "i"))
    if ident == "lesson_08_sprites":
        pos = "vc.width()-3,40,12" if transfer else "20,20,11"
        return _cases(GFX + f"vc.gfx.clear(vc.DARK_BLUE)\nx,y,c = {pos}\nvc.gfx.pixel(x+1,y+2,vc.WHITE)\n"
                      "vc.vsync()\nfor j,row in enumerate(('010','111','101')):\n"
                      "    for i,bit in enumerate(row):\n        if bit == '1':\n            vc.gfx.pixel(x+i, y+j, c)\n",
                      ("непрозрачный фон", "bit == '1'", "bit"), ("сдвинутый спрайт", "x+i", "x+i+1"))
    if ident == "lesson_09_animation":
        step, color = (2, 11) if transfer else (1, 10)
        return _cases(GFX + f"x = 10\nfor _ in range(60):\n    vc.gfx.clear()\n    vc.gfx.pixel(x,20,{color})\n"
                      f"    x += {step}\n    vc.vsync()\n",
                      ("стоит на месте", f"+= {step}", "+= 0"), ("другая строка", "x,20", "x,21"))
    if ident == "lesson_10_pages":
        x, y, colors = (25, 22, [11, 10]*2) if transfer else (20, 20, [8, 12])
        return _cases(GFX + f"for color in {colors}:\n    vc.mem[vc.draw_page() + {y}*vc.width() + {x}] = color\n"
                      "    vc.flip()\n", ("не тот цвет", "= color", "= 0"),
                      ("соседняя клетка", "vc.draw_page()", "vc.draw_page()+1"))
    if ident == "lesson_11_keyboard":
        key, msg = ("KEY_D", "Шаг вправо") if transfer else ("KEY_SPACE", "Прыжок!")
        return _cases(VC + f"while vc.running():\n    event=vc.read_key()\n    while event:\n"
                      f"        if event == (vc.{key}, True):\n            vc.write({msg!r})\n"
                      "        event = vc.read_key()\n    vc.vsync()\n",
                      ("другая клавиша", key, "KEY_F"), ("при отпускании", ", True)", ", False)"))
    if ident == "lesson_12_mouse":
        right = "    elif vc.mouse_inside() and vc.mouse_down(vc.BTN_RIGHT):\n        vc.gfx.pixel(x,y,10)\n" if transfer else ""
        return _cases(GFX + f"vc.gfx.clear({int(transfer)})\nwhile vc.running():\n    x,y=vc.mouse_pos()\n"
                      f"    if vc.mouse_inside() and vc.mouse_down(vc.BTN_LEFT):\n        vc.gfx.pixel(x,y,{8 if transfer else 12})\n"
                      + right + "    vc.vsync()\n",
                      ("движение без нажатия", " and vc.mouse_down(vc.BTN_LEFT)", ""),
                      ("по соседству", "pixel(x,y", "pixel(x+1,y"))
    if ident == "lesson_13_sound":
        channel, freq, duration = (1, 440, 350) if transfer else (0, 660, 200)
        return _cases(VC + f"hz = 220 * {freq//220}\nvc.tone({channel}, hz, ms={duration}, wave=vc.SINE)\n",
                      ("другая волна", "vc.SINE", "vc.SQUARE"), ("другая частота", "220", "110"))
    if ident == "lesson_14_game":
        if transfer:
            return _cases("""import vcomputer as vc
vc.set_mode(vc.MODE_GFX)
keys = [vc.KEY_UP, vc.KEY_DOWN, vc.KEY_LEFT, vc.KEY_RIGHT]
delta = [(0, -1), (0, 1), (-1, 0), (1, 0)]
start = [(20, 20), (19, 20), (18, 20)]
targets = [(21, 20), (24, 22)]
body, points, stopped = start[:], 0, False
while vc.running():
    event = vc.read_key()
    if event == (vc.KEY_ENTER, True):
        body, points, stopped = start[:], 0, False
    elif event and event[1] and event[0] in keys and not stopped:
        dx, dy = delta[keys.index(event[0])]
        x = body[0][0] + dx
        y = body[0][1] + dy
        if (x, y) != body[1]:
            stopped = x in [5,114] or y in [5,84] or (x,y) in body[:-1]
            if not stopped:
                if (x, y) == targets[points % 2]:
                    points += 1
                else:
                    body = body[:-1]
                body = [(x,y)] + body
    vc.gfx.clear()
    vc.gfx.rect(5, 5, 110, 80, vc.LIGHT_GRAY)
    for x,y in body:
        vc.gfx.pixel(x, y, vc.GREEN)
    vc.gfx.pixel(*targets[points % 2], vc.RED)
    if points:
        vc.gfx.hline(5,3,points,vc.YELLOW)
    vc.vsync()
""", ("не начислено очко", "points += 1", "points += 0"),
                          ("без перезапуска", "vc.KEY_ENTER", "vc.KEY_SPACE"))
        return _cases(GFX + "vc.gfx.rect(5,5,110,80,6)\nvc.gfx.hline(18,20,3,11)\nvc.gfx.pixel(50,30,8)\n",
                      ("нет еды", "30,8", "30,0"), ("короткое тело", "20,3,11", "20,2,11"))
    if ident == "lesson_15_font":
        offset, bits = (66*8+4, 0x86) if transfer else (65*8, 0x7C)
        return _cases(VC + "vc.set_font(8)\nvc.write('AAB')\n" + f"p = vc.FONT8 + {offset}\nvc.poke(p, {bits:#010b})\n",
                      ("соседний глиф", "poke(p,", "poke(p+8,"),
                      ("сдвиг маски", f"{bits:#010b}", f"{bits >> 1}"))
    if ident == "lesson_16_files":
        if transfer:
            return _cases(VC + """current = int(vc.read_line())
name = 'score.txt'
data = vc.disk.load_text(name).strip() if vc.disk.exists(name) else ''
previous = int(data) if data.isdigit() else 0
if previous > current:
    current = previous
vc.disk.save_text(name, str(current) + '\\n')
""", ("потерян прежний рекорд", "current = previous", "pass"),
                          ("повреждённая запись", "else 0", "else 10"))
        return _cases(VC + "points = 120 // 2\nvc.disk.save_text('record.txt', 'рекорд=' + str(points*2) + '\\n')\n",
                      ("другое имя", ".txt", "2.txt"), ("лишний ноль", "points*2", "points*20"))
    if ident == "lesson_17_project":
        return _cases(GFX + """for step in range(120):
    x = 11 if vc.key_down(vc.KEY_SPACE) else 10
    vc.gfx.clear()
    vc.gfx.fill_rect(x, 10, 1, 1, vc.GREEN)
    vc.vsync()
""", ("невидимый пиксель", "vc.GREEN", "vc.BLACK"),
                      ("рисунок за экраном", "fill_rect(x,", "fill_rect(-1,"))
    return _lab_cases(ident, transfer)


def _lab_cases(ident, transfer):
    if ident == "lab_01_line":
        line = """def bresenham_line(x0, y0, x1, y1):
    dx, dy = x1 - x0, y1 - y0
    steps = max(abs(dx), abs(dy))
    if steps == 0:
        return [[x0, y0]]
    def offset(delta, i):
        rounded = (2 * abs(delta) * i + steps) // (2 * steps)
        return -rounded if delta < 0 else rounded
    return [[x0 + offset(dx, i), y0 + offset(dy, i)] for i in range(steps + 1)]
"""
        if transfer:
            return _cases(line + """def clipped_line(x0, y0, x1, y1, width, height):
    return [[x, y] for x, y in bresenham_line(x0, y0, x1, y1)
            if x in range(width) and y in range(height)]
""", ("потерян нулевой столбец", "range(width)", "range(1, width)"),
                          ("лишняя граница", "range(width) and y in range(height)",
                           "range(width + 1) and y in range(height + 1)"))
        return _cases(line, ("пропущен конец", "range(steps + 1)", "range(steps)"),
                      ("потеря направления", "-rounded if", "rounded if"))
    if ident == "lab_02_ring_buffer":
        if transfer:
            return _cases("""from collections import deque
def ring_overwrite_trace(values, capacity):
    queue = deque(values, maxlen=capacity)
    return list(queue)

def ring_state(operations, capacity):
    queue = deque(maxlen=capacity)
    removed = []
    head = 0
    for value in operations:
        if value == -1:
            if queue:
                removed.append(queue.popleft())
                head = (head + 1) % capacity
            else:
                removed.append(-1)
        else:
            if len(queue) == capacity:
                head = (head + 1) % capacity
            queue.append(value)
    cells = [-1] * capacity
    for offset, value in enumerate(queue):
        cells[(head + offset) % capacity] = value
    return [head, cells, list(queue), removed]
""", ("лишняя ячейка", "maxlen=capacity", "maxlen=capacity + 1"),
                          ("чтение в обратном порядке", "list(queue)", "list(reversed(queue))"))
        return _cases("""from collections import deque
def ring_trace(values, capacity):
    queue = deque()
    accepted, output = [], []
    for value in values:
        if len(queue) == capacity:
            accepted.append(False)
            output.append(queue.popleft())
        queue.append(value)
        accepted.append(True)
    while queue:
        output.append(queue.popleft())
    return [accepted, output, not queue]
""", ("потерян отказ", "accepted.append(False)", "pass"),
                      ("стек вместо очереди", "queue.popleft()", "queue.pop()"))
    if ident == "lab_03_rle":
        if transfer:
            return _cases("""from itertools import groupby
def encode_limited(values, max_run):
    result = []
    for value, group in groupby(values):
        left = len(list(group))
        while left > 0:
            size = min(max_run, left)
            result.extend([size, value])
            left -= size
    return result

def decode_runs(encoded):
    return [v for n, v in zip(encoded[::2], encoded[1::2]) for _ in range(n)]
""", ("превышен лимит", "min(max_run, left)", "left"),
                          ("остаток дополнен до полной серии", "min(max_run, left)", "max_run"))
        return _cases("""from itertools import groupby
def encode_runs(values):
    encoded = []
    for value, group in groupby(values):
        count = len(list(group))
        encoded.extend([count, value])
    return encoded

def decode_runs(encoded):
    decoded = []
    for count, value in zip(encoded[::2], encoded[1::2]):
        decoded.extend([value] * count)
    return decoded

def round_trip(values):
    encoded = encode_runs(values)
    return [encoded, decode_runs(encoded)]
""", ("перепутаны длина и значение", "[count, value]", "[value, count]"),
                      ("потерян байт серии", "* count", "* (count - 1)"))
    if ident == "lab_04_time_step":
        if transfer:
            return _cases("""def accumulate_steps(frame_ms, step_ms):
    elapsed = 0
    history = []
    for delta in frame_ms:
        elapsed += delta
        history.append([elapsed // step_ms, elapsed % step_ms])
    return history
""", ("отброшен остаток", "elapsed += delta", "elapsed = delta"),
                          ("шаг в начальный момент", "elapsed = 0", "elapsed = step_ms"))
        return _cases("""def distance_after_frames(speed, frames, fps):
    seconds = frames / fps
    return seconds * speed
""", ("фиксированная частота", "frames / fps", "frames / 60"),
                      ("отсчёт со второго кадра", "frames / fps", "(frames - 1) / fps"))
    if ident == "lab_05_pcm":
        samples = """from math import sin, tau
def make_samples(frequency, sample_rate, count):
    step = tau * frequency / sample_rate
    return [round(127 * sin(step * i)) for i in range(count)]
"""
        if transfer:
            return _cases(samples + """def mix_waves(freq1, freq2, sample_rate, count):
    left = make_samples(freq1, sample_rate, count)
    right = make_samples(freq2, sample_rate, count)
    return [round((a + b) / 2) for a, b in zip(left, right)]

def pcm_bytes(samples):
    return bytes(128 + sample for sample in samples)
""", ("потерян второй сигнал", "a + b", "a + a"),
                          ("сложение без нормировки", "(a + b) / 2", "a + b"))
        return _cases(samples, ("другая амплитуда", "127 *", "128 *"),
                      ("сдвиг фазы", "step * i", "step * (i + 1)"))
    if ident == "lab_06_vm":
        sub = "        elif op == 'SUB':\n            acc -= cells[arg]\n" if transfer else ""
        vm = """def run(program, memory):
    cells = list(memory)
    pc = acc = 0
    halted = False
    for _ in range(100):
        if pc not in range(len(program)):
            break
        op, *args = program[pc]
        pc += 1
        if op == 'HALT':
            halted = True
            break
        arg = args[0]
        if op == 'LOAD':
            acc = cells[arg]
        elif op == 'STORE':
            cells[arg] = acc
        elif op == 'ADD':
            acc += cells[arg]
""" + sub + """        elif op == 'JMP' or (op == 'JZ' and not acc):
            pc = arg
    return dict(memory=cells, pc=pc, acc=acc, halted=halted)
"""
        fault = (("сложение вместо вычитания", "acc -=", "acc +=") if transfer else
                 ("переход при ненулевом значении", "and not acc", "and acc"))
        return _cases(vm, fault, ("не учтена команда HALT", "halted = True", "halted = True\n            pc -= 1"))
    raise ValueError(f"Неизвестный блок курса — {ident}")
