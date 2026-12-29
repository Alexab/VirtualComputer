"""Отпечаток зафиксированной копии для старых заданий и CLI."""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
from types import SimpleNamespace

import pytest

from vcomputer import checking, cli
from vcomputer.learning import LearningError, _catalog
from vcomputer.learning.snapshots import SourceSnapshot


GREETING = "python_01_greeting"


def _project(root):
    root.mkdir()
    (root / "vcomputer.toml").write_text('[run]\nmain = "main.py"\n', encoding="utf-8")
    (root / "main.py").write_text('print("Привет, Виртуальный компьютер!")\n', encoding="utf-8")
    (root / "helper.py").write_text("value = 1\n", encoding="utf-8")
    (root / "assets").mkdir()
    (root / "assets" / "значок.bin").write_bytes(b"\xff\x01")
    return root


def test_cli_identifies_the_actual_script_even_without_main_and_ignores_service_data(
    tmp_path, monkeypatch, capsys,
):
    root = _project(tmp_path / "Работа с пробелами")
    entry = "код/решение.py"
    script = root / entry
    script.parent.mkdir()
    (root / "main.py").rename(script)
    monkeypatch.chdir(root)
    monkeypatch.delenv("VCOMPUTER_CONFIG", raising=False)

    def run():
        assert cli.main(["check", GREETING, "--script", entry, "--json"]) == 0
        return json.loads(capsys.readouterr().out)

    version = _catalog()[1]["python_01_start"]["version"]
    first = run()
    assert first["passed"] and not first["progress_saved"]
    assert first["version"] == version and first["task_id"] == GREETING
    assert first["source_script"] == entry
    assert first["checked_sha256"] == hashlib.sha256(script.read_bytes()).hexdigest()
    assert first["source_sha256"] == checking.source_digest(root, GREETING, version, script)
    for relative in (
        ".VComputer/progress.json", "ACTIVITY.jsonl", "Disk/data.txt", ".VENV/env.py", ".git/index",
        "код/__pycache__/helper.pyc", "ScreenShots/last.png", ".pytest_cache/cache", "extra.PYC",
    ):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("служебные данные", encoding="utf-8")
    second = run()
    assert re.fullmatch(r"[a-f0-9]{24}", first["run_id"])
    assert second["run_id"] != first["run_id"]
    assert first["source_sha256"] == second["source_sha256"] == checking.source_digest(root, GREETING, version, entry)


def test_fingerprint_covers_configuration_modules_resources_task_version_and_entrypoint(tmp_path):
    root = _project(tmp_path / "one")
    clone = tmp_path / "two"
    shutil.copytree(root, clone)
    digest = checking.source_digest(root, GREETING, 2)
    assert digest == SourceSnapshot.capture(root, GREETING, 2).digest
    assert digest == checking.source_digest(clone, GREETING, 2)
    assert digest != checking.source_digest(root, GREETING, 3)
    assert digest != checking.source_digest(root, GREETING + "_transfer", 2)
    for relative in ("vcomputer.toml", "helper.py", "assets/значок.bin", "main.py"):
        path = clone / relative
        old = path.read_bytes()
        path.write_bytes(old + b"\x00")
        assert checking.source_digest(clone, GREETING, 2) != digest
        path.write_bytes(old)
    shutil.copyfile(root / "main.py", root / "other.py")
    assert checking.source_digest(root, GREETING, 2) != checking.source_digest(root, GREETING, 2, "other.py")
    with pytest.raises(LearningError):
        checking.source_digest(root, GREETING, 2, clone / "main.py")


def test_source_digests_read_each_file_once(tmp_path, monkeypatch):
    root = _project(tmp_path / "pc")
    expected = SourceSnapshot.capture(root, GREETING, 2)
    original = checking._file_digest
    reads = []

    def digest(path):
        reads.append(path.relative_to(root).as_posix())
        return original(path)

    monkeypatch.setattr(checking, "_file_digest", digest)
    script = "MAIN.py" if os.name == "nt" else "main.py"
    assert checking.source_digests(root, GREETING, 2, script) == (expected.script_sha256, expected.digest)
    assert sorted(reads) == sorted(expected.files)


