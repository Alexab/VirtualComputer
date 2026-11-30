"""Урок 2. Символы и рамки."""

import vcomputer as vc


def put(col, row, ch, color=vc.WHITE):
    addr = vc.VIDEO0 + (row * vc.cols() + col) * 4
    vc.poke16(addr, ord(ch))
    vc.poke(addr + 2, color)


W, H = 20, 6
for c in range(1, W - 1):
    put(c, 0, "─")
    put(c, H - 1, "─")
for r in range(1, H - 1):
    put(0, r, "│")
    put(W - 1, r, "│")
put(0, 0, "┌")
put(W - 1, 0, "┐")
put(0, H - 1, "└")
put(W - 1, H - 1, "┘")

for i, ch in enumerate("Привет!"):
    put(6 + i, 2, ch, vc.YELLOW)
# Ваш код здесь
