"""Изображения символов (глифы) для текстового режима, консоли и gfx.text.

Откуда берётся глиф:
1. Символ есть в сокращённой таблице CHARSET → шрифт FONT8/FONT16 в памяти
   компьютера (его можно перерисовать poke-ами).
2. Иначе → встроенный шрифт пакета: нарисованные символы (font8x8.py),
   линии псевдографики и блоки U+2500–U+259F (рисуются программой).
   Для высоты 16 нарисованные символы растягиваются по высоте вдвое,
   а линии и блоки рисуются сразу в нужной высоте.
3. Символа нет нигде → «▯».

Глиф — bytes длиной 8 или 16, по байту на строку, бит 7 — левая точка.
"""

import unicodedata
from functools import lru_cache

from . import charset
from .font8x8 import GLYPHS
from .memmap import FONT8, FONT16

FALLBACK = "▯"
WIDTH = 8


# --- линии псевдографики -----------------------------------------------------

_WEIGHTS = {"LIGHT": 1, "SINGLE": 1, "DOUBLE": 2, "HEAVY": 3}
_DIRS = {"UP": "U", "DOWN": "D", "LEFT": "L", "RIGHT": "R",
         "HORIZONTAL": "LR", "VERTICAL": "UD"}


def _box_spec(ch):
    """Разбор имени символа Юникода «BOX DRAWINGS …» в описание линий."""
    try:
        name = unicodedata.name(ch)
    except ValueError:
        return None
    prefix = "BOX DRAWINGS "
    if not name.startswith(prefix):
        return None
    rest = name[len(prefix):]
    dashed = False
    for dash in ("DOUBLE DASH", "TRIPLE DASH", "QUADRUPLE DASH"):
        if dash in rest:
            rest = rest.replace(dash, " ")
            dashed = True
    words = rest.split()
    if "DIAGONAL" in words:
        return {"diag": rest}
    arms = {}
    weight = 1
    clause = []
    for word in words + ["AND"]:
        if word != "AND":
            clause.append(word)
            continue
        ws = [_WEIGHTS[w] for w in clause if w in _WEIGHTS]
        if ws:
            weight = ws[0]
        for w in clause:
            for d in _DIRS.get(w, ""):
                arms[d] = weight
        clause = []
    if not arms:
        return None
    return {"arms": arms, "dashed": dashed}


def _box_pixels(spec, h):
    w = WIDTH
    cx, cy = 3, h // 2 - 1
    pix = [[0] * w for _ in range(h)]

    def hseg(y, x0, x1):
        for x in range(min(x0, x1), max(x0, x1) + 1):
            if 0 <= x < w and 0 <= y < h:
                pix[y][x] = 1

    def vseg(x, y0, y1):
        for y in range(min(y0, y1), max(y0, y1) + 1):
            if 0 <= x < w and 0 <= y < h:
                pix[y][x] = 1

    if "diag" in spec:
        name = spec["diag"]
        for y in range(h):
            x = (y * w) // h
            if "UPPER LEFT TO LOWER RIGHT" in name or "CROSS" in name:
                pix[y][x] = 1
            if "UPPER RIGHT TO LOWER LEFT" in name or "CROSS" in name:
                pix[y][w - 1 - x] = 1
        return pix

    arms = spec["arms"]
    U, D, L, R = (arms.get(k, 0) for k in "UDLR")
    vdouble = 2 in (U, D)
    hdouble = 2 in (L, R)

    # Горизонтальные «лучи»: из края клетки к центру.
    for arm, sx in ((L, -1), (R, 1)):
        if not arm:
            continue
        edge = 0 if sx < 0 else w - 1
        opp = R if sx < 0 else L
        if arm == 2:
            for side, y in ((-1, cy - 1), (1, cy + 1)):
                near = U if side < 0 else D      # вертикаль с той же стороны
                far = D if side < 0 else U
                if near == 2:
                    end = cx + sx                # внутренняя линия: до ближней вертикали
                elif near == 0 and far == 2:
                    end = cx - sx                # внешняя линия угла: до дальней вертикали
                else:
                    end = cx
                hseg(y, edge, end)
        else:
            if opp:
                end = cx
            elif vdouble:
                end = cx + sx if (U and D) else cx - sx
            else:
                end = cx
            for y in ([cy] if arm == 1 else [cy, cy + 1]):
                hseg(y, edge, end)

    # Вертикальные «лучи».
    for arm, sy in ((U, -1), (D, 1)):
        if not arm:
            continue
        edge = 0 if sy < 0 else h - 1
        opp = D if sy < 0 else U
        if arm == 2:
            for side, x in ((-1, cx - 1), (1, cx + 1)):
                near = L if side < 0 else R
                far = R if side < 0 else L
                if near == 2:
                    end = cy + sy
                elif near == 0 and far == 2:
                    end = cy - sy
                else:
                    end = cy
                vseg(x, edge, end)
        else:
            if opp:
                end = cy
            elif hdouble:
                end = cy + sy if (L and R) else cy - sy
            else:
                end = cy
            for x in ([cx] if arm == 1 else [cx, cx + 1]):
                vseg(x, edge, end)

    if spec["dashed"]:
        horizontal = not (U or D)
        for y in range(h):
            for x in range(w):
                along = x if horizontal else y
                if along % 4 == 3:
                    pix[y][x] = 0
    return pix


