"""Инспектор проекта и урока в headless Chromium с настоящим процессом Python и SDL dummy."""

import argparse
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

if __package__:
    from .portfolio_smoke import _folder, _post, _session
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from portfolio_smoke import _folder, _post, _session


def _program(symbol, color):
    return f"""import vcomputer as vc
vc.set_mode(vc.MODE_TEXT, 160, 120)
vc.poke16(vc.VIDEO0 + 4, ord("{symbol}"))
vc.mem[vc.VIDEO0 + 6] = {color}
vc.vsync(8)
print("Кадр {symbol} {color}")
"""


def _run(page, view, symbol, color):
    portfolio = view == "portfolio"
    loc = page.locator
    inspect = loc("#portfolio-inspector" if portfolio else "#enable-inspector")
    inspect.check()
    start = loc(".portfolio-card").get_by_role("button", name="Запустить", exact=True) if portfolio else loc("#run")
    endpoint = "/api/portfolio/run" if portfolio else "/api/run"
    with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith(endpoint)) as result:
        start.click()
    assert result.value.ok, result.value.text()
    script = result.value.json()["path"]
    output = loc("#portfolio-run-output code" if portfolio else "#output code")
    expect(output).to_contain_text(f"Кадр {symbol} {color}", timeout=18000)
    expect(loc(f"#{view} #inspector")).to_be_visible(timeout=10000)
    expect(loc("#inspector-source")).to_contain_text(script)
    expect(loc("#inspector-note")).to_contain_text("Конец программы")
    assert 2 <= loc("#snapshot-select option").count() <= 12
    stop = loc("#portfolio-stop" if portfolio else "#stop")
    stop.click()
    expect(stop).to_be_disabled()
    expect(loc(f"#{view} #inspector")).to_be_visible()
    return script


def _select_cell(page, symbol, color):
    canvas = page.locator("#screen-canvas")
    canvas.focus()
    canvas.press("ArrowRight")
    info = page.locator("#pixel-info")
    expect(info).to_contain_text("Клетка (1, 0)")
    expect(info).to_contain_text("1048580 (0x100004)")
    expect(info).to_contain_text(f"«{symbol}»")
    expect(info).to_contain_text(f"Цвет текста {color},")
    expect(page.locator("#pin-point")).to_be_enabled()


def _palette(page):
    items = page.locator("#palette-swatches button")
    stop = page.locator('#palette-swatches button[tabindex="0"]')
    expect(items).to_have_count(256)
    expect(stop).to_have_count(1)
    stop.focus()
    for key, index in (("Home", 0), ("ArrowRight", 1), ("ArrowDown", 17), ("ArrowLeft", 16),
                       ("ArrowUp", 0), ("End", 255), ("Home", 0)):
        page.keyboard.press(key)
        expect(items.nth(index)).to_be_focused()
        expect(stop).to_have_count(1)
        expect(stop).to_have_attribute("data-color", str(index))
        expect(page.locator("#pixel-info")).to_contain_text(f"Индекс {index} (0x")
    page.keyboard.press("Tab")
    assert not page.locator("#palette-swatches :focus").count(), "Tab остался в палитре"
    print("palette: PASS; 256 colors, one Tab stop, arrows and Home/End")


def _switch(page, tab):
    with page.expect_response(lambda r: "/api/inspector?" in r.url) as reply:
        page.locator(f"#{tab}-tab").click()
    assert reply.value.ok
    page.wait_for_load_state("networkidle")
    target = "#portfolio" if tab == "portfolio" else "#lesson"
    expect(page.locator(f"{target} #inspector")).to_have_count(1)
    expect(page.locator("#inspector")).to_have_count(1)


