"""Проверка холодного запуска помощника и восстановления после ошибок.

Рабочая копия: python tools/startup_smoke.py --repeats 5
Установленный пакет: python -I tools/startup_smoke.py --browsers chromium,firefox
Предыдущая версия без экрана запуска: python -I tools/startup_smoke.py --baseline
"""

import argparse
from contextlib import contextmanager, suppress
from http.server import ThreadingHTTPServer
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import threading
import time
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

if not sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import vcomputer
from vcomputer.learning import LearningService, LearningWorkspace, desktop


UNIT = "lesson_01_memory"
ROUTE = "#/unit/" + UNIT
PROGRESS = "/api/progress"
CATALOG = "/api/catalog"
MODULE = "/js/catalog.js"
LOADER = "/js/startup.js"


def _path(request):
    return urlsplit(request.url).path


def _snapshot(page):
    return page.evaluate("""() => {
        const get = id => document.getElementById(id);
        const visible = id => !!get(id)?.getClientRects().length;
        return {
            hash: location.hash, initialized: typeof window.request === 'function',
            track: get('track')?.value, units: document.querySelectorAll('#units button').length,
            startup: visible('startup-status'), message: get('startup-message')?.textContent,
            retry: visible('startup-retry'), offline: visible('service-offline'),
            error: get('global-error')?.textContent, pathPending: get('workspace-path')?.textContent.includes('Загружаю')
        };
    }""")


@contextmanager
def _session(browser, track):
    with TemporaryDirectory(prefix="vc-startup-") as directory:
        ws = LearningWorkspace(Path(directory).resolve() / "Ученик")
        ws.set_track(track)
        assert ws.load_progress()["track"] == track
        service = LearningService(ws)
        server_type = getattr(desktop, "_LearningHTTPServer", ThreadingHTTPServer)
        with server_type(("127.0.0.1", 0), service.handler()) as server:
            server.expected_host = f"127.0.0.1:{server.server_port}"
            server.origin = f"http://{server.expected_host}"
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            thread.start()
            page = browser.new_page(viewport={"width": 390 if track == "junior" else 1365, "height": 850})
            events, errors, external = [], [], []

            def response(r):
                if r.status >= 400 or _path(r) in (PROGRESS, CATALOG):
                    events.append(f"HTTP {r.status} {_path(r)}")

            def observe(request):
                if not request.url.startswith(server.origin + "/"):
                    external.append(_path(request))
                if request.method == "POST":
                    events.append("POST " + _path(request))

            page.on("response", response)
            page.on("requestfailed", lambda r: events.append(f"{_path(r)}: {r.failure}"))
            page.on("request", observe)
            page.on("console", lambda m: events.append(f"console: {m.text}") if m.type == "error" else None)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.set_default_timeout(15000)
            try:
                yield page, server, ws, events
                assert not external, external
                assert not errors, errors
                assert ws.load_progress()["track"] == track
            except Exception:
                print("Диагностика", track, *events, *errors, sep="\n", flush=True)
                with suppress(Exception):
                    print(_snapshot(page), flush=True)
                raise
            finally:
                page.close()
                server.shutdown()
                thread.join(5)
                service.run_session.stop()


def _block_once(page, path, events, *, network=False):
    def fail(route):
        if network:
            route.abort("connectionrefused")
        elif path.endswith(".js"):
            route.fulfill(status=404, content_type="text/plain; charset=utf-8", body="Не найдено")
            events.append(f"served 404 {path}")
        else:
            route.fulfill(status=500, json={"error": "Контрольная ошибка загрузки"})
            events.append(f"served 500 {path}")

    page.route(lambda url: urlsplit(url).path == path, fail, times=1)


def _assert_failure(events, path):
    status = 404 if path.endswith(".js") else 500
    assert events.count(f"served {status} {path}") == 1, events
    # Firefox может отклонить модуль с неподходящим MIME ещё до события response.
    # В этом случае Playwright получает requestfailed с адресом этого же модуля.
    failed_module = status == 404 and any(line.startswith(f"{path}: ") for line in events)
    assert f"HTTP {status} {path}" in events or failed_module, events
    return status


def _baseline(browser):
    # Это наблюдение предыдущего поведения, не зачёт критериев восстановления.
    for path in (PROGRESS, MODULE):
        with _session(browser, "adult") as (page, server, _, events):
            _block_once(page, path, events)
            page.goto(server.origin + "/" + ROUTE, wait_until="networkidle")
            print("BASELINE", path, _snapshot(page), events, flush=True)
            _assert_failure(events, path)


