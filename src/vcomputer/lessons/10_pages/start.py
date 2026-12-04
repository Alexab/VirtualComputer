"""Урок 10. Переключение страниц без промежуточного кадра."""

import vcomputer as vc

vc.set_mode(vc.MODE_GFX)
vc.gfx.pixel(21, 20, vc.RED)
vc.flip()
vc.gfx.pixel(20, 20, vc.BLUE)
vc.flip()
vc.vsync(60)