def test_mid_check_edits_cannot_change_keyboard_inputs_or_the_snapshot(tmp_path, monkeypatch):
    root = _project(tmp_path / "pc")
    (root / "disk").mkdir()
    (root / "disk" / "input.txt").write_text("initial", encoding="utf-8")
    script = root / "main.py"
    script.write_text("""\
from pathlib import Path
import vcomputer as vc
from helper import value
assert value == 1 and vc.disk.load_text("input.txt") == "initial"
asset = Path("assets/значок.bin")
assert asset.read_bytes() == bytes([255, 1])
asset.write_bytes(b"edited")
vc.disk.save_text("input.txt", "edited")
Path(__file__).write_text("raise RuntimeError()", encoding="utf-8")
while vc.running():
    if vc.read_key() == (vc.KEY_SPACE, True):
        vc.write("Прыжок!")
    vc.vsync()
""", encoding="utf-8")
    task = "lesson_11_space"
    version = _catalog()[1]["lesson_11_keyboard"]["version"]
    expected = checking.source_digest(root, task, version)
    original = checking._check_once
    seen = []

    def check_once(case, relative_script, source, deadline, digest, **kwargs):
        seen.append((source, deadline, checking.source_digest(source, task, version)))
        if len(seen) == 1:
            (root / "helper.py").write_text("value = 2\n", encoding="utf-8")
            (root / "assets" / "значок.bin").write_bytes(b"new")
            (root / "disk" / "input.txt").write_text("new", encoding="utf-8")
        return original(case, relative_script, source, deadline, digest, **kwargs)

    monkeypatch.setattr(checking, "_check_once", check_once)
    result = checking.check_task(task, script, root)
    assert result["passed"] and result["source_sha256"] == expected, result
    assert len(seen) == 4 and len(set(seen)) == 1 and seen[0][2] == expected
    assert checking.source_digest(root, task, version) != expected
    assert result["checked_sha256"] == hashlib.sha256(script.read_bytes()).hexdigest()
    assert (root / "disk" / "input.txt").read_text(encoding="utf-8") == "new"


def test_stdin_answers_share_one_deadline_and_get_fresh_copies_and_interpreters(tmp_path, monkeypatch):
    root = _project(tmp_path / "pc")
    task = "python_03_branch"
    script = root / "main.py"
    script.write_text("""\
import builtins
from pathlib import Path
import vcomputer as vc
assert not hasattr(builtins, "_previous_answer")
assert not vc.disk.exists("answer.txt")
answer = input("?")
builtins._previous_answer = answer
vc.disk.save_text("answer.txt", answer)
Path(__file__).write_text("raise RuntimeError()", encoding="utf-8")
print({"да":"Продолжаем", "может быть":"Подумаем ещё немного"}.get(answer, "Попробуйте ещё раз"))
""", encoding="utf-8")
    source = script.read_bytes()
    original = checking._check_once
    seen = []

    def check_once(case, relative_script, source, deadline, digest, **kwargs):
        seen.append((case["stdin"], source, deadline))
        return original(case, relative_script, source, deadline, digest, **kwargs)

    monkeypatch.setattr(checking, "_check_once", check_once)
    result = checking.check_task(task, script, root)
    assert result["passed"] and result["code"] == 0 and not result["diagnostics"], result
    assert [row[0] for row in seen] == ["да\n", "нет\n", "может быть\n", "не знаю\n"]
    assert len({row[1:] for row in seen}) == 1
    assert "branch_output" not in result and script.read_bytes() == source
    assert not (root / "disk" / "answer.txt").exists()
    assert result["source_sha256"] == checking.source_digest(root, task, result["version"])


