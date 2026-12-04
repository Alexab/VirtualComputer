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
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError, sync_playwright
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
    parser.add_argument("--widths", default="960,1200,1440,1920",
                        help="ширины CSS viewport для проверки переполнения")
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


def _launch_helper(workspace):
    env = dict(os.environ)
    for name in ("PYTHONHOME", "PYTHON_HOME", "PYTHON_MAJOR_VERSION", "PYTHON_MINOR_VERSION"):
        env.pop(name, None)
    env["PYTHONPATH"] = str(ROOT / "src")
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


def _smoke_browser(playwright, name, origin, package_path, widths, screenshots_dir):
    if name in ("chrome", "msedge"):
        browser = playwright.chromium.launch(headless=True, channel=name)
    else:
        browser = getattr(playwright, name).launch(headless=True)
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
        assert "Проверка браузера" in page.locator("#portfolio-list").inner_text()
        assert not page_errors, f"{name}: JavaScript errors: {page_errors}"
        assert requests and all(request.startswith(origin.rstrip("/")) for request in requests), (
            f"{name}: a request left localhost: {requests}")

        if screenshots_dir:
            page.screenshot(path=str(screenshots_dir / f"{name}.png"), full_page=True)
        print(
            f"{name}: PASS; version={browser.version}; lessons=29; keyboard_skip=first-tab; "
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
        process, url = _launch_helper(base / "learning")
        try:
            with sync_playwright() as playwright:
                for browser_name in browser_names:
                    _smoke_browser(playwright, browser_name, url, package_path, widths,
                                   args.screenshots_dir)
        finally:
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