# --- блоки и штриховки U+2580–U+259F ----------------------------------------------

def _block_pixels(ch, h):
    code = ord(ch)
    if not 0x2580 <= code <= 0x259F:
        return None
    w = WIDTH
    pix = [[0] * w for _ in range(h)]

    def rect(x0, y0, x1, y1):           # доли клетки 0..1, [x0, x1) × [y0, y1)
        for y in range(round(y0 * h), round(y1 * h)):
            for x in range(round(x0 * w), round(x1 * w)):
                pix[y][x] = 1

    q = {"UL": (0, 0, .5, .5), "UR": (.5, 0, 1, .5),
         "LL": (0, .5, .5, 1), "LR": (.5, .5, 1, 1)}
    quads = {0x2596: "LL", 0x2597: "LR", 0x2598: "UL", 0x2599: "UL LL LR",
             0x259A: "UL LR", 0x259B: "UL UR LL", 0x259C: "UL UR LR",
             0x259D: "UR", 0x259E: "UR LL", 0x259F: "UR LL LR"}
    if code == 0x2580:
        rect(0, 0, 1, .5)
    elif 0x2581 <= code <= 0x2588:          # нижние восьмые … полный блок
        rect(0, 1 - (code - 0x2580) / 8, 1, 1)
    elif 0x2589 <= code <= 0x258F:          # левые 7/8 … 1/8
        rect(0, 0, (0x2590 - code) / 8, 1)
    elif code == 0x2590:
        rect(.5, 0, 1, 1)
    elif code in (0x2591, 0x2592, 0x2593):
        for y in range(h):
            for x in range(w):
                light = (x % 4 == 0 and y % 2 == 0) or (x % 4 == 2 and y % 2 == 1)
                if code == 0x2591:
                    pix[y][x] = int(light)
                elif code == 0x2592:
                    pix[y][x] = int((x + y) % 2 == 0)
                else:
                    pix[y][x] = int(not light)
    elif code == 0x2594:
        rect(0, 0, 1, 1 / 8)
    elif code == 0x2595:
        rect(7 / 8, 0, 1, 1)
    else:
        for name in quads[code].split():
            rect(*q[name])
    return pix


def _pack(pix):
    return bytes(sum(1 << (7 - x) for x, p in enumerate(row) if p) for row in pix)


def _stretch(data, h):
    if h == len(data):
        return bytes(data)
    factor = h // len(data)
    return bytes(b for b in data for _ in range(factor))


@lru_cache(maxsize=4096)
def builtin(ch, h=8):
    """Глиф встроенного шрифта или None, если символа в нём нет."""
    if h not in (8, 16):
        raise ValueError("высота шрифта может быть только 8 или 16")
    if ch == "\0":
        return bytes(h)
    spec = _box_spec(ch)
    if spec is not None:
        return _pack(_box_pixels(spec, h))
    pix = _block_pixels(ch, h)
    if pix is not None:
        return _pack(pix)
    data = GLYPHS.get(ch)
    if data is not None:
        return _stretch(data, h)
    return None


def glyph(ch, h=8, mem=None):
    """Глиф символа: из памяти (для CHARSET), встроенный или «▯»."""
    if mem is not None:
        code = charset.CODES.get(ch)
        if code is not None:
            base = (FONT8 + 8 * code) if h == 8 else (FONT16 + 16 * code)
            return bytes(mem[base:base + h])
    data = builtin(ch, h)
    if data is None:
        data = builtin(FALLBACK, h)
    return data


def has_glyph(ch, h=8):
    return ch in charset.CODES or builtin(ch, h) is not None


def font_rom(h):
    """Начальное содержимое FONT8 (h=8) или FONT16 (h=16) для 256 символов CHARSET."""
    out = bytearray()
    for ch in charset.CHARSET:
        data = builtin(ch, h)
        if data is None:
            data = builtin(FALLBACK, h)
        out += data
    return bytes(out)
