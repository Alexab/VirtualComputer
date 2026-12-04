"""Всё, что касается pygame: окно, события, вывод кадра, служебные клавиши."""

import os
import sys
import time
from pathlib import Path

import pygame

from . import glyphs
from .keyboard import MOD_ALT, MOD_CTRL, MOD_SHIFT, SDL_SCANCODES
from .memmap import MODE_NAMES, MOUSE_CURSOR, MOUSE_INSIDE, VID_BORDER
from .mouse import BTN_LEFT, BTN_MIDDLE, BTN_RIGHT
from .view import View

# scancode SDL служебных клавиш (работают вместе с Ctrl)
SC_F1, SC_F2, SC_F9, SC_F11, SC_F12 = 58, 59, 66, 68, 69
SC_G, SC_0, SC_MINUS, SC_EQUALS = 10, 39, 45, 46
SC_KP_MINUS, SC_KP_PLUS, SC_KP0 = 86, 87, 98
SERVICE = {SC_F1, SC_F2, SC_F9, SC_F11, SC_F12, SC_G, SC_0, SC_MINUS, SC_EQUALS,
           SC_KP_MINUS, SC_KP_PLUS, SC_KP0}
# листание монитора памяти (Ctrl+стрелки, Ctrl+PageUp/PageDown, Ctrl+Home)
SC_HOME, SC_PGUP, SC_PGDN, SC_DOWN, SC_UP = 74, 75, 78, 81, 82
MONITOR_KEYS = {SC_HOME, SC_PGUP, SC_PGDN, SC_DOWN, SC_UP}

PYGAME_BUTTONS = {1: BTN_LEFT, 2: BTN_MIDDLE, 3: BTN_RIGHT}


def _dpi_aware():
    if sys.platform != "win32":
        return
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except (AttributeError, OSError):
            ctypes.windll.user32.SetProcessDPIAware()
    except (AttributeError, OSError):
        pass


def _mods(mod):
    m = 0
    if mod & pygame.KMOD_SHIFT:
        m |= MOD_SHIFT
    if mod & pygame.KMOD_CTRL:
        m |= MOD_CTRL
    if mod & pygame.KMOD_ALT:
        m |= MOD_ALT
    return m


