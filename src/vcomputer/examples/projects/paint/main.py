"""Рисовалка: левая кнопка рисует, колёсико меняет цвет, правая — стирает."""

import vcomputer as vc

vc.set_mode(vc.MODE_GFX)
W, H = vc.width(), vc.height()
color = vc.WHITE
size = 2


def palette_bar():
    for i in range(16):
        vc.gfx.fill_rect(i * 20, H - 12, 20, 12, i)
    vc.gfx.rect(color * 20, H - 12, 20, 12, vc.WHITE if color != vc.WHITE else vc.RED)


vc.gfx.clear(vc.BLACK)
vc.gfx.text(4, 4, "Рисуй мышью! Колёсико - цвет", vc.LIGHT_GRAY)
palette_bar()
while vc.running():
    wheel = vc.mouse_wheel()
    if wheel:
        color = (color - wheel) % 16
        palette_bar()
    x, y = vc.mouse_pos()
    if vc.mouse_inside() and y < H - 14:
        if vc.mouse_down(vc.BTN_LEFT):
            vc.gfx.fill_rect(x - size // 2, y - size // 2, size, size, color)
        if vc.mouse_down(vc.BTN_RIGHT):
            vc.gfx.fill_rect(x - 4, y - 4, 8, 8, vc.BLACK)
    if vc.mouse_inside() and y >= H - 12 and vc.mouse_down(vc.BTN_LEFT):
        color = min(15, x // 20)
        palette_bar()
    vc.vsync()
