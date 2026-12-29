"""Опыты с виртуальной платой. Схемы и проверки общие для Python и ассемблера."""

from copy import deepcopy

from . import lab
from .lab_guides import guide
from .learning.catalog import LearningError

LESSONS = {
    "lamp": "Бит и лампа", "traffic": "Светофор", "button": "Кнопка и лампа",
    "door": "Датчик двери", "edge": "Удержание и фронт", "bounce": "Дребезг контактов",
    "delay": "Две независимые реакции", "timer": "Таймер и опрос", "irq": "Таймер и прерывание",
    "adc": "АЦП и порог", "pwm": "Яркость и ШИМ", "uart": "Терминал UART",
    "spi": "Выбор индикатора SPI", "i2c": "Датчик I²C", "alarm": "Сигнализация",
    "free": "Своя схема",
}
_IMPORT = "import vcomputer as vc\n\n"
_MEM = _IMPORT + "m = vc.mem\n"
_WAIT = "    vc.vsync()\n"
_PINS = {f"P{i}" for i in range(8)}


def _circuit(parts, wires):
    modules = []
    for name, spec in parts.items():
        kind, params = (spec, {}) if isinstance(spec, str) else spec
        modules.append({"id": name, "type": kind, "version": 1, "params": params})
    return {"version": 1, "modules": modules, "wires": [list(wire) for wire in wires]}


def _case(label, inputs, checks, *, focus=None):
    """Каждая запись задаёт необходимые поля снимка по окончании такта."""
    assert len(inputs) == len(checks)
    return {"label": label, "inputs": inputs, "checks": checks, "focus": focus}


def _events(name, values):
    return [{name: value} if i == 0 or value != values[i - 1] else {} for i, value in enumerate(values)]


def _task(circuit, intro, instruction, quiz, explanation, hints, cases, solution, starter, *, build=False):
    initial = deepcopy(circuit)
    if build:
        initial["wires"].clear()
    question, answer, *options = quiz
    return {
        "intro": intro, "instruction": instruction, "code": starter, "solution": solution,
        "circuit": initial, "solution_circuit": circuit, "question": question,
        "options": options, "answer": answer, "explanation": explanation, "hints": list(hints),
        "cases": cases,
    }


def _lamp(t, asm):
    parts = {"lamp": "led"}
    wires = [("P0", "lamp.in")]
    if t:
        parts["lamp2"] = "led"
        wires.append(("P2", "lamp2.in"))
    circuit = _circuit(parts, wires)
    if asm:
        base = "LDI 1\nSTORE GPIO_DIR\nSTORE GPIO_OUT\n"
        if t:
            base += "WAIT\n"
        extra = "LOAD GPIO_DIR\nORI 4\nSTORE GPIO_DIR\nLOAD GPIO_OUT\nORI 4\nSTORE GPIO_OUT\n"
        solution = base + (extra if t else "") + "HALT\n"
        starter = (base if t else "LDI 1\nSTORE GPIO_DIR\nLDI 0\nSTORE GPIO_OUT\n") + "HALT\n"
    else:
        base = _MEM + "m[vc.GPIO_DIR] = 1\nm[vc.GPIO_OUT] = 1\n"
        if t:
            base += "vc.vsync()\n"
        extra = "m[vc.GPIO_DIR] |= 4\nm[vc.GPIO_OUT] |= 4\n"
        solution = base + (extra if t else "")
        starter = base if t else base.replace("OUT] = 1", "OUT] = 0")
    checks = [{"dir": 1, "out": 1, "in": 1, "modules.lamp": 1}]
    if t:
        checks[0]["modules.lamp2"] = 0
        checks.append({"dir": 5, "out": 5, "in": 5, "modules.lamp": 1, "modules.lamp2": 1})
    return _task(
        circuit, ("Зажгите лампу одним битом.", "Сопоставьте направление DIR, запись OUT и уровень на IN."),
        "В первом такте включите только P0. Во втором добавьте P2, сохранив P0. Другие выводы оставьте входами."
        if t else "Провод уже соединяет P0 с lamp.in. P0 настроен на выход. Измените записываемый в OUT "
                  "уровень с 0 на 1. Остальные биты оставьте нулевыми.",
        (("Сначала горит P0. Что будет с ним после записи 4 вместо всего байта OUT?",
          1, "Останется включён", "Погаснет", "Будет мигать") if t else
         ("Что увидит P0, если DIR = 1 и OUT = 0?", 0, "0, лампа погашена", "1, лампа горит")),
        "Запись 4 оставляет в OUT только бит P2. Примените ИЛИ к прежнему значению, чтобы сохранить P0."
        if t else "Бит справа управляет P0. В DIR единица назначает выход. В OUT она подаёт высокий уровень. "
                  "Проверьте IN и саму лампу. Изменение DIR без записи в OUT не зажигает её.",
        ("Сравните последний бит в двух регистрах.", "Чтобы зажечь лампу на выходе, нужен высокий уровень."),
        [_case("Уровни после записи", [{} for _ in checks], checks)], solution, starter,
    )


def _traffic(t, asm):
    a, b = (2, 0) if t else (0, 2)
    circuit = _circuit({"light": "traffic", "pilot": "led"},
                       [(f"P{a}", "light.red"), ("P1", "light.yellow"),
                        (f"P{b}", "light.green"), ("P7", "pilot.in")])
    seq = [1 << a, 2, 1 << b, (1 << a) | 2]
    if asm:
        start = "LDI 135\nSTORE GPIO_DIR\nLDI 128\nSTORE GPIO_OUT\n"

        def program(values):
            return start + "WAIT\n".join(f"LOAD GPIO_OUT\nANDI 248\nORI {n}\nSTORE GPIO_OUT\n" for n in values) + "HALT\n"
    else:
        start = _MEM + "m[vc.GPIO_DIR] = 135\nm[vc.GPIO_OUT] = 128\n"

        def program(values):
            return (start + f"for mask in {values}:\n"
                    "    m[vc.GPIO_OUT] = (m[vc.GPIO_OUT] & 248) | mask\n" + _WAIT)
    checks = [{"modules.light": lights, "modules.pilot": 1, "out": 128 | mask, "dir": 135}
              for mask, lights in zip(seq, (1, 2, 4, 3), strict=True)]
    return _task(
        circuit, ("Задайте четыре сигнала светофора.", "Управляйте младшими битами, сохраняя значение P7."),
        ("Теперь красный провод на P2, зелёный на P0. " if t else
         "Красный соединён с P0, жёлтый с P1, зелёный с P2. ") +
        "За четыре такта покажите красный, жёлтый, зелёный, затем красный с жёлтым. Лампа P7 горит всё время.",
        (("При новой проводке какой огонь включает младший бит OUT?",
          2, "Красный", "Жёлтый", "Зелёный") if t else
         ("Какие огни загорятся вместе, если включить P0 и P1?",
          1, "Красный и зелёный", "Красный и жёлтый", "Только жёлтый")),
        ("Красный теперь на P2, жёлтый на P1, зелёный на P0. "
         if t else "Красный и жёлтый включаются битами P0 и P1. ") +
        "Бит P7 нужен на каждом такте. Маска 248 сохраняет его, очищая три младших бита.",
        ("Найдите четвёртую маску.", "Для одновременного сигнала объедините маски двух цветов."),
        [_case("Четыре фазы", [{} for _ in seq], checks)], program(seq), program([1, 2, 4, 3 if t else 0]),
    )


def _switch_program(asm, source, lamp, inverted):
    if asm:
        test = f"XORI {source}\n" if inverted else ""
        return (f"LDI {lamp}\nSTORE GPIO_DIR\nloop: LOAD GPIO_IN\nANDI {source}\n" + test +
                f"JZ write\nLDI {lamp}\nwrite: STORE GPIO_OUT\nWAIT\nJMP loop\n")
    compare = " == 0" if inverted else " != 0"
    return (_MEM + f"m[vc.GPIO_DIR] = {lamp}\nwhile True:\n"
            f"    active = (m[vc.GPIO_IN] & {source}){compare}\n"
            f"    m[vc.GPIO_OUT] = {lamp} if active else 0\n" + _WAIT)