class PygameBackend:
    def __init__(self, machine):
        self.m = machine
        self.view = None
        self.window = None
        self.grid = False
        self.overlay = False
        self.monitor = False
        self.monitor_addr = 0
        self._consumed = set()         # служебные клавиши, чьё отпускание не нужно программе
        self._panning = False
        self._suppress_text = False
        self._text_cache = {}
        self._screen_size = (1920, 1080)

    # --- окно -------------------------------------------------------------------

    def open(self):
        _dpi_aware()
        os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
        pygame.display.init()
        try:
            sizes = pygame.display.get_desktop_sizes()
            if sizes and sizes[0][0] > 0:
                self._screen_size = sizes[0]
        except pygame.error:
            pass
        v = self.m.video
        self.view = View(v.width, v.height, self._screen_size, self.m.config.scale)
        self._make_window()
        if self.m.config.fullscreen:
            self.toggle_fullscreen()
        if os.name == "nt" and os.environ.get("VCOMPUTER_LAUNCHED_FROM_HELPER") == "1":
            self._focus_from_helper()
        pygame.key.set_repeat(400, 35)
        pygame.key.start_text_input()
        self.update_title()

    def _focus_from_helper(self):
        """Активировать окно учебной программы поверх браузера."""
        try:
            import ctypes
            info = pygame.display.get_wm_info()
            handle = info.get("window")
            if handle:
                user32 = ctypes.windll.user32
                kernel32 = ctypes.windll.kernel32
                hwnd = ctypes.c_void_p(handle)
                user32.GetForegroundWindow.restype = ctypes.c_void_p
                user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
                user32.GetWindowThreadProcessId.restype = ctypes.c_ulong
                user32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
                user32.BringWindowToTop.argtypes = [ctypes.c_void_p]
                user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
                user32.SetActiveWindow.argtypes = [ctypes.c_void_p]
                user32.AttachThreadInput.argtypes = [ctypes.c_ulong, ctypes.c_ulong, ctypes.c_int]
                user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                                ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                                ctypes.c_int, ctypes.c_uint]
                kernel32.GetCurrentThreadId.restype = ctypes.c_ulong

                foreground = user32.GetForegroundWindow()
                foreground_thread = (user32.GetWindowThreadProcessId(foreground, None)
                                     if foreground else 0)
                current_thread = kernel32.GetCurrentThreadId()
                attached = False
                user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                try:
                    if foreground_thread and foreground_thread != current_thread:
                        attached = bool(user32.AttachThreadInput(
                            foreground_thread, current_thread, True))
                    user32.BringWindowToTop(hwnd)
                    user32.SetActiveWindow(hwnd)
                    user32.SetForegroundWindow(hwnd)
                finally:
                    if attached:
                        user32.AttachThreadInput(foreground_thread, current_thread, False)

                # Windows may refuse activation when another process owns foreground.
                # Put the new window at the top of the normal Z order as a visible fallback.
                if user32.GetForegroundWindow() != hwnd.value:
                    user32.SetWindowPos(hwnd, ctypes.c_void_p(0), 0, 0, 0, 0,
                                        0x0001 | 0x0002 | 0x0010 | 0x0040)
        except Exception:  # noqa: BLE001 — focus is best-effort and must not stop a learner's program
            pass

    def _make_window(self):
        if self.view.fullscreen:
            self.window = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
            self.view.resize(*self.window.get_size())
        else:
            self.window = pygame.display.set_mode(self.view.window_size, pygame.RESIZABLE)

    def on_mode_change(self, width, height):
        if self.view is None:
            return                     # окно ещё не открыто
        self.view.set_virtual(width, height)
        self._make_window()

    def toggle_fullscreen(self):
        if self.view.fullscreen:
            self.view.fullscreen = False
            self.view.window_size = self.view.default_window_size()
        else:
            self.view.fullscreen = True
        self._make_window()

    def reset_view(self):
        self.view.reset()
        self._make_window()

    def update_title(self):
        if self.window is None:
            return
        cfg = self.m.config
        title = cfg.name or "vcomputer"
        if self.m.paused:
            title += " — пауза (Ctrl+F9)"
        if self.m.error_text:
            title += " — ошибка в программе"
        elif self.m.finished:
            title += " — программа завершена"
        pygame.display.set_caption(title)

    def close(self):
        if pygame.display.get_init():
            pygame.display.quit()
        self.window = None

    # --- события ------------------------------------------------------------

    def poll(self):
        m = self.m
        kb, mouse, view = m.keyboard, m.mouse, self.view
        for e in pygame.event.get():
            t = e.type
            if t == pygame.QUIT:
                m.on_close()
                return
            if t == pygame.KEYDOWN or t == pygame.KEYUP:
                pressed = t == pygame.KEYDOWN
                mods = _mods(e.mod)
                kb.set_mods(mods)
                if pressed:
                    self._suppress_text = False
                    if mods & MOD_CTRL and (e.scancode in SERVICE or
                                            self.monitor and e.scancode in MONITOR_KEYS):
                        self._service(e.scancode)
                        self._suppress_text = True
                        self._consumed.add(e.scancode)
                        continue
                elif e.scancode in self._consumed:
                    self._consumed.discard(e.scancode)    # отпускание служебной клавиши
                    continue
                code = SDL_SCANCODES.get(e.scancode)
                if code is not None:
                    kb.inject(code, pressed)
            elif t == pygame.TEXTINPUT:
                if self._suppress_text:
                    self._suppress_text = False
                    continue
                kb.push_text(e.text)
            elif t == pygame.MOUSEMOTION:
                if self._panning:
                    view.pan(*e.rel)
                else:
                    x, y, inside = view.to_virtual(*e.pos)
                    mouse.move(x, y, inside)
            elif t == pygame.MOUSEBUTTONDOWN or t == pygame.MOUSEBUTTONUP:
                pressed = t == pygame.MOUSEBUTTONDOWN
                if e.button == 3 and (self._panning or pressed and pygame.key.get_mods() & pygame.KMOD_CTRL):
                    self._panning = pressed
                    continue
                btn = PYGAME_BUTTONS.get(e.button)
                if btn is not None:
                    x, y, inside = view.to_virtual(*e.pos)
                    mouse.move(x, y, inside)
                    mouse.button(btn, pressed)
            elif t == pygame.MOUSEWHEEL:
                if pygame.key.get_mods() & pygame.KMOD_CTRL:
                    view.zoom_at(*pygame.mouse.get_pos(), e.y)
                else:
                    mouse.wheel(e.y)
            elif t == pygame.WINDOWLEAVE:
                m.data[MOUSE_INSIDE] = 0
            elif t == pygame.WINDOWFOCUSLOST:
                kb.release_all()
                mouse.release_all()
                self._panning = False
            elif t in (pygame.WINDOWSIZECHANGED, pygame.WINDOWRESIZED):
                if not view.fullscreen:
                    view.resize(e.x, e.y)
        if self.window is not None:
            inside = m.data[MOUSE_INSIDE]
            pygame.mouse.set_visible(bool(m.data[MOUSE_CURSOR]) or not inside)

    def _service(self, sc):
        m = self.m
        if sc in (SC_0, SC_KP0):
            self.reset_view()
        elif sc in (SC_EQUALS, SC_KP_PLUS):
            if not self.view.fullscreen:
                self.view.step_window(+1)
                self._make_window()
        elif sc in (SC_MINUS, SC_KP_MINUS):
            if not self.view.fullscreen:
                self.view.step_window(-1)
                self._make_window()
        elif sc == SC_F11:
            self.toggle_fullscreen()
        elif sc == SC_G:
            self.grid = not self.grid
        elif sc == SC_F2:
            self.monitor = not self.monitor
        elif sc in MONITOR_KEYS:
            step = {SC_UP: -16, SC_DOWN: 16, SC_PGUP: -256, SC_PGDN: 256}.get(sc)
            if step is None:                       # Ctrl+Home — страница VID_DRAW
                from .memmap import PAGES, VID_DRAW
                self.monitor_addr = PAGES[m.data[VID_DRAW] & 1]
            else:
                self.monitor_addr = max(0, min(len(m.data) - 256, self.monitor_addr + step))
        elif sc == SC_F1:
            self.overlay = not self.overlay
        elif sc == SC_F9:
            m.paused = not m.paused
            self.update_title()
        elif sc == SC_F12:
            self.screenshot()

    def screenshot(self):
        folder = Path.cwd() / "screenshots"
        folder.mkdir(exist_ok=True)
        name = time.strftime("vcomputer_%Y%m%d_%H%M%S.png")
        pygame.image.save(self.m.video.render(), str(folder / name))
        self._flash = (f"Скриншот: screenshots/{name}", time.perf_counter())

    # --- вывод ----------------------------------------------------------------

    def present(self, frame):
        if self.window is None:
            return
        m = self.m
        if m.title_dirty:
            m.title_dirty = False
            self.update_title()
        win = self.window
        pal = m.video.palette()
        win.fill(pal[m.data[VID_BORDER]])
        s, (sx, sy, sw, sh), (dx, dy, dw, dh) = self.view.layout()
        if sw > 0 and sh > 0:
            part = frame.subsurface((sx, sy, sw, sh)) if (sw, sh) != frame.get_size() else frame
            scaled = pygame.transform.scale(part, (max(1, dw), max(1, dh)))
            win.blit(scaled, (dx, dy))
            if self.grid and s >= 8:
                self._draw_grid(s, dx, dy, sw, sh)
        if self.monitor:
            self._draw_monitor()
        if self.overlay:
            self._draw_overlay()
        if m.error_text:
            self._draw_text_box(m.error_text, (255, 255, 255), (160, 0, 40), bottom=True)
        flash = getattr(self, "_flash", None)
        if flash and time.perf_counter() - flash[1] < 2:
            self._draw_text_box(flash[0], (0, 0, 0), (255, 236, 39), top=True)
        pygame.display.flip()

    def _draw_grid(self, s, dx, dy, sw, sh):
        color = (60, 60, 60)
        ww, wh = self.window.get_size()
        for i in range(sw + 1):
            x = round(dx + i * s)
            if 0 <= x < ww:
                pygame.draw.line(self.window, color, (x, max(0, dy)), (x, min(wh, dy + sh * s)))
        for j in range(sh + 1):
            y = round(dy + j * s)
            if 0 <= y < wh:
                pygame.draw.line(self.window, color, (max(0, dx), y), (min(ww, dx + sw * s), y))

    def _text_surface(self, text, fg, bg, scale=2):
        key = (text, fg, bg, scale)
        surf = self._text_cache.get(key)
        if surf is None:
            if len(self._text_cache) > 200:
                self._text_cache.clear()
            w = 8 * len(text)
            pixels = bytearray(w * 8)
            for i, ch in enumerate(text):
                rows = glyphs.glyph(ch, 8)
                for y, r in enumerate(rows):
                    for x in range(8):
                        if (r >> (7 - x)) & 1:
                            pixels[y * w + i * 8 + x] = 1
            small = pygame.image.frombytes(bytes(pixels), (max(1, w), 8), "P")
            small.set_palette([bg, fg])
            surf = pygame.transform.scale(small, (max(1, w) * scale, 8 * scale))
            self._text_cache[key] = surf
        return surf

    def _draw_text_box(self, text, fg, bg, top=False, bottom=False, scale=None):
        ww, wh = self.window.get_size()
        if scale is None:
            scale = 2 if ww >= 8 * 2 * min(len(text), 40) else 1
        lines = []
        per_line = max(1, (ww - 8) // (8 * scale))
        for part in text.split("\n"):
            while len(part) > per_line:
                lines.append(part[:per_line])
                part = part[per_line:]
            lines.append(part)
        h = len(lines) * 8 * scale + 8
        y0 = wh - h if bottom else 0
        self.window.fill(bg, (0, y0, ww, h))
        for i, line in enumerate(lines):
            self.window.blit(self._text_surface(line, fg, bg, scale), (4, y0 + 4 + i * 8 * scale))

    def _draw_monitor(self):
        """Ctrl+F2: 16 строк по 16 байт памяти; Ctrl+стрелки/PageUp/PageDown — листать."""
        d = self.m.data
        a0 = self.monitor_addr
        lines = ["Память (Ctrl+стрелки, Ctrl+PgUp/PgDn, Ctrl+Home - страница рисования)"]
        for r in range(16):
            a = a0 + r * 16
            chunk = d[a:a + 16]
            hexes = " ".join(f"{b:02X}" for b in chunk)
            text = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
            lines.append(f"{a:06X}  {hexes}  {text}")
        self._draw_text_box("\n".join(lines), (200, 255, 200), (0, 30, 0), bottom=True, scale=1)

    def _draw_overlay(self):
        m = self.m
        v = m.video
        mx, my = pygame.mouse.get_pos()
        x, y, inside = self.view.to_virtual(mx, my)
        lines = [
            f"FPS {m.fps_measured:4.1f}  кадр {m.frame_time_ms:4.1f} мс",
            f"{v.width}x{v.height} {MODE_NAMES[v.mode]}  шрифт 8x{v.font_h}  "
            f"масштаб {self.view.scale():.2g}",
        ]
        if inside:
            lines.append(f"мышь {x},{y}")
        self._draw_text_box("\n".join(lines), (255, 255, 255), (0, 0, 0), top=True)
