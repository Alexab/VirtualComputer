"""Урок 11. Состояние клавиш и очередь событий."""

import vcomputer as vc

vc.write("Нажмите стрелку влево.\n")
# Добавьте реакцию на нажатие пробела внутри цикла.
while vc.running():
    event = vc.read_key()
    if event:
        code, pressed = event
        if pressed and code == vc.KEY_LEFT:
            vc.write("Шаг влево\n", vc.YELLOW)
    vc.vsync()
