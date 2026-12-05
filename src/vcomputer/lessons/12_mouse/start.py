"""Урок 12. Рисование под указателем мыши."""

import vcomputer as vc

vc.set_mode(vc.MODE_GFX)
vc.gfx.clear(vc.BLACK)
vc.gfx.text(8, 8, "Удерживай левую кнопку и веди мышью", vc.WHITE)
for _ in range(600):
    if vc.mouse_down(vc.BTN_LEFT) and vc.mouse_inside():
        x, y = vc.mouse_pos()
        vc.gfx.pixel(x, y, vc.RED)
    vc.vsync()
