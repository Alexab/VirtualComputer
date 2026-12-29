"""Пройти переходы Python → процессор → устройства → MicroPython из установленного пакета."""

import argparse
import sys
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

if __package__:
    from .startup_smoke import _session, vcomputer
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from startup_smoke import _session, vcomputer


def exercise(browser, track):
    with _session(browser, track) as (page, server, ws, events):
        loc = page.locator
        url = server.origin + "/#/unit/python_02_values"
        page.goto(url)
        expect(loc("#code-editor")).to_be_visible()
        expect(loc("#code-editor")).to_be_editable()
        program = "print(9 + 4)"
        script = Path(loc("#project-path").text_content())
        assert script.is_relative_to(ws.root)
        loc("#code-editor").fill(program)
        expect(loc("#cpu-bridge")).to_contain_text("LDI")
        loc("#cpu-open").click()
        expect(loc("#cpu-lesson")).to_have_value("asm_01_store")
        expect(loc("#cpu-code")).to_be_editable()
        assert script.read_text(encoding="utf-8") == program
        loc("#cpu-path a").first.click()
        expect(loc("#cpu-lesson")).to_have_value("asm_02_sum")
        expect(loc("#cpu-code")).to_be_editable()
        page.reload()
        expect(loc("#cpu-code")).to_be_visible()
        expect(loc("#cpu-lesson")).to_have_value("asm_02_sum")
        loc("#cpu-back").click()
        expect(page).to_have_url(url)
        expect(loc("#code-editor")).to_have_value(program)
        expect(loc("#code-editor")).to_be_editable()
        loc("#pathway summary").click()
        expect(loc('#path-stages a[href^="#/lab/"]')).to_have_count(16)
        expect(loc('#path-stages a[href^="#/cpu/"]')).to_have_count(6)
        loc('#path-stages a[href="#/unit/lesson_11_keyboard"]').click()
        expect(loc("#device-entry")).to_be_visible()
        expect(loc("#code-editor")).to_be_editable()
        loc("#device-entry a").click()
        expect(loc("#lab-topic")).to_have_value("lamp")
        expect(loc("#lab-code")).to_be_editable()
        for topic in ("traffic", "button", "door", "edge", "bounce", "delay", "timer", "irq"):
            loc(f'#lab-path a[href^="#/lab/{topic}/"]').click()
            expect(loc("#lab-topic")).to_have_value(topic)
            expect(loc("#lab-code")).to_be_editable()
        expect(loc("#lab-language")).to_have_value("asm")
        loc("#pathway summary").click()
        loc('#path-stages a[href^="#/lab/alarm/"]').click()
        expect(loc("#lab-topic")).to_have_value("alarm")
        with page.expect_popup() as popup:
            loc("#lab-path a[href='/docs/board.html']").click()
        board = popup.value
        expect(board.locator("article h1")).to_contain_text("NUCLEO")
        assert board.locator("article details[open]").count() == 0
        board.locator("summary").first.click()
        expect(board.locator("details").first).to_contain_text("PC13 0 LD2 1")
        with board.expect_download() as downloaded:
            board.locator("a[download]").click()
        with ZipFile(BytesIO(downloaded.value.path().read_bytes())) as files:
            assert len(files.namelist()) == 5 and "examples/board/test_logic.py" in files.namelist()
        board.close()
        loc("#lab-back").click()
        expect(page).to_have_url(server.origin + "/#/unit/lesson_11_keyboard")
        expect(loc("#code-editor")).to_be_editable()
        assert "POST /api/check" not in events


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browsers", default="chromium,firefox")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Включите проверки assert.")
    print(vcomputer.__version__, vcomputer.__file__, flush=True)
    expect.set_options(timeout=15000)
    with sync_playwright() as pw:
        for name in args.browsers.split(","):
            browser = getattr(pw, name).launch(headless=True)
            try:
                for track in ("junior", "adult"):
                    exercise(browser, track)
                    print(name, track, "three levels, return, F5, board kit PASS", flush=True)
            finally:
                browser.close()


if __name__ == "__main__":
    main()
