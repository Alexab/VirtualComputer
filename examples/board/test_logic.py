"""Прогон исходников и собственных копий в CPython с программными входами."""

import argparse
import contextlib
from io import StringIO
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
BUTTON_INPUT = [(0, 1), (10, 0), (20, 0), (30, 1)]
# Повтор на 430 мс приходится на активный отсчёт. После остановки
# проверяем третье нажатие, а не только игнорирование второго.
TIMER_INPUT = [
    (0, 0), (29, 0), (30, 0), (200, 1), (230, 1), (400, 0), (430, 0),
    (779, 0), (780, 0), (800, 1), (830, 1), (1000, 0), (1030, 0),
    (1180, 0), (1779, 0), (1780, 0), (1781, 0),
]


class EndOfSamples(Exception):
    pass


def simulate(filename, samples, origin=0, *, transitions=None):
    """Каждый образец содержит время в мс и физический уровень PC13."""
    i = 0
    connections = {}
    writes = []
    modulus = 8192

    def clock():
        if i >= len(samples):
            raise EndOfSamples
        return (origin + samples[i][0]) % modulus

    def diff(end, start):
        half = modulus // 2
        return (end - start + half) % modulus - half

    def read():
        nonlocal i
        if i >= len(samples):
            raise EndOfSamples
        i += 1
        return samples[i - 1][1]

    def pin(name, mode, **settings):
        connections[name] = (mode, settings)

        def write(value):
            if transitions is not None and (not writes or writes[-1] != value):
                transitions.append((samples[i - 1][0] if i else None, value))
            writes.append(value)

        return SimpleNamespace(value=read if name == "PC13" else write)

    pin.IN, pin.OUT = "input", "output"
    modules = {
        "machine": SimpleNamespace(Pin=pin),
        "time": SimpleNamespace(ticks_ms=clock, ticks_diff=diff),
    }
    script = HERE / filename
    code = compile(script.read_text(encoding="utf-8"), str(script), "exec")
    console = StringIO()
    with patch.dict(sys.modules, modules), contextlib.redirect_stdout(console):
        try:
            exec(code, {"__name__": "__main__"})
        except EndOfSamples:
            pass
    return connections, writes, console.getvalue().splitlines()


def prepare(directory):
    """Копирование в новую папку. Повторный запуск не перезаписывает попытку."""
    directory.mkdir(exist_ok=False)
    for name in ("button.py", "timer.py"):
        (directory / name).write_bytes((HERE / name).read_bytes())


def check_copy(script):
    """Сравнить контакты, вывод и моменты изменения света именно в копии ученика."""
    if script.name == "button.py":
        samples = BUTTON_INPUT
        expected = [1, 0, 0, 1, 0]
        messages = ["PC13 1 LD2 1", "PC13 0 LD2 0", "PC13 1 LD2 1"]
    elif script.name == "timer.py":
        samples = TIMER_INPUT
        expected = [1, 0, 1, 0, 0]
        messages = ["START 30", "STOP 780", "START 1030", "STOP 1780"]
    else:
        raise ValueError("Выберите свою копию button.py или timer.py.")
    transitions = []
    pins, writes, output = simulate(script.resolve(), samples, transitions=transitions)
    print("Записи LD2 с завершающим выключением", writes)
    print(*output, sep="\n")
    if pins != {"PC13": ("input", {"pull": None}), "PA5": ("output", {"value": 0})}:
        raise ValueError("Сверьте имена и направления контактов с исходным примером.")
    if script.name == "timer.py" and transitions != [(30, 1), (780, 0), (1030, 1), (1780, 0)]:
        raise ValueError(f"Сверьте моменты изменения света (мс) и уровни LD2. Получено {transitions}.")
    if writes != expected or output != messages:
        expected_light = ", ".join(map(str, expected))
        raise ValueError(f"Ожидались записи LD2 [{expected_light}] и сообщения {messages}.")
    print("Программные входы пройдены. Работа физической платы не проверялась.")


