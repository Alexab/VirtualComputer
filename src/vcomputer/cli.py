"""Команда vcomputer: запуск компьютера, учебный помощник, уроки и примеры."""

import argparse
import json
import os
import runpy
import subprocess
import sys
import traceback
from importlib import resources
from pathlib import Path

from . import config as _config
from ._version import HW_VERSION, __version__
from .memmap import MODE_NAMES, SIZES
from .util import say

EXIT_OK, EXIT_PROGRAM, EXIT_CONFIG = 0, 1, 2


def _template(name):
    return resources.files("vcomputer").joinpath("templates", name).read_text(encoding="utf-8")


# --- init ------------------------------------------------------------------------

def cmd_init(args):
    folder = Path(args.folder or ".").resolve()
    try:
        mode = _config.parse_mode(args.mode)
        width, height = _config.parse_size(args.size)
    except _config.ConfigError as e:
        say(f"Ошибка: {e}")
        return EXIT_CONFIG
    err = _config.check_size(width, height)
    if err:
        say(f"Ошибка: {err}")
        return EXIT_CONFIG
    name = args.name or (folder.name if args.folder else "Мой компьютер")
    subst = {"{name}": name, "{mode}": MODE_NAMES[mode],
             "{width}": str(width), "{height}": str(height)}

    def fill(text):
        for k, v in subst.items():
            text = text.replace(k, v)
        return text

    files = {
        "vcomputer.toml": fill(_template("vcomputer.toml")),
        "main.py": _template("main.py"),
        "README.md": fill(_template("README.md")),
        "disk/readme.txt": _template("disk_readme.txt"),
    }
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "disk").mkdir(exist_ok=True)
    created, skipped = [], []
    for rel, text in files.items():
        path = folder / rel
        if path.exists() and not args.force:
            skipped.append(rel)
            continue
        path.write_text(text, encoding="utf-8")
        created.append(rel)
    say(f"Компьютер «{name}» в папке {folder}", sys.stdout)
    for rel in created:
        say(f"  создан   {rel}", sys.stdout)
    for rel in skipped:
        say(f"  оставлен {rel} (уже есть; --force перезапишет)", sys.stdout)
    rel_folder = args.folder or "."
    say("", sys.stdout)
    if args.folder:
        say(f"Дальше:  cd {rel_folder}  и  vcomputer run", sys.stdout)
    else:
        say("Дальше:  vcomputer run", sys.stdout)
    return EXIT_OK


# --- run -------------------------------------------------------------------------

def _error_message(script, exc):
    """«Ошибка в main.py, строка 12: …» по трассировке исключения."""
    line = None
    script = Path(script).resolve()
    for frame in traceback.extract_tb(exc.__traceback__):
        try:
            if Path(frame.filename).resolve() == script:
                line = frame.lineno
        except (OSError, ValueError):
            pass
    where = f"Ошибка в {script.name}" + (f", строка {line}" if line else "")
    return f"{where}: {type(exc).__name__}: {exc}"


def cmd_run(args):
    cfg_path = _config.find_config()
    if cfg_path is None:
        say("Не найден vcomputer.toml в этой папке и выше.\n"
            "Создайте компьютер командой:  vcomputer init")
        return EXIT_CONFIG
    root = cfg_path.parent
    os.chdir(root)
    os.environ["VCOMPUTER_CONFIG"] = str(cfg_path)
    if args.mode:
        os.environ["VCOMPUTER_MODE"] = args.mode
    if args.size:
        os.environ["VCOMPUTER_SIZE"] = args.size
    if args.scale:
        os.environ["VCOMPUTER_SCALE"] = args.scale
    if args.no_sound:
        os.environ["VCOMPUTER_NO_SOUND"] = "1"
    if args.fullscreen:
        os.environ["VCOMPUTER_FULLSCREEN"] = "1"
    if args.exit:
        os.environ["VCOMPUTER_EXIT"] = "1"
    try:
        cfg = _config.load(cfg_path)
    except _config.ConfigError as e:
        say(f"Ошибка настроек: {e}")
        return EXIT_CONFIG

    script = Path(args.script or cfg.run_main)
    if not script.is_absolute():
        script = (Path(args.cwd) / script) if args.cwd and (Path(args.cwd) / script).exists() else script
    if not script.exists():
        say(f"Не найдена программа {script}")
        return EXIT_CONFIG
    script = script.resolve()

    if script.suffix.lower() == ".asm":
        from .asm_runtime import launch
        return launch(script, cfg.isa)

    from . import api

    sys.argv = [str(script), *args.args]
    sys.path.insert(0, str(script.parent))
    code = EXIT_OK
    error_text = None
    try:
        runpy.run_path(str(script), run_name="__main__")
    except SystemExit as e:
        if isinstance(e.code, int):
            code = e.code
        elif e.code is not None:
            say(str(e.code))
            code = EXIT_PROGRAM
    except KeyboardInterrupt:
        code = EXIT_PROGRAM
    except BaseException as e:  # noqa: BLE001 — показываем любую ошибку программы
        traceback.print_exc()
        error_text = _error_message(script, e)
        say(error_text)
        code = EXIT_PROGRAM
    api._finish(error_text)
    return code


