"""Проверка экрана процессора с настоящим отладчиком и SDL dummy."""

import argparse
import os
import threading
from contextlib import suppress
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from vcomputer.learning import LearningService, LearningWorkspace, desktop


def _walk(page, origin, track, screenshots):
    loc = page.locator
    editor = loc("#cpu-code")

    def fit(name):
        widths = page.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]")
        assert widths[0] <= widths[1] + 1, (name, widths)
        if screenshots:
            page.screenshot(path=screenshots / f"{track}-{name}.png", full_page=True)

    def send(action):
        with page.expect_response(lambda r: r.url.endswith("/api/cpu") and r.request.method == "POST"
                                  and r.request.post_data_json["action"] == action) as response:
            loc("#cpu-" + action).click()
        answer = response.value
        assert answer.ok, (action, answer.text())
        expect(loc("#cpu")).to_have_attribute("aria-busy", "false")
        return answer.json()

    def check(code):
        editor.fill(code)
        result = send("check")["check"]
        assert result["passed"], result
        expect(loc("#cpu-check-table tbody tr")).to_have_count(len(result["rows"]))
        expect(loc("#cpu-error")).to_be_hidden()
        expect(loc("#cpu-check-stale")).to_be_hidden()

    page.goto(origin + "/#/unit/lesson_01_memory")
    expect(loc("#startup-status")).to_be_hidden()
    expect(loc("#track")).to_have_value(track)
    expect(loc("#cpu-open")).to_be_visible()
    original = loc("#code-editor").input_value()
    loc("#cpu-open").click()
    expect(loc("#cpu-lesson")).to_have_value("asm_01_store")
    expect(loc("#cpu-stages")).to_be_visible()
    expect(loc("#cpu-step")).to_be_disabled()
    expect(loc("#cpu-hint-list")).to_be_empty()
    expect(editor).to_have_value("LDI BLUE\nSTORE VIDEO0 + 2\nHALT\n")
    loc('input[name=cpu-prediction][value="0"]').check()
    pending = send("assemble")
    assert "answer" not in pending and not pending["observation"]
    assert send("step")["debug"]["a"] == 12
    observed = send("step")
    assert observed["debug"]["cells"][0]["fg"] == 12 and observed["debug"]["frame"] == 0
    assert observed["forecast"]["correct"] is False
    expect(loc("#cpu-debrief")).to_contain_text("синего цвета")
    assert send("step")["debug"]["frame"] == 1
    send("retry")
    loc("#cpu-hint").click()
    expect(loc("#cpu-hint-list li")).to_have_count(1)
    fit("start")
    source = "LDI RED\nSTORE VIDEO0 + 2\nHALT\n"
    editor.fill(source)
    send("save")
    page.reload()
    expect(editor).to_have_value(source)
    expect(loc("#cpu-hint-list")).to_be_empty()
    expect(loc("#cpu-hint")).to_contain_text("Открытые подсказки (1)")
    loc("#cpu-hint").click()
    expect(loc("#cpu-hint-list li")).to_have_count(1)
    loc('input[name=cpu-prediction][value="unknown"]').check()
    initial = send("assemble")["debug"]
    assert initial["status"] == "paused" and initial["steps"] == 0, initial
    expect(loc("#cpu-a")).to_contain_text("0x00")
    expect(loc("#cpu-pc")).to_contain_text("0x020000")
    step = send("step")["debug"]
    assert step["a"] == 8 and step["pc"] == 0x020004, step
    expect(loc("#cpu-verdict")).to_contain_text("Пока не знаю")
    loc("#cpu-history summary").click()
    expect(loc("#cpu-observation")).to_contain_text("шаг 1")
    loc("#cpu-reflection").fill("LDI записала код красного цвета в A.")
    loc("#cpu-reflect").click()
    expect(loc("#cpu-reflected")).to_contain_text("Объяснение сохранено")
    expect(loc("#cpu-a")).to_contain_text("0x08")
    expect(loc("#cpu-bytes")).to_contain_text("03 02 00 10")
    send("step")
    expect(loc("#cpu-cells small").first).to_contain_text("цвет 8")
    expect(loc("#cpu-trace tbody tr")).to_have_count(2)
    loc("#cpu-trace tbody button").last.click()
    expect(loc("#cpu-trace-selection")).to_contain_text("строка 2")
    note = send("remember")["snapshots"][0]
    assert note["step"] == 2 and note["write"] == 8
    expect(loc("#cpu-notes-list")).to_contain_text("0x100002")
    loc("#cpu-trace tbody button").last.click()
    page.keyboard.press("ArrowUp")
    expect(loc("#cpu-trace-selection")).to_contain_text("строка 1")
    expect(loc("#cpu-highlight span")).to_have_count(1)
    fit("steps")
    send("frame")
    expect(loc("#cpu-counter")).to_have_text("1")
    expect(loc("#cpu-status")).to_have_text("Завершено")
    send("reset")
    expect(loc("#cpu-steps")).to_have_text("0")
    editor.fill("; ошибка\nBAD\n")
    expect(loc("#cpu-stale")).to_be_visible()
    expect(loc("#cpu-step")).to_be_disabled()
    bad = send("assemble")["check"]
    assert bad["error"]["line"] == 2, bad
    expect(loc("#cpu-error")).to_contain_text("Строка 2")
    loc("#cpu-location").click()
    assert editor.evaluate("e => e.selectionStart") == len("; ошибка\n")
    check(source)
    expect(loc("#cpu-next")).to_be_visible()
    expect(loc("#cpu-credits")).to_contain_text("Ассемблер · практика")
    first = loc("#cpu-attempt").input_value()
    send("retry")
    expect(loc("#cpu-hint-list")).to_be_empty()
    expect(loc("#cpu-hint")).to_have_text("Подсказка")
    expect(loc("#cpu-verification")).to_be_hidden()
    loc("#cpu-history summary").click()
    expect(loc("#cpu-reflection")).to_be_empty()
    loc("#cpu-attempt").select_option(first)
    expect(editor).to_have_value(source)
    expect(loc("#cpu-notes-list")).to_contain_text("0x100002")
    expect(loc("#cpu-reflection")).to_have_value("LDI записала код красного цвета в A.")
    expect(loc("#cpu-next")).to_be_visible()
    loc("#cpu-next").click()
    expect(loc("#cpu-transfer")).to_have_attribute("aria-pressed", "true")
    expect(loc("#cpu-hint")).to_be_hidden()
    check("LDI GREEN\nSTORE VIDEO0 + 7\nHALT\n")
    expect(loc("#cpu-progress")).to_contain_text("Новая задача решена")
    saved = send("portfolio")
    assert saved["project_id"]
    expect(loc("#cpu-saved")).to_be_visible()
    loc("#cpu-back").click()
    expect(loc("#code-editor")).to_be_editable()
    assert loc("#code-editor").input_value() == original
    page.goto(origin + "/#/unit/python_02_values")
    expect(loc("#title")).to_contain_text("Значения")
    loc("#cpu-open").click()
    expect(loc("#cpu-lesson")).to_have_value("asm_02_sum")
    if not loc("#cpu-demo").evaluate("section => section.open"):
        loc("#cpu-demo summary").click()
    for step in (1, 2, 3):
        loc("#cpu-demo-next").click()
        expect(loc("#cpu-demo-steps li")).to_have_count(step)
    expect(loc("#cpu-demo-steps")).to_contain_text("Теперь в окне")
    loc("#cpu-demo-back").click()
    expect(editor).to_be_focused()
    assert "LOAD X" in editor.input_value()
    check("LOAD X\nADD Y\nSTORE RESULT\nHALT\nX: .byte 9\nY: .byte 4\nRESULT: .byte 0\n")
    send("assemble")
    send("frame")
    expect(loc("#cpu-watch")).to_contain_text("13 (0x0D)")
    loc("#cpu-transfer").click()
    expect(loc("#cpu-transfer")).to_have_attribute("aria-pressed", "true")
    check("LOAD X\nADD Y\nADD Z\nSTORE RESULT\nHALT\nX: .byte 9\nY: .byte 4\nZ: .byte 2\nRESULT: .byte 0\n")
    if loc('#cpu-lesson option[value="asm_03_branch"]').count():
        loc("#cpu-lesson").select_option("asm_03_branch")
        expect(loc("#cpu-practice")).to_have_attribute("aria-pressed", "true")
        loop = ("loop: LOAD N\nJZ done\nSUB ONE\nSTORE N\nLOAD RESULT\nADD ONE\nSTORE RESULT\nJMP loop\n"
                "done: HALT\nN: .byte 3\nONE: .byte 1\nRESULT: .byte 0\n")
        check(loop)
        loc("#cpu-next").click()
        expect(loc("#cpu-transfer")).to_have_attribute("aria-pressed", "true")
        expect(editor).to_have_value("")
        check(loop.replace("ADD ONE", "ADD ONE\nADD ONE"))
        expect(loc("#cpu-record")).to_contain_text("Цикл проверен с пустого файла")
        send("assemble")
        send("frame")
        expect(loc("#cpu-watch")).to_contain_text("6 (0x06)")
        loc("#cpu-lesson").select_option("asm_04_input")
        expect(loc("#cpu-practice")).to_have_attribute("aria-pressed", "true")
        check("loop: LOAD KEY_STATE + KEY_SPACE\nSTORE VIDEO0 + 3\nWAIT\nJMP loop\n")
        loc("#cpu-next").click()
        expect(loc("#cpu-transfer")).to_have_attribute("aria-pressed", "true")
        expect(loc("#cpu-pairs select")).to_have_count(4)
        for i, value in enumerate(["00", "01", "11", "10"]):
            loc("#cpu-pairs select").nth(i).select_option(value)
        check("loop: LOAD KEY_STATE + KEY_RIGHT\nSTORE VIDEO0 + 3\n"
              "LOAD KEY_STATE + KEY_LEFT\nSTORE VIDEO0 + 7\nWAIT\nJMP loop\n")
        expect(loc("#cpu-pairs select").last).to_be_disabled()
        expect(loc("#cpu-check-table")).to_contain_text("Вправо (129)")
        send("assemble")
        for key in ("128", "129"):
            button = loc(f'#cpu-input button[value="{key}"]')
            button.click()
            expect(button).to_have_attribute("aria-pressed", "true")
        send("frame")
        expect(loc("#cpu-cells small").first).to_contain_text("фон 1")
        expect(loc("#cpu-cells small").last).to_contain_text("фон 1")
        loc('#cpu-input button[value="129"]').click()
        expect(loc('#cpu-input button[value="129"]')).to_have_attribute("aria-pressed", "false")
        send("frame")
        expect(loc("#cpu-cells small").first).to_contain_text("фон 0")
        expect(loc("#cpu-cells small").last).to_contain_text("фон 1")
        send("stop")
        print(track, "asm_03_branch asm_04_input PASS", flush=True)
    loc("#cpu-lesson").select_option("free")
    expect(loc("#cpu-title")).to_have_text("Своя программа")
    expect(loc("#cpu-check")).to_be_hidden()
    expect(loc("#cpu-forecast")).to_be_hidden()
    expect(editor).to_have_value("")
    loc("#cpu-example").click()
    expect(editor).to_have_value("; Число попадает в A, затем в память\nLDI RED\nSTORE VIDEO0 + 2\nHALT\n")
    send("retry")
    expect(editor).to_have_value("")
    editor.fill("again: WAIT\nJMP again\n")
    send("assemble")
    space = loc('#cpu-input button[value="32"]')
    space.click()
    expect(space).to_have_attribute("aria-pressed", "true")
    send("continue")
    expect(loc("#cpu-pause")).to_be_enabled()
    expect(loc("#cpu-counter")).not_to_have_text("0")
    send("pause")
    expect(loc("#cpu-status")).to_have_text("Пауза")
    send("stop")
    expect(loc("#cpu-step")).to_be_disabled()
    expect(loc("#cpu-reset")).to_be_disabled()
    editor.fill("LDI 12\nHALT\n")
    loc("#learn-tab").click()
    expect(loc("#cpu")).to_be_hidden()
    loc("#cpu-tab").click()
    expect(editor).to_have_value("LDI 12\nHALT\n")
    fit("free")


