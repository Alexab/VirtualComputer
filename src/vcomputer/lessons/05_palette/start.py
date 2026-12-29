"""Урок 5. Как перекрасить сразу две точки?"""

import vcomputer as vc

vc.set_mode(vc.MODE_GFX)
for x, index in enumerate([12, 8, 12], 10):
    vc.gfx.pixel(x, 10, index)
vc.vsync(60)

# Меняйте только эту запись палитры.
vc.set_color(12, 240, 40, 100)
vc.vsync(60)
