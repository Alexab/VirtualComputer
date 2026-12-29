"""Сверяем обещанные ученику эффекты с работой опубликованных примеров."""

import re
import runpy

import pytest

from vcomputer.checking import _check_catalog, check_task
from vcomputer.experiment_tasks import spec
from vcomputer.learning import LearningWorkspace
from vcomputer.learning.catalog import _catalog, _course_resource, _quizzes

_, UNITS = _catalog()


def _published(unit):
    source = _course_resource(UNITS[unit]["source"])
    return re.findall(r"^```python\n(.*?)^```$", source, re.MULTILINE | re.DOTALL)[0]


def _run_example(tmp_path, code):
    script = tmp_path / "main.py"
    script.write_text(code, encoding="utf-8")
    return runpy.run_path(str(script), run_name="__main__")


def test_offscreen_addresses_and_safe_pixel(vc, tmp_path):
    unit = "lesson_06_functions"
    scope = _run_example(tmp_path, _published(unit))
    address = vc.VIDEO0 - vc.width()
    assert vc.USER_RAM <= address < vc.VIDEO0
    assert f"0x{address:06X}" in _course_resource(UNITS[unit]["source"])
    for x, y in ((0, -1), (vc.width(), 0)):
        addr = vc.VIDEO0 + y * vc.width() + x
        vc.poke(addr, vc.GREEN)
        scope["safe_pixel"](x, y, vc.RED)
        assert vc.peek(addr) == vc.GREEN


def test_builtin_sprite_transparency_and_unknown_symbols(vc, tmp_path):
    source = _course_resource(UNITS["lesson_08_sprites"]["source"])
    blocks = re.findall(r"^```python\n(.*?)^```$", source, re.MULTILINE | re.DOTALL)
    scope = _run_example(tmp_path, "\n".join(blocks))
    vc.gfx.clear(vc.BLUE)
    colors = {".": vc.BLACK}
    vc.gfx.sprite(2, 1, ["."], colors)
    assert vc.gfx.get_pixel(2, 1) == vc.BLUE
    scope["draw_sprite"](2, 1, ["."], colors)
    assert vc.gfx.get_pixel(2, 1) == vc.BLACK
    with pytest.raises(KeyError):
        vc.gfx.sprite(2, 1, ["#"], colors)
    vc.gfx.sprite(2, 1, [" "], colors, transparent=" ")
    assert vc.gfx.get_pixel(2, 1) == vc.BLACK


@pytest.mark.parametrize(("speed", "color", "task"), [
    (1, "YELLOW", "task"), (2, "GREEN", "transfer_task"),
])
def test_animation_loop_index_and_check_frames(vc, monkeypatch, tmp_path, speed, color, task):
    unit = "lesson_09_animation"
    code = _published(unit)
    if speed == 2:
        code = code.replace("x = 10 + frame", "x = 10 + 2 * frame").replace("vc.YELLOW", "vc.GREEN")
    wait = vc.vsync
    observed = {}

    def observe():
        wait()
        start = vc.VIDEO0 + 20 * vc.width()
        row = vc.mem[start:start + vc.width()]
        assert row.count(getattr(vc, color)) == 1
        observed[vc.frames()] = row.index(getattr(vc, color))

    monkeypatch.setattr(vc, "vsync", observe)
    _run_example(tmp_path, code)
    assert observed[2] == 10
    for frame in _check_catalog()[UNITS[unit][task]]["frames"]:
        assert observed[frame["frame"]] == frame["x"]
    if speed == 2:
        assert observed[20] == 46
        quiz = _quizzes()[unit][2]
        assert quiz["options"][quiz["correct"]] == f"x = {observed[22]}"


def test_flip_sequence_and_frame_numbers(vc, monkeypatch, tmp_path):
    flip = vc.flip
    states = []

    def record():
        states.append((vc.frames(), vc.peek(vc.VID_SHOW), vc.peek(vc.VID_DRAW)))

    def observe():
        if not states:
            record()
        flip()
        record()

    monkeypatch.setattr(vc, "flip", observe)
    _run_example(tmp_path, _published("lesson_10_pages"))
    vc.flip()
    vc.flip()
    assert states == [(1, 0, 0), (2, 0, 1), (3, 1, 0), (4, 0, 1), (5, 1, 0)]


