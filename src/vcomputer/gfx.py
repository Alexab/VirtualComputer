"""Уровень 2: графика — точки, линии, прямоугольники, окружности, спрайты, текст.

Всё рисуется в страницу VID_DRAW прямо через память: адрес точки
page + y * width + x. Координаты за пределами экрана отсекаются без ошибки.
Этот код — учебный материал: каждую функцию можно написать самому через poke.
"""

from . import api, glyphs
from .memmap import MODE_TEXT, PAGES, VID_DRAW


def _screen():
    """(память, адрес страницы, ширина, высота) для рисования."""
    m = api._m()
    v = m.video
    if v.mode == MODE_TEXT:
        raise RuntimeError(
            "gfx рисует в графических режимах. Включите графику: "
            "vc.set_mode(vc.MODE_GFX)"
        )
    return m.data, PAGES[m.data[VID_DRAW] & 1], v.width, v.height


def _color(c):
    if not isinstance(c, int) or isinstance(c, bool) or not 0 <= c <= 255:
        raise ValueError(f"Цвет должен быть числом от 0 до 255, а получено: {c!r}")
    return c


def clear(c=0):
    """Залить весь экран цветом c."""
    d, page, w, h = _screen()
    d[page:page + w * h] = bytes((_color(c),)) * (w * h)


def pixel(x, y, c):
    d, page, w, h = _screen()
    if 0 <= x < w and 0 <= y < h:
        d[page + y * w + x] = _color(c)


def get_pixel(x, y):
    d, page, w, h = _screen()
    if 0 <= x < w and 0 <= y < h:
        return d[page + y * w + x]
    return 0


def hline(x, y, length, c):
    d, page, w, h = _screen()
    c = _color(c)
    if not 0 <= y < h or length <= 0:
        return
    x0, x1 = max(0, x), min(w, x + length)
    if x0 < x1:
        o = page + y * w
        d[o + x0:o + x1] = bytes((c,)) * (x1 - x0)


def vline(x, y, length, c):
    d, page, w, h = _screen()
    c = _color(c)
    if not 0 <= x < w or length <= 0:
        return
    for yy in range(max(0, y), min(h, y + length)):
        d[page + yy * w + x] = c


def line(x0, y0, x1, y1, c):
    """Отрезок по алгоритму Брезенхэма."""
    d, page, w, h = _screen()
    c = _color(c)
    dx, dy = abs(x1 - x0), -abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx + dy
    while True:
        if 0 <= x0 < w and 0 <= y0 < h:
            d[page + y0 * w + x0] = c
        if x0 == x1 and y0 == y1:
            break
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy


def rect(x, y, width, height, c):
    """Контур прямоугольника."""
    if width <= 0 or height <= 0:
        return
    hline(x, y, width, c)
    hline(x, y + height - 1, width, c)
    vline(x, y, height, c)
    vline(x + width - 1, y, height, c)


def fill_rect(x, y, width, height, c):
    """Закрашенный прямоугольник."""
    d, page, w, h = _screen()
    c = _color(c)
    x0, x1 = max(0, x), min(w, x + width)
    if x0 >= x1:
        return
    row = bytes((c,)) * (x1 - x0)
    for yy in range(max(0, y), min(h, y + height)):
        o = page + yy * w
        d[o + x0:o + x1] = row


def circle(cx, cy, r, c, fill=False):
    """Окружность (алгоритм средней точки); fill=True — закрашенный круг."""
    if r < 0:
        return
    x, y, err = r, 0, 1 - r
    while x >= y:
        if fill:
            hline(cx - x, cy + y, 2 * x + 1, c)
            hline(cx - x, cy - y, 2 * x + 1, c)
            hline(cx - y, cy + x, 2 * y + 1, c)
            hline(cx - y, cy - x, 2 * y + 1, c)
        else:
            for px, py in ((x, y), (y, x), (-y, x), (-x, y),
                           (-x, -y), (-y, -x), (y, -x), (x, -y)):
                pixel(cx + px, cy + py, c)
        y += 1
        if err < 0:
            err += 2 * y + 1
        else:
            x -= 1
            err += 2 * (y - x) + 1


def sprite(x, y, rows, colors, transparent="."):
    """Спрайт из строк: rows = ["..##..", ".####."], colors = {"#": vc.RED}.
    Символ transparent не рисуется (прозрачный)."""
    d, page, w, h = _screen()
    for j, line_ in enumerate(rows):
        yy = y + j
        if not 0 <= yy < h:
            continue
        o = page + yy * w
        for i, ch in enumerate(line_):
            if ch == transparent:
                continue
            xx = x + i
            if 0 <= xx < w:
                if ch not in colors:
                    raise KeyError(f"Для символа {ch!r} спрайта не задан цвет в colors")
                d[o + xx] = _color(colors[ch])


def text(x, y, s, c, bg=None, font=8):
    """Текст шрифтом 8×8 (или 8×16) с точки (x, y); bg=None — фон прозрачный."""
    d, page, w, h = _screen()
    c = _color(c)
    if bg is not None:
        bg = _color(bg)
    for k, ch in enumerate(str(s)):
        rows = glyphs.glyph(ch, font, d)
        x0 = x + k * 8
        for j, bits in enumerate(rows):
            yy = y + j
            if not 0 <= yy < h:
                continue
            o = page + yy * w
            for i in range(8):
                xx = x0 + i
                if 0 <= xx < w:
                    if (bits >> (7 - i)) & 1:
                        d[o + xx] = c
                    elif bg is not None:
                        d[o + xx] = bg
