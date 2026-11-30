from vcomputer import charset, glyphs
from vcomputer.charset import CHARSET, decode, encode, to_char, to_code


def test_table_layout():
    assert len(CHARSET) == 256 and len(set(CHARSET)) == 256
    assert to_code("A") == 0x41
    assert to_code("А") == 0x80 and to_code("Я") == 0x9F
    assert to_code("а") == 0xA0 and to_code("я") == 0xBF
    assert to_code("─") == 0xC0 and to_code("═") == 0xCB and to_code("█") == 0xD6
    assert to_code("╟") == 0xDE and to_code("■") == 0xE6
    assert to_code("Ё") == 0xF0 and to_code("ё") == 0xF1 and to_code("€") == 0xFF
    assert to_code("😀") is None


def test_roundtrip():
    for code, ch in enumerate(CHARSET):
        assert to_code(ch) == code and to_char(code) == ch
    text = "Привет, мир! ┌─┐ ★ Ёж"
    assert decode(encode(text)) == text
    assert encode("日") == b"?"


def test_every_char_has_glyph():
    for h in (8, 16):
        rom = glyphs.font_rom(h)
        assert len(rom) == 256 * h
        for ch in CHARSET[1:]:
            assert glyphs.builtin(ch, h) is not None, ch
    for ch in "абвгдеёжзийклмнопрстуфхцчшщъыьэюяАБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ":
        assert any(glyphs.builtin(ch, 8)), ch


def test_box_lines_join():
    for h in (8, 16):
        cy = h // 2 - 1
        for a, b in (("─", "┼"), ("┼", "─"), ("═", "╬"), ("╔", "═"), ("─", "╢")):
            ga, gb = glyphs.builtin(a, h), glyphs.builtin(b, h)
            # правый край a и левый край b горят в одних строках (линия непрерывна)
            right = {y for y in range(h) if ga[y] & 0x01}
            left = {y for y in range(h) if gb[y] & 0x80}
            assert right and right == left, (a, b, h)
        g = glyphs.builtin("│", h)
        assert all(row & 0x10 for row in g)          # вертикаль через всю клетку
        assert glyphs.builtin("─", h)[cy] == 0xFF


def test_fallback():
    assert glyphs.glyph("日", 8) == glyphs.builtin("▯", 8)
    assert glyphs.has_glyph("╳") and glyphs.has_glyph("▚")
    assert charset.UNKNOWN_CODE == 0x3F
