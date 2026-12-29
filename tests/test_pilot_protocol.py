"""Искусственные наблюдения существуют только в каталогах pytest."""

import csv

import pytest

from tools.pilot_protocol import FOLLOWUP_HEADER, HEADER, LEGACY_HEADER, main, prepare, read_visits, summarize


@pytest.fixture
def protocol(tmp_path):
    path = tmp_path / "Две встречи.csv"
    prepare(path)
    rows = read_visits(path)
    for (person, visit), row in rows.items():
        number = int(person[1:])
        row.update(vc="0.1.2", os="win11", python="3.13", transfer_hint="0", exposure="new",
                   obstacles="нет", next_step="0", explain="1")
        if visit == "1":
            row.update(edit_seconds="600" if number <= 5 else "601", check_seconds="750", practice="1",
                       transfer="1" if number <= 4 else "0", start_hint="0", practice_hint="0")
        else:
            row.update(days="2" if number % 2 else "7", transfer="1", explain="2" if number <= 4 else "1")
    return path, rows


def save(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, HEADER, delimiter=";")
        writer.writeheader()
        writer.writerows(rows.values())
    return path


def test_prepare_creates_only_empty_visits_and_does_not_overwrite(tmp_path, capsys):
    path = tmp_path / "Пилот.csv"
    assert main(["prepare", str(path)]) == 0
    visits = read_visits(path)
    assert set(visits) == {(f"{prefix}{i:02}", visit)
                           for prefix in ("J", "A") for i in range(1, 7) for visit in ("1", "2")}
    assert all(not row["transfer"] and not row["explain"] for row in visits.values())
    assert visits["J01", "1"]["check_seconds"] == ""
    assert visits["A01", "2"]["check_seconds"] == "-"
    assert main(["summary", str(path)]) == 1
    output = capsys.readouterr().out
    assert output.count("неполные данные") == 8
    assert "цель достигнута" not in output
    path.write_text("сохранить", encoding="utf-8")
    assert main(["prepare", str(path)]) == 2
    assert path.read_text(encoding="utf-8") == "сохранить"


def test_exact_thresholds_and_intervals_are_inclusive(protocol, tmp_path):
    path, rows = protocol
    for group in ("J", "A"):
        for number in ("05", "06"):
            rows[group + number, "2"]["transfer"] = "0"
    report = tmp_path / "Сводка.md"
    args = ["summary", str(save(path, rows)), "--report", str(report)]
    assert main(args) == 0
    text = report.read_text(encoding="utf-8")
    assert text.count("| 5/6 | 5/6 | 0 | цель достигнута") == 2
    assert text.count("| 4/6 | 4/6 | 0 | цель достигнута") == 6
    assert "J01" not in text and "A01" not in text
    assert main(args) == 2
    assert main(["summary", str(path), "--report", str(path)]) == 2
    assert read_visits(path) == rows


def test_criteria_depend_on_the_right_session_and_person_not_the_route(protocol):
    path, rows = protocol
    rows["J01", "1"].update(edit_seconds="нет", check_seconds="нет", transfer_hint="3", track="adult", explain="2")
    rows["J01", "2"].update(explain="1")
    text, ready = summarize(save(path, rows))
    children, adults = text.split("## Взрослые")
    assert not ready
    assert "| 4/6 | 5/6 | 0 | ниже цели" in children
    assert children.count("| 3/6 | 4/6 | 0 | ниже цели") == 2
    assert adults.count("цель достигнута") == 4


@pytest.mark.parametrize("series", ["0.1.2", "0.2"])
@pytest.mark.parametrize("transfer,hint", [("0", "0"), ("1", "1"), ("1", "2"), ("1", "3")])
def test_second_visit_solution_required_even_with_good_explanations(protocol, series, transfer, hint):
    path, rows = protocol
    if series == "0.2":
        for (_, visit), row in rows.items():
            row.update(series=series, vc="0.2.0.dev3", prediction="unknown" if visit == "1" else "-")
    for person in ("J04", "J05"):
        rows[person, "2"]["transfer"] = "0"
    rows["J06", "2"].update(transfer=transfer, transfer_hint=hint)
    text, ready = summarize(save(path, rows))
    children, adults = text.split("## Взрослые")
    assert not ready and "повторений пока нет" in text
    assert "| Самостоятельное решение на второй встрече | 3/6 | 4/6 | 0 | ниже цели" in children
    assert "| Связь кода с экраном на второй встрече | 4/6 | 4/6 | 0 | цель достигнута" in children
    assert "| Самостоятельное решение на второй встрече | 6/6 | 4/6 | 0 | цель достигнута" in adults


def test_joint_result_uses_same_person_without_changing_group_thresholds(protocol):
    path, rows = protocol
    rows["J01", "1"]["transfer_hint"] = "1"  # На первой встрече разрешена неполная помощь.
    rows["J01", "2"]["transfer"] = rows["J02", "2"]["transfer"] = "0"
    text, ready = summarize(save(path, rows))
    children, adults = text.split("## Взрослые")
    assert ready
    assert "одни и те же участники — 2 из 6" in children
    assert "одни и те же участники — 4 из 6" in adults


