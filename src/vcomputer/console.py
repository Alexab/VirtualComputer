"""Консоль: вывод текста с курсором, переносом и прокруткой во всех режимах.

В текстовом режиме консоль пишет клетки страницы VID_DRAW (символ Юникода +
цвета), в графических — рисует глифы точками в ту же страницу по сетке
width // 8 × height // высота_шрифта.
"""

from . import glyphs
from .memmap import (
    CELL_SIZE, CHAR_W, MODE_TEXT, PAGES, TXT_BG, TXT_CUR_X, TXT_CUR_Y, TXT_FG,
    VID_DRAW,
)

REPLACEMENT = 0xFFFD
TAB = 4


def _cp(ch):
    if isinstance(ch, int):
        if not 0 <= ch <= 0xFFFF:
            raise ValueError(f"Код символа должен быть от 0 до 0xFFFF, а получено: {ch}")
        return ch
    if not isinstance(ch, str) or len(ch) != 1:
        raise TypeError(f"Нужен один символ или его код, а получено: {ch!r}")
    cp = ord(ch)
    return cp if cp <= 0xFFFF else REPLACEMENT


class Console:
    def __init__(self, machine):
        self.m = machine
        self.data = machine.data
        self.shadow = {}           # символы в графическом режиме: (col, row) -> str

    # --- состояние ----------------------------------------------------------

    @property
    def video(self):
        return self.m.video

    def page(self):
        return PAGES[self.data[VID_DRAW] & 1]

    def colors(self, fg=None, bg=None):
        d = self.data
        return (d[TXT_FG] if fg is None else fg), (d[TXT_BG] if bg is None else bg)

    def cursor(self):
        return self.data[TXT_CUR_X], self.data[TXT_CUR_Y]

    def set_cursor(self, col, row):
        v = self.video
        if not (0 <= col < v.cols and 0 <= row < v.rows):
            raise ValueError(
                f"Позиция ({col}, {row}) вне экрана: столбцы 0–{v.cols - 1}, строки 0–{v.rows - 1}"
            )
        self.data[TXT_CUR_X], self.data[TXT_CUR_Y] = col, row

    def on_mode_change(self):
        self.shadow.clear()

    # --- клетки -------------------------------------------------------------

    def put(self, col, row, ch, fg=None, bg=None):
        """Символ в клетку (без проверки границ)."""
        v = self.video
        cp = _cp(ch)
        fg, bg = self.colors(fg, bg)
        d = self.data
        page = self.page()
        if v.mode == MODE_TEXT:
            o = page + (row * v.cols + col) * CELL_SIZE
            d[o] = cp & 0xFF
            d[o + 1] = cp >> 8
            d[o + 2] = fg
            d[o + 3] = bg
        else:
            fh = v.font_h
            rows = glyphs.glyph(chr(cp), fh, d)
            w = v.width
            x0, y0 = col * CHAR_W, row * fh
            for y, bits in enumerate(rows):
                o = page + (y0 + y) * w + x0
                d[o:o + 8] = bytes(fg if (bits >> (7 - x)) & 1 else bg for x in range(8))
            self.shadow[(col, row)] = chr(cp)

    def char_at(self, col, row):
        v = self.video
        if not (0 <= col < v.cols and 0 <= row < v.rows):
            raise ValueError(f"Позиция ({col}, {row}) вне экрана")
        if v.mode == MODE_TEXT:
            o = self.page() + (row * v.cols + col) * CELL_SIZE
            return chr(self.data[o] | self.data[o + 1] << 8)
        return self.shadow.get((col, row), " ")

    # --- вывод с курсором ----------------------------------------------------

    def write(self, text, fg=None, bg=None):
        v = self.video
        d = self.data
        col, row = d[TXT_CUR_X], d[TXT_CUR_Y]
        cols, rows = v.cols, v.rows
        col = min(col, cols - 1)
        row = min(row, rows - 1)
        for ch in str(text):
            if ch == "\n":
                col, row = 0, row + 1
            elif ch == "\r":
                col = 0
            elif ch == "\t":
                col = (col // TAB + 1) * TAB
                if col >= cols:
                    col, row = 0, row + 1
            elif ch == "\b":
                col = max(0, col - 1)
            else:
                self.put(col, row, ch, fg, bg)
                col += 1
                if col >= cols:        # строка кончилась — перенос
                    col, row = 0, row + 1
            if row >= rows:
                self.scroll(row - rows + 1)
                row = rows - 1
        d[TXT_CUR_X] = col
        d[TXT_CUR_Y] = row

    def write_at(self, col, row, text, fg=None, bg=None):
        v = self.video
        if not (0 <= col < v.cols and 0 <= row < v.rows):
            raise ValueError(f"Позиция ({col}, {row}) вне экрана")
        for ch in str(text):
            if col >= v.cols:
                break
            self.put(col, row, ch, fg, bg)
            col += 1

    def scroll(self, n=1):
        v = self.video
        d = self.data
        n = max(0, min(int(n), v.rows))
        if n == 0:
            return
        page = self.page()
        fg, bg = self.colors()
        if v.mode == MODE_TEXT:
            line = v.cols * CELL_SIZE
            total = v.rows * line
            d[page:page + total - n * line] = d[page + n * line:page + total]
            blank = bytes((0x20, 0, fg, bg)) * (v.cols * n)
            d[page + total - n * line:page + total] = blank
        else:
            line = v.width * v.font_h
            total = v.rows * line
            d[page:page + total - n * line] = d[page + n * line:page + total]
            d[page + total - n * line:page + total] = bytes((bg,)) * (n * line)
            self.shadow = {(c, r - n): s for (c, r), s in self.shadow.items() if r >= n}

    def clear(self):
        v = self.video
        d = self.data
        fg, bg = self.colors()
        page = self.page()
        if v.mode == MODE_TEXT:
            d[page:page + v.cols * v.rows * CELL_SIZE] = bytes((0x20, 0, fg, bg)) * (v.cols * v.rows)
        else:
            d[page:page + v.width * v.height] = bytes((bg,)) * (v.width * v.height)
        self.shadow.clear()
        d[TXT_CUR_X] = d[TXT_CUR_Y] = 0
