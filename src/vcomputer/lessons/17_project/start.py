"""Урок 17. Заготовка самостоятельной игры."""

import vcomputer as vc

vc.set_mode(vc.MODE_GFX)
vc.gfx.clear(vc.DARK_BLUE)
vc.gfx.rect(12, 12, 100, 70, vc.WHITE)
vc.gfx.fill_rect(24, 42, 6, 6, vc.GREEN)
vc.gfx.fill_rect(88, 42, 6, 6, vc.YELLOW)
vc.gfx.text(12, 90, "Замени заготовку своей игрой", vc.WHITE)
vc.vsync(60)