def test_exception_on_second_answer_is_not_graded_as_missing_output(tmp_path):
    script = tmp_path / "main.py"
    script.write_text("answer = input()\nif answer == 'нет': raise RuntimeError('ответ')\nprint('Продолжаем')\n",
                      encoding="utf-8")
    result = checking.check_task("python_03_branch", script, tmp_path)
    assert result["code"] == 2 and not result["passed"] and "«нет»" in result["message"], result
    assert "RuntimeError: ответ" in result["details"] and "branch_output" not in result


@pytest.mark.parametrize("program, code", [
    ("print('ещё раз')", 1),
    ("raise ValueError('ошибка')", 2),
    ("while True: pass", 3),
])
def test_unsuccessful_runs_also_report_the_executed_snapshot(tmp_path, program, code):
    script = tmp_path / "main.py"
    script.write_text(program, encoding="utf-8")
    result = checking.check_task(GREETING, script, tmp_path, timeout=0.2 if code == 3 else 15)
    assert result["code"] == code and not result["passed"] and result["run_id"]
    assert result["source_sha256"] == checking.source_digest(tmp_path, GREETING, result["version"])
    assert result["checked_sha256"] == hashlib.sha256(script.read_bytes()).hexdigest()


@pytest.mark.parametrize("location", ["root", "asset", "loop", "entry", "disk"])
def test_directory_links_are_never_followed_in_digest_or_copy(tmp_path, location, monkeypatch):
    root = _project(tmp_path / "pc")
    other = _project(tmp_path / "outside")
    link = {
        "root": tmp_path / "linked",
        "asset": root / "assets" / "linked",
        "loop": root / "loop",
        "entry": root / "linked",
        "disk": root / "disk",
    }[location]
    target = root if location == "loop" else other
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)
    if location == "root":
        root = link
    script = (link if location == "entry" else root) / "main.py"
    monkeypatch.setattr(checking, "_check_once", lambda *args: pytest.fail("Запуск при наличии ссылки"))
    try:
        if location == "disk":
            # Диск не нужно обходить для отпечатка, но копировать ссылку нельзя.
            assert checking.source_digest(root, GREETING, 2)
        else:
            with pytest.raises(LearningError, match="ссылки"):
                checking.source_digest(root, GREETING, 2, script)
        with pytest.raises(LearningError, match="ссылки"):
            checking.check_task(GREETING, script, root)
    finally:
        if os.name == "nt":
            link.rmdir()
        else:
            link.unlink()


@pytest.mark.parametrize("kind", ["file_link", "fifo"])
def test_file_links_and_special_files_are_rejected_before_open(tmp_path, monkeypatch, kind):
    root = _project(tmp_path / "pc")
    item = root / "assets" / "input"
    expected = "ссылки" if kind == "file_link" else "обычные файлы"
    if os.name == "nt":
        # Windows без режима разработчика не всегда разрешает создание файловых
        # ссылок, а именованные каналы доступны через другой интерфейс.
        item.touch()
        original = Path.lstat

        def lstat(path):
            if path == item:
                mode = stat.S_IFLNK if kind == "file_link" else stat.S_IFIFO
                return SimpleNamespace(st_mode=mode, st_file_attributes=0)
            return original(path)

        monkeypatch.setattr(Path, "lstat", lstat)
    elif kind == "file_link":
        item.symlink_to(tmp_path / "missing")
    else:
        os.mkfifo(item)
    digest = checking._file_digest

    def safe_read(path):
        assert path != item, "Специальный файл нельзя открывать"
        return digest(path)

    monkeypatch.setattr(checking, "_file_digest", safe_read)
    with pytest.raises(LearningError, match=expected):
        checking.source_digest(root, GREETING, 2)
    with pytest.raises(LearningError, match=expected):
        checking.check_task(GREETING, root / "main.py", root)
