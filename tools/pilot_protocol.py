"""Локальный бланк и сводка двух встреч по docs/pilot-protocol.md."""

from __future__ import annotations

import argparse
from collections import defaultdict
import csv
from pathlib import Path
import re
from statistics import median
import sys


GROUPS = {"J": ("Дети 10–14 лет", "junior"), "A": ("Взрослые", "adult")}
VISITS = [(f"{group}{i:02}", visit) for group in GROUPS for i in range(1, 7) for visit in ("1", "2")]
FIRST_ONLY = {"edit_seconds", "check_seconds", "practice", "start_hint", "practice_hint", "prediction"}
SERIES = ("0.1.2", "0.1.3", "0.2")  # 0.2 сохраняется для уже выданных бланков
OBSTACLES = {
    "python_01_start": {"edit", "save", "run", "check"},
    "lesson_01_memory": {"address", "glyph", "color", "background", "inspector", "attempt"},
    "two_letters": {"open", "predict", "compare", "address", "color", "background", "width", "neighbor"},
}
HINTS = {"start_hint": "приветствие", "practice_hint": "практика", "transfer_hint": "перенос"}
VERSION = r"[0-9]+(?:\.[0-9]+){1,3}(?:-dirty)?"
FIELDS = {
    "track": "junior|adult",
    "vc": r"[0-9]+(?:\.[0-9]+){1,3}(?:\.dev[0-9]+)?(?:-dirty)?",
    "os": r"win10|win11|ubuntu22\.04|ubuntu24\.04|linux|macos|other",
    "python": VERSION,
    "days": "[0-9]{1,3}",
    "edit_seconds": "[0-9]{1,5}|нет",
    "check_seconds": "[0-9]{1,5}|нет",
    "practice": "[01]",
    "transfer": "[01]",
    "start_hint": "[0-3]",
    "practice_hint": "[0-3]",
    "transfer_hint": "[0-3]",
    "explain": "[0-2]",
    "obstacles": "нет|[a-z ]+",
    "next_step": "[01]",
}
LEGACY_HEADER = ["id", "visit", *FIELDS]
FIELDS.update(series=r"0\.1\.[23]|0\.2", exposure="new|seen", prediction="left|right|both|unknown")
HEADER = ["id", "visit", *FIELDS]
FOLLOWUP_HEADER = ["series", "step", "change", "revision", "participant", "outcome"]


def unused(visit, series):
    if visit == "2":
        return FIRST_ONLY
    return {"days", "prediction"} if series == "0.1.2" else {"days"}


def blocks(series):
    return ("python_01_start", "lesson_01_memory" if series == "0.1.2" else "two_letters")


def prepare(path: Path, series="0.1.2"):
    """Создать бланк, сохраняя ввод ведущего при повторном запуске."""
    if series not in SERIES:
        raise ValueError("Выберите серию 0.1.2 или 0.1.3.")
    with path.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, HEADER, delimiter=";")
        writer.writeheader()
        for person, visit in VISITS:
            row = {field: "-" for field in unused(visit, series)}
            row.update(id=person, visit=visit, track=GROUPS[person[0]][1], series=series)
            writer.writerow(row)


