"""Генератор шрифта: tools/font8x8.txt → src/vcomputer/font8x8.py.

Запуск из корня проекта:  python tools/make_font.py
Формат исходника описан в начале font8x8.txt.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "tools" / "font8x8.txt"
DST = ROOT / "src" / "vcomputer" / "font8x8.py"


def parse_char(token):
    if token == "SP":
        return " "
    if token.startswith("U+") and len(token) > 2:
        return chr(int(token[2:], 16))
    if len(token) != 1:
        raise ValueError(f"непонятный символ {token!r}")
    return token


def is_comment(line):
    return line == "#" or line.startswith("# ")


def parse(text):
    glyphs = {}
    aliases = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        raw = lines[i]
        line = raw.strip()
        lineno = i + 1
        i += 1
        if not line or is_comment(line):
            continue
        if line.startswith(":"):
            chars = [parse_char(t) for t in line[1:].split()]
            rows = []
            for _ in range(8):
                if i >= len(lines):
                    raise ValueError(f"строка {lineno}: блок оборван")
                rows.append(lines[i].split())
                i += 1
            for r, groups in enumerate(rows):
                if len(groups) != len(chars):
                    raise ValueError(
                        f"строка {lineno + 1 + r}: {len(groups)} групп вместо {len(chars)}"
                    )
                for g in groups:
                    if len(g) != 8 or set(g) - {"#", "."}:
                        raise ValueError(f"строка {lineno + 1 + r}: плохая группа {g!r}")
            for k, ch in enumerate(chars):
                data = bytes(
                    sum(1 << (7 - x) for x, p in enumerate(rows[r][k]) if p == "#")
                    for r in range(8)
                )
                if ch in glyphs:
                    raise ValueError(f"строка {lineno}: символ {ch!r} уже нарисован")
                glyphs[ch] = data
        elif line.startswith("="):
            parts = line[1:].split()
            ch = parse_char(parts[0])
            data = bytes(int(h, 16) for h in parts[1:])
            if len(data) != 8:
                raise ValueError(f"строка {lineno}: нужно 8 байт")
            if ch in glyphs:
                raise ValueError(f"строка {lineno}: символ {ch!r} уже нарисован")
            glyphs[ch] = data
        elif line.startswith("alias "):
            _, new, old = line.split()
            aliases.append((parse_char(new), parse_char(old), lineno))
        else:
            raise ValueError(f"строка {lineno}: непонятная строка {raw!r}")
    for new, old, lineno in aliases:
        if old not in glyphs:
            raise ValueError(f"строка {lineno}: {old!r} ещё не нарисован")
        glyphs[new] = glyphs[old]
    return glyphs


def render(glyphs):
    out = [
        '"""Шрифт 8×8 — СГЕНЕРИРОВАНО tools/make_font.py из tools/font8x8.txt, не править вручную."""',
        "",
        "# символ -> 8 байт, бит 7 — левая точка",
        "GLYPHS = {",
    ]
    for ch in sorted(glyphs, key=ord):
        hexes = ", ".join(f"0x{b:02X}" for b in glyphs[ch])
        out.append(f"    {ch!r}: bytes(({hexes})),  # U+{ord(ch):04X}")
    out.append("}")
    out.append("")
    return "\n".join(out)


def main():
    glyphs = parse(SRC.read_text(encoding="utf-8"))
    DST.write_text(render(glyphs), encoding="utf-8")
    print(f"{len(glyphs)} символов -> {DST.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
