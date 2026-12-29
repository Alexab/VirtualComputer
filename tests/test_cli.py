import json
import os
import subprocess
import sys
from pathlib import Path

from vcomputer import __version__, cli
from vcomputer.learning import LearningWorkspace


def run_cli(args, cwd, **env):
    e = dict(os.environ, VCOMPUTER_MAX_FRAMES="20", PYTHONIOENCODING="utf-8", **env)
    e.pop("VCOMPUTER_CONFIG", None)
    return subprocess.run([sys.executable, "-m", "vcomputer", *args], cwd=cwd,
                          capture_output=True, text=True, encoding="utf-8", env=e, timeout=120)


def test_version(tmp_path):
    r = run_cli(["--version"], tmp_path)
    assert r.returncode == 0 and f"vcomputer {__version__}" in r.stdout


def test_board_cli_reads_both_languages_and_declared_isa(tmp_path):
    from vcomputer import lab_course
    from vcomputer.lab_runtime import project_files
    for language, uid, stage in (("python", "button", "practice"), ("asm", "irq", "transfer")):
        task = lab_course.spec(uid, "adult", stage, language)
        files = project_files(language, task["solution"], task["solution_circuit"])
        for name, value in files.items():
            (tmp_path / name).write_text(value, encoding="utf-8")
        key = "board_" + uid + ("_transfer" if stage == "transfer" else "")
        result = run_cli(["check", key, "--json"], tmp_path)
        assert result.returncode == 0, (result.stderr, result.stdout)
        assert json.loads(result.stdout)["passed"]
    (tmp_path / "vcomputer.toml").write_text(files["vcomputer.toml"].replace("isa = 3", "isa = 1"))
    result = run_cli(["check", key, "--json"], tmp_path)
    assert result.returncode == 2 and not json.loads(result.stdout)["passed"]


def test_init_creates_and_keeps(tmp_path):
    assert cli.main(["init", str(tmp_path / "pc")]) == 0
    pc = tmp_path / "pc"
    for rel in ("vcomputer.toml", "main.py", "README.md", "disk/readme.txt"):
        assert (pc / rel).is_file(), rel
    (pc / "main.py").write_text("print('моё')", encoding="utf-8")
    assert cli.main(["init", str(pc)]) == 0
    assert (pc / "main.py").read_text(encoding="utf-8") == "print('моё')"
    assert cli.main(["init", str(pc), "--force"]) == 0
    assert "import vcomputer as vc" in (pc / "main.py").read_text(encoding="utf-8")


def test_init_bad_size(tmp_path):
    assert cli.main(["init", str(tmp_path / "pc"), "--size", "650x480"]) == 2


def make_pc(tmp_path):
    cli.main(["init", str(tmp_path / "pc")])
    return tmp_path / "pc"


def test_run_template_from_subfolder(tmp_path):
    pc = make_pc(tmp_path)
    sub = pc / "disk"
    r = run_cli(["run", "--exit"], sub)
    assert r.returncode == 0, r.stderr


def test_run_without_config(tmp_path):
    r = run_cli(["run"], tmp_path)
    assert r.returncode == 2 and "vcomputer init" in r.stderr


def test_run_error_shows_line(tmp_path):
    pc = make_pc(tmp_path)
    (pc / "bad.py").write_text("import vcomputer as vc\nvc.write('x')\n1/0\n", encoding="utf-8")
    r = run_cli(["run", "--exit", "bad.py"], pc)
    assert r.returncode == 1
    assert "Ошибка в bad.py, строка 3" in r.stderr and "ZeroDivisionError" in r.stderr


def test_run_plain_python_and_other_packages(tmp_path):
    pc = make_pc(tmp_path)
    (pc / "plain.py").write_text(
        "import copy, random, sys\n"
        "print('ok', copy.copy([1]), sys.argv[1:])\n", encoding="utf-8")
    r = run_cli(["run", "--exit", "plain.py", "a", "b"], pc)
    assert r.returncode == 0, r.stderr
    assert "ok [1] ['a', 'b']" in r.stdout
    (pc / "names.py").write_text(
        "import copy\nimport vcomputer as vc\nvc.write('hi')\n"
        "assert copy.deepcopy([1]) == [1]\nassert 'poke' not in globals()\n", encoding="utf-8")
    r = run_cli(["run", "--exit", "names.py"], pc)
    assert r.returncode == 0, r.stderr


def test_run_loop_ends_by_max_frames(tmp_path):
    pc = make_pc(tmp_path)
    (pc / "loop.py").write_text(
        "import vcomputer as vc\nwhile True:\n    vc.vsync()\n", encoding="utf-8")
    r = run_cli(["run", "loop.py"], pc)
    assert r.returncode == 0, r.stderr