def _ready(page, ws, url, track, unit=UNIT):
    expect(page).to_have_url(url)
    loc = page.locator
    expect(loc("#startup-status")).to_have_count(1)
    expect(loc("#startup-status")).to_be_hidden()
    expect(loc("#service-offline")).to_be_hidden()
    expect(loc("#track")).to_have_value(track)
    expect(loc("#track")).to_be_enabled()
    expect(loc("#units button")).to_have_count(len(ws.units))
    expect(loc("#units button").first).to_be_enabled()
    expect(loc("#workspace-path")).to_have_text(str(ws.root))
    if unit is None:
        expect(loc("#welcome")).to_be_visible()
        expect(loc("#welcome-start")).to_be_enabled()
    else:
        title = ws.get_unit(unit)["title"]
        expect(loc("#lesson")).to_be_visible()
        expect(loc("#lesson")).to_have_attribute("aria-busy", "false")
        expect(loc("#units [aria-current=step] .unit-title")).to_have_text(title)
        expect(loc("#title")).to_have_text(title)
        expect(loc("#code-editor")).to_be_editable()
        assert loc("#code-editor").input_value().strip()
    assert not loc("#track").evaluate("el => el.closest('[inert]') !== null")


def _unavailable(page):
    active = page.locator("#track, #portfolio-tab, #welcome-start, #code-editor, #units button").evaluate_all(
        """nodes => nodes.filter(el => !el.disabled && !el.closest('[inert]') &&
            el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden')
            .map(el => el.id || el.textContent)""")
    assert not active, f"Доступные элементы до готовности: {active}"


def _slow_progress(browser, track):
    with _session(browser, track) as (page, server, ws, events):
        queued = []
        page.route(server.origin + PROGRESS, lambda route: queued.append(route), times=1)
        url = server.origin + "/" + ROUTE
        page.goto(url, wait_until="commit")
        deadline = time.monotonic() + 10
        while not queued and time.monotonic() < deadline:
            page.wait_for_timeout(25)
        assert queued, "Нет запроса /api/progress"
        try:
            loc = page.locator
            expect(loc("#startup-status")).to_be_visible()
            expect(loc("#startup-message")).to_have_text(re.compile(r"\S"))
            _unavailable(page)
            assert not any(CATALOG in event for event in events), events
        finally:
            queued[0].continue_()
        _ready(page, ws, url, track)


def _failure(browser, track, path, *, transition=False):
    with _session(browser, track) as (page, server, ws, events):
        url = server.origin + "/" + ROUTE
        if transition:
            first = server.origin + "/#/unit/python_01_start"
            page.goto(first)
            _ready(page, ws, first, track, "python_01_start")
            before = 'print("Моя правка до перехода")'
            page.locator("#code-editor").fill(before)
            expect(page.locator("#save-code")).to_be_enabled()
        _block_once(page, path, events)
        if transition:
            title = ws.get_unit(UNIT)["title"]
            page.locator("#units button").filter(has_text=title).click()
        else:
            page.goto(url)
        loc = page.locator
        expect(loc("#startup-status")).to_be_visible()
        expect(loc("#startup-message")).to_contain_text("Не удалось")
        expect(loc("#startup-retry")).to_be_visible()
        _unavailable(page)
        status = _assert_failure(events, path)
        expect(page).to_have_url(url)
        loc("#startup-retry").focus()
        expect(loc("#startup-retry")).to_be_focused()
        page.keyboard.press("Enter")
        _ready(page, ws, url, track)
        if transition:
            previous = ws.project_dir("python_01_start", track)
            assert (previous / "main.py").read_text(encoding="utf-8") == before
            assert events.count("POST /api/code/save") == 1, events
            assert before not in page.locator("#code-editor").input_value()
        print(track, "navigation" if transition else "startup", path, status, "retry PASS", flush=True)


def _missing_loader(browser, track):
    with _session(browser, track) as (page, server, ws, events):
        url = server.origin + "/" + ROUTE
        _block_once(page, LOADER, events)
        page.goto(url)
        expect(page.locator("#startup-status")).to_be_visible()
        expect(page.locator("#startup-detail")).to_contain_text("F5")
        _unavailable(page)
        _assert_failure(events, LOADER)
        assert "HTTP 200 " + PROGRESS not in events, events
        page.reload()
        _ready(page, ws, url, track)
        print(track, "startup loader 404, static F5 instructions and reload PASS", flush=True)