class BoardLogic(unittest.TestCase):
    def test_button_active_low_and_cleanup(self):
        pins, writes, output = simulate("button.py", [(0, 1), (10, 0), (20, 0), (30, 1), (40, 0)])
        self.assertEqual(pins, {"PC13": ("input", {"pull": None}), "PA5": ("output", {"value": 0})})
        self.assertEqual(writes, [0, 1, 1, 0, 1, 0])
        self.assertEqual(output, ["PC13 1 LD2 0", "PC13 0 LD2 1", "PC13 1 LD2 0", "PC13 0 LD2 1"])

    def test_bounce_and_hold_generate_one_start(self):
        _, writes, output = simulate("timer.py", [
            (0, 0), (9, 1), (20, 0), (49, 0), (50, 0), (2049, 0), (2050, 0), (3000, 0),
        ])
        self.assertEqual(writes, [1, 0, 0])
        self.assertEqual(output, ["START 50", "STOP 2050"])

    def test_second_press_restarts_countdown_after_stable_release(self):
        _, writes, output = simulate("timer.py", [
            (0, 0), (30, 0), (400, 1), (430, 1), (1500, 0), (1530, 0),
            (2030, 0), (3529, 0), (3530, 0),
        ])
        self.assertEqual(writes, [1, 1, 0, 0])
        self.assertEqual(output, ["START 30", "START 1530", "STOP 3530"])

    def test_short_pulse_is_ignored(self):
        _, writes, output = simulate("timer.py", [(0, 1), (5, 0), (34, 1), (64, 1)])
        self.assertEqual(writes, [0])
        self.assertEqual(output, [])

    def test_timer_survives_clock_wrap_and_start_at_zero(self):
        _, _, output = simulate("timer.py", [(0, 0), (30, 0), (2029, 0), (2030, 0)], origin=8192 - 30)
        self.assertEqual(output, ["START 0", "STOP 2000"])
        _, _, output = simulate("timer.py", [(0, 0), (30, 0), (2030, 0)], origin=8100)
        self.assertEqual(output, ["START 8130", "STOP 1938"])

    def test_free_signal_in_separate_copy(self):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as temp:
            folder = Path(temp) / "Попытка 1"
            prepare(folder)
            script = folder / "button.py"
            source = script.read_text(encoding="utf-8")
            script.write_text(source.replace("int(pressed)", "int(not pressed)"), encoding="utf-8")
            with contextlib.redirect_stdout(StringIO()):
                check_copy(script)
            with self.assertRaises(FileExistsError):
                prepare(folder)
            self.assertEqual((HERE / "button.py").read_text(encoding="utf-8"), source)

    def test_short_timer_with_and_without_extension(self):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as temp:
            folder = Path(temp) / "Попытка 2"
            prepare(folder)
            script = folder / "timer.py"
            short = script.read_text(encoding="utf-8").replace("LIGHT_MS = 2000", "LIGHT_MS = 750")
            script.write_text(short, encoding="utf-8")
            _, _, output = simulate(script, TIMER_INPUT[:9] + [(1180, 0)])
            self.assertEqual(output, ["START 30", "START 430", "STOP 1180"])
            with contextlib.redirect_stdout(StringIO()):
                with self.assertRaises(ValueError):
                    check_copy(script)
                script.write_text(short.replace("if stable == 0:", "if stable == 0 and started is None:"),
                                  encoding="utf-8")
                check_copy(script)
            _, _, wrapped = simulate(script, TIMER_INPUT, origin=8192 - 30)
            self.assertEqual(wrapped, ["START 0", "STOP 750", "START 1000", "STOP 1750"])


if __name__ == "__main__":
    if "--prepare" in sys.argv or "--check" in sys.argv:
        parser = argparse.ArgumentParser(description=__doc__)
        group = parser.add_mutually_exclusive_group(required=True)
        group.add_argument("--prepare", type=Path, help="Скопировать заготовки в новую папку.")
        group.add_argument("--check", type=Path, help="Запустить свою копию на программных входах.")
        args = parser.parse_args()
        try:
            if args.prepare:
                prepare(args.prepare)
            else:
                check_copy(args.check)
        except (OSError, ValueError) as error:
            parser.exit(1, f"{error}\n")
    else:
        unittest.main()