# --- examples и lesson -------------------------------------------------------------

def _first_line(text):
    for line in text.splitlines():
        line = line.strip().strip('"').strip("#").strip()
        if line:
            return line
    return ""


def _target_folder():
    """Куда копировать: папка компьютера (с vcomputer.toml) или текущая."""
    cfg = _config.find_config()
    return cfg.parent if cfg else Path.cwd()


def cmd_examples(args):
    folder = resources.files("vcomputer").joinpath("examples")
    items = sorted(p for p in folder.iterdir() if p.name.endswith(".py"))
    if not args.copy:
        say("Встроенные примеры (скопировать: vcomputer examples --copy ИМЯ):", sys.stdout)
        for p in items:
            say(f"  {p.name[:-3]:<10} {_first_line(p.read_text(encoding='utf-8'))}", sys.stdout)
        return EXIT_OK
    name = args.copy[:-3] if args.copy.endswith(".py") else args.copy
    src = folder.joinpath(name + ".py")
    if not src.is_file():
        say(f"Нет примера {name!r}. Список: vcomputer examples")
        return EXIT_CONFIG
    dst = _target_folder() / (name + ".py")
    if dst.exists() and not args.force:
        say(f"{dst.name} уже есть в {dst.parent} (--force перезапишет)")
        return EXIT_CONFIG
    dst.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    say(f"Скопирован {dst}\nЗапуск:  vcomputer run {dst.name}", sys.stdout)
    return EXIT_OK


def _lessons():
    folder = resources.files("vcomputer").joinpath("lessons")
    return sorted((p for p in folder.iterdir() if p.is_dir() and p.name[:2].isdigit()),
                  key=lambda p: p.name)


def cmd_lesson(args):
    lessons = _lessons()
    if args.number is None:
        say("Уроки (открыть: vcomputer lesson НОМЕР):", sys.stdout)
        for p in lessons:
            title = _first_line(p.joinpath("lesson.md").read_text(encoding="utf-8"))
            say(f"  {title}", sys.stdout)
        return EXIT_OK
    match = [p for p in lessons if int(p.name[:2]) == args.number]
    if not match:
        say(f"Нет урока {args.number}. Список: vcomputer lesson")
        return EXIT_CONFIG
    src = match[0]
    dst = _target_folder() / f"lesson_{args.number:02d}"
    dst.mkdir(exist_ok=True)
    copied = []
    for f in src.iterdir():
        if not f.is_file() or not f.name.endswith((".md", ".py", ".txt")):
            continue                     # __pycache__ и прочее служебное не копируем
        target = dst / f.name
        if target.exists() and not args.force:
            continue
        target.write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
        copied.append(f.name)
    say(f"Урок {args.number} в папке {dst}", sys.stdout)
    for name in copied:
        say(f"  {name}", sys.stdout)
    say(f"Читайте lesson.md, запуск:  vcomputer run {dst.name}/start.py", sys.stdout)
    return EXIT_OK


# --- интерактивное обучение ------------------------------------------------------

def cmd_learn(args):
    from .learning import LearningError, start_learning

    if args.folder:
        folder = Path(args.folder)
    else:
        pc = _target_folder()
        folder = pc / "Обучение"
    try:
        start_learning(folder, track=args.track, open_browser=not args.no_browser,
                       launcher_ready=args.launcher_ready, desktop=args.desktop)
    except (LearningError, OSError, RuntimeError) as e:
        say(f"Не удалось запустить учебный помощник: {e}")
        return EXIT_CONFIG
    return EXIT_OK


