"""Воспроизводимый генератор офлайн SVG-иллюстраций для всех 29 блоков курса Virtual Computer.

Запуск:
    python tools/make_illustrations.py
"""

from __future__ import annotations

import html
import math
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "src" / "vcomputer" / "courses" / "illustrations"

PAL = {
    "bg": "#f8fafc",
    "card": "#ffffff",
    "ink": "#1e293b",
    "muted": "#526071",
    "line": "#cbd5e1",
    "blue": "#1768b2",
    "blue_soft": "#e0f2fe",
    "green": "#157347",
    "green_soft": "#dcfce7",
    "amber": "#b45309",
    "amber_soft": "#fef3c7",
    "red": "#b91c1c",
    "red_soft": "#fee2e2",
    "purple": "#6d28d9",
    "purple_soft": "#ede9fe",
    "dark": "#0f172a",
    "dark_ink": "#e2e8f0",
}


def svg_wrap(title: str, body: str, width: int = 720, height: int = 260) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" role="img" aria-label="{html.escape(title, quote=True)}">\n'
        f'<title>{html.escape(title)}</title>\n'
        f'<defs><marker id="arr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        f'<path d="M 0 1 L 10 5 L 0 9 z" fill="{PAL["blue"]}"/></marker>'
        f'<marker id="arr-muted" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        f'<path d="M 0 1 L 10 5 L 0 9 z" fill="{PAL["muted"]}"/></marker></defs>\n'
        f'<rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="12" fill="{PAL["bg"]}" stroke="{PAL["line"]}" stroke-width="1.5"/>\n'
        f'<style>text{{font-family:"Segoe UI",system-ui,sans-serif;fill:{PAL["ink"]}}} '
        f'.mono{{font-family:Consolas,"Cascadia Mono",monospace}} '
        f'.muted{{fill:{PAL["muted"]}}} .title{{font-size:15px;font-weight:700}} '
        f'.sub{{font-size:12px;fill:{PAL["muted"]}}} .lbl{{font-size:13px;font-weight:600}} '
        f'.sm{{font-size:11.5px}}</style>\n'
        f'{body}\n</svg>\n'
    )


def box(x, y, w, h, title, sub="", fill=None, stroke=None, title_color=None, mono=False):
    fill = fill or PAL["card"]
    stroke = stroke or PAL["line"]
    tc = title_color or PAL["ink"]
    cls = "lbl mono" if mono else "lbl"
    parts = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>']
    if sub:
        parts.append(f'<text x="{x + w / 2}" y="{y + h / 2 - 4}" text-anchor="middle" class="{cls}" style="fill:{tc}">{html.escape(title)}</text>')
        parts.append(f'<text x="{x + w / 2}" y="{y + h / 2 + 14}" text-anchor="middle" class="sub">{html.escape(sub)}</text>')
    else:
        parts.append(f'<text x="{x + w / 2}" y="{y + h / 2 + 5}" text-anchor="middle" class="{cls}" style="fill:{tc}">{html.escape(title)}</text>')
    return "\n".join(parts)


def arrow(x1, y1, x2, y2, color=None, label=""):
    color = color or PAL["blue"]
    marker = "arr" if color == PAL["blue"] else "arr-muted"
    out = f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="2" marker-end="url(#{marker})"/>'
    if label:
        out += f'<text x="{(x1 + x2) / 2}" y="{(y1 + y2) / 2 - 7}" text-anchor="middle" class="sm muted">{html.escape(label)}</text>'
    return out


