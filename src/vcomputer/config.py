"""Настройки компьютера: vcomputer.toml, значения по умолчанию, переменные VCOMPUTER_*."""

import os
import json
from dataclasses import dataclass, field, replace
from pathlib import Path

from .memmap import DEFAULT_SIZE, MAX_SIDE, MIN_SIDE, MODE_NAMES, PAGE_SIZE

try:  # Python 3.11+
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10
    import tomli as tomllib

CONFIG_NAME = "vcomputer.toml"
MODE_BY_NAME = {name: num for num, name in MODE_NAMES.items()}


class ConfigError(Exception):
    """Ошибка в vcomputer.toml или параметрах запуска."""


@dataclass
class Config:
    name: str = "Мой компьютер"
    mode: int = 0
    width: int = DEFAULT_SIZE[0]
    height: int = DEFAULT_SIZE[1]
    font: object = "auto"          # "auto", 8 или 16
    scale: object = "auto"         # "auto" или 1–32
    fullscreen: bool = False
    warn_slow: bool = True
    fps: int = 60
    threaded: bool = True
    disk_root: str = "disk"
    max_file_kib: int = 1024
    max_total_kib: int = 16384
    max_files: int = 256
    sound: bool = True
    volume: int = 200
    run_main: str = "main.py"
    isa: int = 1
    circuit: dict | None = None
    path: Path = None              # где найден vcomputer.toml (None — не найден)
    root: Path = field(default_factory=Path.cwd)   # папка компьютера
    exit_on_end: bool = False
    max_frames: int = 0            # 0 — без ограничения (для тестов)

    def with_overrides(self, **kw):
        return replace(self, **{k: v for k, v in kw.items() if v is not None})


def find_config(start=None):
    """Ищет vcomputer.toml в папке start и выше (как git ищет .git)."""
    here = Path(start or Path.cwd()).resolve()
    for folder in (here, *here.parents):
        candidate = folder / CONFIG_NAME
        if candidate.is_file():
            return candidate
    return None


def parse_mode(value):
    if isinstance(value, int) and not isinstance(value, bool) and value in MODE_NAMES:
        return value
    if isinstance(value, str) and value.lower() in MODE_BY_NAME:
        return MODE_BY_NAME[value.lower()]
    raise ConfigError(f"Неизвестный режим {value!r}: допустимо text, gfx или rgb")


def parse_size(value):
    """'640x480' -> (640, 480)."""
    try:
        w, h = str(value).lower().replace("×", "x").split("x")
        return int(w), int(h)
    except ValueError:
        raise ConfigError(f"Размер {value!r} нужно записать как ШИРИНАxВЫСОТА, например 640x480") from None


def check_size(width, height):
    """Сообщение об ошибке или None, если размер допустим."""
    for side, what in ((width, "Ширина"), (height, "Высота")):
        if not isinstance(side, int) or isinstance(side, bool):
            return f"{what} должна быть целым числом"
        if side % 8 or not MIN_SIDE <= side <= MAX_SIDE:
            return f"{what} {side} недопустима: нужно кратное 8 число от {MIN_SIDE} до {MAX_SIDE}"
    if width * height > PAGE_SIZE:
        return f"Режим {width}×{height} не помещается в видеостраницу ({PAGE_SIZE} байт)"
    return None


def _parse_scale(value):
    if value == "auto":
        return "auto"
    try:
        v = int(value)
    except (TypeError, ValueError):
        raise ConfigError(f"Масштаб {value!r}: допустимо auto или целое число 1–32") from None
    if not 1 <= v <= 32:
        raise ConfigError(f"Масштаб {v}: допустимо от 1 до 32")
    return v


def _parse_font(value):
    if value == "auto":
        return "auto"
    if value in (8, 16, "8", "16"):
        return int(value)
    raise ConfigError(f"Шрифт {value!r}: допустимо auto, 8 или 16")


def _bool(value, what):
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.lower() in ("1", "true", "yes", "on"):
        return True
    if isinstance(value, str) and value.lower() in ("0", "false", "no", "off", ""):
        return False
    raise ConfigError(f"{what}: нужно true или false, а получено {value!r}")


def load(path=None):
    """Читает настройки. path=None — искать vcomputer.toml от текущей папки вверх."""
    cfg = Config()
    if path is None:
        env_path = os.environ.get("VCOMPUTER_CONFIG")
        path = Path(env_path) if env_path else find_config()
    if path is not None:
        path = Path(path).resolve()
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except OSError as e:
            raise ConfigError(f"Не удалось прочитать {path}: {e}") from None
        except tomllib.TOMLDecodeError as e:
            raise ConfigError(f"Ошибка в {path.name}: {e}") from None
        cfg.path = path
        cfg.root = path.parent
        _apply_toml(cfg, data)
    _apply_env(cfg)
    if cfg.circuit is not None:
        # Программа и устройства лаборатории используют единые границы такта.
        cfg.threaded = False
    err = check_size(cfg.width, cfg.height)
    if err:
        raise ConfigError(err)
    return cfg


