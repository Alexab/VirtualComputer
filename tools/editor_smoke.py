"""Проверка сохранения main.py в браузере во время переключения и конфликта.

python -I tools/editor_smoke.py  # установленный пакет
python tools/editor_smoke.py     # рабочая копия
"""

import argparse
import sys
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

if __package__:
    from .startup_smoke import ROUTE, _ready, _session, vcomputer
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from startup_smoke import ROUTE, _ready, _session, vcomputer


def _hold_next(page, url, action):
    pending = []
    page.route(url, lambda route: pending.append(route), times=1)
    action()
    deadline = time.monotonic() + 10
    while not pending and time.monotonic() < deadline:
        page.wait_for_timeout(20)
    assert pending, f"Не получен запрос {url}"
    return pending[0]


def _exercise(browser, track):
    with _session(browser, track) as (page, server, ws, events):
        url = server.origin + "/" + ROUTE
        page.goto(url)
        _ready(page, ws, url, track)
        loc = page.locator
        editor = loc("#code-editor")
        original = Path(loc("#project-path").text_content())
        assert original.is_relative_to(ws.root)
        first = 'print("Я пишу")'
        second = 'print("Я пишу дальше")'
        editor.fill(first)
        held = _hold_next(page, server.origin + "/api/code/save", lambda: editor.press("Control+s"))
        editor.fill(second)
        editor.press("Control+s")
        held.continue_()
        expect(loc("#save-state")).to_contain_text("Сохраните новые изменения")
        expect(editor).to_have_value(second)
        expect(loc("#save-code")).to_be_enabled()
        assert original.read_text(encoding="utf-8") == first
        assert events.count("POST /api/code/save") == 1
        loc("#save-code").click()
        expect(loc("#save-state")).to_have_text("Сохранено")
        assert original.read_text(encoding="utf-8") == second

        # A file saved outside the browser remains untouched, even when choosing
        # another lesson triggers the conflicting save.
        original.write_text('print("Из другого редактора")', encoding="utf-8")
        outside = original.read_bytes()
        draft = 'print("Моя версия")'
        editor.fill(draft)
        loc("#units button").first.click()
        expect(loc("#conflict-panel")).to_be_visible()
        expect(editor).to_have_value(draft)
        expect(page).to_have_url(url)
        loc("#save-as-attempt").click()
        expect(loc("#feedback")).to_contain_text("Текст сохранён в новой попытке")
        expect(editor).to_be_editable()
        current = Path(loc("#project-path").text_content())
        assert current.is_relative_to(ws.root) and current != original
        assert current.read_text(encoding="utf-8") == draft
        assert original.read_bytes() == outside

        loc("#attempt-select").select_option(original.parent.name)
        expect(loc("#project-path")).to_have_text(str(original))
        expect(editor).to_have_value(outside.decode("utf-8"))
        expect(editor).to_be_editable()
        loc("#attempt-select").select_option(current.parent.name)
        expect(editor).to_have_value(draft)
        expect(editor).to_be_editable()
        final = 'print("Передаю работу")'
        editor.fill(final)
        loc("#portfolio-add").click()
        expect(loc("#feedback")).to_contain_text("добавлен в портфолио")
        assert current.read_text(encoding="utf-8") == final
        assert original.read_bytes() == outside
        page.reload()
        _ready(page, ws, url, track)
        expect(editor).to_have_value(final)
        assert not any(event in ("POST /api/run", "POST /api/check") for event in events)


def _project_review(browser, track):
    with _session(browser, track) as (page, server, ws, events):
        page.goto(server.origin + "/#/unit/lesson_17_project")
        loc = page.locator
        fields = loc("#review-fields textarea")
        expect(fields).to_have_count(3)
        expect(loc("#check")).to_have_text("Проверить запуск и записку")
        expect(loc("#fresh")).to_be_enabled()
        script = Path(loc("#project-path").text_content())
        assert script.is_relative_to(ws.root)
        notes = script.with_name("project.md")
        loc("#code-editor").fill(
            "import vcomputer as vc\nvc.set_mode(vc.MODE_GFX)\n"
            "vc.gfx.pixel(10, 10, vc.RED)\n"
        )
        values = ["Сравните цвет точки.", "Байт задаёт красный цвет.", "Выбран другой цвет."]
        for i, value in enumerate(values):
            fields.nth(i).fill(value)
        loc("#check").click()
        expect(loc("#review-rubric")).to_be_visible(timeout=30000)
        assert events.count("POST /api/project-review") == 1
        assert not ws.load_progress()["mastered_skills"]
        expect(loc("#next-lesson-banner")).to_contain_text("Запуск и записка проверены")
        # Submit the self-report via the UI. It can never create an automatic pass.
        for box in loc("#review-criteria input").all():
            box.check()
        loc("#review-assess").click()
        expect(loc("#review-assess")).to_be_disabled()
        expect(loc("#project-status")).to_contain_text("Демонстрация отмечена учеником")
        assert not ws.load_progress()["mastered_skills"]
        loc("#portfolio-add").click()
        expect(loc("#feedback")).to_contain_text("добавлен в портфолио")
        page.reload()
        expect(fields.nth(1)).to_have_value(values[1])
        expect(loc("#review-rubric")).to_be_visible()
        expect(loc("#review-assess")).to_be_disabled()
        # A concurrent edit must not be overwritten on navigation.
        original = notes.read_bytes()
        notes.write_bytes(original + b"\n## Extra\nNotes")
        fields.first.fill("Мои новые правила.")
        loc("#fresh").click()
        expect(loc("#review-reload")).to_be_visible()
        expect(fields.first).to_have_value("Мои новые правила.")
        assert notes.read_bytes().endswith(b"Notes")
        page.once("dialog", lambda dialog: dialog.accept())
        loc("#review-reload").click()
        expect(fields.first).to_have_value(values[0])
        loc("#fresh").click()
        expect(fields.first).to_have_value("")
        assert notes.read_bytes() == original + b"\n## Extra\nNotes"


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
            engine = pw.chromium if name in ("chrome", "msedge") else getattr(pw, name)
            browser = engine.launch(headless=True, channel=name if name in ("chrome", "msedge") else None)
            try:
                for track in ("junior", "adult"):
                    _exercise(browser, track)
                    _project_review(browser, track)
                    print(name, track, "delayed save, conflict, attempts, project notes, portfolio, reload PASS", flush=True)
            finally:
                browser.close()


if __name__ == "__main__":
    main()
