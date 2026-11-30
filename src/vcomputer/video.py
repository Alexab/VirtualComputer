"""Видеокарта: режимы и разрешения, страницы, палитра, построение кадра из памяти."""

import pygame

from . import glyphs
from .config import check_size
from .memmap import (
    CELL_SIZE, CHAR_W, FONT8, FONT16, MODE_GFX, MODE_NAMES, MODE_RGB, MODE_TEXT,
    PAGE_SIZE, PAGES, PALETTE, SLOW_PIXELS, TXT_COLS, TXT_CUR_ON, TXT_CUR_X,
    TXT_CUR_Y, TXT_FONT_H, TXT_ROWS, VID_DRAW, VID_ERR_PAGE, VID_ERR_SIZE,
    VID_ERR_TYPE, VID_ERROR, VID_FLIP_REQ, VID_HEIGHT, VID_MODE, VID_OK,
    VID_SHOW, VID_SLOWMO, VID_WIDTH,
)
from .memory import rd16, wr16
from .palette import rgb332_palette
from .util import say

FONT_END = FONT16 + 256 * 16
BLINK_FRAMES = 30


def auto_font(width, height):
    """Высота шрифта по умолчанию: 8 до 320×240 включительно, 16 для больших."""
    return 8 if width * height <= 320 * 240 else 16


def validate_mode(mode, width, height):
    if mode not in MODE_NAMES:
        return VID_ERR_TYPE
    err = check_size(width, height)
    if err is None:
        return VID_OK
    if width * height > PAGE_SIZE and "страницу" in err:
        return VID_ERR_PAGE
    return VID_ERR_SIZE


