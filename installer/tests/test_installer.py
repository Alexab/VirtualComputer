"""Проверка собранных установщиков в тихом режиме (только Windows, нужен installer/dist).

    python -m pytest installer/tests -v

Ставят во временную папку с /startmenu и /noarp: меню «Пуск» и реестр не трогаются.
Lite-тест качает ~60 МБ (или берёт из кэша %LOCALAPPDATA%\\Virtual Computer\\cache);
пропускается без переменной VC_TEST_LITE=1.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

DIST = Path(__file__).resolve().parents[1] / "dist"

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="только Windows")


def installer(kind):
    pattern = "VirtualComputerSetup-*-x64-web.exe" if kind == "lite" else "VirtualComputerSetup-*-x64.exe"
    found = sorted(p for p in DIST.glob(pattern) if kind == "lite" or not p.name.endswith("-web.exe"))
    if not found:
        pytest.skip("установщик не собран: python installer/build/build.py")
    return found[-1]


def run_setup(exe, root, *extra):
    args = [str(exe), "/quiet", f"/dir={root / 'prog'}", f"/user={root / 'user'}",
            f"/startmenu={root / 'menu'}", "/noarp", f"/log={root / 'install.log'}", *extra]
    r = subprocess.run(args, timeout=900)
    return r.returncode


def uninstall(root):
    assert (root / "prog" / "uninstall.exe").is_file()
    r = subprocess.run([str(root / "prog" / "uninstall.exe"), "/quiet"], timeout=120)
    for _ in range(20):                      # папку дочищает отложенная команда
        if not (root / "prog").exists():
            break
        time.sleep(0.5)
    return r.returncode


def check_install(root):
    rec = json.loads((root / "prog" / "install.json").read_text(encoding="utf-8"))
    assert Path(rec["python"]).is_file()
    assert (root / "user" / "Мой компьютер" / "vcomputer.toml").is_file()
    assert (root / "user" / "Примеры" / "snake.py").is_file()
    assert (root / "user" / "Уроки" / "01_memory" / "start.py").is_file()
    assert (root / "prog" / "docs" / "guide.html").is_file()
    links = list((root / "menu").rglob("*.lnk"))
    assert len(links) >= 15 and len(links) == len(rec["shortcuts"])
    return rec


def test_full_own_install_launch_uninstall(tmp_path):
    assert run_setup(installer("full"), tmp_path) == 0
    rec = check_install(tmp_path)
    assert rec["mode"] == "own"

    # launcher.exe убирает PYTHONHOME и запускает программу на своём Python
    script = tmp_path / "user" / "envtest.py"
    script.write_text(
        "import os, sys, json, pathlib\n"
        "os.environ['SDL_VIDEODRIVER']='dummy'; os.environ['VCOMPUTER_MAX_FRAMES']='3'; os.environ['VCOMPUTER_EXIT']='1'\n"
        "import vcomputer as vc\n"
        "vc.write('ok'); vc.vsync(2)\n"
        "pathlib.Path(__file__).with_name('envtest.json').write_text(json.dumps("
        "{'home': os.environ.get('PYTHONHOME'), 'exe': sys.executable}))\n", encoding="utf-8")
    env = dict(os.environ, PYTHONHOME=r"C:\definitely\wrong\python")
    subprocess.run([str(tmp_path / "prog" / "launcher.exe"), "script", str(script)], env=env, timeout=60)
    out = tmp_path / "user" / "envtest.json"
    for _ in range(60):
        if out.exists():
            break
        time.sleep(0.5)
    data = json.loads(out.read_text())
    assert data["home"] is None
    assert Path(data["exe"]).resolve() == Path(rec["python"]).resolve()

    assert uninstall(tmp_path) == 0
    assert not (tmp_path / "prog").exists()
    assert not list((tmp_path / "menu").rglob("*.lnk"))
    assert (tmp_path / "user" / "Мой компьютер" / "main.py").is_file()     # работы остались


def test_full_existing_python(tmp_path):
    exe = Path(sys.base_prefix) / "python.exe"
    if sys.version_info < (3, 10) or not exe.is_file():
        pytest.skip("нужен обычный CPython 3.10+")
    code = run_setup(installer("full"), tmp_path, "/mode=existing", f"/python={exe}")
    assert code == 0
    rec = check_install(tmp_path)
    assert rec["mode"] == "existing" and "env" in rec["python"]
    assert uninstall(tmp_path) == 0


def test_bad_args(tmp_path):
    assert subprocess.run([str(installer("full")), "/quiet", "/mode=wrong"], timeout=120).returncode == 2


def test_not_empty_dir_is_refused(tmp_path):
    (tmp_path / "prog").mkdir()
    (tmp_path / "prog" / "keep.txt").write_text("моё")
    assert run_setup(installer("full"), tmp_path) == 1
    assert (tmp_path / "prog" / "keep.txt").read_text() == "моё"         # чужое не тронуто


@pytest.mark.skipif(os.environ.get("VC_TEST_LITE") != "1", reason="качает из интернета; VC_TEST_LITE=1")
def test_lite_own(tmp_path):
    assert run_setup(installer("lite"), tmp_path) == 0
    check_install(tmp_path)
    assert uninstall(tmp_path) == 0
