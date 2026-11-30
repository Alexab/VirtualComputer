"""Уровень 1: функции для программ пользователя — тонкие обёртки над памятью и регистрами.

Компьютер включается сам при первом обращении к любой функции (или к vc.mem).
"""

import atexit
import threading

from . import charset as _charset
from . import config as _config
from .console import Console
from .memmap import (
    FRAME_COUNTER, KEY_STATE, MODE_NAMES, MOUSE_BUTTONS, MOUSE_CURSOR,
    MOUSE_INSIDE, MOUSE_X, MOUSE_Y, PAGES, PALETTE, SIZES, TIME_MS, TXT_BG,
    TXT_CUR_ON, TXT_FG, VID_BORDER, VID_DRAW, VID_ERROR, VID_FLIP_REQ,
    VID_HEIGHT, VID_MODE, VID_OK, VID_SHOW, VID_WIDTH, SND_CH, SND_MASTER_VOL,
    PCM_BUF_SIZE, PCM_CTRL, PCM_LEN, PCM_POS, PCM_RATE, PCM_START, PCM_VOLUME,
)
from .memory import rd16, rd32, wr16
from .mouse import BTN_LEFT

_machine = None
_start_lock = threading.Lock()
_finished = False


# --- включение и выключение -----------------------------------------------------

def start(mode=None, width=None, height=None, scale=None, disk=None, threaded=None):
    """Включить компьютер. Необязательно: он включается сам при первом обращении.
    Параметры None берутся из vcomputer.toml. Повторный вызов ничего не делает."""
    global _machine
    with _start_lock:
        if _machine is not None:
            return
        from .machine import Machine

        cfg = _config.load()
        over = {}
        if mode is not None:
            over["mode"] = _config.parse_mode(mode)
        if width is not None:
            over["width"] = width
        if height is not None:
            over["height"] = height
        if scale is not None:
            over["scale"] = scale
        if disk is not None:
            over["disk_root"] = str(disk)
        if threaded is not None:
            over["threaded"] = bool(threaded)
        cfg = cfg.with_overrides(**over)
        err = _config.check_size(cfg.width, cfg.height)
        if err:
            raise ValueError(err)
        m = Machine(cfg)
        m.console = Console(m)
        m.start()
        video = m.video
        backend_cb = video.on_mode_change

        def on_mode_change(w, h):
            if backend_cb:
                backend_cb(w, h)
            m.console.on_mode_change()

        video.on_mode_change = on_mode_change
        _machine = m
        _publish_mem(m.data)
        atexit.register(_finish)


def _publish_mem(data):
    """vc.mem становится обычным атрибутом модуля — без накладных расходов."""
    import sys
    pkg = sys.modules.get(__package__)
    if pkg is not None:
        if data is None:
            pkg.__dict__.pop("mem", None)
        else:
            pkg.mem = data


def _m():
    """Включённый компьютер; если окно закрыто — завершить программу."""
    m = _machine
    if m is None:
        start()
        m = _machine
    if m.quit:
        raise SystemExit(0)
    return m


def _finish(error_text=None):
    """Конец программы: окно остаётся открытым до закрытия (если не задан выход сразу)."""
    global _finished, _machine
    m = _machine
    if m is None or _finished:
        return
    _finished = True
    try:
        if not m.quit and not m.config.exit_on_end:
            m.set_finished(error_text)
            m.wait_closed()
    finally:
        m.shutdown()
        _machine = None
        _publish_mem(None)


def _reset():
    """Выключить компьютер (для тестов)."""
    global _machine, _finished
    if _machine is not None:
        _machine.shutdown()
    _machine = None
    _finished = False
    _publish_mem(None)


def running():
    """False, если окно закрыто."""
    m = _machine
    if m is None:
        start()
        m = _machine
    return not m.quit


def wait():
    """Ждать, пока пользователь закроет окно."""
    m = _m()
    m.wait_closed()


def _mem():
    return _m().data


# --- память ----------------------------------------------------------------------

def peek(addr):
    return _m().memory.peek(addr)


def poke(addr, value):
    _m().memory.poke(addr, value)


def peek16(addr):
    return _m().memory.peek16(addr)


def poke16(addr, value):
    _m().memory.poke16(addr, value)


def peek32(addr):
    return _m().memory.peek32(addr)


def poke32(addr, value):
    _m().memory.poke32(addr, value)


def fill(addr, count, value):
    _m().memory.fill(addr, count, value)


def copy(src, dst, count):
    _m().memory.copy(src, dst, count)


# --- экран -----------------------------------------------------------------------