def cmd_desktop(args):
    if not sys.platform.startswith("linux"):
        say("Команда desktop install/remove предназначена для Linux.")
        return EXIT_CONFIG
    target = Path(args.file).expanduser().resolve() if args.file else Path.home() / ".local" / "share" / "applications" / "virtualcomputer-learn.desktop"
    if args.action == "remove":
        try:
            target.unlink(missing_ok=True)
            say(f"Ярлык удалён: {target}")
            return EXIT_OK
        except OSError as e:
            say(f"Не удалось удалить ярлык: {e}")
            return EXIT_CONFIG
    workspace = Path(args.workspace).expanduser().resolve() if args.workspace else (_target_folder() / "Обучение").resolve()
    def desktop_arg(value):
        text = str(value).replace("%", "%%").replace("\\", "\\\\").replace('"', '\\"')
        return '"' + text + '"'
    command = " ".join((desktop_arg(sys.executable), "-m", "vcomputer", "learn", "--desktop", desktop_arg(workspace)))
    content = ("[Desktop Entry]\nType=Application\nName=Virtual Computer\n"
               "Comment=Открыть учебный помощник и программы Python\n"
               "Exec=" + command + "\nTerminal=false\nCategories=Education;Development;\n")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_suffix(target.suffix + ".tmp")
        temp.write_text(content, encoding="utf-8")
        temp.chmod(0o600)
        os.replace(temp, target)
        say(f"Ярлык создан: {target}")
        return EXIT_OK
    except OSError as e:
        say(f"Не удалось установить ярлык: {e}")
        return EXIT_CONFIG


def _record_learning_check(task_id, script, project_root, result):
    """Сохранить результат CLI-проверки, если скрипт принадлежит учебному проекту."""
    if not result.get("passed"):
        return False
    from .learning import LearningError, LearningWorkspace

    script_dir = script.parent.resolve()
    for candidate in (project_root, *project_root.parents):
        progress_path = candidate / ".vcomputer" / "progress.json"
        if not progress_path.is_file():
            continue
        try:
            workspace = LearningWorkspace(candidate)
            progress = workspace.load_progress()
            projects = progress.get("projects", {})
            if isinstance(projects, dict):
                for key, rel in projects.items():
                    if not isinstance(key, str) or not isinstance(rel, str):
                        continue
                    track, sep, ident = key.partition(":")
                    if not sep or track not in ("junior", "adult"):
                        continue
                    unit = workspace.units.get(ident)
                    if not unit or task_id not in {unit.get("task"), unit.get("transfer_task")}:
                        continue
                    if (workspace.root / rel).resolve() == script_dir:
                        workspace.record_check(ident, result, track, script)
                        return True
            relative = script_dir.relative_to(candidate.resolve())
            if len(relative.parts) < 3 or relative.parts[0] != "work":
                continue
            track, folder_name = relative.parts[1:3]
            if track not in ("junior", "adult"):
                continue
            ident = folder_name if folder_name in workspace.units else folder_name.split("-", 1)[0]
            unit = workspace.units.get(ident)
            if not unit or task_id not in {unit.get("task"), unit.get("transfer_task")}:
                continue
            if workspace.project_dir(ident, track) != script_dir:
                continue
            workspace.record_check(ident, result, track, script)
            return True
        except (LearningError, OSError, ValueError):
            continue
    return False


