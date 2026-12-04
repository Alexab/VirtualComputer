"""Урок 7. Диагонали и окружности."""

import vcomputer as vc

vc.set_mode(vc.MODE_GFX)
vc.gfx.clear(vc.BLACK)
vc.gfx.line(10, 10, 60, 35, vc.GREEN)
vc.gfx.line(60, 35, 10, 10, vc.ORANGE)
vc.gfx.circle(110, 50, 22, vc.YELLOW)
vc.gfx.circle(180, 50, 20, vc.BLUE, fill=True)
vc.vsync(60)