def make_all() -> dict[str, str]:
    figs: dict[str, str] = {}

    # 1. python_flow.svg
    figs["python_flow.svg"] = svg_wrap(
        "Цикл работы с программой Python в Virtual Computer",
        '\n'.join([
            '<text x="24" y="34" class="title">Путь команды от файла main.py до результата</text>',
            box(24, 64, 145, 78, "1. Файл main.py", "текст на Python", PAL["blue_soft"], PAL["blue"]),
            arrow(169, 103, 207, 103),
            box(209, 64, 145, 78, "2. Сохранение", "Ctrl+S / кнопка", PAL["card"], PAL["line"]),
            arrow(354, 103, 392, 103),
            box(394, 64, 140, 78, "3. Python", "выполняет строки", PAL["amber_soft"], PAL["amber"]),
            arrow(534, 86, 566, 76),
            arrow(534, 120, 566, 134),
            box(568, 48, 128, 52, "print(...)", "панель вывода", PAL["green_soft"], PAL["green"], mono=True),
            box(568, 114, 128, 52, "vc.*", "окно компьютера", PAL["purple_soft"], PAL["purple"], mono=True),
            '<text x="24" y="210" class="sub">Ошибки синтаксиса и исключения тоже печатаются в панели вывода с номером строки.</text>',
        ]),
        height=235,
    )

    # 2. variables_box.svg
    figs["variables_box.svg"] = svg_wrap(
        "Переменные и вычисление выражения total = price * count",
        '\n'.join([
            '<text x="24" y="34" class="title">Переменная связывает имя со значением</text>',
            box(28, 62, 150, 72, "price = 6", "число int", PAL["blue_soft"], PAL["blue"], mono=True),
            box(28, 152, 150, 72, "count = 4", "число int", PAL["blue_soft"], PAL["blue"], mono=True),
            arrow(178, 98, 260, 128),
            arrow(178, 188, 260, 154),
            box(264, 102, 178, 76, "price * count", "вычисляется до присваивания", PAL["amber_soft"], PAL["amber"], mono=True),
            arrow(442, 140, 502, 140, label="24"),
            box(506, 102, 184, 76, "total = 24", "новое имя хранит итог", PAL["green_soft"], PAL["green"], mono=True),
        ]),
        height=245,
    )

    # 3. branching_if.svg
    figs["branching_if.svg"] = svg_wrap(
        "Ветвление if / elif / else по введённой строке",
        '\n'.join([
            '<text x="24" y="34" class="title">Как Python выбирает ровно одну ветку if / elif / else</text>',
            box(24, 96, 150, 62, 'answer = input()', 'строка от пользователя', PAL["blue_soft"], PAL["blue"], mono=True),
            arrow(174, 127, 224, 70),
            arrow(174, 127, 224, 127),
            arrow(174, 127, 224, 184),
            box(228, 44, 200, 48, 'if answer == "да":', "", PAL["green_soft"], PAL["green"], mono=True),
            box(228, 103, 200, 48, 'elif answer == "может быть":', "", PAL["amber_soft"], PAL["amber"], mono=True),
            box(228, 162, 200, 48, 'else:', "", PAL["red_soft"], PAL["red"], mono=True),
            arrow(428, 68, 476, 68),
            arrow(428, 127, 476, 127),
            arrow(428, 186, 476, 186),
            box(480, 44, 214, 48, 'Ветка 1: «Продолжаем»', "", PAL["card"], PAL["green"]),
            box(480, 103, 214, 48, 'Ветка 2: своя фраза', "", PAL["card"], PAL["amber"]),
            box(480, 162, 214, 48, 'Ветка 3: запасной ответ', "", PAL["card"], PAL["red"]),
        ]),
        height=235,
    )

    # 4. loops_trace.svg
    cells = []
    for idx in range(8):
        x = 32 + idx * 82
        fill = PAL["blue_soft"] if idx < 5 else PAL["green_soft"]
        stroke = PAL["blue"] if idx < 5 else PAL["green"]
        cells.append(box(x, 70, 72, 62, f"step = {idx}", f"Шаг {idx}", fill, stroke, mono=True))
    figs["loops_trace.svg"] = svg_wrap(
        "Последовательность значений range(8)",
        '\n'.join([
            '<text x="24" y="34" class="title">range(8) выдаёт ровно 8 чисел: от 0 до 7 включительно</text>',
            *cells,
            '<text x="32" y="165" class="sm">Синие — первые 5 шагов (range(5)); зелёные — добавляются при range(8).</text>',
            '<text x="32" y="190" class="sm muted">Для диапазона range(3, 6) цикл выдаст только 3, 4 и 5: правая граница 6 не включается.</text>',
        ]),
        height=215,
    )

    # 5. functions_io.svg
    figs["functions_io.svg"] = svg_wrap(
        "Вызов функции: аргумент → тело функции → return",
        '\n'.join([
            '<text x="24" y="34" class="title">Функция принимает вход, вычисляет результат и возвращает его через return</text>',
            box(28, 86, 150, 68, "Вызов: double(12)", "аргумент 12", PAL["blue_soft"], PAL["blue"], mono=True),
            arrow(178, 120, 232, 120, label="number = 12"),
            box(236, 70, 224, 100, "def double(number):", "return number * 2", PAL["amber_soft"], PAL["amber"], mono=True),
            arrow(460, 120, 520, 120, label="24"),
            box(524, 86, 168, 68, "Результат: 24", "можно передать в print()", PAL["green_soft"], PAL["green"]),
            '<text x="28" y="210" class="sub">Функция с return универсальна: её результат можно напечатать, сохранить в переменную или проверить тестом.</text>',
        ]),
        height=230,
    )

    # 6. lists_indices.svg
    items = [("0", '"ключ"'), ("1", '"карта"'), ("2", '"фонарик"'), ("3", '"компас"')]
    lboxes = []
    for idx, (num, val) in enumerate(items):
        x = 36 + idx * 164
        fill = PAL["green_soft"] if idx == 3 else PAL["blue_soft"]
        stroke = PAL["green"] if idx == 3 else PAL["blue"]
        lboxes.append(f'<text x="{x + 72}" y="72" text-anchor="middle" class="sm mono muted">items[{num}]</text>')
        lboxes.append(box(x, 82, 144, 62, val, "новый элемент" if idx == 3 else f"индекс {num}", fill, stroke, mono=True))
    figs["lists_indices.svg"] = svg_wrap(
        "Устройство списка и индексация с нуля",
        '\n'.join([
            '<text x="24" y="34" class="title">Список хранит элементы по порядку; первый индекс всегда 0</text>',
            *lboxes,
            '<text x="36" y="182" class="sm">items.append("компас") добавляет элемент в конец списка, не трогая прежние индексы.</text>',
        ]),
        height=210,
    )

    # 7. memory_map_5mib.svg
    regions = [
        ("0x000000", "Регистры устройств", "256 Б", PAL["red_soft"], PAL["red"]),
        ("0x000100", "Палитра (256×RGB)", "768 Б", PAL["amber_soft"], PAL["amber"]),
        ("0x010000", "Шрифты FONT8/16", "6 КиБ", PAL["purple_soft"], PAL["purple"]),
        ("0x018000", "Звуковой буфер PCM", "32 КиБ", PAL["blue_soft"], PAL["blue"]),
        ("0x020000", "Свободное ОЗУ", "896 КиБ", PAL["card"], PAL["line"]),
        ("0x100000", "Видеостраница VIDEO0", "2 МиБ", PAL["green_soft"], PAL["green"]),
        ("0x300000", "Видеостраница VIDEO1", "2 МиБ", PAL["green_soft"], PAL["green"]),
    ]
    rparts = ['<text x="24" y="32" class="title">Карта памяти Virtual Computer (5 МиБ = 0x000000 … 0x4FFFFF)</text>']
    for i, (addr, name, size, fill, stroke) in enumerate(regions):
        y = 48 + i * 31
        rparts.append(f'<text x="26" y="{y + 19}" class="sm mono">{addr}</text>')
        rparts.append(f'<rect x="112" y="{y}" width="440" height="25" rx="5" fill="{fill}" stroke="{stroke}" stroke-width="1.3"/>')
        rparts.append(f'<text x="124" y="{y + 17}" class="sm" style="font-weight:600">{html.escape(name)}</text>')
        rparts.append(f'<text x="564" y="{y + 17}" class="sm muted">{size}</text>')
    figs["memory_map_5mib.svg"] = svg_wrap("Карта памяти Virtual Computer 5 МиБ", "\n".join(rparts), height=280)

    # 8. text_cell_4bytes.svg
    figs["text_cell_4bytes.svg"] = svg_wrap(
        "Четыре байта одной клетки текстового экрана",
        '\n'.join([
            '<text x="24" y="34" class="title">Клетка (col, row) = 4 соседних байта в VIDEO0</text>',
            box(30, 62, 150, 80, "addr + 0", "младший байт ord(ch)", PAL["blue_soft"], PAL["blue"], mono=True),
            box(192, 62, 150, 80, "addr + 1", "старший байт ord(ch)", PAL["blue_soft"], PAL["blue"], mono=True),
            box(354, 62, 158, 80, "addr + 2", "цвет символа (0–255)", PAL["green_soft"], PAL["green"], mono=True),
            box(524, 62, 166, 80, "addr + 3", "цвет фона (0–255)", PAL["amber_soft"], PAL["amber"], mono=True),
            '<text x="30" y="178" class="sm mono">Пример: символ "Ж" (1046 = 0x0416), цвет GREEN (11), фон BLACK (0) → байты: 0x16, 0x04, 11, 0</text>',
            '<text x="30" y="204" class="sub">Формула адреса клетки: addr = VIDEO0 + (row * cols + col) * 4</text>',
        ]),
        height=230,
    )

    # 9. text_grid_frame.svg
    gparts = ['<text x="24" y="34" class="title">Построение рамки в текстовой сетке 40 × 30</text>']
    x0, y0, cw, ch = 46, 56, 46, 36
    sample = [
        ["┌", "─", "─", "─", "─", "┐"],
        ["│", " ", " ", " ", " ", "│"],
        ["│", " ", " ", " ", " ", "│"],
        ["└", "─", "─", "─", "─", "┘"],
    ]
    for r, row in enumerate(sample):
        for c, ch_sym in enumerate(row):
            is_corner = (r in (0, 3) and c in (0, 5))
            is_edge = (r in (0, 3) or c in (0, 5))
            fill = PAL["amber_soft"] if is_corner else (PAL["blue_soft"] if is_edge else PAL["card"])
            stroke = PAL["amber"] if is_corner else (PAL["blue"] if is_edge else PAL["line"])
            gparts.append(f'<rect x="{x0 + c * cw}" y="{y0 + r * ch}" width="{cw}" height="{ch}" fill="{fill}" stroke="{stroke}"/>')
            gparts.append(f'<text x="{x0 + c * cw + cw / 2}" y="{y0 + r * ch + 24}" text-anchor="middle" class="mono" style="font-size:18px">{ch_sym}</text>')
    gparts.append(box(360, 62, 330, 58, "Углы: ┌ ┐ └ ┘ (4 отдельных вызова)", "ставятся в крайних точках", PAL["amber_soft"], PAL["amber"]))
    gparts.append(box(360, 134, 330, 58, "Стороны: ─ и │ (два цикла for)", "проходят между углами по col и row", PAL["blue_soft"], PAL["blue"]))
    figs["text_grid_frame.svg"] = svg_wrap("Построение рамки из псевдографики", "\n".join(gparts), height=225)

    # 10. console_cursor.svg
    console = ['<text x="24" y="34" class="title">Курсор показывает, откуда продолжит писать vc.write()</text>']
    for i, (command, first, second, cursor) in enumerate((
        ("vc.write('ABC')", "ABC_", "", 3),
        ("vc.write_at(0, 1, 'X')", "ABC_", "X", 3),
        ("vc.write('!')", "ABC!_", "X", 4),
    )):
        x = 20 + i * 230
        console.extend([
            f'<text x="{x + 105}" y="67" text-anchor="middle" class="lbl mono">{command}</text>',
            f'<rect x="{x}" y="80" width="210" height="74" rx="8" fill="{PAL["dark"]}"/>',
            f'<text x="{x + 20}" y="108" class="mono" style="fill:#ffffff">{first}</text>',
            f'<text x="{x + 20}" y="137" class="mono" style="fill:#4ade80">{second}</text>',
            f'<text x="{x + 105}" y="177" text-anchor="middle" class="lbl">Курсор ({cursor}, 0)</text>',
        ])
    console.append('<text x="24" y="209" class="sub">Знак _ отмечает курсор. Запись X через write_at сохраняет его позицию в первой строке.</text>')
    figs["console_cursor.svg"] = svg_wrap("Курсор после write и write_at", "\n".join(console), height=230)

    # 11. gfx_pixel_addr.svg
    pparts = ['<text x="24" y="34" class="title">2D-экран развёрнут в одномерный массив байтов: addr = VIDEO0 + y * W + x</text>']
    for row in range(3):
        for col in range(6):
            rx = 34 + col * 38
            ry = 64 + row * 34
            hit = (row == 1 and col == 1)
            fill = PAL["green_soft"] if hit else PAL["card"]
            stroke = PAL["green"] if hit else PAL["line"]
            pparts.append(f'<rect x="{rx}" y="{ry}" width="36" height="32" fill="{fill}" stroke="{stroke}"/>')
            pparts.append(f'<text x="{rx + 18}" y="{ry + 20}" text-anchor="middle" class="sm mono">{col},{row}</text>')
    pparts.append(arrow(272, 114, 330, 114))
    for i in range(9):
        bx = 336 + i * 39
        hit = (i == 7)
        fill = PAL["green_soft"] if hit else PAL["blue_soft"] if i < 6 else PAL["amber_soft"]
        stroke = PAL["green"] if hit else PAL["line"]
        pparts.append(f'<rect x="{bx}" y="86" width="37" height="52" rx="4" fill="{fill}" stroke="{stroke}"/>')
        pparts.append(f'<text x="{bx + 18}" y="116" text-anchor="middle" class="sm mono">+{i}</text>')
    pparts.append('<text x="336" y="164" class="sm">При W = 6 точка (1, 1) даёт смещение 1 × 6 + 1 = 7.</text>')
    pparts.append('<text x="34" y="200" class="sub">Для экрана 320×240 пиксель (10, 12) лежит по адресу VIDEO0 + 12 * 320 + 10 = VIDEO0 + 3850.</text>')
    figs["gfx_pixel_addr.svg"] = svg_wrap("Развёртка координат пикселя в линейный адрес", "\n".join(pparts), height=225)

    # 12. palette_dac.svg
    figs["palette_dac.svg"] = svg_wrap(
        "Связь индекса цвета в пикселе с таблицей палитры RGB",
        '\n'.join([
            '<text x="24" y="34" class="title">Пиксель хранит только номер цвета (0–255), а RGB лежит в палитре</text>',
            box(28, 72, 170, 74, "Пиксель в VIDEO0", "байт = 12 (индекс)", PAL["blue_soft"], PAL["blue"]),
            arrow(198, 109, 258, 109, label="× 3 байта"),
            box(262, 62, 224, 94, "PALETTE + 12 * 3", "R=20, G=180, B=240", PAL["amber_soft"], PAL["amber"], mono=True),
            arrow(486, 109, 540, 109),
            '<rect x="544" y="72" width="144" height="74" rx="10" fill="rgb(20,180,240)" stroke="#0e4b85" stroke-width="2"/>',
            '<text x="616" y="114" text-anchor="middle" class="lbl" style="fill:#0f172a">Цвет на экране</text>',
            '<text x="28" y="196" class="sub">Изменив 3 байта палитры, Вы мгновенно перекрашиваете все пиксели с этим индексом без перерисовки экрана.</text>',
        ]),
        height=220,
    )

    # 13. clipping_bounds.svg
    figs["clipping_bounds.svg"] = svg_wrap(
        "Проверка границ экрана перед записью в видеопамять",
        '\n'.join([
            '<text x="24" y="34" class="title">Проверяем 0 &lt;= x &lt; width и 0 &lt;= y &lt; height</text>',
            f'<rect x="50" y="58" width="240" height="140" rx="6" fill="{PAL["green_soft"]}" stroke="{PAL["green"]}" stroke-width="2"/>',
            '<text x="170" y="130" text-anchor="middle" class="lbl" style="fill:#157347">Допустимая область экрана</text>',
            '<text x="58" y="76" class="sm mono">(0, 0)</text>',
            '<text x="210" y="188" class="sm mono">(W-1, H-1)</text>',
            f'<circle cx="34" cy="96" r="7" fill="{PAL["red"]}"/>',
            '<text x="48" y="100" class="sm" style="fill:#b91c1c">x = -2 (вне!)</text>',
            f'<circle cx="312" cy="148" r="7" fill="{PAL["red"]}"/>',
            '<text x="326" y="152" class="sm" style="fill:#b91c1c">x = W при y = 0 даст начало второй строки</text>',
            box(340, 62, 348, 66, "def in_bounds(x, y, w, h):", "return 0 <= x < w and 0 <= y < h", PAL["blue_soft"], PAL["blue"], mono=True),
        ]),
        height=225,
    )

    # 14. bresenham_grid.svg
    bparts = ['<text x="24" y="34" class="title">Алгоритм Брезенхэма: выбор целых пикселей отрезка (10,10) → (14,12)</text>']
    pts = {(0, 0), (1, 1), (2, 1), (3, 2), (4, 2)}
    gx0, gy0, sz = 56, 62, 42
    for r in range(3):
        for c in range(5):
            hit = (c, r) in pts
            fill = PAL["red_soft"] if hit else PAL["card"]
            stroke = PAL["red"] if hit else PAL["line"]
            bparts.append(f'<rect x="{gx0 + c * sz}" y="{gy0 + r * sz}" width="{sz}" height="{sz}" fill="{fill}" stroke="{stroke}"/>')
            bparts.append(f'<text x="{gx0 + c * sz + 21}" y="{gy0 + r * sz + 25}" text-anchor="middle" class="sm mono">{10 + c},{10 + r}</text>')
    bparts.append(f'<line x1="{gx0 + 21}" y1="{gy0 + 21}" x2="{gx0 + 4 * sz + 21}" y2="{gy0 + 2 * sz + 21}" stroke="{PAL["blue"]}" stroke-width="2" stroke-dasharray="5,4"/>')
    bparts.append(box(310, 68, 380, 114, "Накопление ошибки err = dx + dy", "Если 2*err >= dy → шаг по x; если 2*err <= dx → шаг по y", PAL["blue_soft"], PAL["blue"]))
    figs["bresenham_grid.svg"] = svg_wrap("Целочисленная линия Брезенхэма на сетке пикселей", "\n".join(bparts), height=220)

    # 15. sprite_transparency.svg
    sparts = ['<text x="24" y="34" class="title">Символьный спрайт 3×3: точка «.» остаётся прозрачной</text>']
    pattern = [".#.", "###", "#.#"]
    sx0, sy0, ss = 52, 62, 44
    for r, row in enumerate(pattern):
        for c, ch_sym in enumerate(row):
            solid = ch_sym == "#"
            fill = PAL["green_soft"] if solid else PAL["card"]
            stroke = PAL["green"] if solid else PAL["line"]
            sparts.append(f'<rect x="{sx0 + c * ss}" y="{sy0 + r * ss}" width="{ss}" height="{ss}" fill="{fill}" stroke="{stroke}" stroke-dasharray="{"" if solid else "4,3"}"/>')
            sparts.append(f'<text x="{sx0 + c * ss + 22}" y="{sy0 + r * ss + 27}" text-anchor="middle" class="lbl mono">{ch_sym}</text>')
    sparts.append(arrow(204, 128, 266, 128, label="смещение (x, y)"))
    sparts.append(box(272, 66, 412, 54, "«#» → записать цвет пикселя в (x + dx, y + dy)", "байт видеопамяти обновляется", PAL["green_soft"], PAL["green"]))
    sparts.append(box(272, 134, 412, 54, "«.» → пропустить точку (ничего не писать)", "прежний фон под спрайтом сохраняется", PAL["card"], PAL["line"]))
    figs["sprite_transparency.svg"] = svg_wrap("Прозрачность символьного спрайта", "\n".join(sparts), height=225)

    # 16. animation_loop.svg
    figs["animation_loop.svg"] = svg_wrap(
        "Четыре шага игрового цикла",
        '\n'.join([
            '<text x="24" y="34" class="title">Один оборот цикла = один кадр анимации</text>',
            box(26, 78, 146, 70, "1. Очистка", "gfx.clear(BLACK)", PAL["card"], PAL["line"]),
            arrow(172, 113, 206, 113),
            box(208, 78, 152, 70, "2. Обновление", "x = 10 + frame", PAL["amber_soft"], PAL["amber"]),
            arrow(360, 113, 394, 113),
            box(396, 78, 146, 70, "3. Отрисовка", "gfx.pixel(x, y, c)", PAL["green_soft"], PAL["green"]),
            arrow(542, 113, 576, 113),
            box(578, 78, 116, 70, "4. vsync()", "ждать кадр", PAL["blue_soft"], PAL["blue"]),
            f'<path d="M 636 148 L 636 190 L 99 190 L 99 152" fill="none" stroke="{PAL["blue"]}" stroke-width="2" marker-end="url(#arr)"/>',
            '<text x="368" y="182" text-anchor="middle" class="sm muted">Цель при стандартных настройках — 60 кадров/с</text>',
        ]),
        height=220,
    )

    # 17. double_buffering.svg
    figs["double_buffering.svg"] = svg_wrap(
        "Двойная буферизация: VID_SHOW, VID_DRAW и flip()",
        '\n'.join([
            '<text x="24" y="34" class="title">Рисуем на скрытой странице, затем мгновенно меняем страницы через flip()</text>',
            box(36, 62, 210, 76, "Страница 0 (VIDEO0)", "VID_SHOW = 0 → на экране", PAL["green_soft"], PAL["green"]),
            box(36, 154, 210, 76, "Страница 1 (VIDEO1)", "VID_DRAW = 1 → программа рисует", PAL["amber_soft"], PAL["amber"]),
            arrow(254, 144, 344, 144, label="vc.flip()"),
            box(352, 62, 210, 76, "Страница 0 (VIDEO0)", "VID_DRAW = 0 → следующий кадр", PAL["amber_soft"], PAL["amber"]),
            box(352, 154, 210, 76, "Страница 1 (VIDEO1)", "VID_SHOW = 1 → готовый кадр!", PAL["green_soft"], PAL["green"]),
            '<text x="580" y="148" class="sm muted">Без мерцания</text>',
        ]),
        height=252,
    )

    # 18. keyboard_queue.svg
    figs["keyboard_queue.svg"] = svg_wrap(
        "Клавиатура: состояние клавиш и очередь событий",
        '\n'.join([
            '<text x="24" y="34" class="title">Два способа читать клавиатуру: состояние сейчас vs история нажатий</text>',
            box(26, 90, 150, 72, "Нажатие клавиши", "scancode SDL", PAL["blue_soft"], PAL["blue"]),
            arrow(176, 112, 240, 86),
            arrow(176, 140, 240, 168),
            box(244, 52, 444, 68, "KEY_STATE (таблица 256 байт) → vc.key_down(code)", "удобно для плавного движения, пока клавиша удержана", PAL["green_soft"], PAL["green"]),
            box(244, 134, 444, 68, "Кольцевой буфер событий → vc.read_key() → (code, pressed)", "не теряет короткий одиночный клик (прыжок, выстрел)", PAL["amber_soft"], PAL["amber"]),
        ]),
        height=225,
    )

    # 19. mouse_coords.svg
    figs["mouse_coords.svg"] = svg_wrap(
        "Пересчёт координат мыши окна в виртуальные пиксели",
        '\n'.join([
            '<text x="24" y="34" class="title">Окно масштабируется, но программа всегда видит виртуальные координаты</text>',
            box(28, 72, 180, 80, "Окно ОС (960×720)", "курсор (36, 60)", PAL["card"], PAL["line"]),
            arrow(208, 112, 276, 112, label="÷ масштаб 3×"),
            box(280, 72, 200, 80, "Виртуальный экран", "vc.mouse_pos() → (12, 20)", PAL["blue_soft"], PAL["blue"]),
            arrow(480, 112, 534, 112),
            box(538, 72, 154, 80, "Проверка", "mouse_inside() и BTN_LEFT", PAL["green_soft"], PAL["green"]),
            '<text x="28" y="190" class="sub">Если указатель на полях окна, mouse_inside() возвращает False — рисовать по краям не нужно.</text>',
        ]),
        height=215,
    )

    # 20. sound_waveforms.svg
    wparts = ['<text x="24" y="34" class="title">Четыре формы волны звукового чипа (задают тембр)</text>']
    waves = [
        ("SQUARE (0)", "прямоугольная", lambda t: 1 if math.sin(t) >= 0 else -1),
        ("TRIANGLE (1)", "треугольная", lambda t: 2 / math.pi * math.asin(math.sin(t))),
        ("SAW (2)", "пилообразная", lambda t: ((t / math.pi + 1) % 2) - 1),
        ("SINE (3)", "синусоида", lambda t: math.sin(t)),
    ]
    for idx, (name, desc, fn) in enumerate(waves):
        bx = 24 + idx * 172
        wparts.append(f'<rect x="{bx}" y="54" width="158" height="122" rx="8" fill="{PAL["card"]}" stroke="{PAL["line"]}"/>')
        wparts.append(f'<text x="{bx + 79}" y="74" text-anchor="middle" class="sm mono" style="font-weight:700">{name}</text>')
        wparts.append(f'<text x="{bx + 79}" y="166" text-anchor="middle" class="sm muted">{desc}</text>')
        pts_s = []
        for s in range(0, 130, 3):
            t = (s / 130) * 4 * math.pi
            py = 118 - fn(t) * 26
            pts_s.append(f"{bx + 14 + s:.1f},{py:.1f}")
        wparts.append(f'<polyline points="{" ".join(pts_s)}" fill="none" stroke="{PAL["blue"]}" stroke-width="2.2"/>')
    wparts.append('<text x="24" y="206" class="sub">Частота (Гц) определяет высоту тона, форма волны — тембр, длительность (мс) — время звучания.</text>')
    figs["sound_waveforms.svg"] = svg_wrap("Четыре формы звуковой волны", "\n".join(wparts), height=225)

    # 21. snake_state.svg
    figs["snake_state.svg"] = svg_wrap(
        "Разделение состояния игры «Змейка» и отрисовки",
        '\n'.join([
            '<text x="24" y="34" class="title">Сначала обновляем модель данных, затем рисуем её на экран</text>',
            box(26, 62, 224, 128, "Модель данных (Python)", "snake = [(20,20),(19,20),(18,20)]", PAL["blue_soft"], PAL["blue"], mono=True),
            '<text x="138" y="158" text-anchor="middle" class="sm mono">apple = (50, 30)</text>',
            '<text x="138" y="176" text-anchor="middle" class="sm mono">direction = (1, 0)</text>',
            arrow(250, 126, 314, 126, label="каждый шаг"),
            box(318, 62, 166, 128, "Правила", "движение, границы, съела ли цель?", PAL["amber_soft"], PAL["amber"]),
            arrow(484, 126, 534, 126),
            f'<rect x="538" y="62" width="154" height="128" rx="8" fill="{PAL["dark"]}" stroke="{PAL["green"]}" stroke-width="2"/>',
            '<rect x="552" y="76" width="126" height="96" fill="none" stroke="#94a3b8" stroke-width="1.5"/>',
            '<rect x="574" y="110" width="12" height="12" fill="#22c55e"/>',
            '<rect x="588" y="110" width="12" height="12" fill="#22c55e"/>',
            '<rect x="602" y="110" width="12" height="12" fill="#4ade80"/>',
            '<rect x="646" y="132" width="12" height="12" fill="#ef4444"/>',
        ]),
        height=220,
    )

    # 22. font_bits_8x8.svg
    fparts = ['<text x="24" y="34" class="title">Строка глифа 8×8: байт 0x7C = 0b01111100 (бит 7 — слева)</text>']
    bits = [0, 1, 1, 1, 1, 1, 0, 0]
    weights = [128, 64, 32, 16, 8, 4, 2, 1]
    for i, (b, w) in enumerate(zip(bits, weights)):
        bx = 40 + i * 78
        fill = PAL["blue_soft"] if b else PAL["card"]
        stroke = PAL["blue"] if b else PAL["line"]
        fparts.append(f'<text x="{bx + 34}" y="66" text-anchor="middle" class="sm muted">бит {7 - i} ({w})</text>')
        fparts.append(f'<rect x="{bx}" y="76" width="68" height="58" rx="6" fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>')
        fparts.append(f'<text x="{bx + 34}" y="112" text-anchor="middle" class="lbl mono" style="font-size:18px">{b}</text>')
    fparts.append('<text x="40" y="168" class="sm mono">64 + 32 + 16 + 8 + 4 = 124 = 0x7C → зажжены 5 центральных пикселей строки</text>')
    fparts.append('<text x="40" y="194" class="sub">FONT8 + code * 8. Для печатных ASCII code = ord(ch), для кириллицы code = vc.to_code(ch).</text>')
    figs["font_bits_8x8.svg"] = svg_wrap("Битовая маска строки глифа 8x8", "\n".join(fparts), height=218)

    # 23. virtual_disk_sandbox.svg
    figs["virtual_disk_sandbox.svg"] = svg_wrap(
        "Песочница виртуального диска disk/",
        '\n'.join([
            '<text x="24" y="34" class="title">vc.disk.* разрешает файлы только внутри папки disk/ проекта</text>',
            box(26, 78, 178, 72, "Программа main.py", 'save_text("record.txt")', PAL["blue_soft"], PAL["blue"]),
            arrow(204, 114, 258, 114),
            box(262, 62, 200, 104, "Контроллер vc.disk", "проверка имени, лимита, symlink", PAL["amber_soft"], PAL["amber"]),
            arrow(462, 92, 520, 82, label="OK"),
            arrow(462, 136, 520, 152, color=PAL["muted"], label="../ отклонён"),
            box(524, 56, 170, 52, "disk/record.txt", "безопасно внутри", PAL["green_soft"], PAL["green"], mono=True),
            box(524, 128, 170, 52, "DiskError", "выход наружу запрещён", PAL["red_soft"], PAL["red"]),
        ]),
        height=215,
    )

    # 24. project_architecture.svg
    figs["project_architecture.svg"] = svg_wrap(
        "Архитектура самостоятельного проекта и самооценка",
        '\n'.join([
            '<text x="24" y="34" class="title">Как разбить собственную игру на независимые части</text>',
            box(24, 68, 152, 68, "1. Состояние", "координаты, очки", PAL["blue_soft"], PAL["blue"]),
            arrow(176, 102, 204, 102),
            box(206, 68, 152, 68, "2. Ввод и правила", "клавиши, столкновения", PAL["amber_soft"], PAL["amber"]),
            arrow(358, 102, 386, 102),
            box(388, 68, 152, 68, "3. Отрисовка", "VIDEO0/1 + flip()", PAL["green_soft"], PAL["green"]),
            arrow(540, 102, 568, 102),
            box(570, 68, 126, 68, "4. project.md", "правила и память", PAL["purple_soft"], PAL["purple"]),
            '<text x="24" y="182" class="sub">Итоговый проект проверяет: работу с API vc.*, видимый результат на экране и объяснение в project.md.</text>',
        ]),
        height=210,
    )

    # 25. lab_ring_buffer.svg
    rb = ['<text x="24" y="34" class="title">Очередь из двух ячеек. Куда поместится 12?</text>']
    for i, (title, slots, head, note) in enumerate((
        ("Записали 4 и 9", (4, 9), 0, "Нет места для 12"),
        ("Прочитали 4", (None, 9), 1, "Свободна ячейка 0"),
        ("Повторили запись 12", (12, 9), 1, "Порядок чтения — 9, затем 12"),
    )):
        x = 26 + i * 232
        rb.append(f'<text x="{x + 100}" y="63" text-anchor="middle" class="lbl">{title}</text>')
        for idx, value in enumerate(slots):
            rb.append(box(x + idx * 104, 78, 94, 60, str(value) if value is not None else "пусто",
                          f"ячейка {idx}", PAL["green_soft"] if idx == head else PAL["card"],
                          PAL["green"] if idx == head else PAL["line"]))
        rb.append(f'<text x="{x + 100}" y="160" text-anchor="middle" class="lbl mono">head = {head}</text>')
        rb.append(f'<text x="{x + 100}" y="183" text-anchor="middle" class="sub">{note}</text>')
    figs["lab_ring_buffer.svg"] = svg_wrap("Кольцевой буфер. head указывает, откуда читать", "\n".join(rb), height=210)

    # 26. lab_rle_compression.svg
    figs["lab_rle_compression.svg"] = svg_wrap(
        "Сжатие RLE: замена повторов на пару (длина, значение)",
        '\n'.join([
            '<text x="24" y="34" class="title">RLE заменяет одинаковые цвета подряд парами [длина, цвет]</text>',
            box(28, 68, 280, 66, "[0, 0, 0, 3, 3, 7]", "шесть элементов списка", PAL["blue_soft"], PAL["blue"], mono=True),
            arrow(308, 101, 396, 101, label="encode_runs"),
            box(400, 68, 290, 66, "[3, 0, 2, 3, 1, 7]", "3 нуля, 2 тройки, 1 семёрка", PAL["green_soft"], PAL["green"], mono=True),
            '<text x="28" y="176" class="sub">При записи в файл один байт длины может хранить число повторов от 1 до 255.</text>',
        ]),
        height=205,
    )

    # 27. lab_timestep_fps.svg
    figs["lab_timestep_fps.svg"] = svg_wrap(
        "Одинаковая дистанция при 30, 60 и 120 FPS",
        '\n'.join([
            '<text x="24" y="34" class="title">Как проехать 60 пикселей за секунду при разном числе кадров</text>',
            box(30, 62, 198, 46, "30 FPS · 30 кадров = 1 с", "2 пикселя за кадр", PAL["blue_soft"], PAL["blue"]),
            box(30, 118, 198, 46, "60 FPS · 60 кадров = 1 с", "1 пиксель за кадр", PAL["green_soft"], PAL["green"]),
            box(30, 174, 198, 46, "120 FPS · 120 кадров = 1 с", "0,5 пикселя за кадр", PAL["amber_soft"], PAL["amber"]),
            arrow(228, 85, 330, 138),
            arrow(228, 141, 330, 141),
            arrow(228, 197, 330, 144),
            box(336, 98, 354, 86, "Во всех случаях путь равен 60 пикселям", "скорость · 60 пикселей в секунду", PAL["purple_soft"], PAL["purple"]),
        ]),
        height=242,
    )

    # 28. lab_pcm_sampling.svg
    sp = ['<text x="24" y="34" class="title">Дискретизация синусоиды PCM: 8 отсчётов на период (амплитуда ±127)</text>']
    sp.append(f'<line x1="40" y1="126" x2="670" y2="126" stroke="{PAL["line"]}" stroke-width="1.5"/>')
    curve = []
    for k in range(100):
        px = 52 + k * 6.0
        py = 126 - 58 * math.sin(2 * math.pi * k / 100)
        curve.append(f"{px:.1f},{py:.1f}")
    sp.append(f'<polyline points="{" ".join(curve)}" fill="none" stroke="{PAL["blue"]}" stroke-width="2" opacity="0.45"/>')
    for i in range(8):
        val = round(127 * math.sin(2 * math.pi * i / 8))
        px = 52 + i * (600 / 8)
        py = 126 - (val / 127) * 58
        sp.append(f'<line x1="{px:.1f}" y1="126" x2="{px:.1f}" y2="{py:.1f}" stroke="{PAL["green"]}" stroke-width="2.5"/>')
        sp.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="5" fill="{PAL["green"]}"/>')
        sp.append(f'<text x="{px:.1f}" y="{py - 10 if val >= 0 else py + 18:.1f}" text-anchor="middle" class="sm mono">{val}</text>')
    sp.append('<text x="40" y="212" class="sub">Байт PCM_BUF = амплитуда + 128. Уровням −127, 0 и 127 соответствуют байты 1, 128 и 255.</text>')
    figs["lab_pcm_sampling.svg"] = svg_wrap("Дискретные отсчёты PCM синусоиды", "\n".join(sp), height=232)

    # 29. lab_vm_cycle.svg
    figs["lab_vm_cycle.svg"] = svg_wrap(
        "Цикл работы простой виртуальной машины",
        '\n'.join([
            '<text x="24" y="34" class="title">Что меняется при выполнении программы с памятью [7, 5, 0]</text>',
            box(22, 68, 148, 88, "0 · LOAD 0", "acc = 7", PAL["blue_soft"], PAL["blue"]),
            arrow(170, 112, 193, 112),
            box(196, 68, 148, 88, "1 · ADD 1", "acc = 12", PAL["amber_soft"], PAL["amber"]),
            arrow(344, 112, 367, 112),
            box(370, 68, 148, 88, "2 · STORE 2", "memory = [7, 5, 12]", PAL["green_soft"], PAL["green"]),
            arrow(518, 112, 541, 112),
            box(544, 68, 148, 88, "3 · HALT", "pc = 4 · halted = True", PAL["purple_soft"], PAL["purple"]),
            '<text x="26" y="196" class="sub">Номер команды в списке начинается с нуля. При выборке каждой команды pc увеличивается на один.</text>',
        ]),
        height=220,
    )

    return figs


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    figs = make_all()
    for name, content in sorted(figs.items()):
        (OUT / name).write_text(content, encoding="utf-8", newline="\n")
    print(f"Generated {len(figs)} SVG illustrations in {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
