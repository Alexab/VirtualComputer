"""Команда vcomputer: init, run, info, --version."""

import argparse
import os
import runpy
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

    pn = sub.add_parser("info", help="настройки и сведения о компьютере")
    pn.set_defaults(func=cmd_info)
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
