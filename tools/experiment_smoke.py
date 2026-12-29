"""Браузерная приёмка опыта «Какая буква поменяет цвет?» в пустых учебных папках."""

import argparse
from collections import deque
from contextlib import suppress
from http.server import ThreadingHTTPServer
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import threading
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from vcomputer.learning import LearningService, LearningWorkspace, desktop


def _check_fit(dialog):
    sizes = dialog.evaluate("""d => ({
        inner: d.clientWidth, content: d.scrollWidth, right: d.getBoundingClientRect().right,
        viewport: window.innerWidth, height: d.getBoundingClientRect().height,
        available: window.innerHeight
    })""")
    assert sizes["content"] <= sizes["inner"] + 1 and sizes["right"] <= sizes["viewport"] + 1, sizes
    assert sizes["height"] <= sizes["available"] + 1, sizes


def _check_transfer(page):
    """Проверяем все строки вместе с атрибутами и скрытой расшифровкой до успеха."""
    loc = page.locator
    table = loc("#experiment-bytes")
    expect(table.locator("tbody tr")).to_have_count(8, timeout=20000)
    expect(table.locator("tbody th")).to_have_text([f"+{i}" for i in range(8)])
    expect(table.locator("[title], .mismatch, .changed")).to_have_count(0)
    expect(loc("#experiment-inspect")).to_be_hidden()
    expect(loc("#experiment-byte option")).to_have_count(0)
    expect(loc("#experiment-decoded")).to_be_empty()
    geometry = loc("#experiment-geometry").inner_text()
    pair = re.search(r"столбцов (\d+).*Б \((\d+), (\d+)\)", geometry)
    assert pair, geometry
    cols, column, row = map(int, pair.groups())
    offset = (row * cols + column) * 4 + 3
    html = table.evaluate("el => el.outerHTML")
    assert not re.search(r"0x[0-9a-f]+|VIDEO0|\b\d{6,}\b", html, re.I), html
    feedback = " ".join(loc("#experiment-message, #experiment-details, #experiment-explanation").all_text_contents())
    assert not re.search(r"\bбайт\w*\s*(?:№\s*)?7\b|\+\s*7\b|0x[0-9a-f]+|VIDEO0", feedback, re.I), feedback
    assert str(offset) not in feedback and str(0x100000 + offset) not in feedback, feedback
    return column, row, offset


