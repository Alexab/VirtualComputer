"""Окно: размер, масштаб, увеличение и прокрутка изображения (без pygame).

Изображение виртуального экрана (vw × vh) показывается в окне (ww × wh):
- базовый масштаб — вписать в окно: целый, если помещается хотя бы ×1, иначе дробный;
- поверх него — увеличение zoom (Ctrl+колёсико) и прокрутка (Ctrl+правая кнопка);
- reset() — вид по умолчанию (Ctrl+0).
"""

import math

MAX_SCALE = 32
SCREEN_FRACTION = 0.8


def auto_scale(vw, vh, screen_w, screen_h, fraction=SCREEN_FRACTION):
    """Наибольший целый масштаб, при котором окно занимает не больше fraction экрана.
    Если даже ×1 не помещается — дробный масштаб «вписать»."""
    fit = min(screen_w * fraction / vw, screen_h * fraction / vh)
    if fit >= 1:
        return max(1, min(MAX_SCALE, int(fit)))
    return fit


class View:
    def __init__(self, vw, vh, screen_size=(1920, 1080), scale="auto"):
        self.screen_size = screen_size
        self.scale_setting = scale
        self.fullscreen = False
        self.set_virtual(vw, vh)

    # --- вид по умолчанию -----------------------------------------------

    def default_scale(self):
        if self.scale_setting != "auto":
            return self.scale_setting
        return auto_scale(self.vw, self.vh, *self.screen_size)

    def default_window_size(self):
        s = self.default_scale()
        return max(1, round(self.vw * s)), max(1, round(self.vh * s))

    def set_virtual(self, vw, vh):
        """Новое разрешение виртуального экрана — вид сбрасывается."""
        self.vw, self.vh = vw, vh
        self.reset()

    def reset(self):
        self.window_size = self.default_window_size()
        self.zoom = 1
        self.ox = self.oy = 0.0
        self.fullscreen = False

    # --- расчёт -------------------------------------------------------------

    def base_scale(self):
        ww, wh = self.window_size
        fit = min(ww / self.vw, wh / self.vh)
        if fit >= 1:
            return float(int(fit))
        return fit

    def scale(self):
        return self.base_scale() * self.zoom

    def _clamp_offset(self):
        s = self.scale()
        ww, wh = self.window_size
        vis_w = min(self.vw, ww / s)
        vis_h = min(self.vh, wh / s)
        self.ox = min(max(0.0, self.ox), self.vw - vis_w)
        self.oy = min(max(0.0, self.oy), self.vh - vis_h)

    def layout(self):
        """(scale, src, dst): src — область виртуального экрана (x, y, w, h) в целых
        пикселях, dst — куда её нарисовать в окне (x, y, w, h)."""
        self._clamp_offset()
        s = self.scale()
        ww, wh = self.window_size
        sx, sy = int(self.ox), int(self.oy)
        sw = min(self.vw - sx, math.ceil(ww / s) + 1)
        sh = min(self.vh - sy, math.ceil(wh / s) + 1)
        x0 = (ww - self.vw * s) / 2 if self.vw * s < ww else -(self.ox - sx) * s
        y0 = (wh - self.vh * s) / 2 if self.vh * s < wh else -(self.oy - sy) * s
        dst = (round(x0), round(y0), round(sw * s), round(sh * s))
        return s, (sx, sy, sw, sh), dst

    def to_virtual(self, mx, my):
        """Окно -> пиксель виртуального экрана: (x, y, inside); x, y прижаты к краю."""
        s, (sx, sy, _, _), (dx, dy, _, _) = self.layout()
        fx = sx + (mx - dx) / s
        fy = sy + (my - dy) / s
        x, y = math.floor(fx), math.floor(fy)
        inside = 0 <= x < self.vw and 0 <= y < self.vh
        return min(max(x, 0), self.vw - 1), min(max(y, 0), self.vh - 1), inside

    # --- действия пользователя ---------------------------------------------

    def resize(self, ww, wh):
        self.window_size = (max(1, ww), max(1, wh))
        self._clamp_offset()

    def zoom_at(self, mx, my, steps):
        """Увеличить/уменьшить вокруг точки окна (mx, my)."""
        base = self.base_scale()
        max_zoom = max(1, int(MAX_SCALE // max(base, 1)))
        new = min(max(1, self.zoom + steps), max_zoom)
        if new == self.zoom:
            return
        s_old = self.scale()
        _, (sx, sy, _, _), (dx, dy, _, _) = self.layout()
        px = sx + (mx - dx) / s_old            # виртуальная точка под курсором
        py = sy + (my - dy) / s_old
        self.zoom = new
        s_new = self.scale()
        self.ox = px - mx / s_new
        self.oy = py - my / s_new
        self._clamp_offset()

    def pan(self, dx_window, dy_window):
        s = self.scale()
        self.ox -= dx_window / s
        self.oy -= dy_window / s
        self._clamp_offset()

    def step_window(self, delta):
        """Ctrl+= / Ctrl+-: окно на шаг масштаба больше/меньше. Возвращает новый размер."""
        base = self.base_scale()
        cur = int(base) if base >= 1 else 1
        new = max(1, min(MAX_SCALE, cur + delta))
        sw, sh = self.screen_size
        if delta > 0 and (self.vw * new > sw or self.vh * new > sh):
            return self.window_size        # больше экрана не растём
        self.window_size = (self.vw * new, self.vh * new)
        self.zoom = 1
        self.ox = self.oy = 0.0
        return self.window_size
