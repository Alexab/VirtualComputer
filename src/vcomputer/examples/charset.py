"""Таблица символов: все 256 символов сокращённой таблицы с кодами."""

import vcomputer as vc

vc.set_text_color(vc.YELLOW)
vc.write("Сокращённая таблица символов\n\n")
vc.set_text_color(vc.LIGHT_GRAY)
vc.write("    " + " ".join(f"{c:X}" for c in range(16)) + "\n")
for row in range(16):
    vc.set_text_color(vc.LIGHT_GRAY)
    vc.write(f" {row:X}  ")
    vc.set_text_color(vc.WHITE)
    for col in range(16):
        ch = vc.to_char(row * 16 + col)
        vc.write((ch if ch != "\0" else " ") + " ")
    vc.write("\n")
vc.set_text_color(vc.GREEN)
vc.write("\nЮникод вне таблицы тоже работает: ╳ ▚ ╭ ┅\n")
vc.text_cursor(False)
vc.wait()