def _walk(page, root, screenshots):
    loc = page.locator
    loc("#new-project-title").fill("Две буквы")
    item = _post(page, "create", loc("#create-project-form button").click)
    program = _folder(root, item) / "main.py"
    program.write_text(_program("Ж", 8), encoding="utf-8")
    assert Path(_run(page, "portfolio", "Ж", 8)).resolve() == program
    _select_cell(page, "Ж", 8)
    loc("#pin-point").click()
    expect(loc("#point-diff")).to_be_visible()
    expect(loc("#point-caption")).to_have_text("Клетка (1, 0) · VIDEO0")
    expect(loc("#point-values > div")).to_have_count(4)
    expect(loc("#point-values .changed")).to_have_count(0)
    program.write_text(_program("Ж", 11), encoding="utf-8")
    assert Path(_run(page, "portfolio", "Ж", 11)).resolve() == program
    expect(loc("#point-diff")).to_be_visible()
    changed = loc("#point-values .changed")
    expect(changed).to_have_count(1)
    expect(changed).to_contain_text("Цвет знака")
    expect(changed.locator("code")).to_have_text("1048582 (0x100006) · 8 (0x08) → 11 (0x0B)")
    expect(loc("#point-effects")).to_contain_text("RGB(255, 0, 77) → RGB(0, 228, 54)")
    ids = re.findall(r"запуск ([^,]+),", loc("#point-source").inner_text())
    assert len(set(ids)) == 2, ids
    if screenshots:
        loc(".point-comparison").screenshot(path=screenshots / "inspector-color.png")
    print("comparison: PASS; two runs, VIDEO0 + 6 = 1048582; RED 8 -> GREEN 11, same glyph")
    _palette(page)

    # Без выбора урока вкладка «Курс» сначала показывает приветствие.
    loc("#learn-tab").click()
    loc("#units button").first.click()
    expect(loc("#code-editor")).to_be_editable()
    expect(loc("#lesson #inspector")).to_be_hidden()
    _switch(page, "portfolio")
    expect(loc("#portfolio #inspector")).to_be_visible()
    expect(loc("#inspector-source")).to_contain_text(str(program))
    expect(loc("#point-diff")).to_be_visible()
    _switch(page, "learn")
    expect(loc("#lesson #inspector")).to_be_hidden()
    loc("#code-editor").fill(_program("Б", 12))
    loc("#save-code").click()
    expect(loc("#save-state")).to_have_text("Сохранено")
    lesson = _run(page, "lesson", "Б", 12)
    assert Path(lesson).resolve() != program
    _select_cell(page, "Б", 12)
    expect(loc("#point-diff")).to_be_hidden()
    expect(loc("#pin-point")).to_have_text("Запомнить точку")
    _switch(page, "portfolio")
    expect(loc("#portfolio #inspector")).to_be_hidden()
    _switch(page, "learn")
    expect(loc("#lesson #inspector")).to_be_visible()
    expect(loc("#inspector-source")).to_contain_text(lesson)
    expect(loc("#point-diff")).to_be_hidden()
    print("source isolation: PASS; project and lesson snapshots scoped to their respective tabs")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots-dir", type=Path)
    parser.add_argument("--installed", action="store_true", help="Требовать установленный пакет из текущего окружения")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Включите проверки assert в Python.")
    if args.screenshots_dir:
        args.screenshots_dir.mkdir(parents=True, exist_ok=True)
    src = Path(__file__).resolve().parents[1] / "src"
    os.environ.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", PYTHONDONTWRITEBYTECODE="1")
    if args.installed:
        os.environ.pop("PYTHONPATH", None)
    else:
        os.environ["PYTHONPATH"] = str(src)
        sys.path.insert(0, str(src))
    import vcomputer
    expected = Path(sys.prefix).resolve() if args.installed else src
    assert Path(vcomputer.__file__).resolve().is_relative_to(expected), vcomputer.__file__
    with TemporaryDirectory(prefix="vc-inspector-") as directory, sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        print(f"Chromium {browser.version}; SDL dummy; {vcomputer.__version__}; {vcomputer.__file__}")
        try:
            root = Path(directory).resolve() / "Проекты и уроки"
            with _session(browser, root) as (page, runs):
                _walk(page, root, args.screenshots_dir)
                assert len(runs) == 3, runs
        finally:
            browser.close()
    print("inspector: PASS; three explicit runs; no external requests or JS errors")


if __name__ == "__main__":
    main()