def _walk(page, origin, track, screenshots):
    errors = []
    external = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("request", lambda r: external.append(r.url) if not r.url.startswith(origin + "/") else None)
    page.set_default_timeout(22000)
    page.goto(origin + "/#/unit/python_01_start", wait_until="networkidle")
    loc = page.locator
    expect(loc("#startup-status")).to_be_hidden()
    expect(loc("#track")).to_have_value(track)
    main = loc("#code-editor")
    expect(main).to_be_editable()
    expect(loc("#experiment-offer")).not_to_be_visible()
    greeting = 'print("Привет, Виртуальный компьютер!")'
    main.fill(greeting)
    main.press("Control+s")
    expect(loc("#experiment-offer")).to_be_visible(timeout=5000)
    loc("#check").click()
    expect(loc("#verification-entries li")).to_have_count(1, timeout=20000)
    expect(loc("#check")).to_have_text("Проверить новый вариант")
    expect(loc("#check-changed")).to_be_hidden()
    # История появляется раньше, чем загрузится карточка опыта. Firefox не
    # переводит фокус на кнопку, пока она ещё отключена.
    expect(loc("#lesson")).to_have_attribute("aria-busy", "false")
    expect(loc("#experiment-open")).to_be_enabled()
    loc("#experiment-open").focus()
    expect(loc("#experiment-open")).to_be_focused()
    page.keyboard.press("Enter")
    dialog = loc("#experiment-dialog")
    expect(dialog).to_be_visible()
    expect(dialog).to_have_attribute("data-stage", "predict")
    _check_fit(dialog)
    run = loc("#experiment-run")
    expect(run).to_be_disabled()
    expect(loc("#experiment-result")).to_be_hidden()
    if screenshots:
        page.screenshot(path=screenshots / f"{track}-predict.png")
    prediction = "left" if track == "junior" else "unknown"
    choice = loc(f'input[name=experiment-prediction][value="{prediction}"]')
    choice.check()
    loc("#experiment-predict").click()
    expect(run).to_be_enabled()
    expect(loc("#experiment-result")).to_be_hidden()
    page.reload(wait_until="networkidle")
    expect(dialog).to_be_visible()
    expect(choice).to_be_checked()
    expect(loc("#experiment-result")).to_be_hidden()
    run.click()
    advance = loc("#experiment-next")
    expect(advance).to_be_visible(timeout=20000)
    table = loc("#experiment-bytes")
    expect(table.locator("[data-offset]")).to_have_count(8)
    expect(table.locator(".changed")).to_have_count(1)
    expect(table.locator(".changed")).to_have_attribute("data-offset", "6")
    offsets = loc("#experiment-offsets button")
    expect(offsets).to_have_count(8)
    offsets.nth(1).click()
    expect(loc("#experiment-observation")).to_contain_text("совпадают")
    offsets.nth(6).click()
    expect(loc("#experiment-observation")).to_contain_text("Верно")
    expect(loc("#experiment-milestones")).to_contain_text("Найден изменившийся байт — готово")
    loc("#experiment-inspect summary").click()
    picker = loc("#experiment-byte")
    expect(picker).to_have_value("6")
    expect(loc("#experiment-decoded")).to_contain_text("1041 (0x411)")
    picker.select_option("1")
    expect(loc("#experiment-decoded")).to_contain_text("1040 (0x410)")
    loc("#experiment-inspect summary").click()
    _check_fit(dialog)
    if screenshots:
        table.scroll_into_view_if_needed()
        page.screenshot(path=screenshots / f"{track}-result.png")
    advance.click()
    expect(dialog).to_have_attribute("data-stage", "practice")
    hint = loc("#experiment-hint")
    for level in range(1, 4):
        hint.click()
        expect(loc("#experiment-hint-list li")).to_have_count(level)
    expect(hint).to_be_disabled()
    _check_fit(dialog)
    editor = loc("#experiment-code")
    practice = editor.input_value()
    assert "vc.BLUE" not in practice
    editor.fill(practice + "\nvc.mem[vc.VIDEO0 + 2] = vc.BLUE\n")
    run.click()
    expect(table.locator(".mismatch")).to_have_count(2, timeout=20000)
    expect(advance).to_be_hidden()
    editor.fill(practice + "\nvc.mem[vc.VIDEO0 + 3] = vc.BLUE\n")
    expect(loc("#experiment-changed")).to_be_visible()
    run.click()
    expect(advance).to_be_visible(timeout=20000)
    expect(table.locator(".changed")).to_have_attribute("data-offset", "3")
    advance.click()
    expect(dialog).to_have_attribute("data-stage", "transfer")
    expect(hint).to_be_hidden()
    expect(loc("#experiment-geometry")).to_contain_text("32")
    run.click()
    column, row, offset = _check_transfer(page)
    first = dialog.get_attribute("data-attempt")
    geometry = loc("#experiment-geometry").inner_text()
    source = editor.input_value()
    assert "vc.GREEN" not in source
    editor.fill(source + f"\np = ({row} * vc.cols() + {column}) * 4\nvc.poke(vc.VIDEO0 + p + 3, vc.GREEN)\n")
    editor.press("Control+s")
    expect(loc("#experiment-status")).to_have_text("Сохранено")
    loc("#experiment-retry").click()
    expect(dialog).not_to_have_attribute("data-attempt", first)
    expect(loc("#experiment-geometry")).not_to_have_text(geometry)
    assert "vc.GREEN" not in editor.input_value()
    loc("#experiment-attempt").select_option(first)
    expect(dialog).to_have_attribute("data-attempt", first)
    expect(loc("#experiment-geometry")).to_have_text(geometry)
    assert "vc.GREEN" in editor.input_value()
    run.click()
    expect(loc("#experiment-finish")).to_be_visible(timeout=20000)
    expect(table.locator(".changed")).to_have_attribute("data-offset", "7")
    expect(loc("#experiment-explanation")).to_contain_text(f"VIDEO0 + {offset}")
    pair = loc("#experiment-screen > div:last-child")
    expect(pair.locator("small")).to_have_text(["«А» · цвет 7, фон 0", "«Б» · цвет 7, фон 11"])
    glyph = pair.locator("b").last
    expect(glyph).to_have_css("color", "rgb(255, 241, 232)")
    expect(glyph).to_have_css("background-color", "rgb(0, 228, 54)")
    expect(glyph).not_to_have_css("text-shadow", "none")
    _check_fit(dialog)
    if screenshots:
        pair.scroll_into_view_if_needed()
        page.screenshot(path=screenshots / f"{track}-transfer.png")
    page.reload(wait_until="networkidle")
    expect(dialog).to_be_visible()
    expect(dialog).to_have_attribute("data-attempt", first)
    expect(loc("#experiment-finish")).to_be_visible()
    loc("#experiment-finish").click()
    expect(dialog).to_be_hidden()
    expect(main).to_have_value(greeting)
    loc("#units button").nth(6).click()
    expect(page).to_have_url(origin + "/#/unit/lesson_01_memory")
    expect(loc("#experiment-open")).to_be_visible()
    expect(dialog).to_be_hidden()
    loc("#experiment-open").click()
    expect(dialog).to_be_visible()
    expect(dialog).to_have_attribute("aria-busy", "false")
    expect(dialog).to_have_attribute("data-attempt", first)
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    loc("#experiment-open").click()
    expect(loc("#experiment-projects")).to_be_visible()
    loc("#experiment-projects").click()
    expect(dialog).to_be_hidden()
    expect(loc("#portfolio-assessment-prompt")).to_contain_text("Адреса памяти")
    loc("#new-project-title").fill("Дверь")
    loc("#create-project-form button").click()
    loc(".assessment-open").press("Enter")
    assessment = loc("#assessment-dialog")
    expect(assessment).to_be_visible()
    _check_fit(assessment)
    expect(loc("#assessment-skill")).to_have_value("memory_addressing")
    loc("#assessment-where").fill("Меняю фон клетки двери.")
    loc("#assessment-why").fill("Фон хранится в четвёртом байте клетки.")
    loc("#assessment-save").click()
    expect(loc("#assessment-status")).to_contain_text("Самооценка сохранена")
    if screenshots:
        page.screenshot(path=screenshots / f"{track}-assessment.png")
    page.keyboard.press("Escape")
    expect(assessment).to_be_hidden()
    expect(loc(".assessment-open")).to_be_focused()
    loc("#learn-tab").click()
    expect(loc("#skills [data-skill-id=memory_addressing] .skill-application")).to_contain_text("Дверь")
    loc("#experiment-open").click()
    expect(loc("#experiment-applications")).to_contain_text("Дверь")
    expect(loc("#experiment-applications li")).to_have_attribute("data-changed", "false")
    loc("#experiment-finish").click()
    expect(dialog).to_be_hidden()
    loc("#units button").first.click()
    expect(main).to_have_value(greeting)
    loc("#verification-history summary").click()
    expect(loc("#verification-entries li")).to_contain_text("main.py")
    main.fill(greeting + "\n# ещё один вариант")
    main.press("Control+s")
    expect(loc("#check-changed")).to_be_visible()
    assert not errors, errors
    assert not external, external


