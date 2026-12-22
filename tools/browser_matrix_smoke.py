"""Проверка локального помощника в установленных браузерах через Playwright.

Пример:
    python tools/browser_matrix_smoke.py --browsers chromium,firefox,chrome,msedge

Chrome и Edge должны быть установлены в системе; Chromium и Firefox — через Playwright.
Скрипт запускает только локальный помощник и не отправляет запросы во внешнюю сеть.
"""

import argparse
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

try:
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError, expect, sync_playwright
except ImportError as error:
    raise SystemExit(
        "Для браузерной проверки установите дополнительную зависимость: "
        'python -m pip install -e ".[ui-test]"'
    ) from error

from vcomputer.project_exchange import ProjectPortfolio


def _arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browsers", default="chromium,firefox",
                        help="список через запятую: chromium,firefox,chrome,msedge")
    parser.add_argument("--widths", default="390,960,1280,1440,1920",
                        help="ширины CSS viewport для проверки переполнения")
    parser.add_argument("--url", help="проверить уже запущенный помощник по этому localhost URL")
    parser.add_argument("--verify-shutdown", action="store_true",
                        help="остановить тестовый помощник в конце и проверить устаревшую вкладку")
    parser.add_argument("--verify-graphics", action="store_true",
                        help="запустить короткую графическую программу с реальным окном; нужен графический сеанс")
    parser.add_argument("--verify-window-focus", action="store_true",
                        help="на Windows проверить, что окно программы оказалось активным поверх браузера")
    parser.add_argument("--graphics-hold-seconds", type=int, default=15,
                        help="сколько секунд держать графическое окно открытым")
    parser.add_argument("--screenshots-dir", type=Path,
                        help="необязательная папка для снимков страниц")
    return parser.parse_args()


def _prepare_package(base):
    source_root = base / "source"
    portfolio = ProjectPortfolio(source_root, source_root / ".vcomputer")
    item = portfolio.create("Проверка браузера", "Пакет для UI-проверки", ["импорт"])
    portfolio.folder(item["id"]).joinpath("main.py").write_text(
        "print('проект импортирован')\n", encoding="utf-8")
    _, package = portfolio.export(item["id"])
    package_path = base / "browser-smoke.vcproject"
    package_path.write_bytes(package)
    return package_path


def _wait_for_focus(page, element_id, timeout_ms=5000):
    deadline = time.monotonic() + timeout_ms / 1000
    while time.monotonic() < deadline:
        if page.evaluate("document.activeElement.id") == element_id:
            return
        page.wait_for_timeout(25)
    raise AssertionError(f"Focus did not reach #{element_id}")


def _assert_foreground_window(pid):
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    windows = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL

    def collect(hwnd, _):
        process_id = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process_id))
        if process_id.value == pid and user32.IsWindowVisible(hwnd):
            windows.append(hwnd)
        return True

    callback = callback_type(collect)
    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.GetForegroundWindow.restype = wintypes.HWND
    assert user32.EnumWindows(callback, 0), "Windows did not enumerate desktop windows"
    foreground = user32.GetForegroundWindow()
    window_ids = {int(window) for window in windows}
    assert window_ids, f"pygame process {pid} has no visible top-level window"
    assert foreground and int(foreground) in window_ids, (
        f"pygame process {pid} is visible but not foreground (hwnds={window_ids}, foreground={foreground})")


def _launch_helper(workspace, use_dummy_video=True):
    env = dict(os.environ)
    for name in ("PYTHONHOME", "PYTHON_HOME", "PYTHON_MAJOR_VERSION", "PYTHON_MINOR_VERSION"):
        env.pop(name, None)
    env["PYTHONPATH"] = str(ROOT / "src")
    if use_dummy_video:
        env["SDL_VIDEODRIVER"] = "dummy"
        env["SDL_AUDIODRIVER"] = "dummy"
    process = subprocess.Popen(
        [sys.executable, "-s", "-m", "vcomputer", "learn", str(workspace), "--no-browser"],
        cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace",
    )
    ready = queue.Queue()
    threading.Thread(target=lambda: ready.put(process.stdout.readline()), daemon=True).start()
    try:
        line = ready.get(timeout=30)
    except queue.Empty:
        process.terminate()
        output = process.communicate(timeout=10)[0]
        raise RuntimeError(f"Учебный помощник не сообщил адрес запуска:\n{output}") from None
    match = re.search(r"http://127\.0\.0\.1:\d+/", line)
    if not match:
        process.terminate()
        output = process.communicate(timeout=10)[0]
        raise RuntimeError(f"Не удалось запустить помощник: {line}{output}")
    return process, match.group(0)