def cmd_check(args):
    from .checking import check_task
    from .learning import LearningError

    try:
        cfg_path = _config.find_config()
        if cfg_path is None:
            raise LearningError("Не найден vcomputer.toml. Откройте учебный проект или создайте компьютер командой vcomputer init.")
        root = cfg_path.parent.resolve()
        script = (root / (args.script or _config.load(cfg_path).run_main)).resolve()
        if not script.is_relative_to(root):
            raise LearningError("Файл проверки должен находиться внутри папки компьютера.")
        if args.task_id.startswith("board_"):
            from .learning.laboratory import check_project
            result = check_project(args.task_id, script, _config.load(cfg_path), args.timeout)
        elif args.task_id.startswith("asm_"):
            from .asm_course import check_source
            if script.suffix.lower() != ".asm":
                raise LearningError("Для этого задания нужен файл .asm.")
            if script.stat().st_size > 2 * 1024 * 1024:
                raise LearningError("Размер программы должен быть не больше 2 МиБ.")
            result = check_source(args.task_id, script.read_bytes().decode("utf-8"), args.timeout)
        else:
            if script.suffix.lower() == ".asm":
                raise LearningError("Для этого задания нужен файл Python.")
            result = check_task(args.task_id, script, root, timeout=args.timeout)
    except (LearningError, OSError, subprocess.SubprocessError, _config.ConfigError, ValueError) as e:
        result = {"task_id": args.task_id, "passed": False, "code": EXIT_CONFIG,
                  "message": str(e), "progress_saved": False}
    else:
        result["progress_saved"] = _record_learning_check(args.task_id, script, root, result)
    if args.json:
        say(json.dumps(result, ensure_ascii=False), sys.stdout)
    else:
        say(result.get("message", "Проверка завершилась."),
            sys.stdout if result.get("passed") else sys.stderr)
        if result.get("details"):
            say(result["details"], sys.stderr)
    return int(result.get("code", EXIT_PROGRAM if not result.get("passed") else EXIT_OK))


# --- обмен проектами -------------------------------------------------------------

def _project_message(message, stream=None):
    """Названия и пути из чужого пакета выводим без управляющих символов терминала."""
    say("".join(ch if ch.isprintable() else ascii(ch)[1:-1] for ch in message), stream)


def cmd_pack(args):
    """Сначала показать состав. Создание пакета требует явного имени нового файла."""
    from .project_exchange import ProjectError, pack_folder, preview_folder

    try:
        folder = args.project.expanduser()
        preview = preview_folder(folder)
        optional = {row["path"] for row in preview["files"] if not row["required"]}
        excluded = [Path(name.replace("\\", "/")).as_posix() for name in args.exclude]
        if not set(excluded) <= optional:
            raise ProjectError("В --exclude укажите относительный путь к дополнительному файлу из списка.")
        _project_message(f"Состав пакета «{preview['title']}»", sys.stdout)
        _project_message(f"Файл запуска — {preview['entry']} ({preview['language']}).", sys.stdout)
        if preview.get("isa_version"):
            _project_message(f"Версия набора команд — {preview['isa_version']}.", sys.stdout)
        if preview.get("circuit"):
            _project_message(f"Профиль {preview['device_profile']}. Устройства — "
                             f"{', '.join(preview['required_devices']) or 'нет'}.", sys.stdout)
        _project_message(f"Минимальная версия Virtual Computer — {preview['minimum_vcomputer']}.", sys.stdout)
        for row in preview["files"]:
            if row["path"] in excluded:
                continue
            mark = ", обязательный" if row["required"] else ""
            _project_message(f"  {row['path']} ({row['size']} байт{mark})", sys.stdout)
        if args.output is None:
            say("Это предварительный просмотр. Чтобы сохранить пакет, добавьте --output ИМЯ.vcproject.", sys.stdout)
            return EXIT_OK

        output = args.output.expanduser()
        if output.suffix.casefold() != ".vcproject":
            raise ProjectError("Укажите для --output имя с расширением .vcproject.")
        package = pack_folder(folder, fingerprint=preview["fingerprint"], exclude=excluded)
        try:
            with output.open("xb") as stream:
                stream.write(package)
        except FileExistsError:
            raise ProjectError("Файл пакета уже существует. Выберите другое имя.") from None
    except (OSError, ProjectError, RuntimeError) as error:
        _project_message(f"Не удалось упаковать проект. {error}")
        return EXIT_CONFIG
    _project_message(f"Пакет сохранён в {output}", sys.stdout)
    return EXIT_OK


