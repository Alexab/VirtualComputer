"""Урок 4. Графика и первый пиксель."""

import vcomputer as vc

vc.set_mode(vc.MODE_GFX, 320, 240)           # 320×240, 1 байт на точку
W = vc.width()
vc.poke(vc.VIDEO0 + 120 * W + W // 2, vc.RED)  # точка в центре при высоте 240
for x in range(W):
    vc.poke(vc.VIDEO0 + 100 * W + x, vc.YELLOW)
# Ваш код здесь
