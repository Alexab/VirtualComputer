"""Исполнимые примеры и ответы после перестановки вариантов самопроверки."""

import re

import pytest

from vcomputer.learning import teaching
from vcomputer.learning.catalog import _catalog, _course_resource, _quizzes
from vcomputer.lesson_markup import render_lesson_html

ANSWERS = {
    "lab_01_line": ("(1, 1)", "Только x", "(3, 2)"),
    "lab_02_ring_buffer": (
        "В ячейку 1",
        "5, 6",
        "Забрать значение в ячейке 2, сдвинуть голову на 0 и уменьшить размер",
    ),
    "lab_03_rle": ("[0, 0, 4]", "10 байтов", "3 и 1"),
    "lab_04_time_step": ("35 пикселей", "1 шаг, 25 мс", "Три шага"),
    "lab_05_pcm": ("10 мс", "[0, 0, 0, 0]", "128"),
    "lab_06_vm": ("3", "pc = 0, halted = False", "9"),
}


@pytest.mark.parametrize("uid", ANSWERS)
def test_quiz_feedback_matches_the_chosen_value(uid):
    questions = _quizzes()[uid]
    assert len(questions) == 3
    for question, answer in zip(questions, ANSWERS[uid], strict=True):
        assert question["options"][question["correct"]] == answer
        assert len(set(question["explanations"])) == 4
        for variant, feedback in zip(question["options"], question["explanations"], strict=True):
            assert feedback.startswith("Верно. " if variant == answer else "Неверно. ")


@pytest.mark.parametrize("uid", ANSWERS)
def test_three_steps_and_an_independent_task_for_both_routes(uid):
    unit = _catalog()[1][uid]
    source = _course_resource(unit["source"])
    duration = re.findall(r"Шаг [123] · (\d+) минут", source)
    assert len(duration) == 3 and sum(map(int, duration)) == unit["duration_minutes"]
    assert unit["prerequisites"]
    transfer = teaching.current_assignment(source, unit["transfer_prompt"])
    for track in ("junior", "adult"):
        for new_task in (False, True):
            page = render_lesson_html(transfer if new_task else source, track=track)
            assert ("Новая задача</h2>" if new_task else "Задание</h2>") in page
            assert "Перед запуском" in page and "$" not in page
            guide = teaching.presentation(unit, track, new_task)
            assert "main.py" in guide["first_step"] and guide["why_question"].endswith("?")
            assert len(guide["hints"]) == 3


def test_examples_demonstrate_practice_without_supplying_the_transfer_code():
    for uid, missing in (
        ("lab_01_line", "clipped_line"),
        ("lab_02_ring_buffer", "ring_state"),
        ("lab_03_rle", "encode_limited"),
        ("lab_04_time_step", "accumulate_steps"),
        ("lab_05_pcm", "mix_waves"),
        ("lab_06_vm", "SUB"),
    ):
        source = _course_resource(_catalog()[1][uid]["source"])
        scripts = re.findall(r"^```python\n(.*?)^```$", source, re.MULTILINE | re.DOTALL)
        assert scripts and all(missing not in code for code in scripts)
        scope = {}
        for code in scripts:
            exec(code, scope)  # noqa: S102 — только примеры из пакета
        if uid == "lab_01_line":
            assert scope["bresenham_line"](0, 0, 2, 1)[1] == [1, 1]
            assert scope["bresenham_line"](2, 1, 0, 0)[1] == [1, 0]
        elif uid == "lab_02_ring_buffer":
            queue = scope["RingBuffer"](2)
            assert queue.push(7) and queue.push(8) and queue.pop() == 7
            assert queue.push(11) and queue.items == [11, 8]
            assert (queue.pop(), queue.pop()) == (8, 11)
        elif uid == "lab_03_rle":
            assert scope["decode_runs"]([2, 0, 1, 4]) == [0, 0, 4]
        elif uid == "lab_04_time_step":
            assert scope["distance_after_frames"](70, 18, 36) == 35
            assert scope["simulate_steps"](10, 0.1, 0.06)[0] == 0
        elif uid == "lab_05_pcm":
            assert scope["make_samples"](0, 8, 4) == [0, 0, 0, 0]
        else:
            assert scope["run"]([["LOAD", 0], ["ADD", 1], ["HALT"]], [255, 1])["acc"] == 256
            assert scope["run"]([["JMP", 0]], [])["halted"] is False
