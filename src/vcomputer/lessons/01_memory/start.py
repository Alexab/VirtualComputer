"""Урок 1. Память и первый символ."""

import vcomputer as vc

vc.poke16(vc.VIDEO0, ord("A"))          # символ в клетку (0, 0)
vc.poke(vc.VIDEO0 + 2, vc.RED)          # цвет символа

row, col = 2, 5                         # строка 2, столбец 5
addr = vc.VIDEO0 + (row * 40 + col) * 4
vc.poke16(addr, ord("Ж"))
vc.poke(addr + 2, vc.YELLOW)
vc.poke(addr + 3, vc.DARK_BLUE)

print("Младший байт кода", vc.peek(vc.VIDEO0), "Весь код", vc.peek16(vc.VIDEO0))
# Ваш код здесь
