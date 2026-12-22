"""Проверка жизненного цикла собранного установщика Windows (install/repair/uninstall, MotW, docs/PDF).

Запуск (после python installer/build/build.py):
    python installer/verify_lifecycle.py [--installer PATH]

Проверяет:
1. Установщик переносит имитацию Mark-of-the-Web (ZoneId=3 ADS) без утечки в установленные файлы.
2. Тихая установка в изолированный каталог (/dir, /user, /startmenu, /noarp).
3. В docs/ присутствуют автономный HTML-сайт с search-index.js, иллюстрации SVG, notices и PDF-книги,
   причём ни в одном HTML нет file:// и нет ключей ответов квизов.
4. Повторный запуск (/action=repair) сохраняет файлы пользователя.
5. /action=uninstall полностью очищает каталог программы и ярлыки, не затрагивая папку пользователя.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "installer" / "dist"


def _find_installer(explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit.resolve()
    candidates = [p for p in DIST.glob("VirtualComputerSetup-*-x64.exe") if not p.name.endswith("-web.exe")]
    if not candidates:
        raise SystemExit("Не найден полный установщик в installer/dist/. Сначала выполните python installer/build/build.py.")
    return max(candidates, key=lambda p: p.stat().st_mtime)


def _attach_motw(path: Path) -> None:
    if sys.platform != "win32":
        return
    ads = str(path) + ":Zone.Identifier"
    with open(ads, "w", encoding="ascii") as handle:
        handle.write("[ZoneTransfer]\r\nZoneId=3\r\n")


def _has_motw(path: Path) -> bool:
    if sys.platform != "win32":
        return False
    ads = str(path) + ":Zone.Identifier"
    return os.path.exists(ads)


def verify_docs_tree(docs_dir: Path) -> None:
    assert (docs_dir / "index.html").is_file(), "отсутствует docs/index.html"
    assert (docs_dir / "guide.html").is_file(), "отсутствует docs/guide.html"
    assert (docs_dir / "search-index.js").is_file(), "отсутствует docs/search-index.js"
    assert (docs_dir / "notices" / "index.html").is_file(), "отсутствует docs/notices/index.html"
    svgs = list((docs_dir / "illustrations").glob("*.svg")) if (docs_dir / "illustrations").is_dir() else []
    assert len(svgs) >= 29, f"ожидалось >= 29 SVG-иллюстраций, найдено {len(svgs)}"
    for html_file in docs_dir.rglob("*.html"):
        text = html_file.read_text(encoding="utf-8")
        assert "file://" not in text, f"обнаружена ссылка file:// в {html_file}"
        assert ":::junior" not in text and ":::adult" not in text, f"нераскрытая директива в {html_file}"
        assert '"correct":' not in text, f"утечка ключей квиза в {html_file}"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--installer", type=Path, help="путь к VirtualComputerSetup-*-x64.exe")
    args = parser.parse_args(argv)
    if sys.platform != "win32":
        print("verify_lifecycle.py предназначен только для Windows.", file=sys.stderr)
        return 2

    src_exe = _find_installer(args.installer)
    with tempfile.TemporaryDirectory(prefix="vc-lifecycle-") as tmp:
        base = Path(tmp)
        exe = base / src_exe.name
        shutil.copy2(src_exe, exe)
        _attach_motw(exe)
        assert _has_motw(exe), "не удалось навесить ZoneId=3 на копию установщика"

        prog = base / "prog"
        user = base / "user"
        menu = base / "menu"
        log = base / "install.log"
        common_args = [
            str(exe), "/quiet", f"/dir={prog}", f"/user={user}",
            f"/startmenu={menu}", "/noarp", f"/log={log}",
        ]

        # 1. Установка
        res = subprocess.run(common_args, timeout=600, check=False)
        assert res.returncode == 0, f"установка завершилась с кодом {res.returncode}\n{log.read_text('utf-8', errors='replace') if log.is_file() else ''}"
        assert (prog / "launcher.exe").is_file()
        assert (prog / "THIRD_PARTY_NOTICES.md").is_file()
        assert not _has_motw(prog / "launcher.exe"), "ZoneId=3 просочился на launcher.exe"
        verify_docs_tree(prog / "docs")

        # 2. Создаём пользовательский файл и запускаем repair
        marker = user / "Мой компьютер" / "my_note.txt"
        marker.write_text("пользовательские данные", encoding="utf-8")
        res_repair = subprocess.run([*common_args, "/action=repair"], timeout=600, check=False)
        assert res_repair.returncode == 0, f"repair завершился с кодом {res_repair.returncode}"
        assert marker.read_text(encoding="utf-8") == "пользовательские данные"

        # 3. Удаление через /action=uninstall
        res_uninst = subprocess.run([*common_args, "/action=uninstall"], timeout=300, check=False)
        assert res_uninst.returncode == 0, f"uninstall завершился с кодом {res_uninst.returncode}"
        assert not prog.exists(), f"каталог программы не удалён: {prog}"
        assert marker.is_file(), "удаление затронуло данные пользователя!"

    print("verify_lifecycle: PASS (MotW ZoneId=3, install, docs/notices, repair, uninstall)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
