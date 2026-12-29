"""Урок 7. Соедините концы и обведите мишень."""

import vcomputer as vc

vc.set_mode(vc.MODE_GFX)
vc.gfx.clear(vc.BLACK)
# Исправьте конец красного отрезка. Фон рядом оставьте чёрным.
vc.gfx.line(10, 10, 14, 10, vc.RED)
vc.gfx.circle(100, 60, 20, vc.YELLOW)
vc.vsync(60)
