"""Контроль комплектности дополнительных учебных программ без запуска pygame."""

import ast
from types import SimpleNamespace

from tools.course_audit import PROJECT_ID, PROJECT_SOLUTION, audit
from tools.course_solutions import PRACTICE_SOLUTIONS, TRANSFER_SOLUTIONS
from tools.course_variants import variants


def test_variants_cover_every_assignment_with_distinct_programs():
    practice = {**PRACTICE_SOLUTIONS, PROJECT_ID: PROJECT_SOLUTION}
    for transfer, programs in ((False, practice), (True, TRANSFER_SOLUTIONS)):
        for ident, reference in programs.items():
            cases = variants(ident, transfer)
            assert [v.passed for v in cases] == [True, False, False], ident
            assert len({v.name for v in cases}) == 3, ident
            trees = {ast.dump(ast.parse(code)) for code in [reference, *(v.code for v in cases)]}
            assert len(trees) == 4, ident


def test_audit_reports_missing_required_blocks_even_if_checks_are_also_missing(monkeypatch):
    monkeypatch.setattr("tools.course_audit._check_catalog", lambda: {})
    _, issues = audit(SimpleNamespace(units={}, _quizzes={}, list_units=lambda track: []))
    assert any("lesson_01_memory" in issue for issue in issues)
    assert any(PROJECT_ID in issue for issue in issues)


def test_reference_programs_for_empty_queue_and_fractional_time():
    ring, timer = {}, {}
    exec(PRACTICE_SOLUTIONS["lab_02_ring_buffer"], ring)
    exec(TRANSFER_SOLUTIONS["lab_04_time_step"], timer)
    assert ring["ring_trace"]([], 2) == [[], [], True]
    assert ring["ring_trace"]([1, 2, 3], 1) == [[True, False, True, False, True], [1, 2, 3], True]
    assert timer["accumulate_steps"]([60, 60, 80], 100) == [[0, 60], [1, 20], [2, 0]]
