"""Локальная карточка и фиксированный комплект исходников практикума."""

from importlib import resources
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from ..lesson_markup import render_lesson_html

PAGES = {"/docs/board.html": "docs/board-practice.md", "/docs/board-run.html": "examples/board/README.md"}
SCRIPTS = {f"/docs/board/{file}": f"examples/board/{file}" for file in ("button.py", "timer.py", "test_logic.py")}


def _read(name):
    source = resources.files("vcomputer").joinpath("practicum", *name.split("/"))
    if source.is_file():
        return source.read_bytes()
    # При разработке эти файлы лежат рядом с src. Hatch добавляет их в wheel.
    root = Path(__file__).resolve().parents[3]
    if (root / "src/vcomputer/learning").resolve() != Path(__file__).resolve().parent:
        raise FileNotFoundError(name)
    return (root / name).read_bytes()


def kit():
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        for name in (*PAGES.values(), *SCRIPTS.values()):
            archive.writestr(name, _read(name))
    return buffer.getvalue()


def resource(path):
    """Вернуть (тип содержимого, данные, заголовки) для известных путей."""
    if path == "/docs/board.zip":
        return "application/zip", kit(), {"Content-Disposition": 'attachment; filename="vc-board.zip"'}
    if path in SCRIPTS:
        return "text/plain; charset=utf-8", _read(SCRIPTS[path]), {}
    if path not in PAGES:
        return None
    raw = _read(PAGES[path]).decode("utf-8")
    for url, name in {**SCRIPTS, **PAGES}.items():
        for prefix in ("../", "../../"):
            raw = raw.replace(f"]({prefix}{name})", f"]({url})")
    body = render_lesson_html(raw, track="adult", glossary=False)
    page = (
        '<!doctype html><html lang="ru"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>Практикум MicroPython · Virtual Computer</title>'
        '<link rel="stylesheet" href="/styles.css"></head><body class="guide-page">'
        '<main class="main guide-main"><nav class="path-options">'
        '<a href="/">К курсу</a><a href="/docs/board.html">Задания</a>'
        '<a href="/docs/board-run.html">Запуск</a>'
        '<a href="/docs/board.zip" download>Скачать примеры и проверки ZIP</a></nav>'
        f'<article class="lesson-content">{body}</article></main></body></html>'
    )
    return "text/html; charset=utf-8", page, {}
