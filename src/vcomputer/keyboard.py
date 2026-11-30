"""Клавиатура: коды клавиш, таблица состояния, очереди событий и символов.

Коды привязаны к физическим клавишам (scancode), поэтому KEY_W — одна и та же
клавиша в любой раскладке. Символы (с учётом раскладки и регистра) идут в
отдельную очередь.
"""

from .memmap import (
    CHAR_BUF, CHAR_HEAD, CHAR_OVERFLOW, CHAR_QUEUE, CHAR_SIZE, CHAR_TAIL,
    KEY_EV_HEAD, KEY_EV_OVERFLOW, KEY_EV_SIZE, KEY_EV_TAIL, KEY_EVENTS,
    KEY_MODS, KEY_QUEUE, KEY_STATE,
)

# --- коды клавиш -------------------------------------------------------------

KEY_BACKSPACE = 0x08
KEY_TAB = 0x09
KEY_ENTER = 0x0D
KEY_ESC = 0x1B
KEY_SPACE = 0x20
KEY_LEFT, KEY_RIGHT, KEY_UP, KEY_DOWN = 0x80, 0x81, 0x82, 0x83
KEY_HOME, KEY_END, KEY_PAGE_UP, KEY_PAGE_DOWN = 0x84, 0x85, 0x86, 0x87
KEY_INSERT, KEY_DELETE = 0x88, 0x89
KEY_LSHIFT, KEY_RSHIFT, KEY_LCTRL, KEY_RCTRL, KEY_LALT, KEY_RALT = range(0xA0, 0xA6)
KEY_MINUS, KEY_EQUALS, KEY_LBRACKET, KEY_RBRACKET, KEY_BACKSLASH = range(0xB0, 0xB5)
KEY_SEMICOLON, KEY_QUOTE, KEY_BACKQUOTE, KEY_COMMA, KEY_PERIOD, KEY_SLASH = range(0xB5, 0xBB)
KEY_CAPS_LOCK = 0xBB

# Цифры 0–9 и буквы A–Z: коды совпадают с ASCII.
_NAMES = {f"KEY_{d}": 0x30 + d for d in range(10)}
_NAMES.update({f"KEY_{chr(c)}": c for c in range(ord("A"), ord("Z") + 1)})
_NAMES.update({f"KEY_F{n}": 0x90 + n - 1 for n in range(1, 13)})
_NAMES.update({f"KEY_KP{d}": 0xC0 + d for d in range(10)})
globals().update(_NAMES)

#: Все константы KEY_* этого модуля.
KEY_CONSTANTS = {k: v for k, v in globals().items() if k.startswith("KEY_") and isinstance(v, int)}

# Флаги события
EV_PRESSED = 0x01
MOD_SHIFT = 0x02
MOD_CTRL = 0x04
MOD_ALT = 0x08
EV_REPEAT = 0x10

# --- scancode SDL -> код клавиши ------------------------------------------------

SDL_SCANCODES = {
    40: KEY_ENTER, 41: KEY_ESC, 42: KEY_BACKSPACE, 43: KEY_TAB, 44: KEY_SPACE,
    45: KEY_MINUS, 46: KEY_EQUALS, 47: KEY_LBRACKET, 48: KEY_RBRACKET,
    49: KEY_BACKSLASH, 51: KEY_SEMICOLON, 52: KEY_QUOTE, 53: KEY_BACKQUOTE,
    54: KEY_COMMA, 55: KEY_PERIOD, 56: KEY_SLASH, 57: KEY_CAPS_LOCK,
    73: KEY_INSERT, 74: KEY_HOME, 75: KEY_PAGE_UP, 76: KEY_DELETE, 77: KEY_END,
    78: KEY_PAGE_DOWN, 79: KEY_RIGHT, 80: KEY_LEFT, 81: KEY_DOWN, 82: KEY_UP,
    88: KEY_ENTER,
    224: KEY_LCTRL, 225: KEY_LSHIFT, 226: KEY_LALT,
    228: KEY_RCTRL, 229: KEY_RSHIFT, 230: KEY_RALT,
}
SDL_SCANCODES.update({4 + i: ord("A") + i for i in range(26)})          # A–Z
SDL_SCANCODES.update({30 + i: ord("1") + i for i in range(9)})          # 1–9
SDL_SCANCODES[39] = ord("0")
SDL_SCANCODES.update({58 + i: 0x90 + i for i in range(12)})             # F1–F12
SDL_SCANCODES.update({89 + i: 0xC1 + i for i in range(9)})              # KP1–KP9
SDL_SCANCODES[98] = 0xC0                                                # KP0