def _smoke_browser(playwright, name, origin, package_path, widths, screenshots_dir,
                   verify_graphics=False, verify_window_focus=False, graphics_hold_seconds=15):
    if name in ("chrome", "msedge"):
        browser = playwright.chromium.launch(headless=not verify_graphics, channel=name)
    else:
        browser = getattr(playwright, name).launch(headless=not verify_graphics)
    try:
        page = browser.new_page(viewport={"width": 1365, "height": 900})
        page_errors = []
        requests = []
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.on("request", lambda request: requests.append(request.url))
        response = page.goto(origin, wait_until="networkidle", timeout=20000)
        assert response.status == 200, f"{name}: HTTP {response.status}"
        page.locator("#units button").nth(28).wait_for(state="attached", timeout=15000)
        assert page.locator("#units button").count() == 29, f"{name}: expected 29 lessons"
        page.keyboard.press("Tab")
        assert page.evaluate("document.activeElement.classList.contains('skip-link')"), (
            f"{name}: first Tab did not reach the skip link")
        page.keyboard.press("Enter")
        _wait_for_focus(page, "main")
        page.locator("#units button").nth(1).focus()
        page.keyboard.press("Enter")
        _wait_for_focus(page, "title")
        assert page.locator(".sidebar-tools > summary").inner_text() == "Навыки и статистика"
        expect(page.locator("#skills")).to_be_hidden()
        page.locator(".sidebar-tools > summary").click()
        expect(page.locator("#skills")).to_be_visible()
        page.locator(".sidebar-tools > summary").click()
        progress = page.evaluate("request('/api/progress')")
        assert page.locator("#workspace-path").inner_text() == progress["workspace_path"]
        expect(page.locator("#open-workspace")).to_be_enabled()

        # Проверка встроенной справки /docs/guide.html
        guide_status = page.evaluate("fetch('/docs/guide.html').then(r => r.status)")
        assert guide_status == 200, f"{name}: /docs/guide.html returned {guide_status}"

        # Проверка переключения тёмной темы
        page.locator("#theme-mode").click()
        assert page.evaluate("document.documentElement.dataset.theme") in ("dark", "light")
        page.locator("#theme-mode").click()

        # Проверка реального различия контента junior / adult и интерактивного квиза
        page.locator("#units button").nth(6).click()
        page.wait_for_function("() => document.querySelector('#content').innerHTML.length > 100")
        junior_html = page.locator("#content").inner_html()
        expect(page.locator("#quiz-panel")).to_be_visible()
        page.locator("#quiz-list .quiz-option").first.click()
        expect(page.locator("#quiz-list .quiz-explanation").first).to_be_visible()

        page.locator("#track").select_option("adult")
        expect(page.locator("#track")).to_have_value("adult")
        expect(page.locator("#units button").first).to_be_enabled(timeout=15000)
        adult_html = page.locator("#content").inner_html()
        assert junior_html != adult_html, f"{name}: junior and adult lesson HTML did not differ"
        page.locator("#track").select_option("junior")
        expect(page.locator("#track")).to_have_value("junior")
        expect(page.locator("#units button").first).to_be_enabled(timeout=15000)

        # Проверка выхода из редактора по Esc -> Tab (без keyboard trap)
        page.locator("#code-editor").focus()
        page.keyboard.press("Escape")
        page.keyboard.press("Tab")
        assert page.evaluate("document.activeElement.id") != "code-editor", (
            f"{name}: Esc -> Tab did not leave #code-editor")

        for track in ("junior", "adult"):
            if page.locator("#track").input_value() != track:
                page.locator("#track").select_option(track)
                expect(page.locator("#track")).to_have_value(track)
                expect(page.locator("#units button").first).to_be_enabled(timeout=15000)
            for index in range(29):
                button = page.locator("#units button").nth(index)
                title = button.locator(".unit-title").inner_text()
                button.click()
                page.wait_for_function(
                    "(expected) => document.querySelector('#title').textContent === expected", arg=title)
                expect(page.locator("#code-editor")).to_be_enabled(timeout=15000)
                expect(page.locator("#save-state")).to_have_text("Сохранено", timeout=15000)
                content_order = page.evaluate("""() => {
                  const content = document.querySelector('#content');
                  const work = document.querySelector('.work-panel');
                  const check = document.querySelector('#check');
                  return {
                    hasContent: Boolean(content.textContent.trim()),
                    contentBeforeWork: Boolean(content.compareDocumentPosition(work) & Node.DOCUMENT_POSITION_FOLLOWING),
                    checkInWork: work.contains(check),
                  };
                }""")
                assert content_order["hasContent"] and content_order["contentBeforeWork"], (
                    f"{name}/{track}/{index + 1}: lesson text must precede the editor: {content_order}")
                assert content_order["checkInWork"], (
                    f"{name}/{track}/{index + 1}: assignment check is outside the work area")
                first_step = page.locator("#first-step").inner_text().strip()
                assert first_step, f"{name}/{track}/{index + 1}: no first-step instructions"
                assert "**" not in first_step, f"{name}/{track}/{index + 1}: raw Markdown in instructions"
                assert page.locator("#code-editor").input_value().strip(), (
                    f"{name}/{track}/{index + 1}: starter file is empty")
                if track == "junior" and index == 0:
                    page.locator("#code-editor").fill('print("Привет, Виртуальный компьютер!")\n')
                    page.locator("#save-code").click()
                    expect(page.locator("#save-state")).to_have_text("Сохранено")
                    with page.expect_response(
                            lambda response: response.url.endswith("/api/run") and
                            response.request.method == "POST") as run_response:
                        page.locator("#run").click()
                    assert run_response.value.ok, f"{name}: program did not start"
                    expect(page.locator("#output")).to_contain_text("Привет, Виртуальный компьютер!", timeout=15000)
                    with page.expect_response(
                            lambda response: response.url.endswith("/api/check") and
                            response.request.method == "POST") as check_response:
                        page.locator("#check").click()
                    result = check_response.value.json()
                    assert result["passed"], f"{name}: first task did not pass: {result}"

        page.locator("#code-editor").fill("\n".join(f"line_{index}" for index in range(100)))
        gutter = page.evaluate("""async () => {
          const editor = document.querySelector('#code-editor');
          const lines = document.querySelector('.line-numbers');
          const numbers = document.querySelector('#line-numbers-content');
          editor.scrollTop = editor.scrollHeight;
          await new Promise(requestAnimationFrame);
          return {
            overflow: getComputedStyle(lines).overflowY,
            editorTop: editor.scrollTop,
            gutterTop: lines.scrollTop,
            gutterHeight: lines.clientHeight,
            numberOffset: numbers.getBoundingClientRect().top - lines.getBoundingClientRect().top,
            expectedOffset: editor.getBoundingClientRect().top - lines.getBoundingClientRect().top +
              parseFloat(getComputedStyle(editor).paddingTop) - editor.scrollTop,
          };
        }""")
        assert gutter["overflow"] == "hidden" and gutter["editorTop"] > 0 and gutter["gutterTop"] == 0, (
            f"{name}: line number gutter should not have its own scrollbar: {gutter}")
        assert abs(gutter["numberOffset"] - gutter["expectedOffset"]) <= 1, (
            f"{name}: line numbers did not follow editor scrolling: {gutter}")

        if page.locator("#track").input_value() != "junior":
            page.locator("#track").select_option("junior")
            expect(page.locator("#units button").first).to_be_enabled(timeout=15000)
        sprite_unit = page.get_by_role("button", name=re.compile("Спрайты")).first
        sprite_title = sprite_unit.locator(".unit-title").inner_text()
        sprite_unit.click()
        page.wait_for_function(
            "(expected) => document.querySelector('#title').textContent === expected", arg=sprite_title)
        expect(page.locator("#code-editor")).to_be_enabled(timeout=15000)
        expect(page.locator("#save-state")).to_have_text("Сохранено", timeout=15000)
        with page.expect_response(
                lambda response: response.url.endswith("/api/check") and
                response.request.method == "POST") as diagnostics_response:
            page.locator("#check").click()
        diagnostics_result = diagnostics_response.value.json()
        assert not diagnostics_result["passed"] and len(diagnostics_result.get("diagnostics", [])) >= 2, (
            f"{name}: sprite checker did not return multiple diagnostics: {diagnostics_result}")
        expect(page.locator("#output code")).to_contain_text("Найдено расхождений", timeout=10000)
        formatted = page.locator("#output code").inner_text()
        assert formatted.count("ожидалось") >= 2 and formatted.count("\n") >= 3, (
            f"{name}: checker diagnostics are not formatted as separate lines: {formatted!r}")
        print(f"diagnostics: PASS; sprite mismatches={len(diagnostics_result['diagnostics'])}")

        if verify_graphics:
            if page.locator("#track").input_value() != "junior":
                page.locator("#track").select_option("junior")
            graphics_unit = page.locator("#units button").first
            graphics_title = graphics_unit.locator(".unit-title").inner_text()
            graphics_unit.click()
            page.wait_for_function(
                "(expected) => document.querySelector('#title').textContent === expected", arg=graphics_title)
            expect(page.locator("#code-editor")).to_be_enabled(timeout=15000)
            expect(page.locator("#save-state")).to_have_text("Сохранено", timeout=15000)
            page.locator("#code-editor").fill(
                "import vcomputer as vc\n"
                "vc.set_mode(vc.MODE_GFX)\n"
                "vc.gfx.clear(vc.BLACK)\n"
                "vc.gfx.text(8, 8, 'WINDOW QA', vc.WHITE)\n"
                "vc.gfx.flip()\n")
            page.locator("#save-code").click()
            expect(page.locator("#save-state")).to_have_text("Сохранено", timeout=15000)
            with page.expect_response(
                    lambda response: response.url.endswith("/api/run") and
                    response.request.method == "POST") as graphics_response:
                page.locator("#run").click()
            assert graphics_response.value.ok, f"{name}: graphics program did not start"
            expect(page.locator("#stop")).to_be_enabled(timeout=15000)
            pid = graphics_response.value.json()["pid"]
            page.wait_for_timeout(1500)
            run_status = page.evaluate("request('/api/run/status')")
            assert run_status["running"], (
                f"{name}: graphics program exited before the window check: {run_status}")
            if verify_window_focus:
                _assert_foreground_window(pid)
                print("window focus: PASS; pygame window is foreground", flush=True)
            print(f"graphics: RUNNING pid={pid} hold={graphics_hold_seconds}s", flush=True)
            page.wait_for_timeout(max(0, graphics_hold_seconds) * 1000)
            page.locator("#stop").click()
            expect(page.locator("#run")).to_be_enabled(timeout=15000)
            print("graphics: PASS; program stopped through the helper")

        for width in widths:
            page.set_viewport_size({"width": width, "height": 800})
            dimensions = page.evaluate(
                "({document: document.documentElement.scrollWidth, body: document.body.scrollWidth})")
            assert dimensions["document"] <= width and dimensions["body"] <= width, (
                f"{name}: horizontal overflow at {width}px: {dimensions}")

        page.set_viewport_size({"width": 1365, "height": 900})
        page.locator("#portfolio-tab").focus()
        page.keyboard.press("Enter")
        page.locator("#portfolio").wait_for(state="visible", timeout=10000)
        page.locator("#import-project-file").focus()
        assert page.evaluate("document.activeElement.id") == "import-project-file"

        keyboard_file_key = "Enter"
        try:
            with page.expect_file_chooser(timeout=3000) as chooser:
                page.keyboard.press("Enter")
            chooser.value.set_files(str(package_path))
        except PlaywrightTimeoutError:
            keyboard_file_key = "Space"
            try:
                with page.expect_file_chooser(timeout=3000) as chooser:
                    page.keyboard.press("Space")
                chooser.value.set_files(str(package_path))
            except PlaywrightTimeoutError:
                keyboard_file_key = "label-click-fallback"
                with page.expect_file_chooser(timeout=5000) as chooser:
                    page.locator(".file-import-label").click()
                chooser.value.set_files(str(package_path))

        page.get_by_text("импортирован в новую папку", exact=False).wait_for(timeout=15000)
        expect(page.locator("#portfolio-list")).to_contain_text("Проверка браузера", timeout=10000)
        assert not page_errors, f"{name}: JavaScript errors: {page_errors}"
        assert requests and all(request.startswith(origin.rstrip("/")) for request in requests), (
            f"{name}: a request left localhost: {requests}")

        if screenshots_dir:
            page.screenshot(path=str(screenshots_dir / f"{name}.png"), full_page=True)
        print(
            f"{name}: PASS; version={browser.version}; lessons=29x2; keyboard_skip=first-tab; "
            f"keyboard_import={keyboard_file_key}; requests=localhost-only ({len(requests)}); "
            f"widths={','.join(map(str, widths))}; js_errors=0"
        )
    finally:
        browser.close()