def set_mode(mode, width=None, height=None):
    """Сменить режим: vc.set_mode(vc.MODE_GFX, 640, 480). Без размера — текущий."""
    m = _m()
    mode = _config.parse_mode(mode)
    v = m.video
    width = v.width if width is None else width
    height = v.height if height is None else height
    err = _config.check_size(width, height)
    if err:
        raise ValueError(err)
    want = (mode, width, height)
    d = m.data
    with m.lock:
        wr16(d, VID_WIDTH, width)
        wr16(d, VID_HEIGHT, height)
        d[VID_MODE] = mode
    while v.applied != want:
        if not m.wait_frames(1):
            raise SystemExit(0)
        if d[VID_ERROR] != VID_OK:
            raise ValueError(f"Видеокарта не приняла режим: код ошибки {d[VID_ERROR]}")


def mode():
    return _m().video.mode


def width():
    return _m().video.width


def height():
    return _m().video.height


def vsync(n=1):
    """Дождаться n-го следующего кадра."""
    m = _m()
    if not m.wait_frames(n):
        raise SystemExit(0)


def flip():
    """Поменять страницы на следующем кадре и дождаться его (двойная буферизация)."""
    m = _m()
    m.data[VID_FLIP_REQ] = 1
    vsync()


def draw_page():
    """Адрес страницы, в которую сейчас рисуем."""
    return PAGES[_m().data[VID_DRAW] & 1]


def show_page():
    """Адрес страницы, которая сейчас показывается."""
    return PAGES[_m().data[VID_SHOW] & 1]


def _byte(v, what):
    if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= 255:
        raise ValueError(f"{what} должен быть числом от 0 до 255, а получено: {v!r}")
    return v


def set_color(i, r, g, b):
    """Изменить цвет i палитры."""
    d = _m().data
    o = PALETTE + 3 * _byte(i, "Номер цвета")
    d[o:o + 3] = bytes((_byte(r, "Красный"), _byte(g, "Зелёный"), _byte(b, "Синий")))


def get_color(i):
    d = _m().data
    o = PALETTE + 3 * _byte(i, "Номер цвета")
    return d[o], d[o + 1], d[o + 2]


def set_border(c):
    _m().data[VID_BORDER] = _byte(c, "Цвет")


def frames():
    """Номер кадра с включения (60 в секунду)."""
    return rd32(_m().data, FRAME_COUNTER)


def millis():
    """Миллисекунды с включения компьютера."""
    return rd32(_m().data, TIME_MS)


# --- текст и консоль ----------------------------------------------------------------

def _con():
    return _m().console


def clear():
    """Очистить экран текущим цветом фона, курсор — в начало."""
    _con().clear()


def write(text, fg=None, bg=None):
    """Вывести текст с курсора; \\n — новая строка, в конце экрана — прокрутка."""
    _con().write(text, fg, bg)


def write_at(col, row, text, fg=None, bg=None):
    """Вывести текст с позиции (col, row), курсор не двигается."""
    _con().write_at(col, row, text, fg, bg)


def set_cursor(col, row):
    _con().set_cursor(col, row)


def cursor():
    return _con().cursor()


def text_cursor(on=True):
    """Показать или скрыть мигающий текстовый курсор."""
    _m().data[TXT_CUR_ON] = 3 if on else 0


def set_text_color(fg, bg=None):
    """Цвет символов (и фона) для следующего вывода, 0–255."""
    d = _m().data
    d[TXT_FG] = _byte(fg, "Цвет символа")
    if bg is not None:
        d[TXT_BG] = _byte(bg, "Цвет фона")


def set_font(h):
    """Высота шрифта текста: 8 или 16."""
    if h not in (8, 16):
        raise ValueError("Высота шрифта может быть только 8 или 16")
    m = _m()
    with m.lock:
        m.video.set_font(h)


def cols():
    return _m().video.cols


def rows():
    return _m().video.rows


def put_char(col, row, ch, fg=None, bg=None):
    c = _con()
    v = c.video
    if not (0 <= col < v.cols and 0 <= row < v.rows):
        raise ValueError(f"Позиция ({col}, {row}) вне экрана")
    c.put(col, row, ch, fg, bg)


def char_at(col, row):
    return _con().char_at(col, row)


def scroll(n=1):
    _con().scroll(n)


CHARSET = _charset.CHARSET
to_code = _charset.to_code
to_char = _charset.to_char
encode = _charset.encode
decode = _charset.decode


# --- клавиатура --------------------------------------------------------------------

def key_down(code):
    """True, если клавиша нажата."""
    return _m().data[KEY_STATE + _byte(code, "Код клавиши")] == 1


def read_key():
    """Следующее событие клавиатуры (код, нажата) или None."""
    return _m().keyboard.read_key()


def read_char():
    """Следующий напечатанный символ или None."""
    return _m().keyboard.read_char()


