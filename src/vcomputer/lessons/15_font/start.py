"""Урок 15. Битовая маска строки глифа."""

import vcomputer as vc

vc.set_font(8)
vc.text_cursor(False)
vc.write_at(0, 0, "AAB", vc.WHITE, vc.BLACK)
vc.vsync(60)

# Измените байт верхней строки. Что произойдёт с обеими буквами A?
address = vc.FONT8 + ord("A") * 8
vc.poke(address, 0x81)
vc.vsync(60)
