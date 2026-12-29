"""Бланк раннего показа. Синтетические ответы остаются во временной папке pytest."""

import json

import pytest

from tools.experiment_observation import main


def _record(monkeypatch, folder, group, answers):
    iterator = iter(answers.split())
    monkeypatch.setattr("builtins.input", lambda prompt: next(iterator))
    return main(["record", str(folder), group])


def test_separate_observations_without_grading_predictions(tmp_path, monkeypatch, capsys):
    folder = tmp_path / "Два показа"
    assert main(["review", str(folder)]) == 1
    assert not folder.exists()
    assert _record(monkeypatch, folder, "child", "0 1 0 1 1 3 1 2 1 5") == 0
    assert main(["review", str(folder)]) == 1
    assert _record(monkeypatch, folder, "adult", "1 1 1 1 1 0 2 1 2 5") == 0
    assert {p.name for p in folder.iterdir()} == {"child.json", "adult.json"}
    capsys.readouterr()
    assert main(["review", str(folder)]) == 0
    text = capsys.readouterr().out
    child, adult = text.split("Начинающий взрослый")
    assert "Прогноз не оценивается" in text
    assert "Первый прогноз — пока не знаю" in child
    assert "Первый прогноз — только А" in adult
    assert "на новой сетке — самостоятельно" in child
    assert "на новой сетке — с помощью" in adult
    assert "Повторилось затруднение «ширина строки»" in text


def test_missing_observation_is_separate_from_failure_and_group_from_track(tmp_path, monkeypatch, capsys):
    assert _record(monkeypatch, tmp_path, "child", "1 1 1 2 1 1 - - - 0") == 0
    assert _record(monkeypatch, tmp_path, "adult", "0 1 0 1 1 0 0 0 2 0") == 0
    capsys.readouterr()
    assert main(["review", str(tmp_path)]) == 1
    child, adult = capsys.readouterr().out.split("Начинающий взрослый")
    assert "Маршрут — взрослый" in child and "на новой сетке — нет наблюдения" in child
    assert "Маршрут — детский" in adult and "на новой сетке — не получилось" in adult
    assert "Повторилось затруднение" not in adult


def test_record_never_overwrites_or_stores_free_text(tmp_path, monkeypatch, capsys):
    assert _record(monkeypatch, tmp_path, "adult", "private 1 1 1 1 1 0 3 2 0 0") == 0
    path = tmp_path / "adult.json"
    original = path.read_text(encoding="utf-8")
    assert "private" not in original and "private" not in capsys.readouterr().out
    row = json.loads(original)
    assert set(row) == {"format", "group", "answers"}
    assert all(type(value) is int for value in row["answers"].values())
    assert main(["record", str(tmp_path), "adult"]) == 2
    assert original == path.read_text(encoding="utf-8")


@pytest.mark.parametrize("field,value", [
    ("group", "adult"), ("format", "pilot"), ("name", "private"),
    ("answers", {"submission": "private"}), ("explain", 3), ("transfer", False),
])
def test_foreign_or_invalid_forms_are_rejected_without_printing_values(tmp_path, monkeypatch, capsys, field, value):
    assert _record(monkeypatch, tmp_path, "child", "0 1 0 1 1 1 1 2 1 0") == 0
    path = tmp_path / "child.json"
    row = json.loads(path.read_text(encoding="utf-8"))
    target = row["answers"] if field in row["answers"] else row
    target[field] = value
    path.write_text(json.dumps(row), encoding="utf-8")
    assert main(["review", str(tmp_path)]) == 2
    output = capsys.readouterr()
    assert "private" not in output.out + output.err


def test_cancel_before_saving_creates_no_record(tmp_path, monkeypatch):
    def cancel(prompt):
        raise EOFError

    monkeypatch.setattr("builtins.input", cancel)
    assert main(["record", str(tmp_path), "child"]) == 2
    assert not list(tmp_path.iterdir())