class VideoCard:
    def __init__(self, data, font_setting="auto", warn_slow=True):
        self.data = data
        self.font_setting = font_setting
        self.warn_slow = warn_slow
        self.warned = False
        self.applied = None             # (mode, width, height)
        self.font_h = 8
        self.cols = self.rows = 0
        self.on_mode_change = None      # обратный вызов (width, height)
        self._rgb332 = rgb332_palette()
        self._pal_bytes = None
        self._pal = None
        self._font_bytes = None
        self._glyph_cache = {}
        self._text_surf = None
        self._prev_cells = None
        self._cursor_cell = None
        self._slow_surf = None
        self._slow_row = 0
        self._keep = None

    # --- режимы -------------------------------------------------------------

    @property
    def mode(self):
        return self.applied[0]

    @property
    def width(self):
        return self.applied[1]

    @property
    def height(self):
        return self.applied[2]

    def apply_mode(self, mode, width, height):
        """Применить режим (уже проверенный). Обе страницы очищаются."""
        d = self.data
        d[VID_MODE] = mode
        wr16(d, VID_WIDTH, width)
        wr16(d, VID_HEIGHT, height)
        d[VID_ERROR] = VID_OK
        for page in PAGES:
            d[page:page + PAGE_SIZE] = bytes(PAGE_SIZE)
        self.applied = (mode, width, height)
        self.font_h = auto_font(width, height) if self.font_setting == "auto" else self.font_setting
        d[TXT_FONT_H] = self.font_h
        self._update_text_geometry()
        d[TXT_CUR_X] = d[TXT_CUR_Y] = 0
        self._prev_cells = None
        self._text_surf = None
        self._slow_surf = None
        if self.warn_slow and not self.warned and width * height > SLOW_PIXELS:
            self.warned = True
            say(f"vcomputer: режим {width}x{height} - {width * height} пикселей. "
                "Рисование по одному пикселю на Python будет медленным; "
                "для игр удобнее 320x240 или 160x120. "
                "(Отключить предупреждение: warn_slow = false в vcomputer.toml)")
        if self.on_mode_change:
            self.on_mode_change(width, height)

    def _update_text_geometry(self):
        d = self.data
        self.cols = self.width // CHAR_W
        self.rows = self.height // self.font_h
        wr16(d, TXT_COLS, self.cols)
        wr16(d, TXT_ROWS, self.rows)
        self._prev_cells = None
        self._text_surf = None

    def set_font(self, h):
        self.font_h = h
        self.data[TXT_FONT_H] = h
        self._update_text_geometry()

    def update_mode(self):
        """Проверка регистров: программа могла записать новый режим или шрифт."""
        d = self.data
        want = (d[VID_MODE], rd16(d, VID_WIDTH), rd16(d, VID_HEIGHT))
        if want != self.applied:
            err = validate_mode(*want)
            d[VID_ERROR] = err
            if err == VID_OK:
                self.apply_mode(*want)
            return
        fh = d[TXT_FONT_H]
        if fh != self.font_h:
            if fh in (8, 16):
                self.set_font(fh)
            else:
                d[TXT_FONT_H] = self.font_h

    def handle_flip(self):
        """Запрос смены страниц (VID_FLIP_REQ)."""
        d = self.data
        if d[VID_FLIP_REQ]:
            show, draw = d[VID_SHOW] & 1, d[VID_DRAW] & 1
            if show == draw:          # первый flip: начинаем рисовать во второй странице
                d[VID_DRAW] = 1 - show
            else:
                d[VID_SHOW], d[VID_DRAW] = draw, show
            d[VID_FLIP_REQ] = 0

    # --- палитра и шрифт ------------------------------------------------

    def palette(self):
        raw = bytes(self.data[PALETTE:PALETTE + 768])
        if raw != self._pal_bytes:
            self._pal_bytes = raw
            self._pal = [tuple(raw[i:i + 3]) for i in range(0, 768, 3)]
            self._glyph_cache.clear()
            self._prev_cells = None
        return self._pal

    def _check_font(self):
        raw = bytes(self.data[FONT8:FONT_END])
        if raw != self._font_bytes:
            self._font_bytes = raw
            self._glyph_cache.clear()
            self._prev_cells = None

    def _glyph_surface(self, cp, fg, bg, fh, pal):
        key = (cp, fg, bg, fh)
        surf = self._glyph_cache.get(key)
        if surf is None:
            if len(self._glyph_cache) > 20000:
                self._glyph_cache.clear()
            rows = glyphs.glyph(chr(cp), fh, self.data)
            pixels = bytes((r >> (7 - x)) & 1 for r in rows for x in range(8))
            surf = pygame.image.frombytes(pixels, (8, fh), "P")
            surf.set_palette([pal[bg], pal[fg]])
            self._glyph_cache[key] = surf
        return surf

    # --- построение кадра ---------------------------------------------------

    def render(self, frame_no=0):
        """Кадр в разрешении виртуального экрана (pygame.Surface)."""
        mode, w, h = self.applied
        page = PAGES[self.data[VID_SHOW] & 1]
        if mode == MODE_TEXT:
            surf = self._render_text(page, frame_no)
        else:
            buf = bytes(self.data[page:page + w * h])
            surf = pygame.image.frombuffer(buf, (w, h), "P")
            self._keep = buf
            surf.set_palette(self.palette() if mode == MODE_GFX else self._rgb332)
        slow = self.data[VID_SLOWMO]
        if slow:
            return self._slowmo(surf, slow)
        self._slow_surf = None
        return surf

    def _render_text(self, page, frame_no):
        d = self.data
        mode, w, h = self.applied
        cols, rows, fh = self.cols, self.rows, self.font_h
        pal = self.palette()
        self._check_font()
        if self._text_surf is None or self._text_surf.get_size() != (w, h):
            self._text_surf = pygame.Surface((w, h))
            self._prev_cells = None
        surf = self._text_surf
        n = cols * rows
        cells = bytes(d[page:page + n * CELL_SIZE])
        prev = self._prev_cells
        if prev is None or len(prev) != len(cells):
            surf.fill(pal[0])
            prev = None
        if self._cursor_cell is not None and prev is not None:
            # клетку, где был курсор, перерисовываем
            o = self._cursor_cell * CELL_SIZE
            if o + CELL_SIZE <= len(prev):
                prev = prev[:o] + b"\xff\xff\xff\xff" + prev[o + CELL_SIZE:]
        self._cursor_cell = None
        blit = surf.blit
        gs = self._glyph_surface
        for i in range(n):
            o = i * CELL_SIZE
            cell = cells[o:o + CELL_SIZE]
            if prev is not None and cell == prev[o:o + CELL_SIZE]:
                continue
            row, col = divmod(i, cols)
            blit(gs(cell[0] | cell[1] << 8, cell[2], cell[3], fh, pal), (col * CHAR_W, row * fh))
        self._prev_cells = cells
        # курсор
        cur_on = d[TXT_CUR_ON]
        cx, cy = d[TXT_CUR_X], d[TXT_CUR_Y]
        visible = cur_on & 1 and (not cur_on & 2 or (frame_no // BLINK_FRAMES) % 2 == 0)
        if visible and cx < cols and cy < rows:
            idx = cy * cols + cx
            fg = cells[idx * CELL_SIZE + 2] if idx * CELL_SIZE + 2 < len(cells) else 7
            thick = 1 if fh == 8 else 2
            surf.fill(pal[fg], (cx * CHAR_W, cy * fh + fh - thick, CHAR_W, thick))
            self._cursor_cell = idx
        return surf

    def _slowmo(self, fresh, rows_per_tick):
        """Медленная видеокарта: кадр обновляется по rows_per_tick строк за тик."""
        w, h = fresh.get_size()
        if self._slow_surf is None or self._slow_surf.get_size() != (w, h):
            self._slow_surf = pygame.Surface((w, h))
            self._slow_row = 0
        y = self._slow_row
        n = min(rows_per_tick, h - y)
        self._slow_surf.blit(fresh, (0, y), (0, y, w, n))
        self._slow_row = (y + n) % h
        return self._slow_surf

    def snapshot(self):
        """Текущий кадр без курсора (для скриншота)."""
        return self.render().copy()


__all__ = ["VideoCard", "auto_font", "validate_mode", "MODE_GFX", "MODE_RGB", "MODE_TEXT"]