def read_line(prompt=""):
    """Ввод строки с эхом на экране. Enter — закончить, Backspace — стереть."""
    m = _m()
    con = m.console
    if prompt:
        con.write(prompt)
    text = []
    graphics = m.video.mode != 0
    while True:
        if graphics:
            col, row = con.cursor()
            con.put(col, row, "_")
        ch = m.keyboard.read_char()
        while ch is None:
            vsync()
            ch = m.keyboard.read_char()
        if graphics:
            col, row = con.cursor()
            con.put(col, row, " ")
        if ch in ("\n", "\r"):
            con.write("\n")
            return "".join(text)
        if ch == "\b":
            if text:
                text.pop()
                col, row = con.cursor()
                if col == 0 and row > 0:
                    col, row = con.video.cols - 1, row - 1
                elif col > 0:
                    col -= 1
                con.put(col, row, " ")
                con.set_cursor(col, row)
            continue
        if ch in ("\t", "\x1b") or ord(ch) < 32:
            continue
        text.append(ch)
        con.write(ch)


# --- мышь ----------------------------------------------------------------------------

def mouse_x():
    return rd16(_m().data, MOUSE_X)


def mouse_y():
    return rd16(_m().data, MOUSE_Y)


def mouse_pos():
    d = _m().data
    return rd16(d, MOUSE_X), rd16(d, MOUSE_Y)


def mouse_cell():
    """Клетка текста под курсором мыши: (col, row)."""
    m = _m()
    v = m.video
    x, y = rd16(m.data, MOUSE_X), rd16(m.data, MOUSE_Y)
    return min(x // 8, v.cols - 1), min(y // v.font_h, v.rows - 1)


def mouse_inside():
    return _m().data[MOUSE_INSIDE] == 1


def mouse_down(button=BTN_LEFT):
    return bool(_m().data[MOUSE_BUTTONS] & button)


def mouse_wheel():
    """Накопленная прокрутка колёсика (вверх +); после чтения обнуляется."""
    return _m().mouse.take_wheel()


def read_mouse():
    """Следующее событие мыши MouseEvent(kind, buttons, x, y, wheel) или None."""
    return _m().mouse.read_event()


def mouse_cursor(on=True):
    """Показать или скрыть системный курсор мыши над изображением."""
    _m().data[MOUSE_CURSOR] = 1 if on else 0


# --- звук ----------------------------------------------------------------------------

SQUARE, TRIANGLE, SAW, SINE, NOISE = range(5)


def _channel(ch):
    if not isinstance(ch, int) or not 0 <= ch <= 3:
        raise ValueError(f"Номер звукового канала должен быть от 0 до 3, а получено: {ch!r}")
    return SND_CH + 16 * ch


def tone(ch, freq, ms=0, volume=200, wave=SQUARE, slide=0, attack=1, release=3):
    """Звук на канале ch (0–3): частота в Гц, длительность в мс (0 — пока не stop),
    громкость 0–255, форма волны SQUARE/TRIANGLE/SAW/SINE/NOISE."""
    m = _m()
    base = _channel(ch)
    if not 0 <= freq <= 20000:
        raise ValueError(f"Частота должна быть от 0 до 20000 Гц, а получено: {freq}")
    if not 0 <= ms <= 0xFFFF:
        raise ValueError(f"Длительность должна быть от 0 до 65535 мс, а получено: {ms}")
    d = m.data
    with m.lock:
        wr16(d, base + 0, int(freq))
        d[base + 2] = _byte(volume, "Громкость")
        d[base + 3] = wave if wave in range(5) else SQUARE
        d[base + 4] = 128
        wr16(d, base + 6, int(ms))
        d[base + 8] = _byte(attack, "Нарастание")
        d[base + 9] = _byte(release, "Затухание")
        wr16(d, base + 10, int(slide) & 0xFFFF)
        d[base + 5] = 1 | 2              # включить + перезапуск


def stop(ch):
    """Выключить канал ch (с плавным затуханием)."""
    m = _m()
    m.data[_channel(ch) + 5] &= 0xFE


def stop_all():
    for ch in range(4):
        stop(ch)
    stop_pcm()


def set_volume(v):
    """Общая громкость 0–255."""
    _m().data[SND_MASTER_VOL] = _byte(v, "Громкость")


def play_pcm(start=0, length=None, rate=11025, loop=False, volume=255):
    """Проиграть сэмплы из PCM_BUF (8 бит без знака, 128 — тишина)."""
    m = _m()
    d = m.data
    if length is None:
        length = PCM_BUF_SIZE - start
    if not (0 <= start < PCM_BUF_SIZE and 0 < length <= PCM_BUF_SIZE - start):
        raise ValueError("Начало и длина должны лежать внутри PCM_BUF (32768 байт)")
    with m.lock:
        wr16(d, PCM_START, start)
        wr16(d, PCM_LEN, length)
        wr16(d, PCM_RATE, int(rate))
        wr16(d, PCM_POS, 0)
        d[PCM_VOLUME] = _byte(volume, "Громкость")
        d[PCM_CTRL] = 1 | (2 if loop else 0)


def stop_pcm():
    _m().data[PCM_CTRL] = 0


__all__ = []
_ = (SIZES, MODE_NAMES)