def _switch(t, asm, door):
    name = "door" if door else "button"
    source, target = (1, 4) if t and not door else (2, 5)
    input_mask, output_mask = 1 << source, 1 << target
    inverted = door and t
    circuit = _circuit({name: name, "lamp": "led"},
                       [(f"{name}.out", f"P{source}"), (f"P{target}", "lamp.in")])
    solution = _switch_program(asm, input_mask, output_mask, inverted)
    cases = []
    for label, levels in (("Короткое удержание", [0, 1, 1, 0, 1]),
                          ("Другое удержание", [1, 0, 0, 1, 1, 1, 0])):
        checks = []
        for state in levels:
            line = state ^ int(door)
            lamp = line ^ int(inverted)
            checks.append({"dir": output_mask, f"pins.P{source}": line,
                           "out": lamp << target, "modules.lamp": lamp})
        cases.append(_case(label, _events(name, levels), checks))
    if door:
        return _task(
            circuit, ("Дверь использует обратный сигнал.", "Различите логическое открытие и электрический уровень."),
            "Открытая дверь даёт 0 на P2, закрытая — 1. " +
            ("Зажигайте лампу P5 при открывании и гасите при закрывании."
             if t else "Сделайте индикатор закрытой двери. Лампа P5 горит при закрытой двери и гаснет при открытии."),
            (("Дверь снова закрыли. Какой уровень у P2 и что должна сделать новая программа?",
              1, "0, погасить лампу", "1, погасить лампу", "1, зажечь лампу") if t else
             ("Дверь открыта. Что прочитает прежняя программа кнопки на P2?", 0, "0", "1")),
            "Команда открыть дверь равна 1, но на проводе при этом 0. У неподключённого входа IN тоже 0. "
            "Проверьте бит P2 в GPIO_CONNECTED. У соединённого контакта он равен 1.",
            ("Сопоставьте состояние двери с уровнем P2.", "Для закрытой двери выделенный бит P2 ненулевой."),
            cases, solution, _switch_program(asm, input_mask, output_mask, not inverted),
        )
    correction = ("Исправьте маску чтения GPIO_IN, направление GPIO_DIR и значение GPIO_OUT для включения лампы."
                  if t else "Проверьте маску чтения GPIO_IN в заготовке.")
    return _task(
        circuit, ("Соедините кнопку с компьютером, компьютер с лампой.",
                  "Соберите два независимых соединения через вход и выход GPIO."),
        f"Соедините button.out с P{source}, а P{target} с lamp.in. Лампа горит только пока кнопка нажата. "
        f"Назначьте выходом лишь контакт лампы. Остальные биты OUT оставьте нулевыми. {correction}",
        ((f"Кнопка на P{source} остаётся нажатой три такта. Как должна вести себя лампа P{target}?",
          0, "Гореть три такта", "Зажечься лишь на один такт", "Мигать") if t else
         ((f"Программа каждый такт повторяет уровень P{source} на P{target}. "
           "Что произойдёт с лампой после отпускания кнопки?"), 1,
          "Лампа продолжит гореть", "К концу следующего такта лампа погаснет")),
        f"P{source} и P{target} занимают разные биты. По биту {source} в GPIO_IN узнаём, нажата ли кнопка. "
        f"Чтобы зажечь лампу, ставим единицу в бит {target} регистра GPIO_OUT. Запись нуля гасит лампу.",
        (f"Проверьте два провода. P{source} читает кнопку, P{target} управляет лампой.",
         f"Для входа P{source} используйте маску {input_mask}. Для выхода P{target} нужна маска {output_mask}."),
        cases, solution, _switch_program(asm, 0, 0 if t else output_mask, False), build=True,
    )


def _edge(t, asm):
    circuit = _circuit({"button": "button", "lamp": "led"}, [("button.out", "P2"), ("P5", "lamp.in")])
    if asm:
        branch = "LOAD previous\n" if t else "LOAD current\n"
        solution = (
            "LDI 32\nSTORE GPIO_DIR\n"
            "loop: LOAD GPIO_IN\nANDI 4\nSTORE current\nSUB previous\nJZ done\n" + branch +
            "JZ done\nLOAD GPIO_OUT\nXORI 32\nSTORE GPIO_OUT\n"
            "done: LOAD current\nSTORE previous\nWAIT\nJMP loop\n"
            "current: .byte 0\nprevious: .byte 0\n"
        )
        starter = (solution.replace("LOAD previous\n", "LOAD current\n") if t else
                   solution.replace("SUB previous\nJZ done\n", ""))
    else:
        test = "previous and not current" if t else "current and not previous"
        solution = (
            _MEM + "m[vc.GPIO_DIR] = 32\nprevious = 0\nwhile True:\n"
            "    current = m[vc.GPIO_IN] & 4\n"
            f"    if {test}:\n        m[vc.GPIO_OUT] ^= 32\n"
            "    previous = current\n" + _WAIT
        )
        starter = solution.replace(test, "current and not previous" if t else "current")
    cases = []
    for label, levels in (("Удержание", [0, 1, 1, 1, 0, 1]), ("Начало с нажатия", [1, 0, 0, 1, 0, 0])):
        checks, lamp = [], 0
        for previous, value in zip([0, *levels[:-1]], levels):
            if previous != value and value == int(not t):
                lamp ^= 1
            checks.append({"pins.P2": value, "modules.lamp": lamp, "dir": 32})
        cases.append(_case(label, _events("button", levels), checks))
    return _task(
        circuit, ("Удерживайте кнопку и следите за лампой.", "Отделите уровень сигнала от его фронта."),
        "Кнопка P2 переключает лампу P5 один раз при " + ("отпускании." if t else "нажатии.") +
        " До первого такта кнопка отпущена. Направление остальных выводов оставьте входным.",
        (("Сколько отпусканий в последовательности 0, 1, 1, 1, 0, 1?", 0, "Одно", "Два", "Четыре") if t else
         ("Сколько нажатий в последовательности 0, 1, 1, 1, 0, 1?", 1, "Одно", "Два", "Четыре")),
        "Сравните нынешний бит и сохранённый previous. Переход 0 → 1 означает нажатие, 1 → 0 — отпускание. "
        "Сначала проверьте переход, затем запомните новое значение для следующего такта.",
        ("Удержание даёт несколько единиц подряд.", "Пропустите переключение, если current и previous равны."),
        cases, solution, starter,
    )