def cmd_unpack(args):
    """Проверить и распаковать пакет, не исполняя присланный код."""
    from .project_exchange import MAX_PACKAGE_BYTES, ProjectError, unpack_folder

    try:
        package = args.package.expanduser()
        destination = args.directory.expanduser()
        if not package.is_file():
            raise ProjectError("Укажите существующий файл .vcproject.")
        if destination.exists() or destination.is_symlink():
            raise ProjectError("Папка назначения уже существует. Выберите новое имя.")
        with package.open("rb") as stream:
            data = stream.read(MAX_PACKAGE_BYTES + 1)
        if len(data) > MAX_PACKAGE_BYTES:
            raise ProjectError(f"Размер пакета превышает {MAX_PACKAGE_BYTES // (1024 * 1024)} МиБ.")
        project = unpack_folder(data, destination)
    except (OSError, ProjectError, RuntimeError) as error:
        _project_message(f"Не удалось распаковать проект. {error}")
        return EXIT_CONFIG
    _project_message(f"Проект «{project['title']}» распакован в {destination}.", sys.stdout)
    _project_message(f"Файл запуска — {project['entry']} ({project['language']}).", sys.stdout)
    if project.get("isa_version"):
        _project_message(f"Версия набора команд — {project['isa_version']}.", sys.stdout)
    if project.get("circuit"):
        _project_message(f"Профиль {project['device_profile']}. Устройства — "
                         f"{', '.join(project['required_devices']) or 'нет'}.", sys.stdout)
    _project_message(f"Требуется Virtual Computer {project['minimum_vcomputer']} или новее.", sys.stdout)
    say("Программа не запускалась. Перед запуском изучите исходники.", sys.stdout)
    for name in project["files"]:
        if name.casefold().endswith((".py", ".asm")) or name == project.get("circuit"):
            _project_message(f"  {destination / name}", sys.stdout)
    return EXIT_OK


# --- info ------------------------------------------------------------------------

def cmd_info(args):
    out = sys.stdout
    say(f"vcomputer {__version__}, железо версии {HW_VERSION}, Python {sys.version.split()[0]}", out)
    try:
        os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
        import pygame
        kind = "pygame-ce" if getattr(pygame, "IS_CE", False) else "pygame (классический — лучше pygame-ce в отдельном venv)"
        say(f"Графика: {kind} {pygame.version.ver}", out)
    except ImportError:
        say("Графика: pygame не установлен", out)
    path = _config.find_config()
    if path is None:
        say("vcomputer.toml не найден (будут настройки по умолчанию; создать: vcomputer init)", out)
    else:
        say(f"Настройки: {path}", out)
    try:
        cfg = _config.load(path) if path else _config.Config()
    except _config.ConfigError as e:
        say(f"Ошибка настроек: {e}", out)
        return EXIT_CONFIG
    say(f"  режим {MODE_NAMES[cfg.mode]}, {cfg.width}x{cfg.height}, шрифт {cfg.font}, "
        f"масштаб {cfg.scale}, fps {cfg.fps}", out)
    say(f"  диск: {cfg.disk_root}, звук: {'включён' if cfg.sound else 'выключен'}", out)
    say("Память (5 МиБ): регистры 0x000000, палитра 0x000100, шрифты 0x010000, "
        "PCM 0x018000, ОЗУ 0x020000, страницы 0x100000 и 0x300000", out)
    say("Разрешения: " + ", ".join(f"{w}x{h}" for w, h in SIZES), out)
    return EXIT_OK


# --- doctor & pilot --------------------------------------------------------------

def _default_learning_root():
    return (_target_folder() / "Обучение").resolve()


