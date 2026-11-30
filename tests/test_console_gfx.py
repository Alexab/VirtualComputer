import pytest


def cell(vc, col, row):
    o = vc.draw_page() + (row * vc.cols() + col) * 4
    d = vc.mem
    return chr(d[o] | d[o + 1] << 8), d[o + 2], d[o + 3]


def test_write_wrap_newline(vc):
    vc.write("Ж" * 41)
    assert vc.cursor() == (1, 1)
    vc.write("\nПривет")
    assert vc.cursor() == (6, 2)
    assert cell(vc, 0, 2) == ("П", 7, 0)


def test_colors(vc):
    vc.set_text_color(200, 17)
    vc.write("A")
    assert cell(vc, 0, 0) == ("A", 200, 17)
    vc.write_at(5, 5, "Б", fg=1, bg=2)
    assert cell(vc, 5, 5) == ("Б", 1, 2)


def test_scroll(vc):
    for i in range(31):
        vc.write(f"строка {i}\n")
    assert vc.cursor() == (0, 29)
    assert vc.char_at(7, 0) == "2"           # строка 0 и 1 уехали наверх
    assert vc.char_at(0, 29) == " "


def test_emoji_replaced(vc):
    vc.write("😀")
    assert vc.char_at(0, 0) == "�"


def test_graphics_console_same_grid(vc):
    vc.set_mode(vc.MODE_GFX)
    assert (vc.cols(), vc.rows()) == (40, 30)
    vc.set_text_color(vc.YELLOW, vc.BLACK)
    vc.write("█")
    assert vc.char_at(0, 0) == "█"
    assert vc.mem[vc.draw_page() + 3 * 320 + 3] == vc.YELLOW
    vc.clear()
    assert vc.char_at(0, 0) == " "


def test_read_line(vc):
    kb = vc.api._machine.keyboard
    kb.push_text("Пэтя")
    kb.push_char("\b")
    kb.push_char("\b")
    kb.push_text("тя\n")
    assert vc.read_line("Имя: ") == "Пэтя"[:2] + "тя"
    assert vc.char_at(5, 0) == "П"


def test_gfx_primitives(vc):
    vc.set_mode(vc.MODE_GFX, 160, 120)
    g = vc.gfx
    g.clear(1)
    g.fill_rect(10, 10, 5, 3, 8)
    p = vc.draw_page()
    assert vc.mem[p + 10 * 160 + 10] == 8 and vc.mem[p + 12 * 160 + 14] == 8
    assert vc.mem[p + 13 * 160 + 10] == 1
    g.line(0, 0, 9, 9, 2)
    assert all(g.get_pixel(i, i) == 2 for i in range(10))
    g.rect(-5, -5, 20, 20, 3)                  # отсечение без ошибок
    g.pixel(1000, 1000, 3)
    g.sprite(50, 50, [".#.", "###"], {"#": 9})
    assert g.get_pixel(51, 50) == 9 and g.get_pixel(50, 50) != 9
    g.circle(80, 60, 10, 4)
    assert g.get_pixel(90, 60) == 4


def test_gfx_needs_graphics_mode(vc):
    with pytest.raises(RuntimeError, match="графических"):
        vc.gfx.pixel(0, 0, 1)
