"""Урок 6. Параметры, адрес точки и границы."""

import vcomputer as vc

vc.set_mode(vc.MODE_GFX)
vc.gfx.clear(vc.BLACK)


def pixel_address(x, y, width):
    # Исправьте формулу так, чтобы у соседних точек x и x + 1 смещения отличались на 1.
    return x * width + y


for x, y, color in ((10, 10, vc.RED), (11, 10, vc.ORANGE), (12, 10, vc.YELLOW)):
    vc.mem[vc.VIDEO0 + pixel_address(x, y, vc.width())] = color
vc.vsync(60)
