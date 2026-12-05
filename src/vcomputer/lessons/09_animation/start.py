"""Урок 9. Движение точки по кадрам."""

import vcomputer as vc

vc.set_mode(vc.MODE_GFX)
for frame in range(60):
    vc.gfx.clear(vc.BLACK)
    vc.gfx.pixel(9 + frame, 20, vc.YELLOW)
    vc.vsync()
