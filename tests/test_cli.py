import os
import subprocess
import sys
from pathlib import Path

from vcomputer import cli


def run_cli(args, cwd, **env):
    e = dict(os.environ, VCOMPUTER_MAX_FRAMES="20", PYTHONIOENCODING="utf-8", **env)
    e.pop("VCOMPUTER_CONFIG", None)
    return subprocess.run([sys.executable, "-m", "vcomputer", *args], cwd=cwd,
                          capture_output=True, text=True, encoding="utf-8", env=e, timeout=120)


def test_version(tmp_path):
    r = run_cli(["--version"], tmp_path)
    assert r.returncode == 0 and "vcomputer 0.1.0" in r.stdout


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