def _bounce(t, asm):
    circuit = _circuit({"button": "button", "lamp": "led"}, [("button.out", "P2"), ("P5", "lamp.in")])
    ticks = 4 if t else 3
    if asm:
        solution = (
            "LDI 32\nSTORE GPIO_DIR\n"
            "loop: LOAD GPIO_IN\nANDI 4\nSTORE current\nSUB stable\nJZ reset\n"
            "LOAD count\nADD one\nSTORE count\nSUB limit\nJZ accept\nJMP done\n"
            "accept: LOAD current\nSTORE stable\nJZ reset\nLOAD GPIO_OUT\nXORI 32\nSTORE GPIO_OUT\n"
            "reset: LDI 0\nSTORE count\ndone: WAIT\nJMP loop\n"
            f"limit: .byte {ticks}\none: .byte 1\ncount: .byte 0\ncurrent: .byte 0\nstable: .byte 0\n"
        )
        starter = solution.replace(f"limit: .byte {ticks}", "limit: .byte 1")
        if t:
            starter = starter.replace("JZ reset", "JZ done", 1)
    else:
        solution = (
            _MEM + "m[vc.GPIO_DIR] = 32\nstable = count = 0\nwhile True:\n"
            "    current = m[vc.GPIO_IN] & 4\n"
            "    count = count + 1 if current != stable else 0\n"
            f"    if count == {ticks}:\n"
            "        stable = current\n        count = 0\n"
            "        if stable:\n            m[vc.GPIO_OUT] ^= 32\n" + _WAIT
        )
        starter = solution.replace(f"count == {ticks}", "count == 1")
        if t:
            starter = starter.replace("else 0", "else count")
    cases = []
    for label, levels in (("Помеха в начале", [1, 0, 1, 1, 1, 1, 1]),
                          ("Два нажатия", [0, 1, 1, 0] + [1] * 4 + [0] * 4 + [1] * 4),
                          ("Краткое отпускание", [1] * 4 + [0] * (ticks - 1) + [1] * 4)):
        checks, on, stable = [], 0, 0
        for i, current in enumerate(levels):
            if i + 1 >= ticks and levels[i + 1 - ticks:i + 1] == [current] * ticks and current != stable:
                stable = current
                on ^= stable
            checks.append({"pins.P2": current, "modules.lamp": on, "dir": 32})
        cases.append(_case(label, _events("button", levels), checks))
    return _task(
        circuit, ("Уберите ложные нажатия кнопки.", "Отфильтруйте дребезг с задержкой в несколько тактов."),
        f"Примите новое состояние P2 после {ticks} одинаковых показаний подряд. При подтверждённом нажатии "
        "переключите лампу P5. Отпускание подтверждайте тем же правилом. Изначально кнопка отпущена. " +
        ("Восстановите сброс счётчика при помехе и установите новый предел." if t else "Выберите предел счётчика."),
        (("Какое нажатие подтвердит фильтр на входе 1, 0, 1, 1, 1?", 2,
          "Первую единицу", "Последние три единицы", "Пока никакое") if t else
         ("На каком отсчёте подтвердится нажатие в ряду 1, 0, 1, 1, 1, 1?", 1, "На третьем", "На пятом", "На шестом")),
        "При возврате к принятому уровню начните отсчёт заново. "
        f"Между первым и последним из {ticks} отсчётов проходит {(ticks - 1) * lab.TICK_MS} мс.",
        ("Считайте показания подряд, включая первое.", "Сравните count с длиной непрерывной серии."),
        cases, solution, starter,
    )


def _period(asm, ms, repeat):
    mode = 2 if repeat else 1
    if asm:
        return (f"LDI {ms % 256}\nSTORE TIMER_PERIOD\nLDI {ms // 256}\nSTORE TIMER_PERIOD + 1\n"
                f"LDI {mode}\nSTORE TIMER_CTRL\n")
    return f"vc.poke16(vc.TIMER_PERIOD, {ms})\nm[vc.TIMER_CTRL] = {mode}\n"


