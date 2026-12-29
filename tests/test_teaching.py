"""Первые шаги, рекомендуемые знания и помощь для обоих маршрутов."""

import pytest

from vcomputer.learning import LearningError, LearningWorkspace
from vcomputer.learning.catalog import _catalog, _steps
from vcomputer.learning.teaching import presentation

_, UNITS = _catalog()


def test_steps_match_catalog_and_have_only_earlier_recommendations():
    assert set(_steps()) == UNITS.keys()
    earlier = set()
    for ident, unit in UNITS.items():
        before = unit["prerequisites"]
        assert bool(before) == bool(earlier)
        assert set(before) <= earlier and len(before) == len(set(before))
        assert ("transfer" in _steps()[ident]) == bool(unit.get("transfer_task"))
        earlier.add(ident)


def test_transfer_replaces_assignment_in_every_presented_lesson():
    from vcomputer.learning.catalog import _course_resource, _split_hints
    from vcomputer.learning.teaching import current_assignment

    for ident, unit in UNITS.items():
        if not unit.get("transfer_task"):
            continue
        text, _ = _split_hints(_course_resource(unit["source"]))
        updated = current_assignment(text, unit["transfer_prompt"])
        assert "## Новая задача" in updated and "## Задание" not in updated, ident


@pytest.mark.parametrize("ident", UNITS)
def test_stage_and_route_have_specific_actions_and_help(ident):
    unit = UNITS[ident]
    fields = ("first_step", "why_question", "hints")
    for transfer in (False, True):
        junior, adult = [presentation(unit, t, transfer) for t in unit["tracks"]]
        for field in fields:
            assert junior[field] != adult[field]
        for track, data in zip(unit["tracks"], (junior, adult)):
            first = data["first_step"]
            assert "main.py" in first and len(first) <= 200
            assert first.endswith((".", "!", "?", "»")) and "\n" not in first
            assert all(mark not in first for mark in ("**", chr(96), "Перенос навыка", "Дополнительные опыты"))
            assert data["why_question"].endswith("?")
            assert data["experiment_prompt"] and data["result_location"]
            assert data["prerequisites"] == unit["prerequisites"]
            assert len(set(data["hints"])) == len(data["hints"]) == 3
            if unit["category"] == "lab":
                assert "print()" in data["result_location"]
            if transfer:
                practice = presentation(unit, track, False)
                if unit.get("transfer_task"):
                    assert all(practice[key] != data[key] for key in fields)
                    assert not set(practice["hints"]).intersection(data["hints"])
                else:
                    assert ident == "lesson_17_project"
                    assert data == practice and "project.md" in data["result_location"]


@pytest.mark.parametrize("track", ["junior", "adult"])
def test_course_delivers_the_current_step_and_specific_input_source(tmp_path, track):
    ws = LearningWorkspace(tmp_path / "Занятия")
    for ident, unit in ws.units.items():
        view = ws.unit_view(ident, track)
        expected = presentation(unit, track, False)
        assert all(view[name] == value for name, value in expected.items()), ident
    dialog = ws.unit_view("python_03_conditions", track)
    assert "может быть" in dialog["first_step"] and "Ответ программе" in dialog["result_location"]
    assert "Запускаем игру" not in str(dialog["hints"])
    assert "в окне Virtual Computer" in ws.unit_view("lesson_03_console", track)["result_location"]
    letter = ws.unit_view("lesson_01_memory", track)
    assert "Ж" in letter["first_step"] and "(4, 3)" not in letter["first_step"]
    sprite = ws.unit_view("lesson_08_sprites", track)
    assert "звезд" in sprite["result_location"] and "#.#" in sprite["hints"][2]
    assert "vc.width() - 3" not in str(sprite["hints"])
    assert "звезд" in presentation(UNITS["lesson_08_sprites"], track, True)["result_location"]


def test_cached_lists_are_not_shared_with_views():
    unit = UNITS["lesson_08_sprites"]
    data = presentation(unit, "junior", False)
    data["hints"].clear()
    data["prerequisites"].clear()
    assert len(presentation(unit, "junior", False)["hints"]) == 3
    assert presentation(unit, "junior", False)["prerequisites"]
    with pytest.raises(LearningError):
        presentation(unit, "unknown", False)
