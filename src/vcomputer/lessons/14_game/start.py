"""Урок 14. Поле игры, змейка и цель."""

import vcomputer as vc

vc.set_mode(vc.MODE_GFX)
vc.gfx.clear(vc.BLACK)
vc.gfx.rect(8, 8, 100, 70, vc.LIGHT_GRAY)
# Задайте сегменты змейки в (20, 20), (19, 20), (18, 20) цветом vc.GREEN
# и красную цель (vc.RED) в точке (50, 30).
snake = [(12, 12), (11, 12), (10, 12)]
for x, y in snake:
    vc.gfx.fill_rect(x, y, 5, 5, vc.YELLOW)
vc.gfx.text(8, 90, "Змейка: состояние, цель, границы", vc.WHITE)
vc.vsync(60)
