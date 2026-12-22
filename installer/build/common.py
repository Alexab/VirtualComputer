"""Общие пути и чтение payload.toml для скриптов сборки установщика."""

import hashlib
import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib

ROOT = Path(__file__).resolve().parents[2]          # корень репозитория
INSTALLER = ROOT / "installer"
CACHE = INSTALLER / ".cache"                        # скачанные артефакты (не в git)
WORK = INSTALLER / ".cache" / "work"                # промежуточные файлы сборки
DIST = INSTALLER / "dist"                           # готовые установщики (не в git)


def load_manifest():
    with open(INSTALLER / "payload.toml", "rb") as f:
        return tomllib.load(f)


def artifacts(manifest):
    """Все тяжёлые артефакты: переносимый Python, колёса и VC++ Redistributable."""
    py = dict(manifest["python"], kind="python")
    items = [py]
    for w in manifest["wheels"]:
        items.append(dict(w, kind="wheel", mirror=w.get("mirror", w["file"])))
    if "vcredist" in manifest:
        vc = dict(manifest["vcredist"], kind="vcredist")
        vc.setdefault("mirror", vc["file"])
        items.append(vc)
    return items


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def say(*args):
    print(*args, flush=True)


def fail(message):
    print(f"ОШИБКА: {message}", file=sys.stderr, flush=True)
    raise SystemExit(1)