def read_visits(path: Path):
    rows = {}
    series = None
    exposure = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, delimiter=";", strict=True, restval="")
        legacy = reader.fieldnames == LEGACY_HEADER
        if not legacy and reader.fieldnames != HEADER:
            raise ValueError("Ожидается заголовок из команды prepare и разделитель «;».")
        for row in reader:
            line = f"Строка {reader.line_num}"
            if None in row:
                raise ValueError(f"{line} — лишние столбцы.")
            row = {name: value.strip() for name, value in row.items()}
            person, visit = key = row["id"], row["visit"]
            if not re.fullmatch(r"[JA](?:0[1-9]|[1-9][0-9])", person) or visit not in ("1", "2"):
                raise ValueError(f"{line} — проверьте id и visit.")
            if key in rows:
                raise ValueError(f"{line} — эта встреча уже записана.")
            if legacy:
                row.update(series="0.1.2", exposure="", prediction="-")
            if row["series"] not in SERIES or (series and series != row["series"]):
                raise ValueError(f"{line} — для каждой серии нужен отдельный файл.")
            series = row["series"]
            for name, pattern in FIELDS.items():
                value = row[name]
                if not value:
                    continue
                if name in unused(visit, series):
                    if value != "-":
                        raise ValueError(f"{line} — поле {name} не используется на этой встрече.")
                elif not re.fullmatch(pattern, value):
                    raise ValueError(f"{line} — проверьте поле {name}.")
            vc = row["vc"].removesuffix("-dirty")
            if vc and not (vc == series or (series == "0.2" and vc.startswith("0.2."))):
                raise ValueError(f"{line} — версия vc не соответствует серии.")
            if row["exposure"]:
                if exposure.setdefault(person, row["exposure"]) != row["exposure"]:
                    raise ValueError(f"{line} — знакомство до начала серии одинаково для двух встреч.")
                if sum(p[0] == person[0] and value == "new" for p, value in exposure.items()) > 6:
                    raise ValueError(f"{line} — в группе допускается шесть новичков.")
            edit, check = row["edit_seconds"], row["check_seconds"]
            if row["visit"] == "1" and edit and check not in ("", "нет"):
                if edit == "нет" or int(check) < int(edit):
                    raise ValueError(
                        f"{line} — проверьте edit_seconds и check_seconds. "
                        "Сначала нужно сохранить правку, чтобы пройти проверку приветствия."
                    )
            codes = row["obstacles"].split()
            if codes != ["нет"] and set(codes) - set.union(*(OBSTACLES[b] for b in blocks(series))):
                raise ValueError(f"{line} — неизвестный код в obstacles.")
            rows[key] = row
    if not rows:
        raise ValueError("В бланке нет строк встреч.")
    return rows


def repeated_steps(rows, series):
    """По одному голосу на человека, даже если трудность встречалась дважды."""
    issues = defaultdict(set)
    for (person, visit), row in rows.items():
        if visit == "2" and row["days"] and not 2 <= int(row["days"]) <= 7:
            continue
        for block in blocks(series):
            stops = OBSTACLES[block].intersection(row["obstacles"].split())
            if stops:
                issues[f"{block}.stop"].add(person)
            for code in stops:
                issues[f"{block}.{code}"].add(person)
        for hint in HINTS:
            if row[hint] in ("1", "2", "3"):
                issues[f"{hint}.{row[hint]}"].add(person)
    repeated = {step: ids for step, ids in issues.items() if len(ids) >= 2}
    for block in blocks(series):
        # Не просим дважды исправить один и тот же шаг и весь блок.
        covered = set().union(*(repeated.get(f"{block}.{code}", set()) for code in OBSTACLES[block]))
        if repeated.get(f"{block}.stop", set()) <= covered:
            repeated.pop(f"{block}.stop", None)
    return repeated


def prepare_followup(path, output):
    rows = read_visits(path)
    series = next(iter(rows.values()))["series"]
    with output.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, FOLLOWUP_HEADER, delimiter=";")
        writer.writeheader()
        for step in sorted(repeated_steps(rows, series)):
            writer.writerow(dict(series=series, step=step))


