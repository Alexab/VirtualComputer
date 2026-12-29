"""Проверка переноса своего тестового .vcproject между двумя установками.

На первой машине запустите python -I project_transfer.py send one.vcproject.
На второй выполните python -I project_transfer.py receive one.vcproject.
Для обратного направления создайте на второй машине новый пакет.
"""

import argparse
import hashlib
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

from vcomputer import __version__
from vcomputer.project_exchange import ProjectPortfolio, SCHEMA_VERSION


TITLE = "Мой первый экран"
ASSET = "assets/цвет экрана.txt"
PROGRAM = """from pathlib import Path
import vcomputer as vc
vc.start(threaded=False)
color = int(Path('assets/цвет экрана.txt').read_text(encoding='utf-8'))
vc.put_char(2, 1, 'Ж', color)
print(vc.char_at(2, 1), vc.mem[vc.VIDEO0 + (vc.cols() + 2) * 4 + 2])
"""


def send(portfolio, target):
    item = portfolio.create(TITLE, "Обмен между двумя установками", ["текстовый экран"])
    folder = portfolio.folder(item["id"])
    (folder / "main.py").write_text(PROGRAM, encoding="utf-8")
    (folder / "assets").mkdir()
    (folder / ASSET).write_bytes(b"11")
    for path in (".env", "private.txt", "disk/save.txt", ".vcomputer/progress.json"):
        filename = folder / path
        filename.parent.mkdir(exist_ok=True)
        filename.write_bytes(b"local only")
    _, package = portfolio.export(item["id"])
    with target.open("xb") as stream:
        stream.write(package)
    return package


def receive(portfolio, source):
    package = source.read_bytes()
    folders = []
    for _ in range(2):
        project = portfolio.import_archive(package)
        folder = portfolio.folder(project["id"])
        if project["title"] != TITLE or folder in folders:
            raise ValueError("Повторный импорт должен сохранить название и создать новую папку.")
        folders.append(folder)
        names = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
        if names != {"main.py", "vcomputer.toml", "project.json", "README.md", ASSET}:
            raise ValueError(f"Неожиданный состав проекта {sorted(names)}")
        # Никогда не исполнять присланный код. Пробу запускаем со своим известным
        # текстом, только после сравнения программы и ресурса в обеих копиях.
        if (folder / "main.py").read_text(encoding="utf-8") != PROGRAM or (folder / ASSET).read_bytes() != b"11":
            raise ValueError("Программа или ресурс отличаются от контрольных.")
    env = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy",
               VCOMPUTER_EXIT="1", VCOMPUTER_NO_SOUND="1", PYGAME_HIDE_SUPPORT_PROMPT="1")
    with tempfile.TemporaryDirectory() as test:
        root = Path(test)
        (root / "assets").mkdir()
        (root / ASSET).write_bytes((folders[0] / ASSET).read_bytes())
        (root / "main.py").write_text(PROGRAM, encoding="utf-8")
        result = subprocess.run([sys.executable, "-I", "-X", "utf8", "main.py"], cwd=root,
                                capture_output=True, encoding="utf-8", env=env, timeout=30, check=False)
        if result.returncode or result.stdout.strip() != "Ж 11":
            raise RuntimeError(result.stderr or result.stdout)
    return package


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["send", "receive"])
    parser.add_argument("package", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="vc-transfer-") as directory:
        root = Path(directory) / "Учебная папка"
        portfolio = ProjectPortfolio(root, root / ".vcomputer")
        action = send if args.action == "send" else receive
        package = action(portfolio, args.package)
    print(platform.system(), platform.python_version(), "vcomputer", __version__,
          "format", SCHEMA_VERSION, args.action, hashlib.sha256(package).hexdigest(), "OK")


if __name__ == "__main__":
    main()
