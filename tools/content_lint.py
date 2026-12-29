"""Линтер качества учебных материалов Virtual Computer.

Запуск:
    python -m tools.content_lint

Проверяет:
- целостность catalog.toml, labs.toml, checks.toml, glossary.toml, quizzes.toml;
- наличие обязательных разделов, адаптации под оба маршрута (junior/adult) и блока «Глубже»;
- минимальный объём прозы для каждого типа блока;
- единый тон обращения на «Вы» (без случайных форм на «ты» вне кода и цитат);
- существование всех упомянутых иллюстраций и непустой alt-текст;
- корректность квизов самопроверки (≥ 3 вопросов, 4 варианта, пояснение каждого варианта).
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib

if __package__:
    from .course_inventory import catalog_errors
else:  # Прямой запуск python tools/content_lint.py.
    from course_inventory import catalog_errors

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "src" / "vcomputer"
COURSES = PKG / "courses"
ILLUST = COURSES / "illustrations"

# Явные формы обращения на «ты», недопустимые в прозе курса (вне кода и кавычек).
INFORMAL_RE = re.compile(
    r"(?<![А-Яа-яЁёA-Za-z0-9_])("
    r"ты|тебя|тебе|тобой|твой|твоя|твоё|твои|твоего|твоей|твоих|твоим|твоими|"
    r"измени|напиши|нарисуй|сделай|поставь|запиши|проверь|создай|добавь|поменяй|"
    r"собери|запусти|сохрани|открой|выбери|посмотри|сравни|передвинь|перенеси|"
    r"останови|реализуй|попробуй|объясни|попроси|установи|включи|обработай|"
    r"запомни|закончи|прочти|прочитай|разберись|проследи|сопоставь|выдели|оставь|"
    r"построй|доработай|выведи|начни|верни|задай|изучи|оцени|проведи|закодируй|"
    r"исследуй|раздели|используй|примени|исправь|переключи|щёлкни"
    r")(?![А-Яа-яЁёA-Za-z0-9_])",
    re.IGNORECASE,
)

IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)")
HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$", re.MULTILINE)
FENCE_CODE_RE = re.compile(r"```.*?```", re.DOTALL)
INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
QUOTED_RE = re.compile(r"«[^»\n]+»|\"[^\"\n]+\"|'[^'\n]+'")

MIN_PROSE_CHARS = {
    "python": 1400,
    "hardware": 1800,
    "project": 1800,
    "lab": 1600,
}


def strip_code_and_quotes(text: str) -> str:
    cleaned = FENCE_CODE_RE.sub(" ", text)
    cleaned = INLINE_CODE_RE.sub(" ", cleaned)
    cleaned = QUOTED_RE.sub(" ", cleaned)
    return cleaned


def prose_only(text: str) -> str:
    cleaned = FENCE_CODE_RE.sub(" ", text)
    cleaned = re.sub(r"^:::(?:junior|adult|deep).*$", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"^:::\s*$", "", cleaned, flags=re.MULTILINE)
    cleaned = IMAGE_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def load_course():
    catalog = tomllib.loads((COURSES / "catalog.toml").read_text(encoding="utf-8"))
    labs = tomllib.loads((COURSES / "labs.toml").read_text(encoding="utf-8"))
    checks_raw = tomllib.loads((COURSES / "checks.toml").read_text(encoding="utf-8"))
    glossary_raw = tomllib.loads((COURSES / "glossary.toml").read_text(encoding="utf-8"))
    quizzes_raw = tomllib.loads((COURSES / "quizzes.toml").read_text(encoding="utf-8"))

    units = list(catalog.get("units", [])) + list(labs.get("units", []))
    return units, checks_raw["checks"], quizzes_raw["quizzes"], glossary_raw


def lint_course(course=None) -> list[str]:
    units, check_rows, quiz_rows, glossary_raw = course if course is not None else load_course()
    errors = catalog_errors(units)
    checks = {c["id"]: c for c in check_rows}
    quizzes = {q["unit_id"]: q for q in quiz_rows}
    unit_ids = {u["id"] for u in units}
    task_ids = [u[field] for u in units for field in ("task", "transfer_task") if u.get(field)]
    for label, keys in (
        ("проверка", [c["id"] for c in check_rows]),
        ("назначение задания", task_ids),
        ("квиз", [q["unit_id"] for q in quiz_rows]),
    ):
        for key, count in Counter(keys).items():
            if count > 1:
                errors.append(f"{key} · {label} · повтор идентификатора")
    for key in sorted(checks.keys() - set(task_ids)):
        errors.append(f"{key} · проверка не привязана к блоку")
    for key in sorted(quizzes.keys() - unit_ids):
        errors.append(f"{key} · квиз не привязан к блоку")

    if len(glossary_raw.get("terms", [])) < 20:
        errors.append("glossary · объём · в glossary.toml должно быть не менее 20 терминов")

    for u in units:
        uid = u["id"]
        cat = u.get("category", "hardware")
        src_path = PKG / u["source"]
        starter_path = PKG / u["starter"]
        if not src_path.is_file():
            errors.append(f"{uid} · файл · отсутствует {u['source']}")
            continue
        if not starter_path.is_file():
            errors.append(f"{uid} · стартер · отсутствует {u['starter']}")

        raw = src_path.read_text(encoding="utf-8")
        headings = [m.group(1).strip().casefold() for m in HEADING_RE.finditer(raw)]

        # 1. Обязательные разделы
        if not {"задание", "задания"}.intersection(headings):
            errors.append(f"{uid} · структура · отсутствует заголовок '## Задание'")
        if not any(h.startswith(("типичные ошибки", "что сломается")) for h in headings):
            errors.append(f"{uid} · структура · нет раздела 'Типичные ошибки' или 'Что сломается, если…'")

        # 2. Реальные различия маршрутов junior / adult
        has_junior = ":::junior" in raw
        has_adult = ":::adult" in raw
        has_deep = ":::deep" in raw
        if not (has_junior and (has_adult or has_deep)):
            errors.append(f"{uid} · маршруты · нужны блоки :::junior и :::adult / :::deep")
        if u.get("junior_intro", "").strip() == u.get("adult_intro", "").strip():
            errors.append(f"{uid} · маршруты · junior_intro и adult_intro совпадают")

        # 3. Минимальный объём прозы
        prose_len = len(prose_only(raw))
        min_len = MIN_PROSE_CHARS.get(cat, 1600)
        if prose_len < min_len:
            errors.append(f"{uid} · объём · {prose_len} симв. прозы < минимума {min_len}")

        # 4. Иллюстрации
        images = list(IMAGE_RE.finditer(raw))
        if not images:
            errors.append(f"{uid} · иллюстрации · нет ни одной иллюстрации")
        for img in images:
            alt, target = img.group(1).strip(), img.group(2).strip()
            if not alt:
                errors.append(f"{uid} · иллюстрации · пустой alt у {target}")
            if target.startswith("illustrations/"):
                img_file = ILLUST / target[len("illustrations/"):]
                if not img_file.is_file():
                    errors.append(f"{uid} · иллюстрации · файл не найден: {target}")
            else:
                errors.append(f"{uid} · иллюстрации · недопустимый путь {target} (ожидается illustrations/...)")

        # 5. Тон обращения на «Вы» в тексте урока и метаданных каталога
        informal_md = sorted({m.group(1).lower() for m in INFORMAL_RE.finditer(strip_code_and_quotes(raw))})
        if informal_md:
            errors.append(f"{uid} · тон «Вы» (урок) · найдены формы на «ты»: {', '.join(informal_md[:6])}")
        for field in ("title", "objective", "junior_intro", "adult_intro", "check_prompt", "transfer_prompt"):
            val = str(u.get(field, ""))
            hits = sorted({m.group(1).lower() for m in INFORMAL_RE.finditer(strip_code_and_quotes(val))})
            if hits:
                errors.append(f"{uid} · тон «Вы» ({field}) · найдены формы на «ты»: {', '.join(hits[:6])}")
        for idx, hint in enumerate(u.get("hints", []), 1):
            hits = sorted({m.group(1).lower() for m in INFORMAL_RE.finditer(strip_code_and_quotes(str(hint)))})
            if hits:
                errors.append(f"{uid} · тон «Вы» (hint {idx}) · найдены формы на «ты»: {', '.join(hits[:6])}")

        # 6. Проверки и перенос
        if u.get("task") not in checks:
            errors.append(f"{uid} · проверки · task {u.get('task')!r} не найден в checks.toml")
        if u.get("check_level") != "transfer":
            tr = u.get("transfer_task")
            if tr not in checks:
                errors.append(f"{uid} · проверки · transfer_task {tr!r} не найден в checks.toml")
            elif tr == u.get("task"):
                errors.append(f"{uid} · проверки · transfer_task совпадает с task")

        # 7. Квиз самопроверки
        quiz = quizzes.get(uid)
        if not quiz:
            errors.append(f"{uid} · квиз · нет записи в quizzes.toml")
        else:
            qs = quiz.get("questions", [])
            if len(qs) < 3:
                errors.append(f"{uid} · квиз · меньше 3 вопросов ({len(qs)})")
            if len({q.get("id") for q in qs}) != len(qs):
                errors.append(f"{uid} · квиз · повтор идентификатора вопроса")
            for q_idx, q in enumerate(qs, 1):
                opts = q.get("options", [])
                exps = q.get("explanations", [])
                corr = q.get("correct")
                if len(opts) != 4 or len(exps) != 4 or type(corr) is not int or not 0 <= corr < 4:
                    errors.append(f"{uid} · квиз Q{q_idx} · нужно 4 варианта, 4 пояснения и корректный индекс")
                if not q.get("id") or type(q.get("version")) is not int or q["version"] < 1:
                    errors.append(f"{uid} · квиз Q{q_idx} · добавьте идентификатор и версию")
                if (len(set(opts)) != len(opts) or len(set(exps)) != len(exps)
                        or any(not str(value).strip() for value in (q.get("prompt", ""), *opts, *exps))):
                    errors.append(f"{uid} · квиз Q{q_idx} · пустой или повторённый вариант или разбор")
                for text_val in [q.get("prompt", ""), *opts, *exps]:
                    hits = sorted({m.group(1).lower() for m in INFORMAL_RE.finditer(strip_code_and_quotes(str(text_val)))})
                    if hits:
                        errors.append(f"{uid} · тон «Вы» (квиз Q{q_idx}) · найдены формы на «ты»: {', '.join(hits[:4])}")

    # Проверка тона сообщений в checks.toml
    for cid, chk in checks.items():
        msg = str(chk.get("success", ""))
        hits = sorted({m.group(1).lower() for m in INFORMAL_RE.finditer(strip_code_and_quotes(msg))})
        if hits:
            errors.append(f"check:{cid} · тон «Вы» · найдены формы на «ты»: {', '.join(hits[:4])}")

    return errors


def main() -> int:
    course = load_course()
    errors = lint_course(course)
    if errors:
        for err in errors:
            print(err)
        print(f"\nНайдено замечаний: {len(errors)}", file=sys.stderr)
        return 1
    units, checks, quizzes, _ = course
    questions = sum(len(q["questions"]) for q in quizzes)
    print(f"content_lint: OK (блоков {len(units)}, проверок {len(checks)}, вопросов {questions}, 0 замечаний)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