# Клавиши, которые сами по себе дают символ в очереди символов
CONTROL_CHARS = {KEY_ENTER: "\n", KEY_BACKSPACE: "\b", KEY_TAB: "\t", KEY_ESC: "\x1b"}


def ring_push(data, buf, head_reg, tail_reg, overflow_reg, size, entry):
    """Запись в кольцевой буфер (делает устройство). entry — bytes длины записи."""
    rec = len(entry)
    head, tail = data[head_reg], data[tail_reg]
    nxt = (tail + 1) % size
    if nxt == head:
        if data[overflow_reg] < 255:
            data[overflow_reg] += 1
        return False
    data[buf + tail * rec:buf + (tail + 1) * rec] = entry
    data[tail_reg] = nxt
    return True


def ring_pop(data, buf, head_reg, tail_reg, size, rec):
    """Чтение из кольцевого буфера (делает программа). None — пусто."""
    head, tail = data[head_reg], data[tail_reg]
    if head == tail:
        return None
    entry = bytes(data[buf + head * rec:buf + (head + 1) * rec])
    data[head_reg] = (head + 1) % size
    return entry


class Keyboard:
    def __init__(self, data):
        self.data = data
        data[KEY_EV_SIZE] = KEY_QUEUE
        data[CHAR_SIZE] = CHAR_QUEUE

    def set_mods(self, mods):
        self.data[KEY_MODS] = mods & (MOD_SHIFT | MOD_CTRL | MOD_ALT)

    def inject(self, code, pressed, mods=None):
        """Нажатие/отпускание клавиши с кодом code (0–255)."""
        d = self.data
        if mods is not None:
            self.set_mods(mods)
        repeat = pressed and d[KEY_STATE + code] == 1
        d[KEY_STATE + code] = 1 if pressed else 0
        flags = d[KEY_MODS] | (EV_PRESSED if pressed else 0) | (EV_REPEAT if repeat else 0)
        ring_push(d, KEY_EVENTS, KEY_EV_HEAD, KEY_EV_TAIL, KEY_EV_OVERFLOW,
                  KEY_QUEUE, bytes((code, flags)))
        if pressed and code in CONTROL_CHARS:
            self.push_char(CONTROL_CHARS[code])

    def push_char(self, ch):
        cp = ord(ch)
        if cp > 0xFFFF:
            cp = 0xFFFD
        ring_push(self.data, CHAR_BUF, CHAR_HEAD, CHAR_TAIL, CHAR_OVERFLOW,
                  CHAR_QUEUE, cp.to_bytes(2, "little"))

    def push_text(self, text):
        for ch in text:
            self.push_char(ch)

    def release_all(self):
        """Окно потеряло фокус — все клавиши считаются отпущенными."""
        d = self.data
        for code in range(256):
            if d[KEY_STATE + code]:
                self.inject(code, False)

    # --- чтение (используется API) ---------------------------------------

    def read_key(self):
        e = ring_pop(self.data, KEY_EVENTS, KEY_EV_HEAD, KEY_EV_TAIL, KEY_QUEUE, 2)
        if e is None:
            return None
        return e[0], bool(e[1] & EV_PRESSED)

    def read_char(self):
        e = ring_pop(self.data, CHAR_BUF, CHAR_HEAD, CHAR_TAIL, CHAR_QUEUE, 2)
        if e is None:
            return None
        return chr(e[0] | e[1] << 8)
