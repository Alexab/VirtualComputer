"""Мяч: анимация с двойной буферизацией и звуком отскока."""

import vcomputer as vc

vc.set_mode(vc.MODE_GFX)            # 320x240, палитра
x, y, dx, dy = 10, 10, 2, 1
while vc.running():
    vc.gfx.clear(vc.DARK_BLUE)
    vc.gfx.text(4, 4, "Мяч. Esc - выход", vc.LIGHT_GRAY)
    vc.gfx.circle(x, y, 6, vc.YELLOW, fill=True)
    if vc.key_down(vc.KEY_ESC):
        break
    x += dx
    y += dy
    if x <= 6 or x >= vc.width() - 7:
        dx = -dx
        vc.tone(0, 440, 40)
    if y <= 6 or y >= vc.height() - 7:
        dy = -dy
        vc.tone(0, 330, 40)
    vc.flip()                       # показать готовый кадр
