"""Проверка жизненного цикла собранного установщика Windows (install/repair/uninstall, MotW, docs/PDF).

Запуск (после python installer/build/build.py):
    python installer/verify_lifecycle.py [--installer PATH] [--previous PATH]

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
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "installer" / "dist"

# Этот файл переносят отдельно от репозитория. Список сверяется с tools/course_inventory.py.
REQUIRED_UNIT_IDS = frozenset({
    "python_01_start", "python_02_values", "python_03_conditions",
    "python_04_loops", "python_05_functions", "python_06_lists",
    "lesson_01_memory", "lesson_02_symbols", "lesson_03_console",
    "lesson_04_pixel", "lesson_05_palette", "lesson_06_functions",
    "lesson_07_shapes", "lesson_08_sprites", "lesson_09_animation",
    "lesson_10_pages", "lesson_11_keyboard", "lesson_12_mouse",
    "lesson_13_sound", "lesson_14_game", "lesson_15_font",
    "lesson_16_files", "lesson_17_project", "lab_01_line",
    "lab_02_ring_buffer", "lab_03_rle", "lab_04_time_step",
    "lab_05_pcm", "lab_06_vm",
})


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
    for book in ("VirtualComputer-User-Guide-ru.pdf", "VirtualComputer-Learn-ru.pdf"):
        with (docs_dir / book).open("rb") as stream:
            assert stream.read(5) == b"%PDF-", f"неверный формат {book}"
    notices = docs_dir / "notices"
    licenses = json.loads((notices / "licenses.json").read_text(encoding="utf-8"))
    for entry in licenses["licenses"]:
        data = (notices / entry["file"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == entry["sha256"], entry["file"]
    illustrations = set()
    for html_file in docs_dir.rglob("*.html"):
        text = html_file.read_text(encoding="utf-8")
        for src in re.findall(r'src="((?:\.\./)*illustrations/[^"]+\.svg)"', text):
            image = (html_file.parent / src).resolve()
            assert image.is_relative_to((docs_dir / "illustrations").resolve()) and image.is_file(), (html_file, src)
            illustrations.add(image)
        assert "file://" not in text, f"обнаружена ссылка file:// в {html_file}"
        assert ":::junior" not in text and ":::adult" not in text, f"нераскрытая директива в {html_file}"
        assert '"correct":' not in text, f"утечка ключей квиза в {html_file}"
        assert 'src="http' not in text, f"внешний ресурс в {html_file}"
    assert illustrations, "в справке нет ссылок на локальные SVG-иллюстрации"


def verify_shortcuts(menu: Path) -> None:
    assert list(menu.rglob("*.lnk")) == [menu / "Virtual Computer" / "Virtual Computer.lnk"]


def check_learning(prog: Path, user: Path, *, prepare=False) -> dict:
    """Запускать именно тот Python, который только что установил мастер."""
    record = json.loads((prog / "install.json").read_text(encoding="utf-8-sig"))
    python = Path(record["python"]).resolve()
    assert python.is_relative_to(prog.resolve())
    code = """
import sys
from pathlib import Path
import json
import vcomputer as vc
from vcomputer.checking import check_task
from vcomputer.learning import LearningWorkspace

workspace = LearningWorkspace(Path(sys.argv[1]))
unit = 'python_01_start'
if sys.argv[2] == 'prepare':
    folder, _ = workspace.create_project(unit, 'junior')
    script = folder / 'main.py'
    script.write_text('print("Привет, Виртуальный компьютер!")', encoding='utf-8')
    result = check_task(workspace.units[unit]['task'], script, folder)
    assert result['passed'], result
    workspace.record_check(unit, result, 'junior', script)
else:
    assert unit in workspace.load_progress()['completed']
    folder = workspace.project_dir(unit, 'junior')
    assert folder and 'Привет, Виртуальный компьютер!' in (folder / 'main.py').read_text(encoding='utf-8')
assert Path(vc.__file__).resolve().is_relative_to(Path(sys.executable).resolve().parent)
required = set(sys.argv[3:])
assert required <= workspace.units.keys(), sorted(required - workspace.units.keys())
units = {}
for track in ('adult', 'junior'):
    listed = [row['id'] for row in workspace.list_units(track)]
    assert sorted(listed) == sorted(workspace.units), (track, listed)
    units[track] = len(listed)
details = dict(package=vc.__version__, python=sys.version.split()[0], units=units)
if 'two_letters' in workspace.units[unit].get('experiments', []):
    from tempfile import TemporaryDirectory
    from vcomputer.learning.experiment import LetterExperiment
    with TemporaryDirectory() as isolated:
        experiment = LetterExperiment(LearningWorkspace(Path(isolated) / 'Проверка опыта'))
        request = dict(track='junior', attempt_id='new')
        attempt = experiment.action(dict(request, action='open'))
        request.update(attempt_id=attempt['attempt_id'], prediction='unknown')
        experiment.action(dict(request, action='predict'))
        state = experiment.action(dict(request, action='run', code=attempt['code'], sha256=attempt['sha256']))
        assert state['result']['passed'] and state['result']['differences'] == [6], state
        details['two_letters'] = state['result']['differences']
