"""Контракт совместимости курса. Не выводить прежние ID из текущих TOML или эталонов."""

from collections import Counter

# Блок → практика, перенос. У итогового проекта только одна проверка.
RELEASE_012 = {
    "python_01_start": ("python_01_greeting", "python_01_greeting_transfer"),
    "python_02_values": ("python_02_result", "python_02_result_transfer"),
    "python_03_conditions": ("python_03_branch", "python_03_branch_transfer"),
    "python_04_loops": ("python_04_eight_steps", "python_04_eight_steps_transfer"),
    "python_05_functions": ("python_05_double", "python_05_triple_transfer"),
    "python_06_lists": ("python_06_inventory", "python_06_inventory_transfer"),
    "lesson_01_memory": ("lesson_01_symbol", "lesson_01_symbol_transfer"),
    "lesson_02_symbols": ("lesson_02_frame", "lesson_02_frame_transfer"),
    "lesson_03_console": ("lesson_03_guess", "lesson_03_guess_transfer"),
    "lesson_04_pixel": ("lesson_04_pixel", "lesson_04_pixel_transfer"),
    "lesson_05_palette": ("lesson_05_palette", "lesson_05_palette_transfer"),
    "lesson_06_functions": ("lesson_06_pixel_address", "lesson_06_bounds_transfer"),
    "lesson_07_shapes": ("lesson_07_diagonal", "lesson_07_diagonal_transfer"),
    "lesson_08_sprites": ("lesson_08_sprite", "lesson_08_sprite_transfer"),
    "lesson_09_animation": ("lesson_09_motion", "lesson_09_motion_transfer"),
    "lesson_10_pages": ("lesson_10_page_flip", "lesson_10_page_flip_transfer"),
    "lesson_11_keyboard": ("lesson_11_space", "lesson_11_space_transfer"),
    "lesson_12_mouse": ("lesson_12_mouse_pixel", "lesson_12_mouse_pixel_transfer"),
    "lesson_13_sound": ("lesson_13_sine", "lesson_13_sine_transfer"),
    "lesson_14_game": ("lesson_14_game_state", "lesson_14_game_state_transfer"),
    "lesson_15_font": ("lesson_15_glyph", "lesson_15_glyph_transfer"),
    "lesson_16_files": ("lesson_16_record", "lesson_16_record_transfer"),
    "lesson_17_project": ("lesson_17_project", None),
    "lab_01_line": ("lab_01_line", "lab_01_line_transfer"),
    "lab_02_ring_buffer": ("lab_02_ring_buffer", "lab_02_ring_buffer_transfer"),
    "lab_03_rle": ("lab_03_rle", "lab_03_rle_transfer"),
    "lab_04_time_step": ("lab_04_time_step", "lab_04_time_step_transfer"),
    "lab_05_pcm": ("lab_05_pcm", "lab_05_pcm_transfer"),
    "lab_06_vm": ("lab_06_vm", "lab_06_vm_transfer"),
}
REQUIRED_UNIT_IDS = frozenset(RELEASE_012)
TRACKS = ("junior", "adult")


def catalog_errors(units):
    """Допустимы новые блоки. Каждый блок доступен ровно один раз в обоих маршрутах."""
    counts = Counter(unit["id"] for unit in units)
    errors = [f"{key} · обязательный блок отсутствует" for key in sorted(REQUIRED_UNIT_IDS - counts.keys())]
    for key, count in counts.items():
        if count > 1:
            errors.append(f"{key} · блок · повтор идентификатора")
    for unit in units:
        if unit.get("tracks") != list(TRACKS):
            errors.append(f"{unit['id']} · обязательны маршруты junior и adult")
    return errors


def release_012_errors(units, checks, quizzes):
    """Точный состав только для выпуска 0.1.2, независимо от порядка записей."""
    errors = []
    actual = Counter((unit["id"], (unit.get("task"), unit.get("transfer_task"))) for unit in units)
    expected = Counter(RELEASE_012.items())
    if actual != expected:
        changed = sorted({key for key, _ in (expected - actual) + (actual - expected)})
        errors.append(f"0.1.2 · отличаются блоки или их задания: {changed}")
    expected_checks = Counter(task for pair in RELEASE_012.values() for task in pair if task)
    if Counter(checks) != expected_checks:
        errors.append("0.1.2 · состав проверок отличается от выпуска")
    if Counter(quizzes) != Counter((key, 3) for key in RELEASE_012):
        errors.append("0.1.2 · нужен один квиз из трёх вопросов на каждый блок выпуска")
    return errors