def test_time_to_first_success_is_informational_and_excludes_unsolved_cases(protocol):
    path, rows = protocol
    for (person, visit), row in rows.items():
        if visit == "1":
            row["check_seconds"] = {"J01": "710", "J02": "811"}.get(person, "нет")
    text, ready = summarize(save(path, rows))
    children, adults = text.split("## Взрослые")
    assert ready
    assert "у 2 из 6" in children and "Медиана времени — 760,5 с" in children
    assert "у 0 из 6" in adults and "Медиана времени — нет данных" in adults
    rows["A01", "1"]["check_seconds"] = ""
    text, ready = summarize(save(path, rows))
    assert not ready and "A01, встреча 1 — заполните check_seconds" in text


@pytest.mark.parametrize("edit, check", [("600", "15"), ("нет", "0")])
def test_success_without_prior_saved_edit_is_not_a_valid_observation(protocol, edit, check, capsys):
    path, rows = protocol
    rows["J01", "1"].update(edit_seconds=edit, check_seconds=check)
    assert main(["summary", str(save(path, rows))]) == 2
    result = capsys.readouterr()
    assert not result.out and "Строка 2" in result.err
    assert "edit_seconds" in result.err and "check_seconds" in result.err


def test_success_can_share_a_second_with_save_and_missing_time_remains_unknown(protocol):
    path, rows = protocol
    rows["A01", "1"].update(edit_seconds="600", check_seconds="600")
    rows["A06", "1"].update(edit_seconds="нет", check_seconds="нет")
    assert summarize(save(path, rows))[1]
    rows["A01", "1"]["edit_seconds"] = ""
    text, ready = summarize(save(path, rows))
    assert not ready and "A01, встреча 1 — заполните edit_seconds" in text


@pytest.mark.parametrize("days", ["0", "1", "8"])
def test_partial_missing_and_out_of_window_visits_are_visible(protocol, days):
    path, rows = protocol
    del rows["J06", "1"]
    rows["A06", "1"].update(edit_seconds="", transfer_hint="")
    rows["A05", "2"]["days"] = days
    text, ready = summarize(save(path, rows))
    assert not ready
    assert "J06, встреча 1 — нет строки" in text
    assert "A06, встреча 1 — заполните edit_seconds, transfer_hint" in text
    assert "A05, встреча 2 — интервал вне 2–7 дней" in text
    assert text.count("| 1 | неполные данные") == 6
    assert text.count("цель достигнута") == 2


def test_repeated_difficulties_require_distinct_people_even_across_groups(protocol):
    path, rows = protocol
    rows["J01", "1"].update(obstacles="address inspector", transfer_hint="1")
    rows["J01", "2"].update(obstacles="address", transfer_hint="1")
    text, ready = summarize(save(path, rows))
    assert ready and "повторений пока нет" in text
    rows["A04", "1"].update(obstacles="address", transfer_hint="1")
    text, ready = summarize(save(path, rows))
    assert not ready
    assert "lesson_01_memory — address. Участников 2, детей 1, взрослых 1" in text
    assert "перенос — подсказка уровня 1. Участников 2" in text
    assert "inspector" not in text


@pytest.mark.parametrize(("field", "value"), [
    ("id", "J07"), ("visit", "3"), ("track", "other"), ("edit_seconds", "-1"), ("check_seconds", "-1"),
    ("transfer_hint", "4"), ("obstacles", "unknown"), ("transfer", "2"),
    ("explain", "3"), ("days", "4"), ("vc", "личные данные"),
])
def test_bad_input_does_not_echo_observations(protocol, field, value, capsys):
    path, rows = protocol
    rows["A02", "1"][field] = value
    assert main(["summary", str(save(path, rows))]) == 2
    captured = capsys.readouterr()
    assert not captured.out and "Строка " in captured.err
    assert "личные данные" not in captured.err


def test_duplicate_visits_and_extra_fields_are_rejected(protocol):
    path, rows = protocol
    rows["J02", "1"] = rows["A01", "2"]
    with pytest.raises(ValueError, match="уже записана"):
        summarize(save(path, rows))
    path.write_text("id;visit;name\n", encoding="utf-8")
    with pytest.raises(ValueError, match="заголовок"):
        summarize(path)


def test_legacy_observations_do_not_imply_first_exposure(protocol):
    path, rows = protocol
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, LEGACY_HEADER, delimiter=";", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows.values())
    old = path.read_bytes()
    parsed = read_visits(path)
    assert parsed["J01", "1"]["edit_seconds"] == "600"
    assert parsed["J01", "1"]["series"] == "0.1.2"
    text, ready = summarize(path)
    assert not ready and "exposure" in text and "цель достигнута" not in text
    assert "Нет данных о знакомстве" in text and text.count("Правка за 10 минут — 5/6") == 2
    assert path.read_bytes() == old


