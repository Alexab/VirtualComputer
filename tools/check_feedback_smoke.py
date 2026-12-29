"""Проверка обратной связи в браузере с настоящим ограничением времени.

python -I tools/check_feedback_smoke.py  # установленный пакет
python tools/check_feedback_smoke.py     # рабочая копия
"""

from pathlib import Path
import re
import sys

from playwright.sync_api import expect, sync_playwright

if __package__:
    from .startup_smoke import ROUTE, _ready, _session, vcomputer
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from startup_smoke import ROUTE, _ready, _session, vcomputer


def _check(page, events, source, code):
    button = page.locator("#check")
    feedback = page.locator("#feedback")
    previous = events.count("POST /api/check")
    page.locator("#code-editor").fill(source)
    with page.expect_response(lambda response: response.url.endswith("/api/check"), timeout=35_000) as pending:
        button.click()
        if code == 3:
            expect(button).to_be_disabled()
            expect(feedback).to_contain_text("на копии программы", timeout=12_000)
            expect(button).to_have_text(re.compile(r"Проверяем… \d+ с"))
            expect(page.locator("#output")).not_to_be_visible()
    result = pending.value.json()
    assert result["code"] == code, result
    expect(feedback).to_have_text(result["message"])
    expect(button).to_be_enabled()
    assert events.count("POST /api/check") == previous + 1
    if code == 2:
        expect(page.locator("#output")).to_contain_text("ValueError")
    if code == 3:
        expect(feedback).to_have_class(re.compile("warning"))
    print(code, result["message"], flush=True)


def main():
    print(vcomputer.__version__, vcomputer.__file__, flush=True)
    expect.set_options(timeout=15_000)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            with _session(browser, "junior") as (page, server, ws, events):
                url = server.origin + "/" + ROUTE
                page.goto(url)
                _ready(page, ws, url, "junior")
                _check(page, events, "pass", 1)
                _check(page, events, "raise ValueError('пример')", 2)
                _check(page, events, "import time\ntime.sleep(60)", 3)
                _check(page, events, 'import vcomputer as vc\nvc.write_at(0, 0, "Ж", vc.GREEN)', 0)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
