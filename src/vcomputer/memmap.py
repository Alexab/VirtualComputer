"""Карта памяти виртуального компьютера — одно место правды для всех адресов.

Подробное описание — в docs/architecture.md. Все многобайтовые значения хранятся
в little-endian (младший байт по меньшему адресу).
"""

# --- Объём памяти -----------------------------------------------------------

MEM_SIZE = 0x500000          # 5 МиБ

# --- Области памяти ---------------------------------------------------------

REGS = 0x000000              # 256 Б — регистры устройств
PALETTE = 0x000100           # 768 Б — палитра 256 × (R, G, B)
KEY_STATE = 0x000400         # 256 Б — 1, если клавиша с этим кодом нажата
KEY_EVENTS = 0x000500        # 128 Б — очередь событий клавиш: 64 × [код, флаги]
CHAR_BUF = 0x000580          # 128 Б — очередь символов: 64 × UCS-2
DISK_NAME = 0x000600         # 256 Б — имя файла для дискового контроллера
MOUSE_EVENTS = 0x000700      # 128 Б — очередь событий мыши: 16 × 8 байт
SND_CH = 0x000780            # 64 Б — 4 тоновых канала × 16 байт
DISK_BUF = 0x001000          # 4 КиБ — буфер данных диска
FONT8 = 0x010000             # 2 КиБ — шрифт 8×8 сокращённой таблицы
FONT16 = 0x010800            # 4 КиБ — шрифт 8×16 сокращённой таблицы
PCM_BUF = 0x018000           # 32 КиБ — сэмплы PCM
USER_RAM = 0x020000          # 896 КиБ — свободная память программы
VIDEO0 = 0x100000            # 2 МиБ — видеостраница 0
VIDEO1 = 0x300000            # 2 МиБ — видеостраница 1

PAGE_SIZE = 0x200000
USER_RAM_SIZE = VIDEO0 - USER_RAM
PCM_BUF_SIZE = 0x8000
DISK_BUF_SIZE = 0x1000
PAGES = (VIDEO0, VIDEO1)

# --- Регистры ---------------------------------------------------------------

VID_MODE = 0x00              # 1: тип режима (MODE_TEXT, MODE_GFX, MODE_RGB)
VID_SHOW = 0x01              # 1: отображаемая страница
VID_DRAW = 0x02              # 1: страница для рисования
VID_FLIP_REQ = 0x03          # 1: запрос смены страниц
VID_BORDER = 0x04            # 1: цвет рамки
VID_SLOWMO = 0x05            # 1: построчный вывод кадра
VID_WIDTH = 0x06             # 2: ширина
VID_HEIGHT = 0x08            # 2: высота
VID_ERROR = 0x0A             # 1: результат смены режима

FRAME_COUNTER = 0x10         # 4
TIME_MS = 0x14               # 4
RANDOM = 0x18                # 4

KEY_EV_HEAD = 0x20
KEY_EV_TAIL = 0x21
KEY_EV_OVERFLOW = 0x22
KEY_EV_SIZE = 0x23
CHAR_HEAD = 0x24
CHAR_TAIL = 0x25
CHAR_OVERFLOW = 0x26
CHAR_SIZE = 0x27
KEY_MODS = 0x28

DISK_CMD = 0x30
DISK_STATUS = 0x31
DISK_OFFSET = 0x32           # 4
DISK_LEN = 0x36              # 2
DISK_RESULT_LEN = 0x38       # 2
DISK_FILE_SIZE = 0x3A        # 4

MOUSE_X = 0x40               # 2
MOUSE_Y = 0x42               # 2
MOUSE_BUTTONS = 0x44
MOUSE_WHEEL = 0x45           # знаковый
MOUSE_INSIDE = 0x46
MOUSE_CURSOR = 0x47
MOUSE_EV_HEAD = 0x48
MOUSE_EV_TAIL = 0x49
MOUSE_EV_OVERFLOW = 0x4A
MOUSE_EV_SIZE = 0x4B

SND_MASTER_VOL = 0x50
SND_STATUS = 0x51
PCM_CTRL = 0x52
PCM_VOLUME = 0x53
PCM_RATE = 0x54              # 2
PCM_START = 0x56             # 2
PCM_LEN = 0x58               # 2
PCM_POS = 0x5A               # 2

TXT_COLS = 0x60              # 2
TXT_ROWS = 0x62              # 2
TXT_CUR_X = 0x64
TXT_CUR_Y = 0x65
TXT_CUR_ON = 0x66
TXT_FG = 0x67
TXT_BG = 0x68
TXT_FONT_H = 0x69

SYS_QUIT = 0xF0
SYS_VERSION = 0xF1

# --- Видеорежимы ------------------------------------------------------------

MODE_TEXT = 0
MODE_GFX = 1
MODE_RGB = 2
MODE_NAMES = {MODE_TEXT: "text", MODE_GFX: "gfx", MODE_RGB: "rgb"}

#: Стандартные разрешения.
SIZES = (
    (160, 120),
    (320, 200),
    (320, 240),
    (640, 480),
    (800, 600),
    (1024, 768),
    (1280, 720),
    (1280, 1024),
    (1920, 1080),
)
DEFAULT_SIZE = (320, 240)
MIN_SIDE = 64
MAX_SIDE = 2048
SLOW_PIXELS = 640 * 480      # выше — предупреждение о скорости

# Коды VID_ERROR
VID_OK = 0
VID_ERR_TYPE = 1
VID_ERR_SIZE = 2
VID_ERR_PAGE = 3

# Размеры очередей
KEY_QUEUE = 64
CHAR_QUEUE = 64
MOUSE_QUEUE = 16
MOUSE_EVENT_SIZE = 8

CELL_SIZE = 4                # байт на клетку текста
CHAR_W = 8                   # ширина символа в пикселях