def _session(browser, track, screenshots):
    with TemporaryDirectory(prefix="vc-cpu-") as directory:
        ws = LearningWorkspace(Path(directory) / "Учебная папка")
        ws.set_track(track)
        service = LearningService(ws)
        server_type = getattr(desktop, "_LearningHTTPServer", ThreadingHTTPServer)
        with server_type(("127.0.0.1", 0), service.handler()) as server:
            # Дождаться последних запросов журнала перед удалением учебной папки.
            server.daemon_threads = False
            server.expected_host = f"127.0.0.1:{server.server_port}"
            server.origin = f"http://{server.expected_host}"
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            width = 390 if track == "junior" else 1365
            page = browser.new_page(viewport={"width": width, "height": 850})
            page.set_default_timeout(25000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("request", lambda r: errors.append(r.url) if not r.url.startswith(server.origin + "/") else None)
            try:
                _walk(page, server.origin, track, screenshots)
                assert not errors, errors
            except Exception:
                print("FAIL", track, errors, flush=True)
                with suppress(Exception):
                    print(page.locator("#cpu").inner_text(timeout=2000)[:1200], flush=True)
                    if screenshots:
                        page.screenshot(path=screenshots / f"{track}-failure.png", timeout=3000)
                raise
            finally:
                page.close()
                server.shutdown()
                thread.join(5)
                server.server_close()
                service.cpu.close()
                service.lab.close()
    print(track, width, "PASS", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browsers", default="chromium")
    parser.add_argument("--tracks", default="junior,adult")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    os.environ.update(VCOMPUTER_EXIT="1", SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy")
    expect.set_options(timeout=12000)
    with sync_playwright() as pw:
        for name in args.browsers.split(","):
            channel = name if name in ("chrome", "msedge") else None
            engine = pw.chromium if channel else getattr(pw, name)
            browser = engine.launch(headless=True, channel=channel)
            try:
                screenshots = args.screenshots / name if args.screenshots else None
                if screenshots:
                    screenshots.mkdir(parents=True, exist_ok=True)
                print("Browser", name, browser.version, flush=True)
                for track in args.tracks.split(","):
                    _session(browser, track, screenshots)
            finally:
                browser.close()


if __name__ == "__main__":
    main()