def test_release_does_not_replace_press_in_queue(vc):
    from vcomputer import api

    api._machine.keyboard.inject(vc.KEY_SPACE, True)
    api._machine.keyboard.inject(vc.KEY_SPACE, False)
    assert not vc.key_down(vc.KEY_SPACE)
    assert vc.read_key() == (vc.KEY_SPACE, True)
    assert vc.read_key() == (vc.KEY_SPACE, False)
    assert vc.read_key() is None


@pytest.mark.parametrize("track", ["junior", "adult"])
def test_sound_hint_matches_duration_in_practice(track):
    unit = "lesson_13_sound"
    predict = spec(unit, track, "predict")
    practice = spec(unit, track, "practice")
    assert "150 мс" in predict["explanation"]
    assert "200 мс" in practice["hints"][2]
    assert "150 мс" not in practice["hints"][2]


@pytest.mark.parametrize(("use_starter", "mask"), [(True, 0x81), (False, 0x7C)])
def test_shared_font_updates_both_as_in_one_run(vc, monkeypatch, tmp_path, use_starter, mask):
    from vcomputer import api

    unit = "lesson_15_font"
    code = _course_resource(UNITS[unit]["starter"]) if use_starter else _published(unit)
    wait = vc.vsync
    views = []

    def observe(frames):
        wait(1)
        surface = api._machine.video.render()
        views.append([
            tuple(tuple(surface.get_at((8 * cell + x, 0))[:3]) for x in range(8))
            for cell in range(3)
        ])

    monkeypatch.setattr(vc, "vsync", observe)
    _run_example(tmp_path, code)
    assert vc.to_code("Ж") == 134
    assert vc.peek(vc.TXT_FONT_H) == 8
    before, after = views
    assert before[0] == before[1] != after[0]
    assert after[0] == after[1] == tuple(
        vc.get_color(vc.WHITE if mask & (0x80 >> x) else vc.BLACK) for x in range(8)
    )
    assert before[2] == after[2]


@pytest.mark.parametrize(("rows", "background", "star", "expected"), [
    ([".#.", "###"], "BLACK", True, 1),
    ([".#.", "###"], "DARK_BLUE", True, 1),
    ([".#.", "###", "#.#"], "DARK_BLUE", False, 1),
    ([".#.", "###", "#.#"], "DARK_BLUE", True, 0),
])
def test_sprite_complete_and_preserves_background(tmp_path, rows, background, star, expected):
    script = tmp_path / "main.py"
    marker = "vc.gfx.pixel(21, 22, vc.WHITE)\n" if star else ""
    script.write_text(
        "import vcomputer as vc\nvc.set_mode(vc.MODE_GFX)\n"
        f"vc.gfx.clear(vc.{background})\n{marker}vc.gfx.sprite(20, 20, {rows!r}, {{'#': vc.GREEN}})\n",
        encoding="utf-8",
    )
    result = check_task(UNITS["lesson_08_sprites"]["task"], script, tmp_path, timeout=45)
    if result["code"] not in (0, 1):
        pytest.fail(str(result))
    assert result["code"] == expected, result
    if not star:
        assert "белая звезда" in result["details"] and "(21, 22)" in result["details"]


def test_static_point_alone_cannot_confirm_project_skills(tmp_path):
    unit = "lesson_17_project"
    workspace = LearningWorkspace(tmp_path)
    folder, _ = workspace.create_project(unit, "junior")
    script = folder / "main.py"
    script.write_text(
        "import vcomputer as vc\nvc.set_mode(vc.MODE_GFX)\nvc.gfx.pixel(10, 10, vc.RED)\n",
        encoding="utf-8",
    )
    (folder / "project.md").write_text(
        "## Как играть\nЗдесь показана точка.\n"
        "## Что происходит в памяти\nЗаписан один пиксель.\n"
        "## Моё изменение\nВыбран другой цвет точки.\n",
        encoding="utf-8",
    )
    result = check_task(UNITS[unit]["task"], script, folder, timeout=45)
    if result["code"] not in (0, 1):
        pytest.fail(str(result))
    workspace.record_check(unit, result, "junior", script)
    mastered = set(workspace.load_progress()["mastered_skills"])
    assert not mastered.intersection({"independent_project", "game_state", "memory_addressing"})
