"""Опыт 2. Каждое новое нажатие B1 даёт ещё две секунды света."""

from machine import Pin
from time import ticks_diff, ticks_ms

LIGHT_MS = 2000
STABLE_MS = 30

button = Pin("PC13", Pin.IN, pull=None)
led = Pin("PA5", Pin.OUT, value=0)

stable = 1  # пока считаем кнопку отпущенной
candidate = 1
changed_at = ticks_ms()
started = None

try:
    while True:
        now = ticks_ms()
        level = button.value()

        # У контакта бывает дребезг. Ждём 30 мс устойчивого сигнала,
        # продолжая проверять и кнопку, и время выключения света.
        if level != candidate:
            candidate = level
            changed_at = now
        if candidate != stable and ticks_diff(now, changed_at) >= STABLE_MS:
            stable = candidate
            if stable == 0:
                started = now
                led.value(1)
                print("START", now)

        # Долгое удержание не запускает отсчёт заново.
        if started is not None and ticks_diff(now, started) >= LIGHT_MS:
            led.value(0)
            started = None
            print("STOP", now)
finally:
    led.value(0)
