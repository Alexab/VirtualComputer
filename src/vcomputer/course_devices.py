"""Наблюдения за устройствами для обычных заданий 5–16 в дочернем процессе.

Данные читаются из памяти. Не требуется пользоваться конкретной функцией рисования.
Сохраняются только случаи расхождений, без копирования видеостраниц на каждом шаге.
"""

from .keyboard import KEY_DOWN, KEY_ENTER, KEY_LEFT, KEY_RIGHT, KEY_UP
from .memmap import (
    FONT8,
    MODE_GFX,
    MODE_TEXT,
    PAGES,
    PALETTE,
    SND_CH,
    SND_MASTER_VOL,
    TXT_FONT_H,
    VID_DRAW,
    VID_HEIGHT,
    VID_MODE,
    VID_SHOW,
    VID_WIDTH,
)
from .memory import rd16
from .mouse import BTN_LEFT, BTN_RIGHT


def result_with_rows(check, rows, frames, returncode=0):
    detail = "\n".join(f"{r['group']} · {r['location']}. Ожидалось {r['expected']}, получено {r['actual']}."
                       for r in rows[:20])
    return {
        "passed": not rows, "code": int(bool(rows)),
        "message": "Проверьте результат задания." if rows else check["success"],
        "details": detail, "diagnostics": rows[:20], "total_mismatches": len(rows),
        "returncode": returncode, "frames": frames,
    }


def record_runs(check, relative_script, source, deadline, digest):
    """Между запусками передаём только сохранённые байты score.txt.

    Новая копия исходников для каждой игры, никакие правки программы в ходе
    предыдущего запуска не влияют на следующий. Один общий срок проверки.
    """
    from .checking import _check_once, _prepare_pair, _time_limit

    name = check["name"]
    cases = []
    for data in check["cases"]:
        seed = data.get("before")
        cases.append(dict(check, input_case=data, input=f"{data['score']}\n", observe_case=True,
                          disk_file=name, disk_seed=None if seed is None else seed.encode("utf-8")))
    previous = None
    for index in range(0, len(cases), 2):
        pair = cases[index:index + 2]
        with _prepare_pair(pair, relative_script, source, deadline, digest) as workers:
            if workers is None:
                return _time_limit(pair[0])
            for case, worker in zip(pair, workers):
                data = case["input_case"]
                if data.get("resume"):
                    if worker is not None:
                        (worker[2] / "disk" / name).write_bytes(previous)
                    else:
                        case["disk_seed"] = previous
                report = _check_once(case, relative_script, source, deadline, digest, prepared=worker)
                if report["code"]:
                    report["passed"] = False
                    report["message"] = f"{data['label']}. " + report["message"]
                    return report
                previous = bytes(report["disk_bytes"]) if report["disk_bytes"] is not None else None
                wanted = str(data["expected"]).encode("ascii")
                if previous not in (wanted, wanted + b"\n", wanted + b"\r\n"):
                    actual = "нет файла" if previous is None else repr(previous[:80].decode("utf-8", "replace"))
                    row = {"group": "Рекорд на диске", "location": f"{name}, {data['label']}",
                               "expected": str(data["expected"]), "actual": actual}
                    return result_with_rows(check, [row], report["frames"])
    return result_with_rows(check, [], report["frames"])


def _game_steps():
    # Эталонные положения заданы независимо от кода игры ученика. Нажатие и
    # отпускание поступают в разные кадры, отпускание не двигает героя.
    initial = [(20, 20), (19, 20), (18, 20)]
    yield None, initial, 0, "исходная сцена"
    yield KEY_LEFT, initial, 0, "разворот в хвост запрещён"
    grown = [(21, 20), *initial]
    yield KEY_RIGHT, grown, 1, "вправо после запрета разворота, еда, рост и первое очко"
    for y in range(19, 5, -1):
        grown = [(21, y), *grown[:3]]
        yield KEY_UP, grown, 1, "поворот и движение вверх"
    yield KEY_UP, grown, 1, "столкновение со стеной"
    yield KEY_RIGHT, grown, 1, "после столкновения движение остановлено"
    yield KEY_ENTER, initial, 0, "перезапуск по Enter"
    yield KEY_UP, [(20, 19), (20, 20), (19, 20)], 0, "обычный ход, хвост уходит"
    yield KEY_RIGHT, [(21, 19), (20, 19), (20, 20)], 0, "поворот вправо"
    yield KEY_DOWN, [(21, 20), (21, 19), (20, 19), (20, 20)], 1, "еда после поворота"
    # Сначала освободить хвост. Первый в сценарии KEY_LEFT проверял только запрет разворота.
    yield KEY_DOWN, [(21, 21), (21, 20), (21, 19), (20, 19)], 1, "после еды хвост движется"
    yield KEY_LEFT, [(20, 21), (21, 21), (21, 20), (21, 19)], 1, "разрешённый поворот влево"