def _apply_toml(cfg, data):
    comp = data.get("computer", {})
    if "name" in comp:
        cfg.name = str(comp["name"])
    if "mode" in comp:
        cfg.mode = parse_mode(comp["mode"])
    if "width" in comp:
        cfg.width = comp["width"]
    if "height" in comp:
        cfg.height = comp["height"]
    if "font" in comp:
        cfg.font = _parse_font(comp["font"])
    if "scale" in comp:
        cfg.scale = _parse_scale(comp["scale"])
    if "fullscreen" in comp:
        cfg.fullscreen = _bool(comp["fullscreen"], "fullscreen")
    if "warn_slow" in comp:
        cfg.warn_slow = _bool(comp["warn_slow"], "warn_slow")
    if "fps" in comp:
        cfg.fps = int(comp["fps"])
        if not 1 <= cfg.fps <= 240:
            raise ConfigError("fps: допустимо от 1 до 240")
    if "threaded" in comp:
        cfg.threaded = _bool(comp["threaded"], "threaded")
    disk = data.get("disk", {})
    cfg.disk_root = str(disk.get("root", cfg.disk_root))
    cfg.max_file_kib = int(disk.get("max_file_kib", cfg.max_file_kib))
    cfg.max_total_kib = int(disk.get("max_total_kib", cfg.max_total_kib))
    cfg.max_files = int(disk.get("max_files", cfg.max_files))
    sound = data.get("sound", {})
    if "enabled" in sound:
        cfg.sound = _bool(sound["enabled"], "sound.enabled")
    if "volume" in sound:
        cfg.volume = int(sound["volume"])
        if not 0 <= cfg.volume <= 255:
            raise ConfigError("sound.volume: допустимо от 0 до 255")
    run = data.get("run", {})
    cfg.run_main = str(run.get("main", cfg.run_main))
    cfg.isa = run.get("isa", 1)
    if "lab" in data:
        lab = data["lab"]
        if not isinstance(lab, dict) or lab.get("profile") != 3 or lab.get("circuit") != "circuit.json":
            raise ConfigError("Для лаборатории укажите profile = 3 и circuit = \"circuit.json\" в [lab].")
        path = cfg.root / "circuit.json"
        try:
            if path.resolve().parent != cfg.root or path.stat().st_size > 256 * 1024:
                raise ConfigError("Схема должна находиться в папке проекта и занимать до 256 КиБ.")
            cfg.circuit = json.loads(path.read_text(encoding="utf-8-sig"))
            from .lab import validate_circuit
            validate_circuit(cfg.circuit)
        except (OSError, ValueError, RecursionError) as exc:
            raise ConfigError(f"Проверьте circuit.json. {exc}") from None
    if type(cfg.isa) is not int or cfg.isa < 1:
        raise ConfigError("Версия набора команд [run].isa должна быть положительным целым числом.")


def _apply_env(cfg):
    env = os.environ
    if env.get("VCOMPUTER_MODE"):
        cfg.mode = parse_mode(env["VCOMPUTER_MODE"])
    if env.get("VCOMPUTER_SIZE"):
        cfg.width, cfg.height = parse_size(env["VCOMPUTER_SIZE"])
    if env.get("VCOMPUTER_SCALE"):
        cfg.scale = _parse_scale(env["VCOMPUTER_SCALE"])
    if env.get("VCOMPUTER_FONT"):
        cfg.font = _parse_font(env["VCOMPUTER_FONT"])
    if env.get("VCOMPUTER_FULLSCREEN"):
        cfg.fullscreen = _bool(env["VCOMPUTER_FULLSCREEN"], "VCOMPUTER_FULLSCREEN")
    if env.get("VCOMPUTER_NO_SOUND"):
        cfg.sound = not _bool(env["VCOMPUTER_NO_SOUND"], "VCOMPUTER_NO_SOUND")
    if env.get("VCOMPUTER_THREADED"):
        cfg.threaded = _bool(env["VCOMPUTER_THREADED"], "VCOMPUTER_THREADED")
    if env.get("VCOMPUTER_EXIT"):
        cfg.exit_on_end = _bool(env["VCOMPUTER_EXIT"], "VCOMPUTER_EXIT")
    if env.get("VCOMPUTER_MAX_FRAMES"):
        try:
            cfg.max_frames = int(env["VCOMPUTER_MAX_FRAMES"])
        except ValueError:
            raise ConfigError("VCOMPUTER_MAX_FRAMES должно быть целым числом") from None
    if env.get("VCOMPUTER_WARN_SLOW"):
        cfg.warn_slow = _bool(env["VCOMPUTER_WARN_SLOW"], "VCOMPUTER_WARN_SLOW")
