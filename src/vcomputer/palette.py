"""Палитра по умолчанию: 16 базовых цветов + куб 6×6×6 + 24 оттенка серого."""

# 16 базовых цветов (как у PICO-8)
BASE16 = (
    (0, 0, 0),         # 0  BLACK
    (29, 43, 83),      # 1  DARK_BLUE
    (126, 37, 83),     # 2  DARK_PURPLE (бордовый)
    (0, 135, 81),      # 3  DARK_GREEN
    (171, 82, 54),     # 4  BROWN
    (95, 87, 79),      # 5  DARK_GRAY
    (194, 195, 199),   # 6  LIGHT_GRAY
    (255, 241, 232),   # 7  WHITE
    (255, 0, 77),      # 8  RED
    (255, 163, 0),     # 9  ORANGE
    (255, 236, 39),    # 10 YELLOW
    (0, 228, 54),      # 11 GREEN
    (41, 173, 255),    # 12 BLUE (голубой)
    (131, 118, 156),   # 13 LAVENDER
    (255, 119, 168),   # 14 PINK
    (255, 204, 170),   # 15 PEACH
)

BLACK, DARK_BLUE, DARK_PURPLE, DARK_GREEN = 0, 1, 2, 3
BROWN, DARK_GRAY, LIGHT_GRAY, WHITE = 4, 5, 6, 7
RED, ORANGE, YELLOW, GREEN = 8, 9, 10, 11
BLUE, LAVENDER, PINK, PEACH = 12, 13, 14, 15

COLOR_NAMES = (
    "BLACK", "DARK_BLUE", "DARK_PURPLE", "DARK_GREEN",
    "BROWN", "DARK_GRAY", "LIGHT_GRAY", "WHITE",
    "RED", "ORANGE", "YELLOW", "GREEN",
    "BLUE", "LAVENDER", "PINK", "PEACH",
)

_LEVELS = (0, 51, 102, 153, 204, 255)


def default_palette():
    """Список из 256 цветов (r, g, b)."""
    colors = list(BASE16)
    for r in range(6):
        for g in range(6):
            for b in range(6):
                colors.append((_LEVELS[r], _LEVELS[g], _LEVELS[b]))
    for i in range(24):
        v = 8 + 10 * i
        colors.append((v, v, v))
    assert len(colors) == 256
    return colors


def default_palette_bytes():
    return bytes(c for rgb in default_palette() for c in rgb)


def rgb332_palette():
    """256 цветов для режима RGB332: байт RRRGGGBB."""
    colors = []
    for i in range(256):
        r = (i >> 5) & 7
        g = (i >> 2) & 7
        b = i & 3
        colors.append((r * 255 // 7, g * 255 // 7, b * 255 // 3))
    return colors