def _diagnostics(page):
    """Keep enough evidence for intermittent startup failures, without request bodies or tokens."""
    messages = deque(maxlen=32)
    page.on("pageerror", lambda error: messages.append(f"JS: {error}"))
    page.on("console", lambda msg: messages.append(msg.text) if msg.type == "error" else None)
    page.on("requestfailed", lambda r: messages.append(f"{urlsplit(r.url).path}: {r.failure}"))

    def response(r):
        path = urlsplit(r.url).path
        if r.status >= 400 or path == "/api/progress":
            messages.append(f"HTTP {r.status} {path}")

    page.on("response", response)
    return messages


def _session(browser, track, width, screenshots, *, height=850, scale=1):
    with TemporaryDirectory(prefix="vc-experiment-") as directory:
        ws = LearningWorkspace(Path(directory) / "Учебная папка")
        ws.set_track(track)
        service = LearningService(ws)
        server_type = getattr(desktop, "_LearningHTTPServer", ThreadingHTTPServer)
        with server_type(("127.0.0.1", 0), service.handler()) as server:
            server.expected_host = f"127.0.0.1:{server.server_port}"
            server.origin = f"http://{server.expected_host}"
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=scale)
            diagnostics = _diagnostics(page)
            try:
                assert page.evaluate("window.devicePixelRatio") == scale
                _walk(page, server.origin, track, screenshots)
                assert not ws.activity_journal.path.exists()
            except Exception:
                print(track, width, height, scale, *diagnostics, sep="\n", flush=True)
                # The tab may already have closed. Preserve the original exception.
                with suppress(Exception):
                    print(page.evaluate("""() => ({
                        initialized: typeof window.request === "function",
                        track: document.querySelector("#track")?.value,
                        global: document.querySelector("#global-error")?.textContent,
                        experiment: document.querySelector("#experiment-error")?.textContent
                    })"""), flush=True)
                    if screenshots:
                        page.screenshot(path=screenshots / f"{track}-failure.png", timeout=3000)
                raise
            finally:
                page.close()
                server.shutdown()
                thread.join(5)


def main():
    expect.set_options(timeout=15_000)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browsers", default="chromium,firefox")
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--display-scales", action="store_true",
                        help="Эмуляция экрана 1920×1080 при 100, 150 и 200%% для обоих маршрутов")
    args = parser.parse_args()
    with sync_playwright() as pw:
        for name in args.browsers.split(","):
            engine = pw.chromium if name in ("chrome", "msedge") else getattr(pw, name)
            channel = name if name in ("chrome", "msedge") else None
            browser = engine.launch(headless=True, channel=channel)
            try:
                screenshots = args.screenshots / name if args.screenshots else None
                if screenshots:
                    screenshots.mkdir(parents=True, exist_ok=True)
                if args.display_scales:
                    for scale in (1, 1.5, 2):
                        folder = screenshots / f"scale-{int(scale * 100)}" if screenshots else None
                        if folder:
                            folder.mkdir(exist_ok=True)
                        for track in ("junior", "adult"):
                            _session(browser, track, int(1920 / scale), folder, height=int(1080 / scale), scale=scale)
                            print(name, track, scale, "PASS", flush=True)
                else:
                    for track, width in (("junior", 390), ("adult", 1365)):
                        _session(browser, track, width, screenshots)
                        print(name, track, width, "PASS", flush=True)
            finally:
                browser.close()


if __name__ == "__main__":
    main()