def _mouse_steps(transfer):
    a, b = (40, 30) if transfer else (12, 20)
    return [
        (a, b, True, 0, "движение без нажатия"),
        (0, b, False, BTN_LEFT, "нажатие вне экрана"),
        (0, b, True, BTN_LEFT, "нажатие у левой границы"),
        (a, b, True, BTN_LEFT, "нажатие в другой точке"),
        (a + 1, b, True, BTN_LEFT, "продолжение линии"),
        (a + 1, b, True, 0, "отпускание кнопки"),
        (a + 5, b, True, BTN_RIGHT, "правая кнопка"),
        (a + 6, b, False, BTN_RIGHT, "правая кнопка вне экрана"),
        (a + 7, b, True, 0, "сохранение рисунка после отпускания"),
    ]


class Observation:
    """События до чтения, состояние кадра после обработки команд устройств."""

    def __init__(self, machine, check):
        self.m = machine
        self.d = machine.data
        self.check = check
        self.kind = check["device"]
        self.rows = []
        self.frame = 0
        self.required = 0
        self.sound = []
        self.transfer = check["id"].endswith("_transfer")
        if self.kind == "palette":
            self.initial = bytes(self.d[PALETTE:PALETTE + 768])
        elif self.kind == "font":
            self.initial = bytes(self.d[FONT8:FONT8 + 2048])
        elif self.kind == "keyboard":
            self.positive = check["input_case"]["show"]
            if self.positive:
                # Событие нажатия уже подано раннером, отпускаем до первой строки main.py.
                self.m.keyboard.inject(check["input_case"]["code"], False)
                self.required = 7
        elif self.kind == "mouse":
            self.events = _mouse_steps(self.transfer)
            self.required = 1 + len(self.events)
            self.canvas = {}
            for x, y, *_ in self.events:
                for px, py in ((x, y), (x + 1, y), (max(0, x - 1), y), (x, y + 1)):
                    self.canvas[px, py] = check["background"]
        elif self.kind == "motion":
            self.required = check["steps"] + 1
        elif self.kind == "pages":
            self.required = len(check["frames"]) + 1
        elif self.kind == "game":
            self.steps = list(_game_steps())
            self.required = 1 + 2 * len(self.steps)
        if self.kind in ("sound", "keyboard", "mouse", "motion", "pages", "game"):
            self.original_tick = machine.tick
            machine.tick = self.tick

    def add(self, group, location, expected, actual):
        if len(self.rows) < 20:
            self.rows.append({"group": group, "location": str(location), "expected": str(expected), "actual": str(actual)})

    @property
    def width(self):
        return rd16(self.d, VID_WIDTH)

    @property
    def height(self):
        return rd16(self.d, VID_HEIGHT)

    def gfx(self):
        if self.d[VID_MODE] != MODE_GFX:
            self.add("Видеорежим", f"кадр {self.frame}", "MODE_GFX", self.d[VID_MODE])
            return False
        return True

    def color(self, x, y, page=None):
        if page is None:
            page = self.d[VID_SHOW] & 1
        addr = PAGES[page] + y * self.width + x
        if 0 <= x < self.width and 0 <= y < self.height and addr < len(self.d):
            return self.d[addr]
        return None

    def pixel(self, group, x, y, expected, label="", page=None):
        actual = self.color(x, y, page)
        if actual != expected:
            self.add(group, f"{label}({x}, {y})", f"цвет {expected}",
                     f"цвет {actual}" if actual is not None else "за экраном")

    def tick(self):
        if self.kind == "sound":
            self.sample_sound()
        self.original_tick()
        self.frame += 1
        if self.kind == "keyboard":
            self.keyboard()
        elif self.kind == "mouse":
            self.mouse()
        elif self.kind == "game":
            self.game()
        elif self.kind == "motion" and 2 <= self.frame <= self.required:
            self.motion()
        elif self.kind == "pages" and self.frame <= self.required:
            self.pages()

    def finish(self):
        if self.frame < self.required:
            label = f"нет снимка кадра {self.frame + 1}"
            if self.kind == "motion":
                label += f", шаг {max(0, self.frame - 1)}"
            self.add({"mouse": "Мышь", "keyboard": "Клавиатура"}.get(self.kind, "Движение"),
                     label, f"до кадра {self.required} включительно", f"выполнено кадров {self.frame}")
        if self.kind == "sound":
            self.sample_sound()
            self.check_sound()
        elif self.kind == "keyboard":
            self.keyboard(final=True)
        elif self.kind == "font":
            self.font()
        elif self.kind in ("palette", "points", "line", "sprite", "scene") and self.gfx():
            if self.kind == "palette":
                self.palette()
            elif self.kind == "line":
                self.line()
            elif self.kind == "sprite":
                self.sprite()
            elif self.kind == "scene":
                self.scene([(20, 20), (19, 20), (18, 20)], (50, 30), 0, "начало игры")
            else:
                for x, y, color in self.check["pixels"]:
                    self.pixel("Соседние точки", x, y, color)
        return self.rows

    def palette(self):
        i = self.check["index"]
        for x, expected in enumerate(self.check["indices"], 10):
            actual = self.color(x, 10)
            if actual != expected:
                self.add("Рисунок", f"пиксель ({x}, 10)", f"индекс {expected}", actual)
        for n in range(256):
            offset = 3 * n
            rgb = tuple(self.d[PALETTE + offset:PALETTE + offset + 3])
            wanted = tuple(self.check["rgb"]) if n == i else tuple(self.initial[offset:offset + 3])
            if rgb != wanted:
                self.add("Палитра" if n == i else "Сохраните соседние цвета",
                         f"индекс {n}, адрес {PALETTE + offset:#x}", f"RGB {wanted}", f"RGB {rgb}")

    def line(self):
        points = {(x, y): color for x, y, color in self.check["pixels"]}
        xs, ys = zip(*points)
        for y in range(min(ys) - 1, max(ys) + 2):
            for x in range(min(xs) - 1, max(xs) + 2):
                self.pixel("Отрезок" if (x, y) in points else "Фон у отрезка", x, y, points.get((x, y), 0))
        if "circle" in self.check:
            x, y, r, color = self.check["circle"]
            for dx, dy in ((r, 0), (0, r), (-r, 0), (0, -r)):
                self.pixel("Края окружности", x + dx, y + dy, color)
            self.pixel("Центр окружности", x, y, 0)

    def sprite_origin(self):
        return (self.width - 3, 40) if self.transfer else (20, 20)

    def sprite(self):
        x, y = self.sprite_origin()
        for dx, dy in ((1, 0), (0, 1), (1, 1), (2, 1), (0, 2), (2, 2)):
            self.pixel("Цветные точки спрайта", x + dx, y + dy, self.check["color"])
        for dx in (0, 2):
            self.pixel("Прозрачный фон", x + dx, y, 1)
        self.pixel("Прозрачный фон · белая звезда", x + 1, y + 2, 7)
        if self.transfer:
            for row in range(y + 1, y + 4):
                self.pixel("Отсечение за правым краем", 0, row, 1)

    def motion(self):
        if not self.gfx():
            return
        step = self.frame - 2
        x = 10 + self.check["speed"] * step
        label = f"шаг {step}, кадр {self.frame}, "
        self.pixel("Положение точки", x, 20, self.check["color"], label)
        start = PAGES[self.d[VID_SHOW] & 1] + 20 * self.width
        row = self.d[start:start + self.width]
        for pos, index in enumerate(row):
            if index != 0 and pos != x:
                self.pixel("Очистка следов", pos, 20, 0, label)
                break

    def pages(self):
        if not self.gfx():
            return
        index = self.frame - 2
        items = self.check["frames"]
        x, y = items[0]["x"], items[0]["y"]
        show, draw = (0, 0) if index < 0 else (index % 2, 1 - index % 2)
        label = f"кадр {self.frame}, после flip № {index + 1}" if index >= 0 else "после смены режима"
        actual = (self.d[VID_SHOW], self.d[VID_DRAW])
        if (show, draw) != actual:
            self.add("VID_SHOW и VID_DRAW", label, (show, draw), actual)
        for page in (0, 1):
            color = next((f["color"] for f in reversed(items[:index + 1]) if f["page"] == page), 0)
            self.pixel(f"Страница {page}", x, y, color, label + ", ", page)

    def keyboard(self, final=False):
        case = self.check["input_case"]
        expected = (1 + int(self.frame >= 3)) if self.positive else 0
        start = PAGES[self.d[VID_SHOW] & 1]
        size = min(self.width // 8 * (self.height // max(8, self.d[TXT_FONT_H])), 65536)
        text = "".join(chr(rd16(self.d, start + i * 4)) for i in range(size))
        phrase = self.check["expected"]
        actual = text.count(phrase)
        label = case["label"]
        if self.positive:
            label = {1: "быстрое нажатие и отпускание", 2: "отпускание", 3: "повторное нажатие",
                     4: "удержание", 5: "удержание"}.get(self.frame, "отпускание и отсутствие новых событий")
        if self.d[VID_MODE] != MODE_TEXT or actual != expected:
            self.add("Клавиатура", f"кадр {self.frame}, {label}", f"«{phrase}» на текстовом экране × {expected}",
                     f"сообщений {actual}" if self.d[VID_MODE] == MODE_TEXT else "графический экран")
        if not final and self.positive and self.frame in (2, 5):
            self.m.keyboard.inject(case["code"], self.frame == 2)

    def mouse(self):
        i = self.frame - 2
        if 0 <= i < len(self.events) and self.gfx():
            x, y, inside, button, reason = self.events[i]
            if inside and button == BTN_LEFT:
                self.canvas[x, y] = self.check["color"]
            if inside and button == BTN_RIGHT and self.transfer:
                self.canvas[x, y] = self.check["right"]
            for (px, py), value in self.canvas.items():
                self.pixel("Мышь", px, py, value, f"кадр {self.frame}, {reason}, ")
        if 0 <= i + 1 < len(self.events):
            x, y, inside, button, _ = self.events[i + 1]
            self.m.mouse.move(x, y, inside)
            self.m.mouse.button(BTN_LEFT, button == BTN_LEFT)
            self.m.mouse.button(BTN_RIGHT, button == BTN_RIGHT)

    def sample_sound(self):
        addr = SND_CH + 16 * self.check["channel"]
        if self.d[addr + 5] & 1:
            self.sound.append((rd16(self.d, addr), self.d[addr + 3], rd16(self.d, addr + 6),
                               self.d[addr + 2], self.d[SND_MASTER_VOL]))

    def check_sound(self):
        label = f"канал {self.check['channel']}"
        if not self.sound:
            self.add("Запуск звука", label, "включён хотя бы до одного кадра или в конце", "не включался")
            return
        expected = (self.check["frequency"], self.check["wave"], self.check["duration"])
        for tone in self.sound:
            if tone[:3] == expected and min(tone[3:]) > 0:
                return
        nearest = min(self.sound, key=lambda tone: sum(a != b for a, b in zip(tone, expected)))
        for field, a, b in zip(("Частота", "Форма волны", "Длительность"), nearest, expected):
            if a != b:
                self.add(field, label, b, a)
        if not min(nearest[3:]):
            self.add("Громкость", label, "громкость канала и общая громкость больше нуля", nearest[3:])

    def scene(self, snake, food, score, label):
        # Рамка от (5, 5) до (114, 84) включительно. Сравнение строк не
        # ограничивает рисунки за полем и проверяет каждое место внутри.
        if not self.gfx():
            return
        if self.width <= 114 or self.height <= 84:
            self.add("Размер поля", label, "видна рамка до (114, 84)", (self.width, self.height))
            return
        base = PAGES[self.d[VID_SHOW] & 1]
        for y in range(5, 85):
            row = bytearray([6] * 110 if y in (5, 84) else [6] + [0] * 108 + [6])
            if y == food[1]:
                row[food[0] - 5] = 8
            for x, sy in snake:
                if y == sy:
                    row[x - 5] = 11
            start = base + y * self.width + 5
            actual = self.d[start:start + 110]
            if row != actual:
                for i, wanted in enumerate(row):
                    if actual[i] != wanted:
                        self.pixel("Игровое поле", 5 + i, y, wanted, label + ", ")
                        break
                break
        if self.kind == "game":
            self.pixel("Счёт", 5, 3, 10 if score else 0, label + ", ")
            self.pixel("Счёт", 6, 3, 0, label + ", ")

    def game(self):
        if 2 <= self.frame <= self.required:
            _, body, score, label = self.steps[(self.frame - 2) // 2]
            self.scene(body, (24, 22) if score else (21, 20), score, f"кадр {self.frame}, {label}")
        if self.frame < self.required:
            key = self.steps[(self.frame - 1) // 2][0]
            if key is not None:
                self.m.keyboard.inject(key, self.frame % 2 == 1)

    def font(self):
        glyph, row = self.check["glyph"], self.check["row"]
        wanted = bytearray(self.initial)
        wanted[8 * glyph + row] = self.check["value"]
        if self.d[VID_MODE] != MODE_TEXT or self.d[TXT_FONT_H] != 8:
            self.add("Шрифт", "экран", "текстовый режим и vc.set_font(8)", "другая настройка")
        for i, ch in enumerate("AAB"):
            address = PAGES[self.d[VID_SHOW] & 1] + i * 4
            if rd16(self.d, address) != ord(ch):
                self.add("Текст", f"клетка ({i}, 0)", ch, chr(rd16(self.d, address)))
            fg, bg = self.d[address + 2:address + 4]
            if self.d[PALETTE + 3 * fg:PALETTE + 3 * fg + 3] == self.d[PALETTE + 3 * bg:PALETTE + 3 * bg + 3]:
                self.add("Видимость буквы", f"клетка ({i}, 0)", "разные цвета знака и фона", "цвета совпали")
        for i, expected in enumerate(wanted):
            actual = self.d[FONT8 + i]
            if actual != expected:
                group = "Глиф шрифта" if i == 8 * glyph + row else "Лишнее изменение шрифта"
                self.add(group, f"знак {i // 8}, строка {i % 8}", f"0x{expected:02X}", f"0x{actual:02X}")
