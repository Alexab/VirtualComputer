"""Урок 12. Рисуйте мышью. Закройте окно, чтобы остановиться."""

import vcomputer as vc

vc.set_mode(vc.MODE_GFX)
vc.gfx.clear(vc.BLACK)
while vc.running():
    if vc.mouse_down(vc.BTN_LEFT) and vc.mouse_inside():
        x, y = vc.mouse_pos()
        vc.gfx.pixel(x, y, vc.GREEN)
    vc.vsync()