def review_followup(path, series, rows, repeated):
    """Пустые поля оставляют вопрос открытым. Результаты встреч не меняются."""
    changes = {"text": "объяснение", "ui": "интерфейс", "starter": "заготовка",
               "hint": "подсказка", "check": "проверка", "runtime": "запуск"}
    steps = {f"{block}.{code}" for block in blocks(series) for code in OBSTACLES[block] | {"stop"}}
    steps.update(f"{hint}.{level}" for hint in HINTS for level in range(1, 4))
    notes = {}
    resolved = set()
    if path:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, delimiter=";", strict=True, restval="")
            if reader.fieldnames != FOLLOWUP_HEADER:
                raise ValueError("Ожидается заголовок из команды followup.")
            for record in reader:
                line = f"Повторный показ, строка {reader.line_num}"
                if None in record:
                    raise ValueError(f"{line} — лишние столбцы.")
                batch, step, change, revision, person, outcome = (record[k].strip() for k in FOLLOWUP_HEADER)
                if batch != series or step not in steps or step in notes:
                    raise ValueError(f"{line} — проверьте серию и код шага, исключите повторы.")
                if (change and change not in changes) or (revision and not re.fullmatch("[a-f0-9]{7,64}", revision)):
                    raise ValueError(f"{line} — проверьте вид изменения и ревизию.")
                if person and ((person, "1") not in rows or (step in repeated and person not in repeated[step])):
                    raise ValueError(f"{line} — проверьте ID участника повторного показа.")
                if outcome and (outcome not in ("ok", "stuck") or not (person and change and revision)):
                    raise ValueError(f"{line} — для результата укажите исправление, ревизию и участника.")
                note = changes.get(change, "нет исправления") + (f", {revision}" if revision else "")
                if outcome == "ok":
                    resolved.add(step)
                    note += ", повторный показ прошёл"
                elif outcome == "stuck":
                    note += ", затруднение осталось"
                else:
                    note += ", нет результата повторного показа"
                notes[step] = note
    for step in repeated:
        notes.setdefault(step, "нет исправления и повторного показа")
    return notes, resolved == set(notes)


def by_group(records, group):
    return [
        [row for (person, v), row in records.items() if person.startswith(group) and v == visit]
        for visit in ("1", "2")
    ]


def independently_solved(row):
    return row["transfer"] == "1" and row["transfer_hint"] == "0"


def metrics(first, second):
    return [
        ("Правка за 10 минут", first, 5,
         sum(r["edit_seconds"] != "нет" and int(r["edit_seconds"]) <= 600 for r in first)),
        ("Перенос без полного решения", first, 4,
         sum(r["transfer"] == "1" and r["transfer_hint"] != "3" for r in first)),
        ("Самостоятельное решение на второй встрече", second, 4,
         sum(independently_solved(r) for r in second)),
        ("Связь кода с экраном на второй встрече", second, 4,
         sum(r["explain"] == "2" for r in second)),
    ]


