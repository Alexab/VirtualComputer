"""Регрессионные тесты для критических исправлений этапа 0."""

import json
from pathlib import Path

from vcomputer import cli
from vcomputer.checking import check_task
from vcomputer.learning import LearningWorkspace


def test_python_03_accepts_requested_third_branch_and_rejects_starter(tmp_path):
    ws = LearningWorkspace(tmp_path / "learn")
    folder, _ = ws.create_project("python_03_conditions", "adult")
    script = folder / "main.py"
    # Неизменённый стартер («может быть» совпадает с else) должен отклоняться.
    rejected = check_task("python_03_branch", script, folder, timeout=10)
    assert not rejected["passed"], rejected
    # Вариант ветвления может отличаться. Реплики названы в задании.
    script.write_text(
        'answer = input("?")\n'
        'if answer == "да":\n    print("Продолжаем")\n'
        'elif answer == "может быть":\n    print("Подумаем ещё немного")\n'
        'else:\n    print("Попробуйте ещё раз")\n',
        encoding="utf-8",
    )
    accepted = check_task("python_03_branch", script, folder, timeout=10)
    assert accepted["passed"], accepted


def test_cli_check_saves_progress_for_new_attempt_folder(tmp_path, monkeypatch, capsys):
    ws = LearningWorkspace(tmp_path / "learn")
    first, _ = ws.create_project("python_01_start", "adult")
    attempt, _ = ws.create_project("python_01_start", "adult", fresh=True)
    assert attempt != first and "-" in attempt.name
    (attempt / "main.py").write_text('print("Привет, Виртуальный компьютер!")\n', encoding="utf-8")
    monkeypatch.chdir(attempt)
    code = cli.main(["check", "python_01_greeting", "--json"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["passed"] is True
    assert payload["progress_saved"] is True
    assert "python_01_start" in ws.load_progress()["completed"]


def test_checking_respects_active_video_page_and_16px_font_height(tmp_path):
    pc = tmp_path / "pc"
    assert cli.main(["init", str(pc)]) == 0
    script = pc / "main.py"
    # Графический режим с переключением на страницу 1 (VID_SHOW == 1).
    script.write_text(
        "import vcomputer as vc\n"
        "vc.set_mode(vc.MODE_GFX)\n"
        "vc.flip()\n"
        "vc.gfx.pixel(10, 12, vc.GREEN)\n"
        "vc.gfx.pixel(160, 120, vc.RED)\n"
        "vc.gfx.hline(0, 100, 320, vc.YELLOW)\n"
        "vc.flip()\n",
        encoding="utf-8",
    )
    res_gfx = check_task("lesson_04_pixel", script, pc, timeout=10)
    assert res_gfx["passed"], res_gfx

    # Текстовый режим 640x480 использует шрифт 8x16 (30 строк, 80 столбцов).
    script.write_text(
        "import vcomputer as vc\n"
        "vc.set_mode(vc.MODE_TEXT, 640, 480)\n"
        "vc.put_char(0, 0, 'Ж', vc.GREEN)\n",
        encoding="utf-8",
    )
    res_txt = check_task("lesson_01_symbol", script, pc, timeout=10)
    assert res_txt["passed"], res_txt


def test_lesson_11_keyboard_awards_input_handler(tmp_path):
    ws = LearningWorkspace(tmp_path / "learn")
    ws.record_check("lesson_11_keyboard", {"passed": True, "task_id": "lesson_11_space"}, "junior")
    assert "input_handler" in ws.load_progress()["achievements"]


def test_lesson_01_to_04_assignment_prompt_is_extracted(tmp_path):
    ws = LearningWorkspace(tmp_path / "learn")
    for uid in ("lesson_01_memory", "lesson_02_symbols", "lesson_03_console", "lesson_04_pixel"):
        view = ws.unit_view(uid, "adult")
        assert view["category"] == "hardware"
        assert len(view["first_step"]) > 40, uid


def test_third_party_notices_present_and_documented():
    root = Path(__file__).resolve().parents[1]
    notices = (root / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    assert "pygame-ce" in notices and "LGPL-2.1" in notices
    assert "PSF-2.0" in notices and "BSD-3-Clause" in notices
    assert (root / ".gitattributes").is_file()
