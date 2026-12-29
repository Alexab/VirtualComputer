"""Опыт 1. NUCLEO-F401RE, плата MB1136 C04. Нажми синюю B1."""

from machine import Pin

button = Pin("PC13", Pin.IN, pull=None)
led = Pin("PA5", Pin.OUT, value=0)

previous = None
try:
    while True:
        level = button.value()
        pressed = level == 0  # при нажатии B1 на входе ноль
        light = int(pressed)
        led.value(light)
        if level != previous:
            print("PC13", level, "LD2", light)
            previous = level
finally:
    led.value(0)
