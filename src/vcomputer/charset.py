"""Сокращённая таблица символов: 256 символов с редактируемым шрифтом в памяти.

В текстовой странице хранится Юникод (обычный ``ord()``), а эта таблица даёт
8-битные коды там, где нужен один байт на символ, и определяет, у каких
символов шрифт лежит в памяти (FONT8, FONT16) и может быть перерисован.
"""

_PARTS = (
    "\0",
    "☺☻♥♦♣♠•◘○◙♂♀♪♫☼►◄↕‼¶§▬↨↑↓→←∟↔▲▼",          # 0x01–0x1F значки
    "".join(chr(c) for c in range(0x20, 0x7F)),  # 0x20–0x7E ASCII
    "⌂",                                          # 0x7F
    "АБВГДЕЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ",           # 0x80–0x9F
    "абвгдежзийклмнопрстуфхцчшщъыьэюя",           # 0xA0–0xBF
    "─│┌┐└┘├┤┬┴┼",                                # 0xC0–0xCA одинарные линии
    "═║╔╗╚╝╠╣╦╩╬",                                # 0xCB–0xD5 двойные линии
    "█▀▄▌▐░▒▓",                                   # 0xD6–0xDD блоки
    "╟╢╤╧╞╡╥╨",                                   # 0xDE–0xE5 смешанные стыки
    "■□▪●◆◇★☆✓✗",                                 # 0xE6–0xEF игровые значки
    "Ёё",                                         # 0xF0–0xF1
    "°±×÷≤≥≠∞√π«»№€",                             # 0xF2–0xFF
)

#: Кортеж из 256 символов: CHARSET[код] -> символ.
CHARSET = tuple("".join(_PARTS))

#: Обратная таблица: символ -> код.
CODES = {ch: code for code, ch in enumerate(CHARSET)}

assert len(CHARSET) == 256, len(CHARSET)
assert len(CODES) == 256, "символы в таблице повторяются"

UNKNOWN_CODE = CODES["?"]


def to_code(ch):
    """Код символа в сокращённой таблице или ``None``, если его там нет."""
    if not isinstance(ch, str) or len(ch) != 1:
        raise TypeError(f"Нужен один символ (строка длины 1), а получено: {ch!r}")
    return CODES.get(ch)


def to_char(code):
    """Символ по коду сокращённой таблицы (0–255)."""
    if not isinstance(code, int) or isinstance(code, bool):
        raise TypeError(f"Код должен быть целым числом, а получено: {code!r}")
    if not 0 <= code <= 255:
        raise ValueError(f"Код символа должен быть от 0 до 255, а получено: {code}")
    return CHARSET[code]


def encode(text):
    """Строку -> bytes по сокращённой таблице; неизвестные символы -> «?»."""
    return bytes(CODES.get(ch, UNKNOWN_CODE) for ch in text)


def decode(data):
    """bytes по сокращённой таблице -> строка."""
    return "".join(CHARSET[b] for b in data)
