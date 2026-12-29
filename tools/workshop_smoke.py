"""Проверка опытов курса в настоящей службе, отдельных папках и headless-браузере."""

import argparse
from contextlib import suppress
from http.server import ThreadingHTTPServer
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time

from playwright.sync_api import expect, sync_playwright

from vcomputer.experiment_tasks import spec
from vcomputer.learning import LearningService, LearningWorkspace, desktop


def _fit(dialog):
    sizes = dialog.evaluate("""d => ({
        width: d.clientWidth, content: d.scrollWidth, right: d.getBoundingClientRect().right,
        viewport: window.innerWidth, height: d.getBoundingClientRect().height, available: window.innerHeight
    })""")
    assert sizes["content"] <= sizes["width"] + 1 and sizes["right"] <= sizes["viewport"] + 1, sizes
    assert sizes["height"] <= sizes["available"] + 1, sizes


def _walk(page, origin, ws, track, unit, screenshots):
    loc = page.locator
    dialog, editor = loc("#workshop-dialog"), loc("#workshop-code")
    main, run, advance = loc("#code-editor"), loc("#workshop-run"), loc("#workshop-next")

    def snapshot(name):
        if screenshots:
            page.screenshot(path=screenshots / f"{track}-{unit}-{name}.png")

    def execute(passed=True):
        with page.expect_response(lambda r: r.url.endswith("/api/workshop")
                                  and r.request.method == "POST"
                                  and r.request.post_data_json["action"] == "run") as pending:
            run.click()
        response = pending.value
        assert response.ok, response.text()
        data = response.json()
        result = data["result"]
        assert result["passed"] == passed and (result["code"] == 0) == passed, result
        expect(dialog).to_have_attribute("aria-busy", "false")
        expect(loc("#workshop-message")).to_have_text(result["message"])
        expect(loc("#workshop-rows tr")).to_have_count(len(result["rows"]))
        assert loc("#workshop-rows").evaluate(
            """rows => [...rows.children].map(tr => [...tr.children].slice(0, 3).map(td => td.textContent))"""
        ) == [[str(row[k]) for k in ("label", "before", "after")] for row in result["rows"]]
        if passed:
            assert result["rows"]
            expect(loc("#workshop-rows tr.mismatch")).to_have_count(0)
            expect(loc("#workshop-details")).to_be_hidden()
            expect(loc("#workshop-changed")).to_be_hidden()
        else:
            expect(advance).to_be_hidden()
            expect(loc("#workshop-finish")).to_be_hidden()
        _fit(dialog)
        return data

    page.goto(origin + "/#/unit/" + unit)
    expect(loc("#startup-status")).to_be_hidden()
    expect(loc("#track")).to_have_value(track)
    expect(main).to_be_editable()
    # Никаких записей в файлы задания при создании опыта.
    work = main.input_value().rstrip() + "\n# Моя работа в уроке\n"
    main.fill(work)
    main.press("Control+s")
    expect(loc("#save-state")).to_have_text("Сохранено")
    source = ws.project_dir(unit, track) / "main.py"
    assert source.read_text(encoding="utf-8") == work
    progress = ws.load_progress()
    if unit == "python_01_start":
        expect(loc("#experiment-open")).to_be_visible()
        loc("#experiment-open").click()
        expect(loc("#experiment-dialog")).to_be_visible()
        expect(dialog).to_be_hidden()
        loc("#experiment-close").click()
        expect(loc("#experiment-dialog")).to_be_hidden()
    expect(loc("#workshop-open")).to_be_enabled()
    loc("#workshop-open").focus()
    page.keyboard.press("Enter")
    expect(dialog).to_be_visible()
    expect(dialog).to_have_attribute("data-unit", unit)
    expect(dialog).to_have_attribute("data-stage", "predict")
    expect(loc("#workshop-step")).to_contain_text("Попытка № 1")
    expect(loc("#experiment-dialog")).to_be_hidden()
    predict = spec(unit, track, "predict")
    expect(loc("#workshop-title")).to_have_text(predict["title"])
    expect(loc("#workshop-question")).to_have_text(predict["question"])
    expect(editor).not_to_be_editable()
    expect(run).to_be_disabled()
    expect(loc("#workshop-result")).to_be_hidden()
    expect(loc("#workshop-explanation")).to_be_empty()
    _fit(dialog)
    snapshot("predict")
    selected = "0" if track == "junior" else "unknown"
    choice = loc(f'input[name=workshop-prediction][value="{selected}"]')
    choice.check()
    expect(run).to_be_disabled()
    loc("#workshop-predict").click()
    expect(run).to_be_enabled()
    if unit == "python_01_start":
        page.reload()
        expect(dialog).to_be_visible()
        expect(choice).to_be_checked()
        expect(run).to_be_enabled()
    predicted = execute()
    assert predicted["result"]["prediction"] == selected
    expect(loc("#workshop-explanation")).to_contain_text(predict["explanation"])
    expect(loc("#workshop-verdict")).not_to_be_empty()
    if unit == "python_01_start":
        changed = str(predict["answer"])
        loc(f'input[name=workshop-prediction][value="{changed}"]').check()
        expect(advance).to_be_hidden()
        loc("#workshop-predict").click()
        expect(loc("#workshop-result")).to_be_hidden()
        execute()
        expect(loc("#workshop-verdict")).to_contain_text("подтвердился")
    advance.click()
    expect(dialog).to_have_attribute("data-stage", "practice")
    expect(editor).to_be_editable()
    expect(loc("#workshop-forecast")).to_be_hidden()
    practice = spec(unit, track, "practice")
    loc("#workshop-hint").click()
    expect(loc("#workshop-hint-list li")).to_have_text(practice["hints"][:1])
    if unit == "python_01_start":
        editor.fill('print("незакрытая кавычка)\n')
        error = execute(False)["result"]
        assert error["code"] == 2, error
        expect(loc("#workshop-details")).to_be_visible()
    editor.fill(practice["solution"])
    editor.press("Control+s")
    expect(loc("#workshop-status")).to_have_text("Сохранено")
    expect(loc("#workshop-save")).to_be_disabled()
    if unit == "python_01_start":
        page.reload()
        expect(dialog).to_have_attribute("data-stage", "practice")
        expect(loc("#workshop-hint-list li")).to_have_count(1)
        expect(editor).to_have_value(practice["solution"])
    execute()
    advance.click()
    expect(dialog).to_have_attribute("data-stage", "transfer")
    expect(loc("#workshop-step")).to_contain_text("Попытка № 3")
    expect(loc("#workshop-hint")).to_be_hidden()
    expect(loc("#workshop-finish")).to_be_hidden()
    first = spec(unit, track, "transfer", 0)
    expect(dialog).to_have_attribute("data-variant", "0")
    expect(editor).to_have_value(first["code"])
    expect(loc("#workshop-instruction")).to_have_text(first["instruction"])
    if unit == "python_01_start":
        wrong = execute(False)["result"]
        assert wrong["code"] == 1, wrong
        expect(loc("#workshop-rows tr.mismatch").first).to_be_visible()
        expect(loc("#workshop-explanation")).to_be_empty()
    editor.fill(first["solution"])
    solved = execute()
    expect(loc("#workshop-finish")).to_be_visible()
    expect(loc("#workshop-projects")).to_be_visible()
    snapshot("solved")
    loc("#workshop-retry").click()
    expect(dialog).to_have_attribute("data-variant", "1")
    expect(loc("#workshop-step")).to_contain_text("Попытка № 4")
    expect(loc("#workshop-result")).to_be_hidden()
    expect(loc("#workshop-projects")).to_be_hidden()
    second = spec(unit, track, "transfer", 1)
    assert (second["code"], second["instruction"]) != (first["code"], first["instruction"])
    # Обобщённый алгоритм (например, интерпретатор) может решать оба варианта.
    assert second["cases"] != first["cases"] or second["solution"] != first["solution"]
    expect(editor).to_have_value(second["code"])
    expect(loc("#workshop-instruction")).to_have_text(second["instruction"])
    editor.fill(second["solution"])
    expect(loc("#workshop-status")).to_have_text("Сохранено")
    retried = execute()
    assert retried["attempt_id"] != solved["attempt_id"] and retried["result"]["variant"] == 1
    expect(loc("#workshop-finish")).to_be_visible()
    for attempt in (solved, retried):
        loc("#workshop-attempt").select_option(attempt["attempt_id"])
        expect(dialog).to_have_attribute("data-attempt", attempt["attempt_id"])
        expect(editor).to_have_value(attempt["code"])
        expect(loc("#workshop-finish")).to_be_visible()
        expect(loc("#workshop-rows tr")).to_have_count(len(attempt["result"]["rows"]))
    if unit == "python_01_start":
        loc("#workshop-projects").click()
        expect(loc("#portfolio-assessment-prompt")).to_be_visible()
        loc("#learn-tab").click()
    else:
        page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    expect(main).to_have_value(work)
    expect(loc("#workshop-summary")).to_contain_text("Новая задача решена")
    assert source.read_text(encoding="utf-8") == work
    after = ws.load_progress()
    for key in ("completed", "mastered", "projects", "practiced_skills", "mastered_skills"):
        assert after[key] == progress[key], key
    record = after["experiments"]["workshop_" + unit]
    assert record["completed"] == ["predict", "practice", "transfer"]
    assert len(record["routes"][track]["attempts"]) == 4


