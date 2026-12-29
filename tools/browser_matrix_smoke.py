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
if not sys.flags.isolated:
    sys.path.insert(0, str(ROOT / "src"))

try:
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
    from playwright.sync_api import expect, sync_playwright
except ImportError as error:
    raise SystemExit(
        "Для браузерной проверки установите дополнительную зависимость: "
        'python -m pip install -e ".[ui-test]"'
    ) from error

from vcomputer.learning.catalog import _catalog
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
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsIconic.restype = wintypes.BOOL

    def collect(hwnd, _):
        process_id = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process_id))
        if process_id.value == pid and user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd):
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
    print(f"window focus: PASS; pygame window is foreground; pid={pid}; "
          f"visible_nonminimized={sorted(window_ids)}; foreground={foreground}", flush=True)


def _launch_helper(workspace, use_dummy_video=True):
    env = dict(os.environ)
    for name in ("PYTHONHOME", "PYTHON_HOME", "PYTHON_MAJOR_VERSION", "PYTHON_MINOR_VERSION"):
        env.pop(name, None)
    if sys.flags.isolated:
        env.pop("PYTHONPATH", None)
    else:
        env["PYTHONPATH"] = str(ROOT / "src")
    if use_dummy_video:
        env["SDL_VIDEODRIVER"] = "dummy"
        env["SDL_AUDIODRIVER"] = "dummy"
    process = subprocess.Popen(
        [sys.executable, "-I" if sys.flags.isolated else "-s", "-m", "vcomputer", "learn", str(workspace), "--no-browser"],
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


def _check_reading(page, context):
    """Отрисованные формулы, словарь и каждый ответ на узком экране."""
    problems = page.evaluate(r"""() => {
      const problems = [];
      const content = document.querySelector('#content');
      const glossary = document.querySelector('#lesson-terms');
      const entries = Array.from(glossary.querySelectorAll('dd'));
      const terms = Array.from(content.querySelectorAll('abbr.glossary-term'));
      if (terms.length !== entries.length || terms.some((term, i) =>
        !term.title || term.title !== entries[i].textContent || term.title.includes('<abbr'))) {
        problems.push('inconsistent glossary');
      }
      if (/\$[^$\n]+\$|\\(?:frac|pi|sin|approx|sqrt)\b/.test(content.textContent)) {
        problems.push('raw TeX');
      }
      if (Array.from(content.querySelectorAll('img')).some(img => !img.alt.trim())) problems.push('empty alt');
      const questions = document.querySelectorAll('#quiz-list fieldset');
      if (questions.length < 3) problems.push('missing quiz');
      for (const q of questions) {
        const options = Array.from(q.querySelectorAll('.quiz-option'));
        const explanation = q.querySelector('.quiz-explanation');
        let correct = 0;
        const answers = new Set();
        for (const button of options) {
          button.click();
          if (explanation.hidden || !explanation.textContent.trim() ||
              button.getAttribute('aria-pressed') !== 'true') problems.push('invalid feedback');
          if (button.classList.contains('correct')) correct++;
          answers.add(explanation.textContent);
        }
        if (options.length !== 4 || answers.size !== 4 || correct !== 1) {
          problems.push('ambiguous options: ' + q.querySelector('legend').textContent);
        }
      }
      const closed = Array.from(content.querySelectorAll('details:not([open])'));
      closed.forEach(el => { el.open = true; });
      glossary.open = true;
      const wide = Array.from(document.querySelectorAll('.lesson-theory, #content, #quiz-panel, .quiz-question, #lesson-terms'))
        .filter(el => el.scrollWidth > el.clientWidth + 2);
      if (wide.length) problems.push(wide.map(el => [el.id || el.className, el.scrollWidth, el.clientWidth]));
      closed.forEach(el => { el.open = false; });
      glossary.open = false;
      return problems;
    }""")
    assert not problems, (context, problems)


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
        _, units = _catalog()
        expect(page.locator("#units button")).to_have_count(len(units), timeout=15000)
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
        memory_title = units["lesson_01_memory"]["title"]
        page.locator("#units button").filter(has_text=memory_title).click()
        expect(page.locator("#title")).to_have_text(memory_title)
        # Заголовок меняется до загрузки опыта и инспектора. Пока они
        # добавляются выше самопроверки, кнопки ответов ещё смещаются.
        expect(page.locator("#track")).to_be_enabled(timeout=15000)
        page.locator("#content img").evaluate_all("imgs => Promise.all(imgs.map(img => img.decode()))")
        junior_html = page.locator("#content").inner_html()
        expect(page.locator("#quiz-panel")).to_be_visible()
        choice = page.locator("#quiz-list .quiz-option").first
        choice.click()
        expect(choice).to_have_attribute("aria-pressed", "true")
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
            page.set_viewport_size({"width": min(widths), "height": 850})
            if page.locator("#track").input_value() != track:
                page.locator("#track").select_option(track)
                expect(page.locator("#track")).to_have_value(track)
                expect(page.locator("#units button").first).to_be_enabled(timeout=15000)
            for index in range(len(units)):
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
                images = page.locator("#content img").evaluate_all("""async nodes =>
                    Promise.all(nodes.map(async img => {
                      await img.decode();
                      return img.naturalWidth > 0 && img.naturalHeight > 0;
                    }))""")
                assert images and all(images), f"{name}/{track}/{index + 1}: broken illustration"
                first_step = page.locator("#first-step").inner_text().strip()
                assert "main.py" in first_step and len(first_step) <= 200, (name, track, index, first_step)
                for selector in ("#check-prompt-text", "#result-location", "#experience-link", "#why-question"):
                    part = page.locator(selector)
                    assert part.is_visible() and part.inner_text().strip(), (name, track, index, selector)
                assert page.locator("#prerequisites a").count() > 0 or index == 0
                _check_reading(page, (name, track, title))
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

        page.set_viewport_size({"width": 1365, "height": 900})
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
                "import os\n"
                "import vcomputer as vc\n"
                "vc.set_mode(vc.MODE_GFX)\n"
                "vc.gfx.clear(vc.BLACK)\n"
                "vc.gfx.text(8, 8, 'WINDOW QA', vc.WHITE)\n"
                "vc.flip()\n"
                "print('WINDOW QA', os.getpid(), os.getppid(), flush=True)\n")
            page.locator("#save-code").click()
            expect(page.locator("#save-state")).to_have_text("Сохранено", timeout=15000)
            with page.expect_response(
                    lambda response: response.url.endswith("/api/run") and
                    response.request.method == "POST") as graphics_response:
                page.locator("#run").click()
            assert graphics_response.value.ok, f"{name}: graphics program did not start"
            expect(page.locator("#stop")).to_be_enabled(timeout=15000)
            pid = graphics_response.value.json()["pid"]
            try:
                # Холодный запуск pygame иногда дольше 1,5 с. Ждём только первый
                # кадр, затем измеряем активное окно единожды, не запрашивая фокус.
                deadline = time.monotonic() + 10
                page.wait_for_timeout(1500)
                while True:
                    run_status = page.evaluate("request('/api/run/status')")
                    identity = re.search(r"^WINDOW QA (\d+) (\d+)\r?$", run_status["output"], re.MULTILINE)
                    if identity or not run_status["running"] or time.monotonic() >= deadline:
                        break
                    page.wait_for_timeout(100)
                assert run_status["running"], (
                    f"{name}: graphics program exited before the window check: {run_status}")
                assert identity, f"{name}: no frame reported by the graphics program: {run_status}"
                if verify_window_focus:
                    # В Windows python.exe из venv может запустить отдельный интерпретатор.
                    # Показанное окно должно принадлежать именно нашей запущенной программе.
                    window_pid, parent_pid = map(int, identity.groups())
                    assert pid in (window_pid, parent_pid), (
                        f"{name}: unexpected process tree: launcher={pid}, child={window_pid}, parent={parent_pid}")
                    print(f"graphics: launcher={pid} renderer={window_pid} parent={parent_pid}", flush=True)
                    _assert_foreground_window(window_pid)
                print(f"graphics: RUNNING pid={pid} hold={graphics_hold_seconds}s", flush=True)
                page.wait_for_timeout(max(0, graphics_hold_seconds) * 1000)
            finally:
                # Не оставлять окно тестовой программы после неуспешной проверки фокуса.
                if page.locator("#stop").is_enabled():
                    page.locator("#stop").click()
            expect(page.locator("#run")).to_be_enabled(timeout=15000)
            print("graphics: PASS; program stopped through the helper")
            # После закрытия окна pygame Windows может вернуть фокус другому
            # приложению. Дальше проверяем клавиатуру в тестовом браузере.
            if verify_window_focus:
                page.bring_to_front()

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
        page.locator("#portfolio-list > *").first.wait_for(state="visible", timeout=10000)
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

        expect(page.locator("#portfolio-feedback")).to_contain_text(
            "импортирован в новую папку", timeout=15000)
        expect(page.locator("#portfolio-list")).to_contain_text("Проверка браузера", timeout=10000)
        assert not page_errors, f"{name}: JavaScript errors: {page_errors}"
        assert requests and all(request.startswith(origin.rstrip("/")) for request in requests), (
            f"{name}: a request left localhost: {requests}")

        if screenshots_dir:
            page.screenshot(path=str(screenshots_dir / f"{name}.png"), full_page=True)
        print(
            f"{name}: PASS; version={browser.version}; lessons={len(units)}x2; keyboard_skip=first-tab; "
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

    # Успех в первом браузере переключает задание на контрольное. Каждый следующий
    # должен открыть исходную заготовку и получить собственный файл прогресса.
    for browser_name in browser_names:
        _run_session(args, browser_name, widths)
    return 0


def _verify_shutdown(playwright, url):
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
        # The disabled region can include the header and lesson together.
        for selector in ("#main", "#track", "#units"):
            assert page.locator(selector).evaluate("element => element.closest('[inert]') !== null")
        assert page.locator("#service-offline-heading").evaluate("element => document.activeElement === element")
        print("shutdown: PASS; stale tab shows offline instructions")
    finally:
        browser.close()


def _run_session(args, browser_name, widths):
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
                _smoke_browser(playwright, browser_name, url, package_path, widths,
                               args.screenshots_dir, args.verify_graphics, args.verify_window_focus,
                               args.graphics_hold_seconds)
                if args.verify_shutdown:
                    _verify_shutdown(playwright, url)
        finally:
            if process is not None and process.poll() is None:
                process.terminate()
            if process is not None:
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
if __name__ == "__main__":
    raise SystemExit(main())
