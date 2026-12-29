"""Урок 8. Сохраните звезду за кораблём."""

import vcomputer as vc

vc.set_mode(vc.MODE_GFX)
vc.gfx.clear(vc.DARK_BLUE)
for x in range(15, 28, 2):
    vc.gfx.pixel(x, 22, vc.WHITE)
vc.vsync(60)  # Рассмотрите дорожку и звезду в (21, 22).
# Добавьте кораблю третий ряд. Звезда должна остаться между опорами.
vc.gfx.sprite(20, 20, [".#.", "###"], {"#": vc.GREEN})
vc.vsync(60)
