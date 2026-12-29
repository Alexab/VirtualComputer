"""Записка урока 17 и самооценка конкретной проверенной попытки."""

import hashlib
import re
import stat

from ..file_lock import atomic_write_bytes, file_lock
from ..memmap import MODE_GFX, MODE_RGB, MODE_TEXT, PAGES, VID_SHOW
from .catalog import _MAX_CODE_BYTES, LearningError

UNIT = "lesson_17_project"
HEADINGS = ("Как играть", "Что происходит в памяти", "Моё изменение")
RUBRIC = (
    "У игры есть цель и понятные правила.",
    "Я могу показать, где в коде ввод меняет состояние игры.",
    "Я проверил окончание игры и повторный запуск.",
    "Я изменил одно правило и сравнил результат до и после.",
    "Я могу объяснить, как изменение данных становится видимым на экране.",
    "Если игра сохраняет данные, я проверил их после перезапуска.",
)
_HEADING = re.compile(r"^#{1,6}[ \t]+([^\r\n]+?)[ \t]*(?=\r?$)", re.MULTILINE)


def _read(path):
    try:
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or
                getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise LearningError("Для project.md нужен обычный файл в папке попытки.")
        if info.st_size > _MAX_CODE_BYTES:
            raise LearningError("Записка больше 512 КиБ. Отредактируйте project.md отдельно.")
        raw = path.read_bytes()
        return raw.decode("utf-8-sig"), hashlib.sha256(raw).hexdigest(), raw.startswith(b"\xef\xbb\xbf")
    except FileNotFoundError:
        return "", "", False
    except (OSError, UnicodeError) as error:
        raise LearningError(f"Не удалось прочитать project.md в UTF-8. {error}") from None


def _sections(text):
    """Держим границы исходного текста, чтобы не потерять название и другие разделы."""
    headings = list(_HEADING.finditer(text))
    spans = {}
    for i, match in enumerate(headings):
        title = match[1]
        if title not in HEADINGS:
            continue
        if title in spans:
            raise LearningError(f"В project.md повторяется заголовок «{title}». Оставьте один такой раздел.")
        end = headings[i + 1].start() if i + 1 < len(headings) else len(text)
        spans[title] = (match.end(), end)
    return spans


def fields(text):
    spans = _sections(text)
    return [text[slice(*spans[h])].strip() if h in spans else "" for h in HEADINGS]


def _has_output(report, memory, font_height):
    if len(memory) <= VID_SHOW:
        return False
    start = PAGES[memory[VID_SHOW] & 1]
    width, height = report["width"], report["height"]
    if report["mode"] in (MODE_GFX, MODE_RGB):
        return any(memory[start:start + width * height])
    if report["mode"] == MODE_TEXT:
        cells = (width // 8) * (height // font_height)
        for offset in range(start, min(start + 4 * cells, len(memory) - 1), 4):
            code = memory[offset] | (memory[offset + 1] << 8)
            if code and not chr(code).isspace():
                return True
    return False


def evaluate(check, report, memory, project, font_height):
    """Буфер экрана и структура записки не доказывают, что у игры есть правила."""
    visible = _has_output(report, memory, font_height)
    issues = []
    if not visible:
        issues.append("Проверка не нашла видимый текст или цветной пиксель на экране. Покажи состояние игры.")
    described = False
    try:
        sections = fields((project / "project.md").read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError):
        issues.append("Заполните три поля записки под кодом или сохраните project.md в UTF-8.")
    except LearningError as error:
        issues.append(str(error))
    else:
        minimum = check.get("minimum_section_characters", 12)
        missing = [h for h, value in zip(HEADINGS, sections) if len(value) < minimum]
        if missing:
            issues.append("Добавь по одному-два предложения в разделы " + ", ".join(missing) + ".")
        described = not missing
    report["project_status"] = {"runs": True, "output": visible, "described": described}
    return not issues, "\n".join(issues)


def _edited(text, values):
    if (not isinstance(values, list) or len(values) != len(HEADINGS)
            or not all(isinstance(v, str) for v in values)):
        raise LearningError("Заполните три поля записки текстом.")
    if any(_HEADING.search(v) for v in values):
        raise LearningError("Заголовки создаются автоматически. В полях достаточно обычного текста.")
    spans = _sections(text)
    newline = "\r\n" if "\r\n" in text else "\n"
    changes = []
    for header, value in zip(HEADINGS, values):
        value = value.strip().replace("\r\n", "\n").replace("\n", newline)
        if header in spans:
            start, end = spans[header]
            if text[start:end].strip() != value:
                changes.append((start, end, newline + value + 2 * newline))
        else:
            text += (2 * newline if text else "") + "## " + header + newline + value + newline
    for start, end, replacement in sorted(changes, reverse=True):
        text = text[:start] + replacement + text[end:]
    return text


def _key(status):
    record = status["checks"][0]
    return record["project"] + ":" + record["source_sha256"]


def view(workspace, script, status):
    try:
        text, digest, _ = _read(script.with_name("project.md"))
        values = fields(text)
    except LearningError as exc:
        # Редактор Python остаётся доступен, даже если записка требует ручной правки.
        return {"error": str(exc)}
    run = status.get("verified_run_id")
    current = bool(run and not status["changed_after_check"] and status["checks"][0].get("source_sha256"))
    data = workspace.load_progress()
    return {"headings": HEADINGS, "values": values, "sha256": digest, "rubric": RUBRIC,
            "run_id": run if current else None,
            "assessed": current and _key(status) in data.get("project_reviews", {})}


def update(workspace, payload):
    track = payload.get("track")
    if track not in ("junior", "adult"):
        raise LearningError("Выберите маршрут.")
    with workspace.lock, file_lock(workspace.progress_path):
        data = workspace.load_progress()
        folder = workspace.project_dir(UNIT, track, data)
        if folder is None or str(folder / "main.py") != payload.get("script"):
            raise LearningError("Выбрана другая попытка. Скопируйте текст и откройте нужную попытку.")
        script = folder / "main.py"
        path = folder / "project.md"
        text, digest, bom = _read(path)
        if payload.get("sha256") != digest:
            raise LearningError("Файл project.md изменился. Скопируйте свои правки и перечитайте записку.")
        if payload.get("action") == "assess":
            status = workspace.verification_info(UNIT, track)
            run = status["verified_run_id"]
            if (not run or run != payload.get("run_id") or status["changed_after_check"]
                    or not status["checks"][0].get("source_sha256")):
                raise LearningError("Проверьте текущие код и записку ещё раз.")
            answers = payload.get("answers")
            if not isinstance(answers, list) or len(answers) != len(RUBRIC) or not all(a is True for a in answers):
                raise LearningError("Сначала проверьте игру по каждому пункту.")
            data.setdefault("project_reviews", {})[_key(status)] = {
                "source": "self", "run_id": run, "track": track, "project": folder.relative_to(workspace.root).as_posix(),
                "criteria": list(RUBRIC),
            }
            if "game_maker" not in data["achievements"]:
                data["achievements"].append("game_maker")
            workspace.save_progress(data)
        elif payload.get("action") == "save":
            edited = _edited(text, payload.get("values"))
            if edited != text:
                raw = edited.encode("utf-8-sig" if bom else "utf-8")
                if len(raw) > _MAX_CODE_BYTES:
                    raise LearningError("Записка больше 512 КиБ.")
                atomic_write_bytes(path, raw)
        else:
            raise LearningError("Неизвестное действие с запиской.")
        status = workspace.verification_info(UNIT, track)
        return {"review": view(workspace, script, status), "verification": status}
