"""Радуга: анимация палитрой — картинка не перерисовывается, меняются только цвета."""

import math

import vcomputer as vc

vc.set_mode(vc.MODE_GFX, 160, 120)
W, H = vc.width(), vc.height()
page = vc.draw_page()

# Рисуем один раз: цвет точки 16–79 зависит от расстояния до центра.
for y in range(H):
    for x in range(W):
        r = math.hypot(x - W / 2, y - H / 2)
        vc.mem[page + y * W + x] = 16 + int(r) % 64

t = 0
while vc.running():
    for i in range(64):            # меняем цвета 16–79 по кругу
        a = (i + t) / 64 * 2 * math.pi
        vc.set_color(16 + i,
                     int(127 + 127 * math.sin(a)),
                     int(127 + 127 * math.sin(a + 2.1)),
                     int(127 + 127 * math.sin(a + 4.2)))
    t += 1
    vc.vsync()
