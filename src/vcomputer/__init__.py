"""Virtual Computer — учебный виртуальный компьютер.

Штатное подключение в программе::

    import vcomputer as vc

    vc.write("Привет!\\n")
    vc.poke16(vc.VIDEO0, ord("Ж"))

Компьютер включается сам при первом обращении к функции или к vc.mem;
сам по себе import окно не открывает. ``from vcomputer import *`` намеренно
ничего не импортирует (__all__ пуст): пишите ``vc.имя``.
"""

from ._version import HW_VERSION as HW_VERSION, __version__ as __version__
from .lab import (  # noqa: F401 — адреса дополнительного профиля 3
    GPIO_DIR, GPIO_OUT, GPIO_IN, GPIO_CONNECTED, GPIO_ERROR,
    TIMER_PERIOD, TIMER_CTRL, TIMER_PENDING, TIMER_ACK, TIMER_MASK, TIMER_VECTOR, TIMER_STATUS,
    ADC_VALUE, ADC_STATUS, PWM_DUTY, PWM_PIN, PWM_CTRL, PWM_PERIOD,
    UART_RX, UART_TX, UART_CTRL, UART_STATUS, UART_RX_COUNT, UART_TX_COUNT,
    SPI_SELECT, SPI_TX, SPI_CTRL, SPI_RX, SPI_STATUS,
    I2C_ADDR, I2C_FIELD, I2C_CTRL, I2C_DATA, I2C_STATUS,
)
from .memmap import (  # noqa: F401 — адреса и регистры для программ
    CHAR_BUF, CHAR_HEAD, CHAR_OVERFLOW, CHAR_SIZE, CHAR_TAIL, DISK_BUF,
    DISK_CMD, DISK_FILE_SIZE, DISK_LEN, DISK_NAME, DISK_OFFSET,
    DISK_RESULT_LEN, DISK_STATUS, FONT8, FONT16, FRAME_COUNTER, KEY_EV_HEAD,
    KEY_EV_OVERFLOW, KEY_EV_SIZE, KEY_EV_TAIL, KEY_EVENTS, KEY_MODS, KEY_STATE,
    MEM_SIZE, MODE_GFX, MODE_RGB, MODE_TEXT, MOUSE_BUTTONS, MOUSE_CURSOR,
    MOUSE_EV_HEAD, MOUSE_EV_OVERFLOW, MOUSE_EV_SIZE, MOUSE_EV_TAIL,
    MOUSE_EVENTS, MOUSE_INSIDE, MOUSE_WHEEL, MOUSE_X, MOUSE_Y, PAGE_SIZE,
    PALETTE, PCM_BUF, PCM_CTRL, PCM_LEN, PCM_POS, PCM_RATE, PCM_START,
    PCM_VOLUME, RANDOM, REGS, SIZES, SND_CH, SND_MASTER_VOL, SND_STATUS,
    SYS_QUIT, SYS_VERSION, TIME_MS, TXT_BG, TXT_COLS, TXT_CUR_ON, TXT_CUR_X,
    TXT_CUR_Y, TXT_FG, TXT_FONT_H, TXT_ROWS, USER_RAM, VID_BORDER, VID_DRAW,
    VID_ERROR, VID_FLIP_REQ, VID_HEIGHT, VID_MODE, VID_SHOW, VID_SLOWMO,
    VID_WIDTH, VIDEO0, VIDEO1,
)
from .palette import (  # noqa: F401 — 16 базовых цветов
    BLACK, BLUE, BROWN, DARK_BLUE, DARK_GRAY, DARK_GREEN, DARK_PURPLE, GREEN,
    LAVENDER, LIGHT_GRAY, ORANGE, PEACH, PINK, RED, WHITE, YELLOW,
)
from .keyboard import KEY_CONSTANTS as _KEYS
from .mouse import (  # noqa: F401
    BTN_LEFT, BTN_MIDDLE, BTN_RIGHT, DOWN, MOVE, UP, WHEEL, MouseEvent,
)
from .api import (  # noqa: F401 — функции для программы
    CHARSET, char_at, clear, cols, copy, cursor, decode, draw_page, encode,
    fill, flip, frames, get_color, height, key_down, millis, mode,
    mouse_cell, mouse_cursor, mouse_down, mouse_inside, mouse_pos, mouse_wheel,
    mouse_x, mouse_y, peek, peek16, peek32, poke, poke16, poke32, put_char,
    read_char, read_key, read_line, read_mouse, rows, running, scroll,
    set_border, set_color, set_cursor, set_font, set_mode, set_text_color,
    show_page, start, text_cursor, to_char, to_code, vsync, wait, width,
    write, write_at, tone, stop, stop_all, set_volume, play_pcm, stop_pcm,
    SQUARE, TRIANGLE, SAW, SINE, NOISE,
)
from . import disk, gfx, sfx  # noqa: F401,E402 — диск и уровень 2

globals().update(_KEYS)          # KEY_A, KEY_LEFT, KEY_F1 …
del _KEYS

__all__ = []


def __getattr__(name):
    # vc.mem — память компьютера; обращение к ней включает компьютер.
    if name == "mem":
        from . import api
        data = api._m().data
        return data
    raise AttributeError(f"в модуле vcomputer нет имени {name!r}")
