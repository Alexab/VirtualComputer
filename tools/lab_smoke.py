"""Headless-проверка схемы, сигналов, кода и проверок на своих временных работах."""

import argparse
import os
import tempfile
import threading
from contextlib import suppress
from http.server import ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from vcomputer.lab_course import spec
from vcomputer.learning import LearningService, LearningWorkspace, desktop


def _walk(page, origin, track, topics, language, screenshots):
    loc = page.locator
    editor, status = loc("#lab-code"), loc("#lab-status")

    def fit(name):
        widths = page.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]")
        assert widths[0] <= widths[1] + 1, (name, widths)
        if screenshots:
            page.screenshot(path=screenshots / f"{track}-{language}-{name}.png", full_page=True)

    def send(action):
        command = "run" if action == "frame" and "паузе" in loc("#lab-frame").inner_text() else action
        if action == "replay":
            command = "run"
        with page.expect_response(lambda r: r.url.endswith("/api/lab") and r.request.method == "POST"
                                  and r.request.post_data_json["action"] == command) as response:
            loc("#lab-" + action).click()
        answer = response.value
        assert answer.ok, (action, answer.text())
        expect(loc("#lab")).to_have_attribute("aria-busy", "false")
        expect(loc("#lab-error")).to_be_hidden()
        return answer.json()

    def connect(a, b):
        loc(f'[data-pin="{a}"]').click()
        loc(f'[data-pin="{b}"]').click()

    def build(task):
        wires = task["solution_circuit"]["wires"]
        for a, b in wires:
            if [a, b] not in task["circuit"]["wires"]:
                connect(a, b)
        expect(loc("#lab-lines path")).to_have_count(len(wires))
        expect(loc("#lab-wires tr")).to_have_count(len(wires))

    def solve(uid, stage):
        task = spec(uid, track, stage, language)
        expect(loc("#lab-instruction")).to_have_text(task["instruction"])
        expect(loc("#lab-steps li")).to_have_text(task["steps"])
        expect(loc("#lab-inputs thead th")).to_have_text(task["table"]["headers"])
        expect(loc("#lab-explanation")).to_be_hidden()
        expect(loc("#lab-check-observation")).to_be_hidden()
        expect(loc("#lab-operation-list dt")).to_have_count(len(task["opcodes"]))
        expect(loc("#lab-check")).to_be_disabled()
        expect(loc("#lab-run")).to_be_disabled()
        expect(loc("#lab-hint-list")).to_be_empty()
        if stage == "transfer":
            expect(loc("#lab-hint")).to_be_hidden()
        else:
            loc("#lab-hint").click()
            expect(loc("#lab-hint-list li")).to_have_count(1)
        if uid == "traffic" and stage == "practice":
            loc("#lab-inputs input").first.fill("4")
        loc('input[name=lab-prediction][value="unknown"]').check()
        build(task)
        editor.fill(task["solution"])
        data = send("check")
        assert data["check"]["passed"], (uid, stage, data["check"])
        expect(loc("#lab-check-observation")).to_contain_text("такт 1")
        expect(loc("#lab-explanation")).to_be_visible()
        expect(loc("#lab-check-table tbody tr")).to_have_count(len(data["check"]["rows"]))
        expect(loc("#lab-stale")).to_be_hidden()
        expect(loc("#lab-verdict")).not_to_be_empty()
        if uid == "traffic" and stage == "practice":
            loc("#lab-inputs input").first.fill("1")
            send("save")
            page.reload()
            expect(loc("#lab-inputs input").first).to_have_value("1")
            expect(loc("#lab-inputs")).to_contain_text("Первый ответ — 4")
            expect(loc("#lab-verification")).to_be_visible()
        if uid == "lamp" and stage == "practice":
            if not loc("#lab-about").evaluate("(el) => el.open"):
                loc("#lab-about summary").click()
            loc('#lab-mask-buttons [value="5"]').click()
            expect(loc("#lab-mask")).to_contain_text("00000101")
        fit(uid + "-" + stage)

    page.goto(origin + "/#/course")
    expect(loc("#startup-status")).to_be_hidden()
    loc("#lab-tab").click()
    expect(loc("#lab-topic")).to_have_value("lamp")
    if language != "python":
        loc("#lab-language").select_option(language)
        expect(loc("#lab-filename")).to_contain_text("main.asm")
    for uid in topics:
        if uid == "irq" and language == "python":
            continue
        if loc("#lab-topic").input_value() != uid:
            loc("#lab-topic").select_option(uid)
        expect(loc("#lab")).to_have_attribute("aria-busy", "false")
        expect(loc("#lab-title")).to_have_text(spec(uid, track, "practice", language)["title"])
        if uid == "free":
            expect(loc("#lab-transfer")).to_be_disabled()
            expect(loc("#lab-progress")).to_contain_text("только практика")
            expect(loc("#lab-forecast")).to_be_hidden()
            expect(loc("#lab-no-data")).not_to_contain_text("прогноз")
            expect(loc("#lab-replay-tools")).to_be_hidden()
            expect(loc("#lab-run")).to_be_enabled()
            expect(loc("#lab-check")).to_be_hidden()
            for name, kind in [("key", "button"), ("lamp", "led")]:
                loc("#lab-module-name").fill(name)
                loc("#lab-module-type").select_option(kind)
                loc("#lab-add").click()
            connect("key.out", "P2")
            connect("P5", "lamp.in")
            connect("lamp.in", "P5")
            expect(loc("#lab-error")).to_contain_text("провод уже есть")
            loc("#lab-cancel-wire").click()
            expect(loc("#lab-wires tr")).to_have_count(2)
            loc("#lab-clear").click()
            expect(loc("#lab-wires tr")).to_have_count(0)
            loc("#lab-undo").click()
            expect(loc("#lab-wires tr")).to_have_count(2)
            send("save")
            page.reload()
            expect(loc("#lab-wires tr")).to_have_count(2)
            fit("free")
        else:
            solve(uid, "practice")
            if uid == "lamp":
                page.reload()
                expect(loc("#lab-hint")).to_contain_text("Открытые подсказки (1)")
                expect(loc("#lab-hint-list")).to_be_empty()
                expect(loc("#lab-verdict")).to_contain_text("Пока не знаю")
                expect(loc("#lab-verdict")).to_contain_text("Наблюдений в своей программе пока нет")
                other = "asm" if language == "python" else "python"
                loc("#lab-language").select_option(other)
                expect(loc("#lab-hint")).to_have_text("Подсказка")
                expect(loc("#lab-verification")).to_be_hidden()
                expect(loc("#lab-progress")).not_to_contain_text("Практика выполнена")
                name = "Python" if language == "python" else "Ассемблер"
                expect(loc("#lab-credits")).to_contain_text(f"{name} · практика")
                for level in range(1, 4):
                    if level == 3:
                        expect(loc("#lab-hint")).to_have_text("Показать полное решение")
                    send("hint")
                    expect(loc("#lab-hint-list li")).to_have_count(level)
                expect(loc("#lab-record")).to_contain_text("Решение открыто")
                expect(loc("#lab-hint-list")).to_contain_text("P0 ↔ lamp.in")
                loc("#lab-language").select_option(language)
                expect(loc("#lab-hint")).to_contain_text("Открытые подсказки (1)")
                expect(loc("#lab-record")).not_to_contain_text("Решение открыто")
                expect(loc("#lab-verification")).to_be_visible()
                expect(loc("#lab-progress")).to_contain_text("Практика выполнена")
            if uid in ("adc", "pwm"):
                send("frame")
                loc('[data-module="knob"] input[type=range]').fill("500")
                data = send("frame")["debug"]
                assert data["adc"] == 128, data["adc"]
                expect(loc("#lab-devices")).to_contain_text("128 из 255")
                if uid == "pwm":
                    expect(loc("#lab-wave")).to_have_attribute("data-mode", "pwm")
                    expect(loc("#lab-pulse-window")).to_be_visible()
                    assert "V74" in loc("#lab-wave path").get_attribute("d")
                    expect(loc('[data-module="lamp"] meter')).to_have_attribute("value", "128")
                fit(uid + "-live")
                send("stop")
            if uid == "uart":
                send("frame")
                for value in ("65","0"):
                    loc('[data-module="term"] fieldset input').fill(value)
                    loc('[data-module="term"] fieldset button').click()
                    send("frame")
                expect(loc("#lab-rx [data-filled=true]")).to_have_text(["65","0"])
                expect(loc("#lab-bus li")).to_have_count(2)
                loc("#lab-timeline").fill("0")
                expect(loc("#lab-bus li")).to_have_count(1)
                loc("#lab-live").click()
                expect(loc("#lab-bus li")).to_have_count(2)
                fit("uart-live")
                send("stop")
                # Отдельный поток специально заполняет очередь и длинную историю.
                saved = editor.input_value()
                editor.fill("loop: LDI 65\nSTORE UART_TX\nLDI 1\nSTORE UART_CTRL\nWAIT\nJMP loop\n" if language == "asm" else
                            "import vcomputer as vc\nwhile True:\n    vc.mem[vc.UART_TX] = 65\n"
                            "    vc.mem[vc.UART_CTRL] = 1\n    vc.vsync()\n")
                send("run")
                expect(loc("#lab-bus li")).to_have_count(32)
                send("pause")
                expect(loc("#lab-terminal")).to_contain_text("AAAA")
                expect(loc("#lab-uart-status")).to_contain_text("Переполнение передачи")
                loc("#lab-timeline").fill("0")
                assert loc("#lab-bus li").count() < 32
                loc("#lab-live").click()
                expect(loc("#lab-bus li")).to_have_count(32)
                send("stop")
                editor.fill(saved)
                send("save")
            if uid in ("spi", "i2c"):
                send("frame")
                send("frame")
                if uid == "spi":
                    send("frame")
                    expect(loc("#lab-bus")).to_contain_text("байт 165")
                else:
                    expect(loc("#lab-bus")).to_contain_text("адрес 0x40")
                fit(uid + "-live")
                if loc("#lab-stop").is_enabled():
                    send("stop")
            if uid == "irq":
                expect(loc("#lab-language")).to_be_disabled()
                expect(loc("#lab-operation-list")).to_contain_text("IRET")
                send("frame")
                step = send("step")["debug"]
                assert step["tick"] == 0 and step["cpu"]["used"] == 1
                expect(loc("#lab-cpu")).to_be_visible()
                expect(loc("#lab-cpu-trace tbody tr")).to_have_count(1)
                for _ in range(25):
                    tick = send("frame")["debug"]
                assert tick["timer"]["pending"] == 1 and tick["tick"] == 25, tick["timer"]
                entry = send("step")["debug"]
                assert entry["cpu"]["context"] and entry["cpu"]["trace"][-1]["irq"] == "enter"
                expect(loc("#lab-cpu-trace")).to_contain_text("Вход в обработчик")
                expect(loc("#lab-cpu-context")).to_contain_text("Сохранены")
                expect(loc("#lab-interrupt")).to_contain_text("Последний вход по вектору")
                fit("interrupt")
                send("frame")
                expect(loc("#lab-cpu-trace")).to_contain_text("Возврат")
                send("stop")
            if uid in ("lamp", "button"):
                first = send("frame")
                assert first["debug"]["status"] == "paused", first["debug"]
                expect(editor).not_to_be_editable()
                expect(loc("#lab-clear")).to_be_disabled()
                send("frame")
                expect(loc("#lab-registers tbody tr")).to_have_count(4)
                expect(loc("#lab-registers")).to_contain_text("CONNECTED")
                expect(loc("#lab-wave path")).to_have_count(1)
                if uid == "button":
                    press = loc('[data-module="button"] fieldset button')
                    press.focus()
                    page.keyboard.down("Space")
                    expect(loc('[data-module="lamp"]')).to_contain_text("Горит")
                    page.keyboard.up("Space")
                    expect(loc('[data-module="lamp"]')).to_contain_text("Погашен")
                    send("continue")
                    expect(status).to_have_text("Программа работает")
                    send("pause")
                    expect(status).to_have_text("Пауза")
                    send("stop")
                    expect(status).to_have_text("Остановлено")
                    send("replay")
                    expect(press).to_be_disabled()
                    expect(loc("#lab-replay-status")).to_contain_text("Такт 1")
                    for pressed in [0, 1, 1, 0, 1]:
                        observed = send("frame")["debug"]
                        assert observed["modules"]["lamp"] == pressed
                    expect(loc("#lab-replay-status")).to_contain_text("Все входы поданы")
                else:
                    expect(loc('[data-module="lamp"]')).to_contain_text("Горит")
                    if loc("#lab-stop").is_enabled():
                        send("stop")
                    loc("#lab-history summary").click()
                    expect(loc("#lab-observation")).to_contain_text("такт 1")
                    loc("#lab-reflection").fill("Задал направление и включил выход.")
                    loc("#lab-reflect").click()
                    expect(loc("#lab-reflected")).to_contain_text("Объяснение сохранено")
                    first = loc("#lab-attempt").input_value()
                    send("retry")
                    expect(loc("#lab-verification")).to_be_hidden()
                    expect(loc("#lab-verdict")).to_be_empty()
                    loc("#lab-history summary").click()
                    expect(loc("#lab-reflection")).to_be_empty()
                    loc("#lab-attempt").select_option(first)
                    expect(loc("#lab-verification")).to_be_visible()
                    expect(loc("#lab-reflection")).to_have_value("Задал направление и включил выход.")
                    loc("#lab-project summary").click()
                    expect(loc("#lab-note")).to_be_empty()
                    loc("#lab-copy-note").click()
                    expect(loc("#lab-note")).to_have_value("Задал направление и включил выход.")
                    loc("#lab-note").fill("Включаю P0 через регистры направления и выхода.")
                    assert send("portfolio")["project_id"]
                expect(editor).to_be_editable()
                fit(uid + "-board")
            loc("#lab-transfer").click()
            expect(loc("#lab-transfer")).to_have_attribute("aria-pressed", "true")
            solve(uid, "transfer")
        print(track, language, uid, "PASS", flush=True)
    if "lamp" in topics:
        loc("#lab-topic").select_option("free")
        expect(loc("#lab-title")).to_have_text("Своя схема")
        private_source = "LDI 11\nHALT\n" if language == "asm" else "print('моя работа')\n"
        editor.fill(private_source)
        loc("#portfolio-tab").click()
        loc("#portfolio-list").get_by_role("button", name="Открыть на стенде").first.click()
        expect(loc("#lab-event")).to_contain_text("Копия сохранена")
        expect(loc("#lab-topic")).to_have_value("free")
        expect(loc("#lab-lines path")).to_have_count(1)
        expect(editor).to_have_value(spec("lamp", track, "practice", language)["solution"])
        expect(loc("#lab-stop")).to_be_disabled()
        expect(loc("#lab-clock")).to_be_empty()
        private_id = loc("#lab-attempt").input_value()
        loc("#lab-fork").click()
        expect(loc("#lab-attempt")).not_to_have_value(private_id)
        expect(editor).to_have_value(spec("lamp", track, "practice", language)["solution"])
        expect(loc("#lab-clock")).to_be_empty()
        print(track, language, "portfolio -> lab PASS", flush=True)


