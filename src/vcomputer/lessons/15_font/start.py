"""Урок 15. Битовая маска строки глифа."""

import vcomputer as vc

glyph = ord("A")
address = vc.FONT8 + glyph * 8
for row, bits in enumerate((0x18, 0x24, 0x42, 0x7E, 0x42, 0x42, 0x42, 0x00)):
    vc.mem[address + row] = bits
vc.write("Байты глифа A записаны в FONT8.\n")
vc.write("Перезапусти окно, чтобы увидеть изменённую букву.\n")
vc.vsync(60)