def _broken_last_file(browser, track):
    with _session(browser, track) as (page, server, ws, events):
        # Имитация сохранённого вне помощника main.py в другой кодировке.
        folder, _ = ws.create_project(UNIT, track)
        ws.set_current_unit(UNIT, track)
        script = folder / "main.py"
        original = 'print("Привет")\n'.encode("cp1251")
        script.write_bytes(original)
        modified = script.stat().st_mtime_ns
        page.goto(server.origin + "/")
        expect(page.locator("#startup-message")).to_contain_text("Не удалось")
        expect(page.locator("#startup-detail")).to_contain_text("UTF-8")
        _unavailable(page)
        course = page.locator("#startup-course")
        expect(course).to_be_visible()
        course.click()
        _ready(page, ws, server.origin + "/#/course", track, None)
        page.locator("#units button").first.click()
        _ready(page, ws, server.origin + "/#/unit/python_01_start", track, "python_01_start")
        assert ws.load_progress()["current_unit"] == "python_01_start"
        assert ws.project_dir(UNIT, track) == folder
        assert script.read_bytes() == original and script.stat().st_mtime_ns == modified
        assert "POST /api/code/save" not in events
        print(track, "last file unreadable, switched lesson; original bytes and mtime preserved PASS", flush=True)


def _offline(browser, track, *, stale):
    with _session(browser, track) as (page, server, ws, events):
        url = server.origin + "/" + ROUTE
        if stale:
            page.goto(url)
            _ready(page, ws, url, track)
            # Выключаем только свой временный сервер и обращаемся к нему из старой вкладки.
            server.shutdown()
            server.server_close()
            page.locator("#units button").first.click()
        else:
            _block_once(page, PROGRESS, events, network=True)
            page.goto(url)
        expect(page.locator("#service-offline")).to_be_visible()
        expect(page.locator("#service-offline-heading")).to_contain_text("остановлен")
        assert not page.locator("#service-offline").evaluate("el => el.closest('[inert]') !== null")
        _unavailable(page)


def _walk(browser, track, repeats, cold_only):
    for i in range(repeats):
        with _session(browser, track) as (page, server, ws, events):
            start = time.monotonic()
            url = server.origin + "/" + ROUTE
            page.goto(url)
            _ready(page, ws, url, track)
            assert "HTTP 200 " + PROGRESS in events and "HTTP 200 " + CATALOG in events, events
            print(track, f"cold {i + 1}/{repeats} PASS {time.monotonic() - start:.2f}s", flush=True)
    if cold_only:
        return
    with _session(browser, track) as (page, server, ws, _):
        page.goto(server.origin + "/")
        _ready(page, ws, server.origin + "/", track, None)
    _slow_progress(browser, track)
    print(track, "welcome and delayed progress PASS", flush=True)
    for path in (PROGRESS, CATALOG, "/api/unit", "/api/code", "/app.js", MODULE):
        _failure(browser, track, path)
    _missing_loader(browser, track)
    for path in ("/api/unit", "/api/code"):
        _failure(browser, track, path, transition=True)
    _broken_last_file(browser, track)
    _offline(browser, track, stale=False)
    _offline(browser, track, stale=True)
    print(track, "offline at startup and stale tab PASS", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browsers", default="chromium")
    parser.add_argument("--baseline", action="store_true", help="Снять исходное состояние до исправления")
    parser.add_argument("--repeats", type=int, default=3, help="Число холодных запусков на маршрут")
    parser.add_argument("--cold-only", action="store_true", help="Не моделировать ошибки")
    args = parser.parse_args()
    browsers = [name.strip() for name in args.browsers.split(",")]
    if not __debug__ or args.repeats < 1 or args.cold_only and args.baseline:
        parser.error("Нужны assert, положительное число повторов и один режим проверки.")
    if set(browsers) - {"chromium", "firefox", "chrome", "msedge"}:
        parser.error("Поддерживаются chromium, firefox, chrome и msedge.")
    print("vcomputer", vcomputer.__version__, vcomputer.__file__, flush=True)
    expect.set_options(timeout=12000)
    with sync_playwright() as pw:
        for name in browsers:
            channel = name if name in ("chrome", "msedge") else None
            engine = pw.chromium if channel else getattr(pw, name)
            browser = engine.launch(headless=True, channel=channel)
            try:
                print(name, browser.version, flush=True)
                if args.baseline:
                    _baseline(browser)
                else:
                    for track in ("junior", "adult"):
                        _walk(browser, track, args.repeats, args.cold_only)
            finally:
                browser.close()


if __name__ == "__main__":
    main()
