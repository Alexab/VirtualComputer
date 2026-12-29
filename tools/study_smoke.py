"""Браузерная проверка контекста этапа, помощи, попыток и заметок из установленного пакета."""

import argparse
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

if __package__:
    from .course_solutions import PRACTICE_SOLUTIONS, TRANSFER_SOLUTIONS
    from .startup_smoke import _session, vcomputer
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from course_solutions import PRACTICE_SOLUTIONS, TRANSFER_SOLUTIONS
    from startup_smoke import _session, vcomputer


def exercise(browser, track):
    ident = "python_03_conditions"
    with _session(browser, track) as (page, server, ws, events):
        page.goto(server.origin + "/#/unit/" + ident)
        loc = page.locator
        editor = loc("#code-editor")
        label = loc("#check-prompt-label")
        hints = loc("#hint-list .hint")
        expect(editor).to_be_visible()
        expect(editor).to_be_editable()
        expect(label).to_have_text("ПРАКТИКА")
        # Ответ не зависит от места варианта в списке. Перенос имеет собственную самопроверку.
        first_answer = loc("#quiz-list .quiz-option").first
        first_answer.click()
        expect(first_answer).to_have_attribute("aria-pressed", "true")
        page.reload()
        expect(first_answer).to_have_attribute("aria-pressed", "true")
        expect(editor).to_be_editable()
        original = Path(loc("#project-path").text_content())
        assert original.is_relative_to(ws.root)
        for i in range(3):
            loc("#hint-button").click()
            expect(hints).to_have_count(i + 1)
        expect(loc("#hint-button")).to_be_hidden()
        loc("#why-details summary").click()
        answer = "Вторая ветка зависит от ответа."
        loc("#why-text").fill(answer)
        editor.fill(PRACTICE_SOLUTIONS[ident])
        loc("#check").click()
        expect(loc("#next-lesson-banner")).to_contain_text("Практика выполнена", timeout=35000)
        expect(label).to_contain_text("НОВАЯ ЗАДАЧА")
        expect(first_answer).to_have_attribute("aria-pressed", "false")
        expect(hints).to_have_count(0)
        expect(loc("#why-text")).to_have_value("")
        expect(editor).to_have_value(PRACTICE_SOLUTIONS[ident])
        loc("#hint-button").click()
        expect(hints).to_have_count(1)
        loc("#switch-stage").click()
        expect(label).to_have_text("ПРАКТИКА")
        expect(first_answer).to_have_attribute("aria-pressed", "true")
        expect(hints).to_have_count(3)
        expect(loc("#why-text")).to_have_value(answer)
        loc("#switch-stage").click()
        expect(label).to_contain_text("НОВАЯ ЗАДАЧА")
        expect(hints).to_have_count(1)
        expect(editor).to_be_editable()
        editor.fill(TRANSFER_SOLUTIONS[ident])
        loc("#check").click()
        expect(loc("#next-lesson-banner")).to_contain_text("Новая задача решена", timeout=35000)
        expect(loc("#learning-evidence")).to_contain_text("есть своё объяснение")
        loc("#fresh").click()
        expect(label).to_have_text("ПРАКТИКА")
        expect(hints).to_have_count(0)
        expect(loc("#why-text")).to_have_value("")
        expect(loc("#attempt-select")).to_be_enabled()
        loc("#attempt-select").select_option(original.parent.name)
        expect(label).to_contain_text("НОВАЯ ЗАДАЧА")
        expect(editor).to_have_value(TRANSFER_SOLUTIONS[ident])
        expect(loc("#track")).to_be_enabled()
        loc("#track").select_option("adult" if track == "junior" else "junior")
        expect(label).to_have_text("ПРАКТИКА")
        expect(hints).to_have_count(0)
        expect(editor).to_be_editable()
        loc("#resume-work").click()
        expect(label).to_contain_text("НОВАЯ ЗАДАЧА")
        expect(loc("#project-path")).to_have_text(str(original))
        expect(editor).to_be_editable()
        page.reload()
        expect(editor).to_have_value(TRANSFER_SOLUTIONS[ident])
        expect(hints).to_have_count(1)
        assert events.count("POST /api/check") == 2
        assert not any(event.startswith(("HTTP 4", "HTTP 5")) for event in events), events


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browsers", default="chromium,firefox")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Включите проверки assert.")
    print(vcomputer.__version__, vcomputer.__file__, flush=True)
    expect.set_options(timeout=12000)
    with sync_playwright() as pw:
        for name in args.browsers.split(","):
            browser = getattr(pw, name).launch(headless=True)
            try:
                for track in ("junior", "adult"):
                    exercise(browser, track)
                    print(name, track, "practice, transfer, help, explanation, attempts, tracks PASS", flush=True)
            finally:
                browser.close()


if __name__ == "__main__":
    main()