def _session(browser, track, topics, language, screenshots):
    with tempfile.TemporaryDirectory(prefix="vc-lab-") as directory:
        ws = LearningWorkspace(Path(directory) / "Учебная папка")
        ws.set_track(track)
        service = LearningService(ws)
        server_type = getattr(desktop, "_LearningHTTPServer", ThreadingHTTPServer)
        with server_type(("127.0.0.1", 0), service.handler()) as server:
            server.expected_host = f"127.0.0.1:{server.server_port}"
            server.origin = f"http://{server.expected_host}"
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            page = browser.new_page(viewport={"width": 390 if track == "junior" else 1365, "height": 850})
            page.set_default_timeout(25000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("request", lambda r: errors.append(r.url) if not r.url.startswith(server.origin + "/") else None)
            try:
                _walk(page, server.origin, track, topics, language, screenshots)
                assert not errors, errors
            except Exception:
                print("FAIL", track, language, errors, flush=True)
                with suppress(Exception):
                    print(page.locator("#lab").inner_text(timeout=2000)[:1700], flush=True)
                    if screenshots:
                        page.screenshot(path=screenshots / f"{track}-{language}-failure.png", timeout=3000)
                raise
            finally:
                page.close()
                server.shutdown()
                thread.join(5)
                service.lab.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browsers", default="chromium")
    parser.add_argument("--tracks", default="junior,adult")
    parser.add_argument("--topics", default="lamp,traffic,button,door,free")
    parser.add_argument("--languages", default="python,asm")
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
                    for language in args.languages.split(","):
                        _session(browser, track, args.topics.split(","), language, screenshots)
            finally:
                browser.close()


if __name__ == "__main__":
    main()
