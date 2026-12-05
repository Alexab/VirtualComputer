"""Урок 13. Частота, форма волны и длительность."""

import vcomputer as vc

vc.set_text_color(vc.YELLOW)
vc.write("Звуковой канал 0: синусоидальный тон\n")
vc.tone(0, 440, 250, wave=vc.SINE)
vc.vsync(30)
