"""Локальная запись двух ранних показов опыта «А и Б» по отметкам ведущего."""

import argparse
import json
from pathlib import Path
import sys


FORMAT = "two-letters-observation-v1"
GROUPS = {"child": "Ребёнок 10–14 лет", "adult": "Начинающий взрослый"}
# Номера вариантов входят в формат бланка. Пропуск хранится отдельно от нуля.
QUESTIONS = {
    "track": ("Маршрут", ("детский", "взрослый")),
    "entry": ("Нашёл опыт после сохранения", ("нет", "сам", "с помощью")),
    "prediction": ("Первый прогноз", ("пока не знаю", "только А", "только Б", "обе буквы")),
    "comparison": ("Указал изменившийся байт в таблице", ("нет", "сам", "с помощью")),
    "practice": ("Голубой фон А", ("не получилось", "получилось")),
    "practice_hint": ("Подсказка на практике", ("без подсказки", "направление", "пример", "решение")),
    "transfer": ("Зелёный фон Б на новой сетке", (
        "не получилось", "самостоятельно", "с помощью", "после показа ответа",
    )),
    "explain": ("Объяснение", ("связь не показана", "назван эффект", "связаны адрес, байт и эффект")),
    "duration": ("Время от открытия до конца опыта", ("меньше 3 мин", "3–5 мин", "больше 5 мин")),
    "obstacle": ("Первое затруднение", (
        "нет", "вход", "прогноз", "таблица байтов", "цвет и фон", "ширина строки",
        "адрес", "объяснение", "работа программы", "другое",
    )),
}


def _ask(title, choices):
    print(title)
    print(" · ".join(f"{i} — {text}" for i, text in enumerate(choices)))
    while True:
        value = input("Номер или «-», если не наблюдали > ").strip()
        if value == "-":
            return None
        if value in map(str, range(len(choices))):
            return int(value)
        print("Выберите номер из списка или «-».")


def record(folder, group):
    path = folder / f"{group}.json"
    if path.exists():
        raise FileExistsError
    print(GROUPS[group])
    answers = {key: _ask(*question) for key, question in QUESTIONS.items()}
    folder.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        json.dump({"format": FORMAT, "group": group, "answers": answers}, stream, indent=2)
        stream.write("\n")


def _read(path, group):
    data = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or set(data) != {"format", "group", "answers"}
            or data["format"] != FORMAT or data["group"] != group):
        raise ValueError
    answers = data["answers"]
    if not isinstance(answers, dict) or answers.keys() != QUESTIONS.keys():
        raise ValueError
    for key, value in answers.items():
        if value is not None and (type(value) is not int or not 0 <= value < len(QUESTIONS[key][1])):
            raise ValueError
    return answers


def review(folder):
    print("Ранний показ «А и Б». Полный пилот оценивается отдельно.")
    complete = True
    obstacles = []
    for group, title in GROUPS.items():
        print(f"\n{title}")
        path = folder / f"{group}.json"
        if not path.exists():
            print("Нет записи.")
            complete = False
            continue
        answers = _read(path, group)
        for key, (question, choices) in QUESTIONS.items():
            value = answers[key]
            if value is None:
                complete = False
            print(f"{question} — {choices[value] if value is not None else 'нет наблюдения'}.")
        if answers["obstacle"] not in (None, 0):
            obstacles.append(QUESTIONS["obstacle"][1][answers["obstacle"]])
    if len(obstacles) == 2 and obstacles[0] == obstacles[1] and obstacles[0] != "другое":
        print(f"\nПовторилось затруднение «{obstacles[0]}». Разберите этот шаг и повторите показ.")
    print("\nПрогноз не оценивается. Решение о доработках принимает ведущий.")
    return complete


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    write = commands.add_parser("record", help="внести отметки после занятия")
    write.add_argument("folder", type=Path)
    write.add_argument("group", choices=GROUPS)
    commands.add_parser("review", help="посмотреть оба наблюдения").add_argument("folder", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.action == "record":
            record(args.folder, args.group)
            return 0
        return 0 if review(args.folder) else 1
    except FileExistsError:
        print("Запись уже существует. Выберите другую папку.", file=sys.stderr)
    except (EOFError, KeyboardInterrupt):
        print("Ввод прерван.", file=sys.stderr)
    except (OSError, ValueError):
        print("Проверьте доступ к папке и формат бланка опыта «А и Б».", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
