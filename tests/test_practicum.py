"""Автономный практикум. Эти тесты не взаимодействуют с физической платой."""

import subprocess
import sys
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from vcomputer.learning import practicum


def test_offline_materials_and_download_are_self_contained(tmp_path):
    _, text, _ = practicum.resource("/docs/board.html")
    assert text.count("<details>") >= 5
    for path in ("/docs/board-run.html", "/docs/board.zip", *practicum.SCRIPTS):
        assert f'href="{path}"' in text
    assert 'href="/docs/board.html"' in practicum.resource("/docs/board-run.html")[1]
    assert practicum.resource("/docs/board/other.py") is None
    assert practicum.resource("/docs/board/../guide.md") is None
    _, kit, _ = practicum.resource("/docs/board.zip")
    with ZipFile(BytesIO(kit)) as archive:
        assert set(archive.namelist()) == set(practicum.PAGES.values()) | set(practicum.SCRIPTS.values())
        for item in archive.namelist():
            path = Path(__file__).resolve().parents[1] / item
            assert archive.read(item).decode().splitlines() == path.read_text(encoding="utf-8").splitlines()
        archive.extractall(tmp_path)
    folder = tmp_path / "examples/board"

    def run(*args, expected=0):
        proc = subprocess.run([sys.executable, "-I", "-X", "utf8", "test_logic.py", *args],
                              check=False, capture_output=True, timeout=30, cwd=folder)
        assert proc.returncode == expected, (proc.stdout, proc.stderr)
        return proc.stdout.decode("utf-8")

    run()
    run("--prepare", "Моя работа")
    run("--prepare", "Моя работа", expected=1)
    for name in ("button.py", "timer.py"):
        copy = Path("Моя работа") / name
        assert (folder / copy).read_bytes() == (folder / name).read_bytes()
        run("--check", copy, expected=1)