def main():
    args = _arguments()
    browser_names = [name.strip().lower() for name in args.browsers.split(",") if name.strip()]
    allowed = {"chromium", "firefox", "chrome", "msedge"}
    if not browser_names or set(browser_names) - allowed:
        raise SystemExit("Поддерживаются только chromium, firefox, chrome и msedge.")
    if args.verify_window_focus and os.name != "nt":
        raise SystemExit("Проверка активного окна доступна только в Windows.")
    if args.verify_window_focus:
        args.verify_graphics = True
    try:
        widths = [int(value) for value in args.widths.split(",")]
    except ValueError:
        raise SystemExit("Ширины должны быть целыми числами через запятую.") from None
    if not widths or any(width < 320 or width > 7680 for width in widths):
        raise SystemExit("Ширины должны быть в диапазоне от 320 до 7680 CSS px.")

    if args.screenshots_dir:
        args.screenshots_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="vcomputer-browser-smoke-") as temporary:
        base = Path(temporary)
        package_path = _prepare_package(base)
        process = None
        if args.url:
            url = args.url.rstrip("/")
        else:
            process, url = _launch_helper(base / "learning", use_dummy_video=not args.verify_graphics)
        try:
            with sync_playwright() as playwright:
                for browser_name in browser_names:
                    _smoke_browser(playwright, browser_name, url, package_path, widths,
                                   args.screenshots_dir, args.verify_graphics, args.verify_window_focus,
                                   args.graphics_hold_seconds)
                if args.verify_shutdown:
                    browser = playwright.chromium.launch(headless=True)
                    try:
                        page = browser.new_page()
                        response = page.goto(url, wait_until="networkidle", timeout=20000)
                        assert response.status == 200
                        page.locator("#units button").first.wait_for(state="attached", timeout=15000)
                        stopped = page.evaluate("request('/api/session/shutdown', 'POST', {})")
                        assert stopped["stopping"] is True
                        page.evaluate("request('/api/progress').catch(() => null)")
                        panel = page.locator("#service-offline")
                        panel.wait_for(state="visible", timeout=5000)
                        assert "Учебный помощник остановлен" in panel.inner_text()
                        assert page.locator("#main").evaluate("element => element.closest('.layout').inert")
                        print("shutdown: PASS; stale tab shows offline instructions")
                    finally:
                        browser.close()
        finally:
            if process is not None and process.poll() is None:
                process.terminate()
            if process is not None:
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
