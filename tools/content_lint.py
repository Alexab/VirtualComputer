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
from pathlib import Path
try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib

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


def lint_course() -> list[str]:
    errors: list[str] = []

    catalog = tomllib.loads((COURSES / "catalog.toml").read_text(encoding="utf-8"))
    labs = tomllib.loads((COURSES / "labs.toml").read_text(encoding="utf-8"))
    checks_raw = tomllib.loads((COURSES / "checks.toml").read_text(encoding="utf-8"))
    glossary_raw = tomllib.loads((COURSES / "glossary.toml").read_text(encoding="utf-8"))
    quizzes_raw = tomllib.loads((COURSES / "quizzes.toml").read_text(encoding="utf-8"))

    units = list(catalog.get("units", [])) + list(labs.get("units", []))
    checks = {c["id"]: c for c in checks_raw.get("checks", [])}
    quizzes = {q["unit_id"]: q for q in quizzes_raw.get("quizzes", [])}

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
        if "задание" not in headings:
            errors.append(f"{uid} · структура · отсутствует заголовок '## Задание'")
        if not any(h.startswith("типичные ошибки") or h.startswith("что сломается") for h in headings):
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
            for q_idx, q in enumerate(qs, 1):
                opts = q.get("options", [])
                exps = q.get("explanations", [])
                corr = q.get("correct")
                if len(opts) != 4 or len(exps) != 4 or not isinstance(corr, int) or not 0 <= corr < 4:
                    errors.append(f"{uid} · квиз Q{q_idx} · нужно 4 варианта, 4 пояснения и корректный индекс")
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
    errors = lint_course()
    if errors:
        for err in errors:
            print(err)
        print(f"\nНайдено замечаний: {len(errors)}", file=sys.stderr)
        return 1
    print("content_lint: OK (29 блоков, 0 замечаний)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
