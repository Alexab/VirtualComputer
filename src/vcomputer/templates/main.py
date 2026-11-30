"""Первая программа для виртуального компьютера.

Запуск: vcomputer run   (или: python main.py)
Стрелки двигают звёздочку, Esc — выход. Мышью можно рисовать (левая кнопка).
"""

import vcomputer as vc

vc.set_text_color(vc.YELLOW)
vc.write("┌──────────────────────────────────────┐\n")
vc.write("│  Привет! Это виртуальный компьютер.  │\n")
vc.write("└──────────────────────────────────────┘\n")
vc.set_text_color(vc.WHITE)
vc.write("Стрелки - двигать ★, Esc - выход.\n")
vc.write("Левая кнопка мыши - рисовать.\n")

# Символ прямо в видеопамять: клетка = 4 байта (символ, цвет, фон)
addr = vc.VIDEO0 + (vc.rows() - 1) * vc.cols() * 4
vc.poke16(addr, ord("Ж"))
vc.poke(addr + 2, vc.GREEN)

x, y = vc.cols() // 2, vc.rows() // 2
vc.text_cursor(False)
while True:
    vc.put_char(x, y, " ")
    key = vc.read_key()
    if key is not None:
        code, pressed = key
        if pressed and code == vc.KEY_ESC:
            break
        if pressed and code == vc.KEY_LEFT and x > 0:
            x -= 1
        if pressed and code == vc.KEY_RIGHT and x < vc.cols() - 1:
            x += 1
        if pressed and code == vc.KEY_UP and y > 6:
            y -= 1
        if pressed and code == vc.KEY_DOWN and y < vc.rows() - 2:
            y += 1
    if vc.mouse_down(vc.BTN_LEFT) and vc.mouse_inside():
        col, row = vc.mouse_cell()
        if row > 5:
            vc.put_char(col, row, "█", vc.BLUE)
    vc.put_char(x, y, "★", vc.ORANGE)
    vc.vsync()

vc.write_at(0, vc.rows() - 1, "Пока! Закройте окно.", vc.PINK)