def _delay(t, asm):
    ms = 1000 if t else 2000
    when = 430 if t else 700
    circuit = _circuit({"lamp": "led", "button": "button", "pilot": "led"},
                       [("P0", "lamp.in"), ("button.out", "P1"), ("P2", "pilot.in")])
    if asm:
        solution = (
            "LDI 5\nSTORE GPIO_DIR\nLDI 1\nSTORE GPIO_OUT\n" + _period(True, ms, False) +
            "loop: LOAD TIMER_PENDING\nJZ button\nLDI 1\nSTORE TIMER_ACK\n"
            "LOAD GPIO_OUT\nANDI 254\nSTORE GPIO_OUT\n"
            "button: LOAD GPIO_IN\nANDI 2\nJZ off\nLOAD GPIO_OUT\nORI 4\nJMP write\n"
            "off: LOAD GPIO_OUT\nANDI 251\nwrite: STORE GPIO_OUT\nWAIT\nJMP loop\n"
        )
        starter = solution.replace("JZ button", "JZ done").replace("WAIT", "done: WAIT")
    else:
        solution = (
            _MEM + "m[vc.GPIO_DIR] = 5\nm[vc.GPIO_OUT] = 1\n" + _period(False, ms, False) +
            "while True:\n"
            "    if m[vc.TIMER_PENDING]:\n        m[vc.TIMER_ACK] = 1\n        m[vc.GPIO_OUT] &= 254\n"
            "    if m[vc.GPIO_IN] & 2:\n        m[vc.GPIO_OUT] |= 4\n"
            "    else:\n        m[vc.GPIO_OUT] &= 251\n" + _WAIT
        )
        starter = solution.replace("if m[vc.GPIO_IN] & 2:", "if m[vc.TIMER_PENDING] and m[vc.GPIO_IN] & 2:")
    if t:
        starter = starter.replace(_period(asm, ms, False), _period(asm, 2000, False))
    cases = []
    end = ms // lab.TICK_MS
    for press in (when // lab.TICK_MS, end - 1):
        inputs = [{} for _ in range(end + 3)]
        inputs[press] = {"button": 1}
        inputs[press + 3] = {"button": 0}
        checks = [{"modules.lamp": int(i < end), "modules.pilot": int(press <= i < press + 3),
                   "dir": 5, "timer.period": ms, "timer.pending": int(i == end - 1),
                   "timer.periodic": False} for i in range(len(inputs))]
        label = "Кнопка в середине отсчёта" if press == when // lab.TICK_MS else "Кнопка перед истечением"
        cases.append(_case(label, inputs, checks, focus=[0, press, press + 3, end - 1, end, end + 1]))
    return _task(
        circuit, ("Следите сразу за двумя лампами.", "Обслуживайте ввод во время однократного отсчёта."),
        f"В момент 0 включите P0 на {ms} мс. По событию погасите и подтвердите таймер. "
        f"Лампа P2 повторяет состояние кнопки P1 даже во время отсчёта. Первое нажатие в {when} мс. "
        "В таблице слева время чтения входа, справа результат через 10 мс. " +
        ("Измените и длительность отсчёта." if t else "Не пропускайте чтение кнопки между событиями таймера."),
        ((f"Кнопку нажали в {when} мс. Что должно быть на снимке в {when + lab.TICK_MS} мс?", 2,
          "Горит только P2", "Горит только P0", "Горят обе лампы") if t else
         ("Если во время отсчёта нажать кнопку, когда должен загореться P2?", 0,
          "На ближайшем снимке", "Только после срабатывания таймера")),
        f"В {ms} мс появляется событие. На снимке в {ms + lab.TICK_MS} мс уже виден результат обработки. "
        "Программа гасит P0 и подтверждает событие записью 1 в ACK. Кнопку нужно читать на каждом шаге.",
        ("Проверьте кнопку до истечения времени.", "Перейдите к чтению кнопки и при нуле в TIMER_PENDING."),
        cases, solution, starter,
    )



def _timer(t, asm, irq):
    ms = (500 if irq else 100) if t else 250
    duration = 2000
    events = duration // ms
    circuit = _circuit({f"lamp{i}": "led" for i in range(5)}, [(f"P{i}", f"lamp{i}.in") for i in range(5)])
    if asm:
        start = "LDI 31\nSTORE GPIO_DIR\n" + _period(True, ms, True)
        count = "LOAD GPIO_OUT\nADD one\nSTORE GPIO_OUT\nLDI 1\nSTORE TIMER_ACK\n"
        if irq:
            start += ("LDI lo(service)\nSTORE TIMER_VECTOR\nLDI hi(service)\nSTORE TIMER_VECTOR + 1\n"
                      "LDI bank(service)\nSTORE TIMER_VECTOR + 2\nLDI 1\nSTORE TIMER_MASK\n")
            solution = start + "loop: WAIT\nJMP loop\nservice:\n" + count + "IRET\none: .byte 1\n"
            starter = (solution.replace("LDI 1\nSTORE TIMER_ACK\nIRET", "WAIT\nJMP loop") if t else
                       solution.replace("LDI 1\nSTORE TIMER_MASK", "LDI 0\nSTORE TIMER_MASK"))
        else:
            solution = (start + "loop: LOAD TIMER_PENDING\nJZ done\n" + count +
                        "done: WAIT\nJMP loop\none: .byte 1\n")
            starter = solution.replace("STORE TIMER_ACK\n", "")
    else:
        solution = (
            _MEM + "m[vc.GPIO_DIR] = 31\n" + _period(False, ms, True) +
            "while True:\n    if m[vc.TIMER_PENDING]:\n        m[vc.GPIO_OUT] = (m[vc.GPIO_OUT] + 1) % 256\n"
            "        m[vc.TIMER_ACK] = 1\n" + _WAIT
        )
        starter = solution.replace("        m[vc.TIMER_ACK] = 1\n", "")
    if t and not irq:
        starter = starter.replace(_period(asm, ms, True), _period(asm, 250, True))
    step = ms // lab.TICK_MS
    checks = []
    end = duration // lab.TICK_MS
    for i in range(end + 1):
        pending = int((i + 1) % step == 0)
        fields = {"timer.period": ms, "timer.periodic": True, "dir": 31}
        if irq:
            count = i // step
            fields.update({"cpu.interrupt.enter": count, "cpu.interrupt.repeat": 0,
                           "cpu.interrupt.ack": count, "cpu.interrupt.iret": count})
        fields.update({"timer.pending": pending, "timer.irq": bool(irq and pending), "out": (i // step) % 256})
        checks.append(fields)
    cases = [_case("События таймера", [{} for _ in checks], checks,
                   focus=[0, step - 1, step, step + 1, end - 2, end - 1, end])]
    if irq:
        actor = ("Закончите обработчик. Подтвердите событие и вернитесь к прерванной команде вместо WAIT и JMP."
                 if t else "Разрешите прерывание таймера. До IRET подтвердите событие записью 1 в TIMER_ACK.")
    else:
        actor = ("Измените период. " if t else "") + (
            "Читайте TIMER_PENDING каждый такт. После подсчёта подтвердите событие записью 1 в TIMER_ACK.")
    pair = (("Посмотрите, как программа прерывается по сигналу.", "Проверьте маску и возврат из обработчика IRQ.")
            if irq else ("Считайте сигналы таймера по пяти лампам.", "Разделите время события и время обработки."))
    hints = ((f"На отметке {ms} мс проверьте, есть ли событие и разрешён ли вход в обработчик.",
              "Если событие есть, а входа нет, сравните TIMER_MASK с разрешающим значением 1.")
             if irq else (f"После {ms} мс проследите за TIMER_PENDING. Почему одно событие видно несколько тактов?",
                          "Подтвердите событие после увеличения GPIO_OUT, пока такт ещё не завершён."))
    wrap = ("ADD оставляет в A младшие восемь битов суммы." if asm else
            "В Python остаток от деления на 256 удерживает результат в пределах одного байта.")
    choices = (events - 1, events + 1, events) if t else (events - 1, events, events + 1)
    return _task(
        circuit, pair, f"Таймер срабатывает каждые {ms} мс. {actor} "
        "Счётчик GPIO_OUT начинается с нуля. За каждое событие прибавляйте 1, после 255 вернитесь к 0. "
        "Лампы P0–P4 показывают пять младших битов. P5–P7 оставьте входами.",
        ((f"Первое событие появится через {ms} мс. Сколько событий даст таймер к {duration} мс "
          "включительно?"), choices.index(events), *map(str, choices)),
        f"За {duration} мс проходит {events} периодов по {ms} мс. Последнее событие появится на границе "
        f"{duration} мс. Его обработку увидите в снимке за {duration + lab.TICK_MS} мс. "
        "При счёте от 31 к 32 все пять ламп гаснут, но GPIO_OUT содержит 32. "
        f"{wrap} " + ("TIMER_VECTOR указывает адрес обработчика. IRET восстанавливает PC, A и маску прерываний. "
                      "Без подтверждения процессор снова войдёт в обработчик." if irq else
                      "Без подтверждения программа повторно посчитает то же событие."),
        hints, cases, solution, starter,
    )


def _analog(t, asm, pwm):
    circuit = _circuit({"knob": "knob", "lamp": "led"}, [("knob.out", "A0"), ("P0", "lamp.in")])
    turn = [0, 499, 500, 1000, 535, 450, 435, 499, 560, 570, 0]
    if t and not pwm:
        # В обе стороны пересекаем все четыре границы зоны памяти, начиная внутри неё.
        turn = [500, 435, 439, 500, 561, 565, 561, 500, 439, 435, 499, 1000, 0]
    checks = []
    lamp = 0
    for value in turn:
        adc = (value * 255 + 500) // 1000
        if pwm:
            duty = 255 - adc if t else adc
            checks.append({"adc": adc, "pwm.enabled": True, "pwm.duty": duty, "pwm.pin": 0,
                           "brightness.lamp": duty, "pwm.period": 10,
                           "high_us": (duty * 10000 + 127) // 255})
        else:
            if not t:
                lamp = int(adc >= 128)
            elif adc < 112 or adc >= 144:
                lamp = int(adc < 112)
            checks.append({"adc": adc, "modules.lamp": lamp, "dir": 1})
    cases = [_case("Поворот ручки", _events("knob", turn), checks)]
    if pwm:
        if asm:
            invert = "XORI 255\n" if t else ""
            solution = ("LDI 1\nSTORE GPIO_DIR\nSTORE PWM_CTRL\nLDI 0\nSTORE PWM_PIN\n"
                        "loop: LOAD ADC_VALUE\n" + invert + "STORE PWM_DUTY\nWAIT\nJMP loop\n")
            starter = (solution.replace("XORI 255\n", "") if t else
                       solution.replace("LOAD ADC_VALUE", "LDI 128"))
        else:
            duty = "255 - m[vc.ADC_VALUE]" if t else "m[vc.ADC_VALUE]"
            solution = (_MEM + "m[vc.GPIO_DIR] = 1\nm[vc.PWM_PIN] = 0\nm[vc.PWM_CTRL] = 1\n"
                        f"while True:\n    m[vc.PWM_DUTY] = {duty}\n" + _WAIT)
            starter = solution.replace(duty, "m[vc.ADC_VALUE]" if t else "128")
        return _task(
            circuit, ("Управляйте яркостью лампы поворотом ручки.", "Сопоставьте долю импульса с кодом АЦП."),
            "Используйте P0 и заданный при сбросе период ШИМ 10 мс. Меняйте PWM_DUTY каждый такт. " +
            ("Обратите шкалу яркости. При минимуме ручки лампа горит постоянно, при максимуме свет гаснет. "
             "Между ними яркость равномерно убывает с каждым шагом кода АЦП." if t else
             "Меньше код АЦП — меньше яркость. Передайте этот код без преобразования."),
            (("При обратной шкале повернули ручку от минимума к середине. Как изменится импульс?",
              0, "Станет короче", "Станет длиннее", "Не изменится") if t else
             ("При значении 128 как долго горит лампа за период в 10 мс?", 1, "1 мс", "Примерно 5 мс", "10 мс")),
            "При 0 импульсов нет, при 255 сигнал постоянно высокий. Между этими крайностями выход включён "
            "долю PWM_DUTY / 255 каждого периода. Сравните мгновенный уровень и усреднённую яркость.",
            ("Сейчас яркость постоянна.", "Читайте ADC_VALUE перед записью в PWM_DUTY."),
            cases, solution, starter,
        )
    if asm:
        guard = ("LOAD ADC_VALUE\nANDI 240\nSUB low\nJZ done\nLOAD ADC_VALUE\nANDI 240\n"
                 "SUB high\nJZ done\n") if t else ""
        reverse = "XORI 128\n" if t else ""
        solution = (
            "LDI 1\nSTORE GPIO_DIR\nloop:\n" + guard +
            "LOAD ADC_VALUE\nANDI 128\n" + reverse + "JZ write\nLDI 1\n"
            "write: STORE GPIO_OUT\ndone: WAIT\nJMP loop\n"
            + ("low: .byte 112\nhigh: .byte 128\n" if t else "")
        )
        starter = solution.replace(guard, "") if t else solution.replace("ANDI 128", "ANDI 1")
    else:
        init = _MEM + "m[vc.GPIO_DIR] = 1\nwhile True:\n    value = m[vc.ADC_VALUE]\n"
        solution = init + (
            "    if value < 112:\n        m[vc.GPIO_OUT] = 1\n"
            "    elif value >= 144:\n        m[vc.GPIO_OUT] = 0\n" if t else
            "    m[vc.GPIO_OUT] = int(value >= 128)\n"
        ) + _WAIT
        starter = init + "    m[vc.GPIO_OUT] = int(value < 128)\n" + _WAIT
    return _task(
        circuit, ("Сделайте лампу указателем положения ручки.", "Примените порог к цифровому результату АЦП."),
        "Чтобы получить код АЦП, умножьте положение ручки A0 на 255 и разделите на 1000. "
        "Округлите до ближайшего целого, ровно половину округляйте вверх. Например, 250 даёт 63,75, то есть 64. " +
        ("Пусть лампа P0 загорается при коде < 112 и гаснет при коде ≥ 144. Между порогами сохраните "
         "прошлое состояние. Начните с погашенной лампы." if t else
         "Зажигайте лампу P0 при коде не меньше 128, гасите при меньшем. Другие контакты — входы."),
        (("Лампа горит при коде 111. Что будет при переходе к 128?", 2, "Погаснет", "Замигает", "Останется гореть")
         if t else ("Какой код даст половина хода ручки (500)?", 1, "127", "128", "500")),
        "Преобразователь округляет значение положение × 255 / 1000 до ближайшего целого, половину вверх. "
        "Старший бит равен 1 у чисел от 128 до 255. Два разных порога устраняют мигание у границы.",
        ("Проверьте код при 499 и 500.", "В Python сравните с 128. На ассемблере выделите старший бит маской 128."),
        cases, solution, starter,
    )


def _uart(t, asm):
    parts = {"term": "uart"}
    wires = [("term.tx", "UART_RX"), ("term.rx", "UART_TX")]
    cases = []
    if t:
        parts["door"] = "door"
        wires.append(("door.out", "P2"))
        if asm:
            solution = (
                "loop: LOAD GPIO_IN\nANDI 4\nSTORE current\nJZ opened\nJMP done\n"
                "opened: LOAD previous\nJZ done\nLDI 10\nSTORE UART_TX\nLDI 1\nSTORE UART_CTRL\n"
                "done: LOAD current\nSTORE previous\nWAIT\nJMP loop\ncurrent: .byte 0\nprevious: .byte 4\n"
            )
            starter = solution.replace("LOAD previous\nJZ done\n", "")
        else:
            solution = (_MEM + "opened = False\nwhile True:\n"
                        "    now = not (m[vc.GPIO_IN] & 4)\n"
                        "    if now and not opened:\n        m[vc.UART_TX] = 10\n        m[vc.UART_CTRL] = 1\n"
                        "    opened = now\n" + _WAIT)
            starter = solution.replace("now and not opened", "now")
        for label, levels in (("Удержание двери", [0, 1, 1, 0, 1, 1, 1, 0]), ("Два открытия", [1, 0, 0, 0, 1, 0])):
            checks, waiting, sent = [], [], []
            for tick, (previous, level) in enumerate(zip([0, *levels[:-1]], levels), start=1):
                if level and not previous:
                    waiting.append(10)
                if waiting and tick % 2 == 0:
                    sent.append(waiting.pop(0))
                checks.append({"uart.sent": sent.copy(), "uart.tx_queue": waiting.copy(), "pins.P2": 1 - level})
            cases.append(_case(label, _events("door", levels), checks))
        instruction = ("При каждом открывании двери на P2 передавайте терминалу один байт 10. У открытой двери "
                       "уровень 0, при старте считайте дверь закрытой. Пока дверь открыта, байт не повторяйте. "
                       "Запишите число в UART_TX и команду 1 в UART_CTRL. Терминал забирает один байт "
                       "по окончании каждого второго такта.")
    else:
        if asm:
            solution = (
                "pause: WAIT\nLOAD count\nSUB one\nSTORE count\nJZ read\nJMP pause\n"
                "read: LDI 6\nSTORE UART_CTRL\n"
                "loop: WAIT\nLOAD UART_STATUS\nANDI 32\nJZ done\n"
                "LOAD UART_RX\nSTORE UART_TX\nLDI 3\nSTORE UART_CTRL\nJMP loop\n"
                "done: WAIT\nJMP done\ncount: .byte 17\none: .byte 1\n"
            )
            starter = solution.replace("LOAD UART_STATUS\nANDI 32", "LOAD UART_RX")
        else:
            solution = (_MEM + "for _ in range(17):\n    vc.vsync()\n"
                        "m[vc.UART_CTRL] = 6\nvc.vsync()\n"
                        "while m[vc.UART_STATUS] & 32:\n    m[vc.UART_TX] = m[vc.UART_RX]\n"
                        "    m[vc.UART_CTRL] = 3\n    vc.vsync()\n"
                        "while True:\n    vc.vsync()\n")
            starter = solution.replace("m[vc.UART_STATUS] & 32", "m[vc.UART_RX]")
        for incoming in ([7, 0, 8], [7, 0, *range(2, 16), 99], [0, 8, 1]):
            data = incoming[:16]
            checks = []
            for tick in range(1, 19 + 2 * len(data)):
                if tick <= 17:
                    checks.append({"uart.rx_count": min(tick, len(data)), "uart.sent": [],
                                   "uart.status": 7 if tick > 16 and len(incoming) > 16 else 3})
                else:
                    n = tick - 18
                    checks.append({"uart.rx": data[n] if n < len(data) else 0,
                                   "uart.status": 35 if n + 1 < len(data) else 34 if n < len(data) else 18,
                                   "uart.sent": data[:n // 2], "uart.tx_queue": data[n // 2:n]})
            inputs = [{"term": value} for value in incoming] + [{} for _ in range(len(checks) - len(incoming))]
            label = "Переполнение" if len(incoming) > 16 else "Эхо " + ", ".join(map(str, incoming))
            cases.append(_case(label, inputs, checks, focus=[0, 15, 16, 17, 18, 19, len(checks) - 1]))
        instruction = ("Сначала верните терминалу 7, 0, 8. Копите входящие байты 17 тактов. На 18-м прочитайте "
                       "первый и сбросьте флаг переполнения командой 6. Каждым следующим тактом передавайте прочитанный "
                       "байт и читайте новый командой 3. После пустого чтения прекратите передачу. "
                       "Терминал забирает по байту каждые два такта. В длинном ряду 17-й байт не помещается.")
    return _task(
        _circuit(parts, wires), ("Передайте сообщение по одному байту.", "Различите очередь, данные и статус UART."),
        instruction,
        (("Дверь открыли один раз и держали открытой три такта. Сколько байтов нужно отправить?",
          0, "Один", "Два", "Три") if t else
         ("Что означает нулевой байт при установленном бите 5 UART_STATUS?", 1, "Очередь пуста", "Прочитан байт 0")),
        ("Открытие — это смена уровня с 1 на 0. Повторный ноль не добавляет байт. "
         "Сравните очередь отправки после нечётного такта и получение терминалом после чётного." if t else
         "Входная очередь вмещает 16 байтов. Следующий теряется, а бит 2 отмечает переполнение. "
         "Бит 5 подтверждает чтение даже для нулевого байта, бит 4 означает отсутствие данных. "
         "Маски команды 1, 2 и 4 задают отправку, чтение и сброс ошибки."),
        ("Проверьте, где программа остановилась при передаче нуля.",
         "После чтения проверьте UART_STATUS с маской 32 вместо содержимого UART_RX."),
        cases, solution, starter,
    )


def _spi(t, asm):
    parts = {"first": "spi", "second": "spi"}
    wires = [(f"{name}.{pin}", f"SPI_{pin.upper()}") for name in parts for pin in ("mosi", "sck", "miso")]
    wires.extend([("first.cs", "SPI_CS0"), ("second.cs", "SPI_CS1")])
    mask = 2 if t else 1
    values = [165, 90] if t else [165]
    if asm:
        transfers = [f"LDI {mask}\nSTORE SPI_SELECT\nWAIT\nLDI {byte}\nSTORE SPI_TX\nLDI 1\nSTORE SPI_CTRL\n"
                     "WAIT\nLDI 0\nSTORE SPI_SELECT\n" for byte in values]
        solution = "WAIT\n".join(transfers) + "HALT\n"
        starter = solution.replace(f"LDI {mask}\nSTORE SPI_SELECT", f"LDI {3-mask}\nSTORE SPI_SELECT")
    else:
        transfers = [f"m[vc.SPI_SELECT] = {mask}\nvc.vsync()\nm[vc.SPI_TX] = {byte}\n"
                     "m[vc.SPI_CTRL] = 1\nvc.vsync()\nm[vc.SPI_SELECT] = 0\n" for byte in values]
        solution = _MEM + "vc.vsync()\n".join(transfers)
        starter = solution.replace(f"SELECT] = {mask}", f"SELECT] = {3-mask}")
    lights = {"modules.first": 0, "modules.second": 0}
    target = "modules.second" if t else "modules.first"
    checks = []
    for byte in values:
        checks.append({"spi.select": mask, **lights})
        previous = lights[target]
        lights[target] = byte
        checks.append({"spi.select": mask, "spi.status": 5, "spi.rx": previous, **lights})
        checks.append({"spi.select": 0, **lights})
    return _task(
        _circuit(parts, wires), ("Адресуйте байт нужному индикатору.", "Разделите выбор SPI и передачу данных."),
        ("Соедините mosi, sck и miso обоих модулей с SPI_MOSI, SPI_SCK и SPI_MISO. "
         "Соедините first.cs с SPI_CS0 и second.cs с SPI_CS1. "
         "На втором индикаторе покажите 165, затем 90. Выполните два обмена по три такта. "
         if t else "На первом индикаторе покажите 165 за три такта. ") +
        "Для каждого обмена выберите прибор, передайте байт и снимите выбор. Другой индикатор оставьте погашенным.",
        (("До обмена в индикаторе 165. По MOSI отправили 90. Что придёт по MISO?",
          1, "90", "165", "Ничего") if t else
         ("По какой линии принимаем прежнее значение индикатора?", 2, "SCK", "MOSI", "MISO")),
        "Сначала задайте выбор на отдельном такте. Передача по MOSI запускается командой 1. "
        "По MISO возвращается прежний байт. Статус 5 складывается из признаков передачи (1) и ответа (4).",
        ("Сравните бит выбора и контакт cs.", "Для CS0 установите младший бит SPI_SELECT. Завершите такт."),
        [_case("Выбор и передача", [{} for _ in checks], checks)], solution, starter, build=t,
    )


def _i2c(t, asm):
    parts = {"sensor": ("i2c", {"address": 64})}
    if t:
        parts["other"] = ("i2c", {"address": 65})
    wires = [(f"{name}.{pin}", f"I2C_{pin.upper()}") for name in parts for pin in ("sda", "scl")]
    addr = 65 if t else 64
    if asm:
        solution = (f"LDI {addr}\nSTORE I2C_ADDR\nLDI 0\nSTORE I2C_FIELD\n"
                    "loop: LDI 1\nSTORE I2C_CTRL\nWAIT\nLOAD I2C_DATA\nSTORE GPIO_OUT\nJMP loop\n")
        starter = solution.replace("LDI 0\nSTORE I2C_FIELD", "LDI 1\nSTORE I2C_FIELD")
    else:
        solution = (_MEM + f"m[vc.I2C_ADDR] = {addr}\nm[vc.I2C_FIELD] = 0\nwhile True:\n"
                    "    m[vc.I2C_CTRL] = 1\n    vc.vsync()\n    m[vc.GPIO_OUT] = m[vc.I2C_DATA]\n")
        starter = solution.replace("FIELD] = 0", "FIELD] = 1")
    if t:
        starter = starter.replace("LDI 65\n", "LDI 64\n") if asm else starter.replace("ADDR] = 65", "ADDR] = 64")
    inputs = [{"sensor": n} for n in [12, 0, 33, 99, 12]]
    if t:
        for i, n in enumerate([8, 77, 255, 0, 8]):
            inputs[i]["other"] = n
    values = [event["other" if t else "sensor"] for event in inputs]
    checks = [{"i2c.status": 1, "request.address": addr, "request.field": 0, "i2c.data": n, "dir": 0, "out": prev}
              for n, prev in zip(values, [0, *values[:-1]])]
    return _task(
        _circuit(parts, wires), ("Прочитайте показания датчика по адресу.", "Разберите адрес и поле на общей шине I²C."),
        ("Подключите sda и scl обоих датчиков к I2C_SDA и I2C_SCL. Прочитайте other. "
         if t else "Прочитайте sensor. ") +
        "Выберите адрес прибора по его настройкам и запрашивайте показание каждый такт командой 1. "
        "В начале следующего такта перепишите ответ в GPIO_OUT. Оставьте все контакты GPIO входами.",
        (("Данные равны 0, статус равен 1. Что это значит?", 1, "Прибор молчит", "Датчик вернул ноль") if t else
         ("Когда можно прочитать ответ после команды запроса?", 0, "В начале следующего такта", "Сразу до ожидания")),
        "На общей шине отвечает прибор с выбранным адресом. Поля показания и версии различаются. "
        "Статус 1 означает ответ, 2 — отсутствие подтверждения, 4 — конфликт адресов. Нуль может быть данными. "
        "При DIR = 0 запись OUT не задаёт уровень на проводах.",
        ("Сравните значение датчика с ответом на каждом шаге.", "Если ответ всегда 1, проверьте номер поля I2C_FIELD."),
        [_case("Запрос и ответ", inputs, checks)], solution, starter, build=t,
    )


def _alarm(t, asm):
    sensor = 4 if t else 2
    source = 1 << sensor
    circuit = _circuit({"door": ("door", {"active": int(t)}), "lamp": "led", "button": "button", "pilot": "led"},
                       [("door.out", f"P{sensor}"), ("lamp.in", "P0"), ("button.out", "P1"), ("pilot.in", "P3")])
    if asm:
        invert = "" if t else f"XORI {source}\n"
        solution = (
            "LDI 9\nSTORE GPIO_DIR\n"
            "loop: LOAD TIMER_PENDING\nJZ check\nLDI 1\nSTORE TIMER_ACK\n"
            "LOAD GPIO_OUT\nANDI 254\nSTORE GPIO_OUT\n"
            f"check: LOAD GPIO_IN\nANDI {source}\n" + invert + "STORE current\nJZ pilot\n"
            "LOAD previous\nJZ start\nJMP pilot\n"
            "start: LOAD GPIO_OUT\nORI 1\nSTORE GPIO_OUT\n" + _period(True, 2000, False) +
            "pilot: LOAD GPIO_IN\nANDI 2\nJZ off\nLOAD GPIO_OUT\nORI 8\nJMP write\n"
            "off: LOAD GPIO_OUT\nANDI 247\nwrite: STORE GPIO_OUT\n"
            "LOAD current\nSTORE previous\nWAIT\nJMP loop\nprevious: .byte 0\ncurrent: .byte 0\n"
        )
        starter = (solution.replace("ANDI 16\n", "ANDI 4\nXORI 4\n") if t else
                   solution.replace("LOAD previous\nJZ start\nJMP pilot\n", ""))
    else:
        solution = (
            _MEM + "m[vc.GPIO_DIR] = 9\nprevious = False\nwhile True:\n"
            "    if m[vc.TIMER_PENDING]:\n        m[vc.TIMER_ACK] = 1\n        m[vc.GPIO_OUT] &= 254\n"
            f"    opened = (m[vc.GPIO_IN] & {source}) {'!=' if t else '=='} 0\n"
            "    if opened and not previous:\n        m[vc.GPIO_OUT] |= 1\n"
            "        vc.poke16(vc.TIMER_PERIOD, 2000)\n        m[vc.TIMER_CTRL] = 1\n"
            "    if m[vc.GPIO_IN] & 2:\n        m[vc.GPIO_OUT] |= 8\n"
            "    else:\n        m[vc.GPIO_OUT] &= 247\n    previous = opened\n" + _WAIT
        )
        starter = (solution.replace("& 16) != 0", "& 4) == 0") if t else
                   solution.replace("opened and not previous", "opened"))
    cases = []
    for label, changes, until in (
        ("Новое открытие", {0: {"door": 1}, 40: {"door": 0}, 70: {"button": 1}, 80: {"button": 0},
                            150: {"door": 1}, 349: {"button": 1}, 351: {"button": 0}}, 350),
        ("Удержание", {2: {"button": 1}, 9: {"door": 1}, 11: {"button": 0}, 210: {"button": 1}}, 209),
        ("Открытие точно в срок", {0: {"door": 1}, 50: {"door": 0}, 199: {"button": 1},
                                200: {"door": 1}, 201: {"button": 0}}, 400),
    ):
        inputs = [changes.get(i, {}) for i in range(until + 3)]
        checks, door, pilot, stop = [], 0, 0, 0
        for i, events in enumerate(inputs):
            if events.get("door") and not door:
                stop = i + 200
            door = events.get("door", door)
            pilot = events.get("button", pilot)
            light = int(i < stop)
            checks.append({"modules.door": door ^ (1 - int(t)), "modules.lamp": light, "modules.pilot": pilot,
                           "dir_count": 2, "out_count": light + pilot})
        cases.append(_case(label, inputs, checks, focus=[0, *changes, until - 2, until - 1, until, until + 1]))
    return _task(
        circuit, ("Соберите свет у двери и независимый дежурный индикатор.",
                  "Реализуйте перезапускаемую задержку и независимый канал управления."),
        "Подключите door.out, button.out, lamp.in и pilot.in к четырём разным выводам. " +
        ("Открытая дверь теперь даёт 1 на P4. " if t else "Открытая дверь даёт 0. Для неё выберите вывод кроме P4. ") +
        "Заготовка рассчитана на P2, P1, P0 и P3 соответственно. Меняйте выводы вместе с программой. "
        "Считайте дверь сначала закрытой. При каждом открытии включайте lamp на 2000 мс с этого момента. "
        "Удержание не продлевает срок. При совпадении нового открытия со сроком свет остаётся включённым ещё 2000 мс. "
        "Состояние pilot повторяет кнопку, остальные выходы не трогайте. Слева в таблице момент чтения входов. "
        "Объясните отдельно, где в коде и байтах задаётся время.",
        (("Открыли в 0 мс, закрыли в 500 мс и открыли снова в 2000 мс. Каков новый срок?",
          0, "4000 мс", "2000 мс", "2500 мс") if t else
         ("Дверь открыли в 0 мс, закрыли в 400 мс и открыли в 1500 мс. Когда истечёт отсчёт?",
          2, "В 2000 мс", "В 2400 мс", "В 3500 мс")),
        "Сравнение с предыдущим состоянием обнаруживает новое открытие. Таймер выставляет событие к сроку, "
        "а программа даёт команду погасить lamp. Сравните срабатывание и гашение на диаграмме. "
        "Для портфолио объясните путь от контакта двери до изменения лампы и способ найти ошибку. "
        "Для углубления передайте число открытий терминалу и повторите одну часть на втором языке.",
        ("Если дверь открыта долго, проверьте, как часто перезапускается таймер.",
         "Запускайте отсчёт только при открытой двери и нуле в previous."),
        cases, solution, starter, build=True,
    )


def _alarm_wiring(t, circuit):
    unused = {"door.out", "button.out", "lamp.in", "pilot.in"}
    pins = set()
    for a, b in circuit["wires"]:
        pin, contact = (a, b) if a in _PINS else (b, a)
        if pin not in _PINS or pin in pins or contact not in unused:
            return "Для каждого из четырёх контактов выберите отдельный вывод P0–P7."
        if contact == "door.out" and (pin == "P4") != t:
            return "Подключите дверь к P4." if t else "Оставьте P4 для следующего опыта с дверью."
        pins.add(pin)
        unused.remove(contact)
    if unused:
        return "Выберите свободные выводы для контактов " + ", ".join(sorted(unused)) + "."
    return ""


def _free(t, asm):
    code = "loop: WAIT\nJMP loop\n" if asm else _MEM + "while True:\n" + _WAIT
    return _task(
        _circuit({}, []), ("Выберите устройства для своей идеи.", "Спроектируйте собственную схему и протокол опыта."),
        "Начните с пустой схемы или откройте копию работы из портфолио. Соедините контакты и запустите программу. "
        "Перед изменением схемы остановите выполнение. Автоматической оценки здесь нет.",
        ("", None),
        "Сравните ожидаемый и наблюдаемый сигнал. Сохраните объяснение с проектом.",
        (), [], code, code,
    )


_BUILDERS = {"lamp": _lamp, "traffic": _traffic, "button": lambda t, a: _switch(t, a, False),
             "door": lambda t, a: _switch(t, a, True), "edge": _edge, "bounce": _bounce, "delay": _delay,
             "timer": lambda t, a: _timer(t, a, False), "irq": lambda t, a: _timer(t, a, True),
             "adc": lambda t, a: _analog(t, a, False), "pwm": lambda t, a: _analog(t, a, True),
             "uart": _uart, "spi": _spi, "i2c": _i2c, "alarm": _alarm, "free": _free}


def version(uid):
    """До явной версионности проверки стенда считаются первой редакцией."""
    if uid == "irq":
        return 3
    return 2 if uid in ("button", "timer", "adc", "pwm", "uart", "spi", "i2c", "alarm") else 1


def spec(uid, track, stage, language):
    if uid not in LESSONS or track not in ("junior", "adult"):
        raise LearningError("Неизвестный опыт или маршрут лаборатории.")
    if language not in ("python", "asm") or (uid == "irq" and language != "asm"):
        raise LearningError("Для этого опыта выберите доступный язык.")
    if stage not in ("practice", "transfer") or (uid == "free" and stage != "practice"):
        raise LearningError("Для этого опыта нет такого этапа.")
    task = _BUILDERS[uid](stage == "transfer", language == "asm")
    task["title"] = LESSONS[uid]
    task["version"] = version(uid)
    task["forecast_version"] = 2
    task.update(guide(uid, stage == "transfer", language == "asm", track == "adult", task["code"] + task["solution"]))
    task["instruction"] = task.pop("intro")[int(track == "adult")] + " " + task["instruction"]
    if stage == "practice" and uid != "free":
        wires = "\n".join(f"{a} ↔ {b}" for a, b in task["solution_circuit"]["wires"])
        task["hints"].append("Полный пример\n\n" + wires + "\n\n" + task["solution"] + "\n" + task["explanation"])
    else:
        task["hints"] = []
    return task


def _probe(board, circuit):
    """Проверить компоненты на отдельной плате до запуска ученической программы."""
    for wire in circuit["wires"]:
        pin, contact = sorted(wire, key=lambda x: x not in _PINS)
        if pin not in _PINS:
            continue
        name, signal = contact.split(".")
        mask = 1 << int(pin[1])
        board.reset()
        for state in (0, 1):
            if signal == "out":
                board.apply({name: int(state == board.params[name]["active"])})
                correct = bool(board.memory[lab.GPIO_IN] & mask) == state
            else:
                board.memory[lab.GPIO_DIR] = mask
                board.memory[lab.GPIO_OUT] = mask * state
                board.tick()
                correct = board.pins[contact] == state
            if not correct or board.issues:
                return f"Сигнал не проходит между {pin} и {contact}. Проверьте соединение и направление."
    return ""


def validate(uid, stage, circuit):
    """До запуска проверить состав, независимые линии и способность каждого соединения передавать сигнал."""
    try:
        board = lab.Board(bytearray(256), circuit)
    except lab.LabError as exc:
        return str(exc)
    if uid == "free":
        return ""
    try:
        sample = spec(uid, "junior", stage, "asm")["solution_circuit"]
    except LearningError as exc:
        return str(exc)
    ref = lab.Board(bytearray(256), sample)
    if board.kinds != ref.kinds or board.params != ref.params:
        return "Проверьте имена, типы и параметры модулей по заданию."
    if uid == "alarm":
        return _alarm_wiring(stage == "transfer", circuit) or _probe(board, circuit)
    pins = {frozenset(pair) for pair in circuit["wires"]}
    for a, b in sample["wires"]:
        if frozenset((a, b)) not in pins:
            if uid == "spi" and "SPI_MISO" in (a, b):
                return f"Не хватает соединения {a} ↔ {b}. Без MISO нельзя прочитать прежний байт в SPI_RX."
            return f"Не хватает соединения {a} ↔ {b}. Сверьте контакты."
    if len(pins) != len(sample["wires"]):
        return "На схеме есть лишнее соединение. Уберите обход программы или связь разных выводов."
    return _probe(board, sample)


def _read(state, key):
    if key == "high_us":
        # Площадь импульса по фронтам за такт, независимо от значения регистра PWM_DUTY.
        pwm = state["pwm"]
        start = (state["time_ms"] - lab.TICK_MS) * 1000
        level = pwm.get("start_level", 0)
        high = 0
        for when, new_level in pwm["edges"]:
            high += (when - start) * level
            start, level = when, new_level
        return high + (state["time_ms"] * 1000 - start) * level
    if key.startswith("request."):
        for event in reversed(state["transactions"]):
            if event["time_ms"] != state["time_ms"]:
                break
            if event["bus"] == "i2c":
                return event[key.split(".")[1]]
        return None
    if key in ("dir_count", "out_count"):
        return state[key[:-6]].bit_count()
    for name in key.split("."):
        if not isinstance(state, dict) or name not in state:
            return None
        state = state[name]
    return state


_FIELDS = {
    "modules.lamp": "Лампа", "modules.lamp2": "Вторая лампа", "modules.pilot": "Индикатор",
    "modules.door": "Сигнал двери", "modules.first": "Первый", "modules.second": "Второй",
    "adc": "Код АЦП", "brightness.lamp": "Яркость", "pwm.pin": "Вывод ШИМ", "pwm.period": "Период (мс)",
    "pwm.duty": "Код ШИМ", "pwm.enabled": "ШИМ", "timer.period": "Период (мс)",
    "timer.periodic": "Повтор", "timer.pending": "Событий в очереди", "timer.irq": "Запрос IRQ",
    "uart.sent": "Отправлено", "uart.rx": "Принято", "uart.rx_count": "В очереди приёма",
    "uart.status": "Статус UART", "spi.select": "Выбор SPI", "spi.status": "Статус SPI",
    "i2c.data": "Ответ I²C", "i2c.status": "Статус I²C", "knob": "Ручка", "term": "Вход UART",
    "high_us": "Свет за такт (мкс)", "uart.tx_queue": "Очередь передачи", "spi.rx": "Прежний байт",
    "request.address": "Адрес запроса", "request.field": "Поле запроса",
    "cpu.interrupt.enter": "Входы IRQ", "cpu.interrupt.repeat": "Повторные входы",
    "cpu.interrupt.ack": "Подтверждения в обработчике", "cpu.interrupt.iret": "Возвраты IRET",
}


def _fmt(key, value):
    if key == "button":
        return "Кнопка нажата" if value else "Кнопка отпущена"
    if key == "door":
        return "Дверь открыта" if value else "Дверь закрыта"
    if key == "modules.light":
        colors = [label for bit, label in ((1, "красный"), (2, "жёлтый"), (4, "зелёный")) if value and value & bit]
        return "Светофор — " + (" и ".join(colors) if colors else "погашен")
    if isinstance(value, bool):
        value = "да" if value else "нет"
    if key in ("dir_count", "out_count"):
        return ("Выходов" if key == "dir_count" else "Высоких выходов") + f" {value}"
    if key in ("dir", "out", "in") and type(value) is int:
        return f"{key.upper()}={value:08b}"
    return f"{_FIELDS.get(key, key.removeprefix('modules.').removeprefix('pins.'))}={value}"


_ADVICE = {
    "cpu.interrupt.enter": "Событие должен обработать процессор по вектору TIMER_VECTOR.",
    "cpu.interrupt.repeat": "Повторный вход возникает после IRET без снятия запроса.",
    "cpu.interrupt.ack": "Подтвердите событие внутри обработчика до возврата.",
    "cpu.interrupt.iret": "Переход JMP оставит процессор внутри обработчика. Восстановите A и PC через IRET.",
    "timer.pending": "Сопоставьте такт появления события и запись TIMER_ACK на следующем шаге.",
    "timer.irq": "Сравните число ожидающих событий и разрешение TIMER_MASK.",
    "uart.sent": "Проверьте, когда байт попал в очередь и когда терминал забрал его.",
    "uart.tx_queue": "Удержание уровня не должно повторно добавлять байт.",
    "spi.rx": "Посмотрите предыдущий байт выбранного индикатора и линию MISO.",
    "request.address": "Ответ пришёл от другого датчика. Сравните адрес с настройкой требуемого модуля.",
    "request.field": "Запрошена версия прибора. Выберите поле измерения.",
    "high_us": "Проверьте длительность высокого уровня между фронтами.",
    "modules.pilot": "Проверьте, сохраняется ли управление индикатором во время других действий.",
}


def observe(case, history):
    """Проверить все такты. В таблице оставить контрольные точки и первое расхождение."""
    rows = []
    label = case["label"]
    expected = case["checks"]
    if len(history) < len(expected):
        rows.append({"label": label, "before": f"Нужно тактов {len(expected)}", "after": str(len(history)),
                     "ok": False, "note": "Программа остановилась раньше последнего контрольного такта."})
    mismatch = False
    for i, (state, checks) in enumerate(zip(history, expected)):
        actual = {key: _read(state, key) for key in checks}
        wrong = next((key for key, target in checks.items() if actual[key] != target), None)
        issues = state.get("issues", [])
        ok = not issues and wrong is None
        if case["focus"] is not None and i not in case["focus"] and (ok or mismatch):
            continue
        note = ""
        if issues:
            note = issues[0]
        elif wrong is not None:
            advice = _ADVICE.get(wrong, "Проследите сигнал от входа до устройства.")
            if wrong in ("dir", "out") and "modules.lamp2" in checks and i:
                advice = "Полная замена байта может сбросить P0. Сравните с первым тактом."
            if wrong == "modules.pilot" and "modules.light" in checks:
                advice = "Пропал бит P7. Проверьте маску очистки и сохранение старших битов."
            if wrong == "dir" and "i2c.status" in checks:
                advice = "В этом опыте OUT хранит ответ, контакты GPIO остаются входами."
            if wrong == "uart.tx_queue" and "door" not in state["values"]:
                advice = "После успешного чтения передайте байт, даже если его значение равно нулю."
            if wrong.startswith("request.") and actual[wrong] is None:
                advice = "В этом такте не было запроса I²C. Проверьте команду чтения."
            note = f"Ожидалось {_fmt(wrong, checks[wrong])}. {advice}"
        mismatch |= not ok
        events = {**state.get("values", {}), **case["inputs"][i]}
        before = ", ".join(_fmt(name, value) for name, value in events.items())
        rows.append({
            "label": f"{label} · такт {i + 1}",
            "before": f"{i * lab.TICK_MS} мс" + (" · " + before if before else ""),
            "after": ", ".join(_fmt(key, value) for key, value in actual.items()),
            "ok": ok, "note": note,
        })
    return rows