def cmd_doctor(args):
    """Самодиагностика окружения, зависимостей, ресурсов курса и рабочей папки."""
    checks = []

    def add(name, ok, detail):
        checks.append({"name": name, "ok": bool(ok), "detail": str(detail)})

    py_ver = sys.version.split()[0]
    add("python", sys.version_info >= (3, 10), f"Python {py_ver} ({sys.executable})")

    try:
        os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
        import pygame
        is_ce = bool(getattr(pygame, "IS_CE", False))
        add("pygame", True, f"{'pygame-ce' if is_ce else 'pygame'} {pygame.version.ver}")
    except Exception as exc:  # noqa: BLE001
        add("pygame", False, f"не удалось импортировать pygame: {exc}")

    try:
        import markdown
        add("markdown", True, f"Markdown {getattr(markdown, '__version__', 'ok')}")
    except Exception as exc:  # noqa: BLE001
        add("markdown", False, f"не удалось импортировать markdown: {exc}")

    try:
        from .learning.catalog import _catalog, _quizzes
        from .lesson_markup import load_glossary
        _, units = _catalog()
        quizzes = _quizzes()
        glossary = load_glossary()
        add(
            "course_resources",
            len(units) == 29 and len(quizzes) == 29 and len(glossary) >= 20,
            f"блоков: {len(units)}, квизов: {len(quizzes)}, терминов глоссария: {len(glossary)}",
        )
    except Exception as exc:  # noqa: BLE001
        add("course_resources", False, f"ошибка ресурсов курса: {exc}")

    workspace = Path(args.folder).expanduser().resolve() if args.folder else _default_learning_root()
    try:
        probe_dir = workspace if workspace.is_dir() else workspace.parent
        probe_dir.mkdir(parents=True, exist_ok=True)
        probe = probe_dir / ".vcomputer-doctor-probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        add("workspace_writable", True, str(workspace))
    except OSError as exc:
        add("workspace_writable", False, f"{workspace}: {exc}")

    all_ok = all(item["ok"] for item in checks)
    payload = {
        "ok": all_ok,
        "version": __version__,
        "hw_version": HW_VERSION,
        "platform": sys.platform,
        "checks": checks,
    }
    if args.json:
        say(json.dumps(payload, ensure_ascii=False, indent=2), sys.stdout)
    else:
        say(f"Virtual Computer {__version__} — диагностика окружения", sys.stdout)
        for item in checks:
            mark = "OK  " if item["ok"] else "FAIL"
            say(f"  [{mark}] {item['name']}: {item['detail']}", sys.stdout)
        say("Итог: окружение готово." if all_ok else "Итог: обнаружены проблемы.", sys.stdout)
    return EXIT_OK if all_ok else EXIT_CONFIG


