"""Доказываемые наблюдения уроков 5–17 в обоих маршрутах."""

import re
import runpy
import struct

import pytest

from vcomputer import advanced_experiments
from vcomputer.device_experiments import _observe_pixels
from vcomputer.experiment_tasks import spec
from vcomputer.learning.catalog import _catalog, _course_resource, _quizzes
from vcomputer.learning.teaching import current_assignment
from vcomputer.lesson_markup import render_lesson_html
from vcomputer.memmap import SND_CH, VIDEO0

_, _UNITS = _catalog()
_LESSONS = tuple(k for k in _UNITS if k.startswith("lesson_") and 5 <= int(k[7:9]) <= 17)
_QUIZZES = _quizzes()


def _examples(ident):
    source = _course_resource(_UNITS[ident]["source"])
    return re.findall(r"^```python\n(.*?)^```$", source, re.MULTILINE | re.DOTALL)


def _run_example(tmp_path, code):
    script = tmp_path / "main.py"
    script.write_text(code, encoding="utf-8")
    return runpy.run_path(str(script), run_name="__main__")


@pytest.mark.parametrize("ident", _LESSONS)
def test_prediction_before_explanation_and_one_current_assignment(ident):
    unit = _UNITS[ident]
    source = _course_resource(unit["source"])
    views = []
    for track in ("junior", "adult"):
        page = render_lesson_html(source, track)
        views.append(page)
        assert page.index("Прогноз перед запуском") < page.index("Пока не знаю") < page.index("<h2>")
        assert page.count("<h2>Задание</h2>") == 1
        assert all(raw not in page for raw in (":::junior", ":::adult", ":::deep", "$2^", r"\approx"))
        if unit.get("transfer_task"):
            transfer = current_assignment(source, unit["transfer_prompt"])
            assert transfer.count("## Новая задача") == 1
            assert "## Задание" not in transfer
    assert views[0] != views[1]


@pytest.mark.parametrize("ident", _LESSONS)
def test_each_choice_has_its_own_explanation(ident):
    assert len(_LESSONS) == 13
    assert len(_QUIZZES[ident]) == 3
    for q in _QUIZZES[ident]:
        replies = q["explanations"]
        assert len(set(q["options"])) == len(set(replies)) == len(replies) == 4
        assert [i for i, reply in enumerate(replies) if reply.startswith("Верно.")] == [q["correct"]]
        assert all(len(reply.split()) > 3 for reply in replies)


def test_palette_table_matches_both_displays(vc, monkeypatch, tmp_path):
    states = []

    def observe(frames):
        indexes = [vc.gfx.get_pixel(x, 10) for x in (10, 11, 12)]
        states.append([(index, tuple(vc.get_color(index))) for index in indexes])

    monkeypatch.setattr(vc, "vsync", observe)
    ident = "lesson_05_palette"
    _run_example(tmp_path, _examples(ident)[0])
    assert len(states) == 2
    source = _course_resource(_UNITS[ident]["source"])
    for x, ((i, before), (j, after)) in enumerate(zip(*states), 10):
        assert f"| ({x}, 10) | № {i}, RGB {before} | № {j}, RGB {after} |" in source
    assert states[0][1] == states[1][1]
    assert states[0][0] != states[1][0]
    case = spec(ident, "junior", "practice")["cases"][0]
    assert all(row["before"].startswith("По условию") for row in _observe_pixels(case, vc.mem)[:3])


def test_boundary_function_left_for_independent_work():
    assert all("def in_bounds(" not in block for block in _examples("lesson_06_functions"))


@pytest.mark.parametrize("use_starter", [True, False])
def test_sprite_reveals_white_star_and_dark_background(vc, monkeypatch, tmp_path, use_starter):
    states = []

    def observe(frames):
        states.append([vc.gfx.get_pixel(x, 22) for x in range(19, 24)])

    monkeypatch.setattr(vc, "vsync", observe)
    ident = "lesson_08_sprites"
    code = _course_resource(_UNITS[ident]["starter"]) if use_starter else _examples(ident)[0]
    _run_example(tmp_path, code)
    white, dark = vc.WHITE, vc.DARK_BLUE
    support = dark if use_starter else vc.GREEN
    assert states == [[white, dark, white, dark, white], [white, support, white, support, white]]
    assert vc.gfx.get_pixel(20, 20) == vc.gfx.get_pixel(22, 20) == dark


@pytest.mark.parametrize(("x", "y", "expected"), [(12, 8, 1), (13, 9, 7)])
def test_sprite_workshop_pinpoints_a_painted_opening(x, y, expected):
    case = spec("lesson_08_sprites", "adult", "practice")["cases"][0]
    pixels = bytearray([case["bg"]]) * (160 * 120)
    for px, py, color in case["points"]:
        pixels[py * 160 + px] = color
    pixels[y * 160 + x] = 0
    row, = advanced_experiments._picture(case, pixels, VIDEO0)
    assert not row["ok"] and f"({x}, {y})" in row["before"]
    assert f"индекс {expected}, получен 0" in row["note"]


@pytest.mark.parametrize(("offset", "value", "message"), [
    (2, 0, "громкости"), (3, 0, "форму волны"), (5, 0, "номер"), (6, 150, "200 мс"),
])
def test_tone_workshop_explains_the_actual_difference(offset, value, message):
    case = {"tones": {1: (660, 200)}}
    memory = bytearray(SND_CH + 64)
    base = SND_CH + 16
    struct.pack_into("<HBBBBH", memory, base, 660, 64, 3, 0, 1, 200)
    assert all(row["ok"] for row in advanced_experiments._sound_rows(case, memory))
    memory[base + offset] = value
    row = advanced_experiments._sound_rows(case, memory)[1]
    assert not row["ok"] and message in row["note"]


def test_game_extension_retains_tail_and_moves_food_when_growing(vc, tmp_path):
    scene, move = _examples("lesson_14_game")
    scope = _run_example(tmp_path, f"{scene}\nfood = (21, 20)\n{move}")
    assert scope["score"] == 1 and scope["snake"] == [(21, 20), (20, 20), (19, 20), (18, 20)]
    assert vc.gfx.get_pixel(21, 20) == vc.gfx.get_pixel(18, 20) == vc.GREEN
    assert vc.gfx.get_pixel(24, 22) == vc.RED


def test_record_workshop_shows_text_and_bytes_separately():
    cases = spec("lesson_16_files", "adult", "practice")["cases"]
    for case in cases:
        report = {"disk_bytes": case["want_disk"], "stdout": case["expected_output"] + "\n"}
        output, file = advanced_experiments._file_rows(case, report)
        assert output["ok"] and file["ok"]
        assert repr(bytes(case["want_disk"]).decode()) in file["after"]
        assert str(case["want_disk"]) in file["after"]
    extra = {"disk_bytes": [55, 10], "stdout": "0 7\n"}
    _, file = advanced_experiments._file_rows(cases[0], extra)
    assert not file["ok"] and r"7\n" in file["after"] and "[55, 10]" in file["after"]