def summarize(path: Path, followup=None) -> tuple[str, bool]:
    rows = read_visits(path)
    series = next(iter(rows.values()))["series"]
    lines = [f"# Наблюдения за двумя встречами · серия {series}", "",
             "В каждой группе шесть мест для новичков. Пропуски не считаются неудачами.", ""]
    missing = []
    complete = {}
    known = {}
    unclassified = {}
    people = sorted({p for p, _ in VISITS} | {p for p, _ in rows})
    for person in people:
        for visit in ("1", "2"):
            row = rows.get((person, visit))
            label = f"{person}, встреча {visit}"
            if row is None:
                missing.append(f"{label} — нет строки.")
                continue
            fields = [k for k in FIELDS if k not in unused(visit, series) and not row[k]]
            if fields:
                missing.append(f"{label} — заполните {', '.join(fields)}.")
            if visit == "2" and row["days"] and not 2 <= int(row["days"]) <= 7:
                missing.append(f"{label} — интервал вне 2–7 дней, встреча исключена из подсчёта.")
                continue
            if not fields:
                sample = known if row["exposure"] == "seen" else complete
                sample[person, visit] = row
            elif fields == ["exposure"]:
                unclassified[person, visit] = row

    ready = not missing
    for group, (title, _) in GROUPS.items():
        first, second = by_group(complete, group)
        versions = sorted({row["vc"] for row in first + second})
        lines += [f"## {title}", "",
                  "Версии Virtual Computer в полных наблюдениях — " + (", ".join(versions) or "нет данных") + ".", "",
                  "| Критерий | Достигли | Цель | Нет данных | Итог |",
                  "|---|---:|---:|---:|---|"]
        for criterion, sample, target, successes in metrics(first, second):
            if len(sample) < 6:
                status = "неполные данные"
                ready = False
            elif successes < target:
                status = "ниже цели"
                ready = False
            else:
                status = "цель достигнута"
            lines.append(f"| {criterion} | {successes}/6 | {target}/6 | {6 - len(sample)} | {status} |")
        if second:
            both = sum(independently_solved(r) and r["explain"] == "2" for r in second)
            lines += ["", f"На второй встрече самостоятельно решили задачу и объяснили результат "
                      f"на 2 балла одни и те же участники — {both} из {len(second)}. "
                      "Для совпадения двух результатов отдельного порога нет."]
        if not first:
            lines += ["", "Для оценки времени первой успешной проверки пока нет полных записей.", ""]
            continue
        times = [int(r["check_seconds"]) for r in first if r["check_seconds"] != "нет"]
        duration = f"{median(times):g} с".replace(".", ",") if times else "нет данных"
        lines += ["", f"Первая успешная проверка приветствия зафиксирована у {len(times)} из {len(first)} "
                  f"участников с полными записями первой встречи. Медиана времени — {duration}. "
                  "Для этого показателя порога нет.", ""]

    for heading, records in (("Уже знакомы с курсом до начала серии", known),
                             ("Нет данных о знакомстве до начала серии", unclassified)):
        if not records:
            continue
        lines += [f"## {heading}", "",
                  "Эти встречи разобраны отдельно и не входят в показатели новичков.", ""]
        for group, (title, _) in GROUPS.items():
            counts = metrics(*by_group(records, group))
            results = [f"{criterion} — {n}/{len(sample)}" for criterion, sample, _, n in counts if sample]
            if results:
                lines.append(f"- {title}. " + ". ".join(results) + ".")
        lines.append("")

    if missing:
        lines += ["## Неполные наблюдения и отклонения", ""]
        lines.extend(f"- {item}" for item in missing)
        lines.append("")
    lines += ["## Повторяющиеся трудности", ""]
    repeated = repeated_steps(rows, series)
    if repeated:
        for step, ids in sorted(repeated.items()):
            block, code = step.split(".")
            if block in HINTS:
                label = f"{HINTS[block]} — подсказка уровня {code}"
            else:
                label = f"{block} — " + ("остановка в блоке" if code == "stop" else code)
            children = sum(person.startswith("J") for person in ids)
            lines.append(f"- {label}. Участников {len(ids)}, детей {children}, взрослых {len(ids) - children}.")
    else:
        lines.append("В записанных встречах повторений пока нет.")
    notes, reviewed = review_followup(followup, series, rows, repeated)
    if notes:
        lines += ["", "## Исправления и повторные показы", ""]
        lines.extend(f"- {step} — {note}." for step, note in sorted(notes.items()))
        if not reviewed:
            lines += ["", "Разберите эти места до расширения курса."]
    lines += ["", "Наблюдения в малых группах не доказывают эффективность курса."]
    return "\n".join(lines) + "\n", ready and reviewed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    template = commands.add_parser("prepare", help="создать пустой CSV")
    template.add_argument("csv", type=Path)
    template.add_argument("--series", choices=SERIES, default="0.1.2")
    fixes = commands.add_parser("followup", help="создать список повторных показов")
    fixes.add_argument("csv", type=Path)
    fixes.add_argument("steps", type=Path)
    summary = commands.add_parser("summary", help="сверить наблюдения с целями пилота")
    summary.add_argument("csv", type=Path)
    summary.add_argument("--followup", type=Path, help="учесть исправления и повторные показы")
    summary.add_argument("--report", type=Path, help="записать сводку в новый файл Markdown")
    args = parser.parse_args(argv)
    try:
        if args.action == "prepare":
            prepare(args.csv, args.series)
            return 0
        if args.action == "followup":
            prepare_followup(args.csv, args.steps)
            return 0
        report, ready = summarize(args.csv, args.followup)
        if args.report:
            with args.report.open("x", encoding="utf-8") as stream:
                stream.write(report)
        else:
            print(report, end="")
        return 0 if ready else 1
    except FileExistsError:
        print("Файл уже существует. Выберите новое имя.", file=sys.stderr)
    except (OSError, UnicodeError, csv.Error, ValueError) as error:
        print(f"Не удалось обработать протокол. {error}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
