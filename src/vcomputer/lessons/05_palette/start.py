"""Урок 5. Индексы пикселей и RGB-палитра."""

import vcomputer as vc

vc.set_mode(vc.MODE_GFX)
vc.gfx.clear(vc.BLACK)
for y in range(20, 101, 10):
    vc.gfx.pixel(40, y, 12)
vc.set_color(12, 240, 40, 100)
vc.gfx.text(55, 45, "Цвет задаёт палитра", vc.WHITE)
vc.vsync(60)
