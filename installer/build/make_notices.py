"""Collect THIRD_PARTY_NOTICES.md and wheel-distributed licenses into offline docs."""

from __future__ import annotations

import hashlib
import html
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

from common import CACHE, ROOT, say

NOTICE_SOURCE = ROOT / "THIRD_PARTY_NOTICES.md"


def _license_paths(names: list[str]) -> list[str]:
    result = []
    for name in names:
        if name.endswith("/"):
            continue
        parts = name.split("/")
        license_dir = next((i for i, part in enumerate(parts) if part.endswith(".dist-info")), -1)
        if license_dir < 0:
            continue
        leaf = parts[-1].casefold()
        in_license_dir = "licenses" in [part.casefold() for part in parts[license_dir + 1:-1]]
        named_license = leaf.startswith(("license", "copying", "notice", "copyright"))
        if in_license_dir or named_license:
            result.append(name)
    return result


def _safe_package(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._+-]+", "_", value)


def _safe_relative(name: str) -> None:
    path = Path(name)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
        raise ValueError(f"unsafe relative path in wheel: {name!r}")


def build_notices(docs_dir: Path, wheel_dirs: tuple[Path, ...] = (CACHE,)) -> dict:
    if not NOTICE_SOURCE.is_file():
        raise FileNotFoundError(NOTICE_SOURCE)
    target = docs_dir / "notices"
    shutil.rmtree(target, ignore_errors=True)
    licenses_dir = target / "licenses"
    licenses_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(NOTICE_SOURCE, target / "THIRD_PARTY_NOTICES.md")

    entries = []
    seen_wheels = set()
    for wheel_dir in wheel_dirs:
        if not wheel_dir.is_dir():
            continue
        for wheel in sorted(wheel_dir.glob("*.whl"), key=lambda path: path.name.casefold()):
            if wheel.name in seen_wheels:
                continue
            seen_wheels.add(wheel.name)
            with zipfile.ZipFile(wheel) as archive:
                for name in _license_paths(archive.namelist()):
                    _safe_relative(name)
                    relative = Path("licenses") / _safe_package(wheel.stem) / Path(*name.split("/"))
                    _safe_relative(relative.as_posix())
                    destination = target / relative
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    payload = archive.read(name)
                    destination.write_bytes(payload)
                    entries.append({
                        "wheel": wheel.name,
                        "file": relative.as_posix(),
                        "sha256": hashlib.sha256(payload).hexdigest(),
                        "bytes": len(payload),
                    })

    (target / "licenses.json").write_text(
        json.dumps({"schema_version": 1, "licenses": entries}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    links = "\n".join(
        f'<li><a href="{html.escape(entry["file"], quote=True)}">'
        f'{html.escape(entry["wheel"])} — {html.escape(Path(entry["file"]).name)}</a></li>'
        for entry in entries
    ) or "<li>Лицензии встроенных колёс будут добавлены при полной сборке установщика.</li>"
    (target / "index.html").write_text(
        '<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        "<title>Сторонние лицензии — Virtual Computer</title>"
        "<style>body{font:16px/1.55 'Segoe UI',system-ui,sans-serif;max-width:900px;margin:36px auto;padding:0 20px;color:#202a35}"
        "a{color:#1768b2}li{margin:5px 0}</style><body><h1>Сторонние лицензии Virtual Computer</h1>"
        '<p><a href="../index.html">К документации</a> · '
        '<a href="THIRD_PARTY_NOTICES.md">Сводка THIRD_PARTY_NOTICES.md</a></p>'
        "<p>Лицензионные файлы извлечены из закреплённых колёс комплекта.</p>"
        f"<ul>{links}</ul></body></html>\n",
        encoding="utf-8",
    )
    landing = docs_dir / "index.html"
    if landing.is_file():
        text = landing.read_text(encoding="utf-8")
        marker = '<a href="notices/index.html">Лицензии</a>'
        if marker not in text and "</nav>" in text:
            text = text.replace("</nav>", f" · {marker}</nav>", 1)
            landing.write_text(text, encoding="utf-8")
    say(f"Лицензии: {len(entries)} файлов из колёс -> {target}")
    return {"license_files": len(entries), "notice_file": "notices/THIRD_PARTY_NOTICES.md"}


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if len(argv) != 1:
        print("usage: make_notices.py DOCS_DIR")
        return 2
    build_notices(Path(argv[0]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