print(json.dumps(details))
"""
    probe = subprocess.run([str(python), "-I", "-X", "utf8", "-c", code, str(user / "Обучение"),
                            "prepare" if prepare else "verify", *sorted(REQUIRED_UNIT_IDS)],
                           cwd=prog, timeout=90, check=True,
                           stdout=subprocess.PIPE, encoding="utf-8")
    return {**json.loads(probe.stdout.strip().splitlines()[-1]), "setup": record["version"]}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--installer", type=Path, help="путь к VirtualComputerSetup-*-x64.exe")
    parser.add_argument("--previous", type=Path, help="сначала поставить предыдущий выпуск в тестовую папку")
    parser.add_argument("--evidence-dir", type=Path, help="сохранить журналы и lifecycle.json после удаления временных файлов")
    args = parser.parse_args(argv)
    if sys.platform != "win32":
        print("verify_lifecycle.py предназначен только для Windows.", file=sys.stderr)
        return 2
    if not __debug__:
        parser.error("для проверок требуется Python без параметра -O")

    evidence = args.evidence_dir.resolve() if args.evidence_dir else None
    if evidence:
        evidence.mkdir(parents=True, exist_ok=True)
    report = {"status": "incomplete", "steps": {}}

    def save():
        if evidence:
            (evidence / "lifecycle.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    def setup(step, command, timeout=600):
        logfile = (evidence or base) / f"{step}.log"
        report["steps"][step] = {"exit_code": None}
        save()
        result = subprocess.run([*command, f"/log={logfile}"], timeout=timeout, check=False)
        report["steps"][step]["exit_code"] = result.returncode
        save()
        if result.returncode:
            details = logfile.read_text("utf-8", errors="replace") if logfile.is_file() else ""
            raise RuntimeError(f"{step}: код {result.returncode}\n{details}")

    def remember(step):
        report["steps"][step]["progress_sha256"] = hashlib.sha256(progress.read_bytes()).hexdigest()
        report["steps"][step]["shortcuts"] = len(list(menu.rglob("*.lnk")))
        save()

    src_exe = _find_installer(args.installer)
    with tempfile.TemporaryDirectory(prefix="vc-lifecycle-") as tmp:
        base = Path(tmp)
        exe = base / src_exe.name
        shutil.copy2(src_exe, exe)
        _attach_motw(exe)
        assert _has_motw(exe), "не удалось навесить ZoneId=3 на копию установщика"

        prog = base / "prog"
        user = base / "Мои работы"
        menu = base / "menu"
        common_args = [
            str(exe), "/quiet", f"/dir={prog}", f"/user={user}",
            f"/startmenu={menu}", "/noarp", "/mode=own",
        ]

        marker = user / "Мой компьютер" / "my_note.txt"
        progress = user / "Обучение" / ".vcomputer" / "progress.json"
        if args.previous:
            # Только в отдельной тестовой Windows. Предыдущий exe получает те же
            # изолированные пути, что и новый. Не используем реестр пользователя.
            setup("previous", [str(args.previous.resolve()), *common_args[1:]])
            verify_shortcuts(menu)
            marker.write_text("пользовательские данные", encoding="utf-8")
            report["steps"]["previous"]["installed"] = check_learning(prog, user, prepare=True)
            saved_progress = progress.read_bytes()
            remember("previous")

        # 1. Установка или обновление
        step = "upgrade" if args.previous else "install"
        setup(step, common_args)
        assert (prog / "launcher.exe").is_file()
        assert (prog / "THIRD_PARTY_NOTICES.md").is_file()
        assert not _has_motw(prog / "launcher.exe"), "ZoneId=3 просочился на launcher.exe"
        verify_docs_tree(prog / "docs")
        verify_shortcuts(menu)
        if args.previous:
            assert marker.read_text(encoding="utf-8") == "пользовательские данные"
            assert progress.read_bytes() == saved_progress
        report["steps"][step]["installed"] = check_learning(prog, user, prepare=not args.previous)
        if not args.previous:
            saved_progress = progress.read_bytes()
        report["checks"] = ["motw", "docs", "pdf", "licenses", "first_exercise", "shortcut"]
        remember(step)

        # 2. Создаём пользовательский файл и запускаем repair
        marker.write_text("пользовательские данные", encoding="utf-8")
        # При ремонте без /user должна сохраниться нестандартная папка работ.
        repair_args = [arg for arg in common_args if not arg.startswith("/user=")]
        setup("repair", [*repair_args, "/action=repair"])
        assert marker.read_text(encoding="utf-8") == "пользовательские данные"
        assert Path(json.loads((prog / "install.json").read_text(encoding="utf-8"))["user_dir"]) == user
        assert progress.read_bytes() == saved_progress
        report["steps"]["repair"]["installed"] = check_learning(prog, user)
        verify_shortcuts(menu)
        remember("repair")

        # 3. Удаление через /action=uninstall
        setup("uninstall", [*common_args, "/action=uninstall"], timeout=300)
        assert not prog.exists(), f"каталог программы не удалён: {prog}"
        assert marker.is_file(), "удаление затронуло данные пользователя!"
        assert not list(menu.rglob("*.lnk")), "при удалении остались ярлыки"
        assert progress.read_bytes() == saved_progress
        remember("uninstall")

    report["status"] = "passed"
    save()
    print("verify_lifecycle: PASS (MotW ZoneId=3, install, docs/notices, repair, uninstall)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