def _session(browser, track, selected, screenshots):
    with TemporaryDirectory(prefix="vc-workshop-") as directory:
        ws = LearningWorkspace(Path(directory) / "Мои уроки")
        ws.set_track(track)
        units = [item["id"] for item in ws.list_units(track) if item.get("workshop")]
        assert units and set(selected) <= set(units), (selected, units)
        server_type = getattr(desktop, "_LearningHTTPServer", ThreadingHTTPServer)
        service = LearningService(ws)
        with server_type(("127.0.0.1", 0), service.handler()) as server:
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
                for unit in selected or units:
                    start = time.monotonic()
                    _walk(page, server.origin, ws, track, unit, screenshots)
                    assert not errors, errors
                    print(track, width, unit, "PASS", round(time.monotonic() - start, 1), "s", flush=True)
                assert not ws.activity_journal.path.exists()
            except Exception:
                print("FAIL", track, unit, errors, flush=True)
                with suppress(Exception):
                    print(page.locator("#workshop-dialog").inner_text(timeout=2000)[-1500:], flush=True)
                    if screenshots:
                        page.screenshot(path=screenshots / f"{track}-{unit}-failure.png", timeout=3000)
                raise
            finally:
                page.close()
                server.shutdown()
                thread.join(5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browsers", default="chromium")
    parser.add_argument("--tracks", default="junior,adult")
    parser.add_argument("--units", default="", help="Идентификаторы через запятую. По умолчанию все опыты курса.")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    os.environ.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy")
    expect.set_options(timeout=15_000)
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
                    _session(browser, track, args.units.split(",") if args.units else [], screenshots)
            finally:
                browser.close()


if __name__ == "__main__":
    main()