def test_new_series_needs_its_own_visits_and_prediction_but_a_wrong_guess_is_free(protocol, tmp_path):
    path, rows = protocol
    second = tmp_path / "Новые опыты.csv"
    assert main(["prepare", str(second), "--series", "0.2"]) == 0
    template = read_visits(second)
    assert template["A01", "1"]["prediction"] == ""
    assert template["A01", "1"]["exposure"] == ""
    assert template["A01", "2"]["prediction"] == "-"
    for (p, visit), row in rows.items():
        row.update(series="0.2", vc="0.2.0.dev1", prediction="left" if visit == "1" else "-")
    rows["J01", "1"].update(prediction="unknown", obstacles="predict neighbor")
    text, ready = summarize(save(second, rows))
    assert ready and "серия 0.2" in text
    rows["A01", "1"]["prediction"] = ""
    text, ready = summarize(save(second, rows))
    assert not ready and "заполните prediction" in text


@pytest.mark.parametrize("changes", [
    {"series": "0.2", "vc": "0.2.0"}, {"vc": "0.2.0.dev1"}, {"vc": "0.1.1"},
    {"exposure": "seen"}, {"exposure": "имя"}, {"obstacles": "predict"},
])
def test_mixed_series_and_inconsistent_exposure_rejected(protocol, changes):
    path, rows = protocol
    rows["A03", "2"].update(changes)
    with pytest.raises(ValueError, match="Строка"):
        summarize(save(path, rows))


def test_returning_participant_kept_separate_and_can_be_supplemented(protocol):
    path, rows = protocol
    for visit in ("1", "2"):
        rows["J01", visit]["exposure"] = "seen"
    text, ready = summarize(save(path, rows))
    assert not ready and "Уже знакомы" in text
    assert "| Правка за 10 минут | 4/6 | 5/6 | 1 | неполные данные" in text
    assert "Перенос без полного решения — 1/1" in text
    assert "Связь кода с экраном на второй встрече — 1/1" in text
    for visit in ("1", "2"):
        rows["J07", visit] = dict(rows["J01", visit], id="J07", exposure="new")
    assert summarize(save(path, rows))[1]


def save_steps(path, fixes):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, FOLLOWUP_HEADER, delimiter=";")
        writer.writeheader()
        writer.writerows(fixes)
    return path


def test_repeat_needs_documented_fix_and_successful_recheck_without_changing_original_scores(protocol, tmp_path):
    path, rows = protocol
    rows["J01", "1"]["obstacles"] = rows["A02", "1"]["obstacles"] = "address"
    save(path, rows)
    steps = tmp_path / "повтор.csv"
    assert main(["followup", str(path), str(steps)]) == 0
    assert main(["followup", str(path), str(steps)]) == 2
    with steps.open(encoding="utf-8-sig") as file:
        fixes = list(csv.DictReader(file, delimiter=";"))
    assert [f["step"] for f in fixes] == ["lesson_01_memory.address"]
    assert not summarize(path)[1] and not summarize(path, steps)[1]
    fixes[0].update(change="text", revision="123abcd")
    assert not summarize(path, save_steps(steps, fixes))[1]
    fixes[0].update(participant="J01", outcome="stuck")
    text, ready = summarize(path, save_steps(steps, fixes))
    assert not ready and "затруднение осталось" in text
    fixes[0].update(outcome="ok")
    text, ready = summarize(path, save_steps(steps, fixes))
    assert ready and "повторный показ прошёл" in text and "J01" not in text
    assert "Участников 2, детей 1, взрослых 1" in text
    assert main(["summary", str(path), "--followup", str(steps)]) == 0
    rows["J01", "1"]["transfer"] = "0"
    assert not summarize(save(path, rows), steps)[1]


@pytest.mark.parametrize("bad", [
    {"change": ""}, {"revision": ""}, {"participant": ""}, {"participant": "J05"},
    {"revision": "персональные данные"}, {"outcome": "yes"}, {"series": "0.2"},
])
def test_unconfirmed_followup_cannot_clear_a_repeated_problem(protocol, tmp_path, bad):
    path, rows = protocol
    rows["J01", "1"]["obstacles"] = rows["J02", "1"]["obstacles"] = "save"
    fixed = dict(series="0.1.2", step="python_01_start.save", participant="J01",
                 change="ui", revision="fedcba9", outcome="ok")
    fixed.update(bad)
    with pytest.raises(ValueError, match="Повторный показ"):
        summarize(save(path, rows), save_steps(tmp_path / "повтор.csv", [fixed]))


def test_additional_unchecked_steps_and_missing_repeated_rows_are_visible(protocol, tmp_path):
    path, rows = protocol
    rows["J01", "1"]["start_hint"] = rows["A02", "1"]["start_hint"] = "2"
    steps = save_steps(tmp_path / "повтор.csv", [dict(series="0.1.2", step="lesson_01_memory.inspector")])
    text, ready = summarize(save(path, rows), steps)
    assert not ready
    assert "start_hint.2" in text and "lesson_01_memory.inspector" in text
