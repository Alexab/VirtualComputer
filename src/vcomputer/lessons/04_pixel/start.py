"""Урок 4. Графика и первый пиксель."""

import vcomputer as vc

vc.set_mode(vc.MODE_GFX)                     # 320×240, 1 байт на точку
W = vc.width()
vc.poke(vc.VIDEO0 + 120 * W + 160, vc.RED)   # точка в центре
for x in range(W):
    vc.poke(vc.VIDEO0 + 100 * W + x, vc.YELLOW)
# Ваш код здесь