def cmd_pilot(args):
    """Сводка или обезличенный экспорт локального журнала пилота."""
    from .activity import ActivityJournal

    workspace = Path(args.folder).expanduser().resolve() if args.folder else _default_learning_root()
    journal_path = workspace / ".vcomputer" / "activity.jsonl"
    journal = ActivityJournal(journal_path)
    if args.pilot_action == "summary":
        summary = journal.summary()
        summary["event_count"] = journal.count()
        summary["workspace"] = str(workspace)
        if args.json:
            say(json.dumps(summary, ensure_ascii=False, indent=2), sys.stdout)
        else:
            say(f"Папка: {workspace}", sys.stdout)
            say(f"Событий в журнале: {summary['event_count']}", sys.stdout)
            say(
                f"Уроки открыты: {summary['lesson_openings']}, портфолио: {summary['portfolio_openings']}, "
                f"активное время: {summary['active_seconds']} с, подсказок: {summary['hints']}, "
                f"проверок: {summary['checks_passed']} пройдено / {summary['checks_failed']} не пройдено, "
                f"достижений: {summary['achievements']}",
                sys.stdout,
            )
        return EXIT_OK
    exported = journal.export()
    text = json.dumps(exported, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        out_path = Path(args.output).expanduser().resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
        say(f"Обезличенный журнал сохранён в {out_path}", sys.stdout)
    else:
        say(text.rstrip("\n"), sys.stdout)
    return EXIT_OK


# --- main --------------------------------------------------------------------------

def build_parser():
    p = argparse.ArgumentParser(
        prog="vcomputer",
        description="Учебный виртуальный компьютер.",
    )
    p.add_argument("--version", action="version",
                   version=f"vcomputer {__version__} (железо {HW_VERSION})")
    sub = p.add_subparsers(dest="command", metavar="команда")

    pi = sub.add_parser("init", help="создать новый компьютер в папке")
    pi.add_argument("folder", nargs="?", help="папка (по умолчанию текущая)")
    pi.add_argument("--mode", default="text", help="text, gfx или rgb (по умолчанию text)")
    pi.add_argument("--size", default="320x240", help="разрешение, например 640x480")
    pi.add_argument("--name", help="имя компьютера")
    pi.add_argument("--force", action="store_true", help="перезаписать существующие файлы")
    pi.set_defaults(func=cmd_init)

    pr = sub.add_parser("run", help="включить компьютер и выполнить программу")
    pr.add_argument("script", nargs="?", help="программа (по умолчанию [run] main из vcomputer.toml)")
    pr.add_argument("args", nargs=argparse.REMAINDER, help="аргументы программы")
    pr.add_argument("--mode", help="text, gfx или rgb")
    pr.add_argument("--size", help="разрешение, например 640x480")
    pr.add_argument("--scale", help="масштаб окна: auto или 1-32")
    pr.add_argument("--no-sound", action="store_true", help="без звука")
    pr.add_argument("--fullscreen", action="store_true", help="полноэкранный режим")
    pr.add_argument("--exit", action="store_true", help="закрыть окно сразу после конца программы")
    pr.set_defaults(func=cmd_run)

    pe = sub.add_parser("examples", help="встроенные примеры")
    pe.add_argument("--copy", metavar="ИМЯ", help="скопировать пример в папку компьютера")
    pe.add_argument("--force", action="store_true", help="перезаписать существующий файл")
    pe.set_defaults(func=cmd_examples)

    pl = sub.add_parser("lesson", help="уроки")
    pl.add_argument("number", nargs="?", type=int, help="номер урока")
    pl.add_argument("--force", action="store_true", help="перезаписать файлы урока")
    pl.set_defaults(func=cmd_lesson)

    plearn = sub.add_parser("learn", help="локальный учебный помощник в браузере")
    plearn.add_argument("folder", nargs="?", help="папка ученика (по умолчанию: Обучение рядом с компьютером)")
    plearn.add_argument("--track", choices=("junior", "adult"), help="маршрут: junior или adult")
    plearn.add_argument("--no-browser", action="store_true", help="не открывать браузер автоматически")
    plearn.add_argument("--launcher-ready", action="store_true", help=argparse.SUPPRESS)
    plearn.add_argument("--desktop", action="store_true", help="запуск для графического ярлыка Linux с повторным открытием страницы")
    plearn.set_defaults(func=cmd_learn)

    pdesktop = sub.add_parser("desktop", help="установить или удалить ярлык Linux")
    pdesktop.add_argument("action", choices=("install", "remove"))
    pdesktop.add_argument("--workspace", help="папка работ для ярлыка")
    pdesktop.add_argument("--file", help=argparse.SUPPRESS)
    pdesktop.set_defaults(func=cmd_desktop)

    pcheck = sub.add_parser("check", help="проверить решение учебного задания")
    pcheck.add_argument("task_id", help="идентификатор задания, указанный в уроке")
    pcheck.add_argument("--script", help="файл ученика .py или .asm (по умолчанию [run].main)")
    pcheck.add_argument("--timeout", type=float, default=15, help="ограничение времени проверки в секундах")
    pcheck.add_argument("--json", action="store_true", help="вывести структурированный результат JSON")
    pcheck.set_defaults(func=cmd_check)

    pack = sub.add_parser("pack", help="показать состав проекта или сохранить пакет .vcproject")
    pack.add_argument("project", metavar="PROJECT", type=Path, help="папка проекта Python или ассемблера")
    pack.add_argument("--output", metavar="FILE", type=Path, help="новый файл с расширением .vcproject")
    pack.add_argument("--exclude", metavar="RELATIVE", action="append", default=[],
                      help="пропустить дополнительный файл по относительному пути, можно повторять")
    pack.set_defaults(func=cmd_pack)

    unpack = sub.add_parser("unpack", help="распаковать проект в новую папку без запуска кода")
    unpack.add_argument("package", metavar="PACKAGE", type=Path, help="файл .vcproject")
    unpack.add_argument("directory", metavar="DIRECTORY", type=Path, help="имя новой папки")
    unpack.set_defaults(func=cmd_unpack)

    pn = sub.add_parser("info", help="настройки и сведения о компьютере")
    pn.set_defaults(func=cmd_info)

    pdoc = sub.add_parser("doctor", help="проверить окружение, зависимости и ресурсы курса")
    pdoc.add_argument("folder", nargs="?", help="папка ученика для проверки прав записи")
    pdoc.add_argument("--json", action="store_true", help="вывести отчёт в формате JSON")
    pdoc.set_defaults(func=cmd_doctor)

    ppilot = sub.add_parser("pilot", help="сводка и экспорт локального журнала пилота")
    ppilot.add_argument("pilot_action", choices=("summary", "export"), help="summary или export")
    ppilot.add_argument("folder", nargs="?", help="папка ученика (по умолчанию: Обучение)")
    ppilot.add_argument("--json", action="store_true", help="вывести сводку в формате JSON")
    ppilot.add_argument("--output", help="файл для сохранения экспортированного журнала")
    ppilot.set_defaults(func=cmd_pilot)
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return EXIT_OK
    if args.command == "run":
        args.cwd = os.getcwd()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