def test_plain_python_same(tmp_path):
    pc = make_pc(tmp_path)
    (pc / "p.py").write_text("import vcomputer as vc\nvc.write('x')\nprint(vc.cols())\n",
                             encoding="utf-8")
    e = dict(os.environ, VCOMPUTER_MAX_FRAMES="5", VCOMPUTER_EXIT="1")
    r = subprocess.run([sys.executable, "p.py"], cwd=pc, capture_output=True, text=True,
                       env=e, timeout=60)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "40"
    assert Path(pc / "vcomputer.toml").exists()


def test_check_json_stdout_and_exit_codes(tmp_path):
    workspace = LearningWorkspace(tmp_path / "learning")
    pc, _ = workspace.create_project("lesson_01_memory", "junior")
    script = pc / "main.py"
    script.write_text(
        "import vcomputer as vc\nvc.put_char(0, 0, 'Ж', vc.GREEN)\n",
        encoding="utf-8",
    )
    passed = run_cli(["check", "lesson_01_symbol", "--json"], pc)
    assert passed.returncode == 0, (passed.stdout, passed.stderr)
    passed_json = json.loads(passed.stdout)
    assert passed_json["passed"] is True and passed_json["progress_saved"] is True
    progress = workspace.load_progress()
    assert "lesson_01_memory" in progress["completed"]
    assert "memory_bytes" in progress["practiced_skills"]
    assert progress["verified_files"]["junior:lesson_01_memory"]["sha256"]

    script.write_text(
        "import vcomputer as vc\nvc.put_char(4, 3, 'К', vc.YELLOW)\n",
        encoding="utf-8",
    )
    transfer = run_cli(["check", "lesson_01_symbol_transfer", "--json"], pc)
    assert transfer.returncode == 0, (transfer.stdout, transfer.stderr)
    assert json.loads(transfer.stdout)["progress_saved"] is True
    progress = workspace.load_progress()
    assert "lesson_01_memory" in progress["mastered"]
    assert "memory_bytes" in progress["mastered_skills"]
    assert progress["verified_files"]["junior:lesson_01_memory"]["task_id"] == "lesson_01_symbol_transfer"

    script.write_text("print('неверный ответ')\n", encoding="utf-8")
    failed = run_cli(["check", "lesson_01_symbol", "--json"], pc)
    assert failed.returncode == 1, (failed.stdout, failed.stderr)
    assert json.loads(failed.stdout)["passed"] is False

    script.write_text("while True: pass\n", encoding="utf-8")
    timeout = run_cli(["check", "lesson_01_symbol", "--timeout", "0.2", "--json"], pc)
    assert timeout.returncode == 3, (timeout.stdout, timeout.stderr)
    assert json.loads(timeout.stdout)["code"] == 3


def test_check_preparation_error_returns_code_2(tmp_path):
    pc = make_pc(tmp_path)
    result = run_cli(["check", "unknown_task", "--json"], pc)
    assert result.returncode == 2, (result.stdout, result.stderr)
    payload = json.loads(result.stdout)
    assert payload["code"] == 2 and payload["passed"] is False


def test_check_json_without_a_computer(tmp_path):
    result = run_cli(["check", "lesson_01_symbol", "--json"], tmp_path)
    assert result.returncode == 2 and not result.stderr
    payload = json.loads(result.stdout)
    assert payload["code"] == 2 and payload["passed"] is False and not payload["progress_saved"]
    assert "vcomputer.toml" in payload["message"]


def test_check_json_for_a_script_outside_the_computer(tmp_path):
    pc = make_pc(tmp_path)
    script = tmp_path / "соседний файл.py"
    script.write_text("raise RuntimeError('не запускать')\n", encoding="utf-8")
    result = run_cli(["check", "lesson_01_symbol", "--script", str(script), "--json"], pc)
    assert result.returncode == 2 and not result.stderr
    payload = json.loads(result.stdout)
    assert payload["code"] == 2 and payload["passed"] is False and not payload["progress_saved"]
    assert "внутри папки" in payload["message"]


def test_linux_desktop_entry_quotes_workspace_and_can_be_removed(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.sys, "platform", "linux")
    desktop_file = tmp_path / "applications" / "virtualcomputer.desktop"
    workspace = tmp_path / "Ученик A" / "Обучение"
    assert cli.main(["desktop", "install", "--workspace", str(workspace), "--file", str(desktop_file)]) == 0
    entry = desktop_file.read_text(encoding="utf-8")
    assert "Terminal=false" in entry
    assert "--desktop" in entry
    escaped_workspace = str(workspace.resolve()).replace("%", "%%").replace("\\", "\\\\").replace('"', '\\"')
    assert f'"{escaped_workspace}"' in entry
    assert cli.main(["desktop", "remove", "--file", str(desktop_file)]) == 0
    assert not desktop_file.exists()
