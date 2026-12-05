"""Значок Virtual Computer (.ico) — рисуется при сборке, в репозиторий не кладётся.

    python installer/build/make_icon.py OUT.ico

Монитор с текстовым экраном: «>_» шрифтом самого компьютера. Внутри ICO — PNG 16, 32, 48 и 256.
"""

import io
import os
import struct
import sys

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402

from common import ROOT  # noqa: E402

sys.path.insert(0, str(ROOT / "src"))
from vcomputer.glyphs import glyph  # noqa: E402

BLUE = (41, 173, 255)
DARK = (29, 43, 83)
SCREEN = (0, 0, 0)
YELLOW = (255, 236, 39)
GREEN = (0, 228, 54)


def draw(size=64):
    s = pygame.Surface((size, size), pygame.SRCALPHA)
    pygame.draw.rect(s, DARK, (2, 4, 60, 44), border_radius=6)          # корпус
    pygame.draw.rect(s, BLUE, (2, 4, 60, 44), width=3, border_radius=6)
    pygame.draw.rect(s, SCREEN, (8, 10, 48, 32))                        # экран
    for i, ch in enumerate(">_"):
        rows = glyph(ch, 8)
        for y, bits in enumerate(rows):
            for x in range(8):
                if (bits >> (7 - x)) & 1:
                    s.fill(YELLOW if ch == ">" else GREEN, (12 + i * 16 + x * 2, 14 + y * 2, 2, 2))
    pygame.draw.rect(s, BLUE, (26, 48, 12, 6))                          # подставка
    pygame.draw.rect(s, BLUE, (16, 54, 32, 5), border_radius=2)
    return s


def png_bytes(surface):
    buf = io.BytesIO()
    pygame.image.save(surface, buf, "icon.png")
    return buf.getvalue()


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    out = argv[0] if argv else "app.ico"
    pygame.init()
    images = []
    base = draw(64)
    for size in (16, 32, 48, 256):
        if size == 64:
            surf = base
        elif size > 64:
            surf = pygame.transform.scale(base, (size, size))          # крупно — без размытия
        else:
            surf = pygame.transform.smoothscale(base, (size, size))    # мелко — сглаженно
        images.append((size, png_bytes(surf)))
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, data = b"", b""
    for size, png in images:
        dim = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png), offset + len(data))
        data += png
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "wb") as f:
        f.write(header + entries + data)
    print(f"Значок -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
