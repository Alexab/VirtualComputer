"""Проверка собранных установщиков в тихом режиме (только Windows, нужен installer/dist).

    python -m pytest installer/tests -v

Ставят во временную папку с /startmenu и /noarp: меню «Пуск» и реестр не трогаются.
Lite-тест качает ~60 МБ (или берёт из кэша %LOCALAPPDATA%\\Virtual Computer\\cache);
пропускается без переменной VC_TEST_LITE=1.
"""

import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest

DIST = Path(__file__).resolve().parents[1] / "dist"

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="только Windows")


def installer(kind):
    pattern = "VirtualComputerSetup-*-x64-web.exe" if kind == "lite" else "VirtualComputerSetup-*-x64.exe"
    found = [p for p in DIST.glob(pattern) if kind == "lite" or not p.name.endswith("-web.exe")]
    if not found:
        pytest.skip("установщик не собран: python installer/build/build.py")
    return max(found, key=lambda path: path.stat().st_mtime)


def run_setup(exe, root, *extra):
    args = [str(exe), "/quiet", f"/dir={root / 'prog'}", f"/user={root / 'user'}",
            f"/startmenu={root / 'menu'}", "/noarp", f"/log={root / 'install.log'}", *extra]
    r = subprocess.run(args, timeout=900)
    return r.returncode


def uninstall(root):
    assert (root / "prog" / "uninstall.exe").is_file()
    r = subprocess.run([str(root / "prog" / "uninstall.exe"), "/quiet"], timeout=120)
    for _ in range(60):                      # папку дочищает отложенная команда; полный комплект удаляется не сразу
        if not (root / "prog").exists():
            break
        time.sleep(0.5)
    return r.returncode


def check_install(root):
    rec = json.loads((root / "prog" / "install.json").read_text(encoding="utf-8"))
    python_exe = Path(rec["python"])
    assert python_exe.is_file()
    assert (root / "user" / "Мой компьютер" / "vcomputer.toml").is_file()
    assert (root / "user" / "Примеры" / "snake.py").is_file()
    assert (root / "user" / "Уроки" / "01_memory" / "start.py").is_file()
    assert (root / "prog" / "docs" / "guide.html").is_file()
    assert (root / "prog" / "docs" / "first-run.html").is_file()
    assert (root / "prog" / "docs" / "parents.html").is_file()
    assert (root / "prog" / "docs" / "teachers.html").is_file()
    assert (root / "prog" / "docs" / "roadmap.html").is_file()
    package_root = python_exe.parent.parent if python_exe.parent.name.lower() == "scripts" else python_exe.parent
    installed_package = package_root / "Lib" / "site-packages" / "vcomputer"
    for relative in (
        "courses/catalog.toml", "courses/checks.toml", "courses/labs.toml",
        "courses/labs/starters/06_vm.py", "learn_ui/index.html", "learn_ui/app.js",
        "learn_ui/styles.css", "lessons/17_project/start.py", "project_exchange.py", "activity.py",
        "examples/projects/snake/main.py", "examples/projects/ball/README.md",
        "examples/projects/paint/LICENSE",
    ):
        assert (installed_package / relative).is_file(), relative
    learning_page = (installed_package / "learn_ui" / "index.html").read_text(encoding="utf-8")
    learning_page = learning_page.casefold()
    assert "статистика пилота" in learning_page and "ничего не отправляется автоматически" in learning_page
    learning_source = (installed_package / "learn_ui" / "index.html").read_text(encoding="utf-8")
    learning_script = (installed_package / "learn_ui" / "app.js").read_text(encoding="utf-8")
    learning_styles = (installed_package / "learn_ui" / "styles.css").read_text(encoding="utf-8")
    assert '<a class="skip-link" href="#main">' in learning_source
    assert '<h2 id="title" tabindex="-1">' in learning_source
    assert '$("title").focus({ preventScroll: true })' in learning_script
    assert "await loadRoute({ focusTitle: false })" in learning_script
    assert ".skip-link:focus-visible" in learning_styles
    assert "--muted: #5c6874;" in learning_styles
    help_result = subprocess.run([str(python_exe), "-m", "vcomputer", "learn", "--help"],
                                 capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    assert help_result.returncode == 0 and "--track" in help_result.stdout, help_result.stderr
    links = list((root / "menu").rglob("*.lnk"))
    assert len(links) >= 15 and len(links) == len(rec["shortcuts"])
    return rec


def check_installed_learning(python_exe, workspace):
    workspace.mkdir(parents=True)
    env = dict(os.environ)
    for name in ("PYTHONHOME", "PYTHON_HOME", "PYTHON_MAJOR_VERSION", "PYTHON_MINOR_VERSION"):
        env.pop(name, None)
    process = subprocess.Popen(
        [str(python_exe), "-E", "-s", "-m", "vcomputer", "learn", str(workspace), "--no-browser"],
        cwd=workspace, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace",
    )
    first_line = queue.Queue()
    reader = threading.Thread(target=lambda: first_line.put(process.stdout.readline()), daemon=True)
    reader.start()
    try:
        line = first_line.get(timeout=30)
        match = re.search(r"http://127\.0\.0\.1:\d+/", line)
        assert match, f"Installed helper did not start: {line!r}; exit={process.poll()}"
        origin = match.group(0).rstrip("/")
        with urllib.request.urlopen(origin + "/", timeout=10) as response:
            page = response.read().decode("utf-8")
        token = re.search(r'<meta name="vc-token" content="([^"]+)"', page)
        assert token, "Installed helper did not inject its session token into the offline page"
        headers = {"X-VC-Token": token.group(1)}

        with urllib.request.urlopen(urllib.request.Request(
                origin + "/api/catalog?track=junior", headers=headers), timeout=10) as response:
            catalog = json.loads(response.read().decode("utf-8"))
        assert len(catalog["units"]) == 29

        def post(path, payload):
            request = urllib.request.Request(
                origin + path, data=json.dumps(payload).encode("utf-8"),
                headers={**headers, "Origin": origin, "Content-Type": "application/json"},
            )
            with urllib.request.urlopen(request, timeout=20) as response:
                return json.loads(response.read().decode("utf-8"))

        work = post("/api/workspace", {"id": "python_01_start", "track": "junior"})
        script = Path(work["script"]).resolve()
        script.relative_to(workspace.resolve())
        script.write_text('print("Привет, Виртуальный компьютер!")\n', encoding="utf-8")
        result = post("/api/check", {"id": "python_01_start", "track": "junior"})
        assert result["passed"] and result["task_id"] == "python_01_greeting", result
        progress = workspace / ".vcomputer" / "progress.json"
        assert "python_01_start" in json.loads(progress.read_text(encoding="utf-8"))["completed"]
        return script, progress
    finally:
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=10)


def _check_learning_entrypoint(python_exe, workspace, start):
    """Проверить локальный помощник через установленную точку входа."""
    workspace.mkdir(parents=True)
    env = dict(os.environ)
    for name in ("PYTHONHOME", "PYTHON_HOME", "PYTHON_MAJOR_VERSION", "PYTHON_MINOR_VERSION"):
        env.pop(name, None)
    env["PYTHONHOME"] = r"C:\definitely\wrong\python"
    env["BROWSER"] = "false"
    start(env, workspace)

    py_path = str(Path(python_exe).resolve()).replace("'", "''")
    powershell = (
        f"$python = '{py_path}'; "
        "for ($i = 0; $i -lt 60; $i++) { "
        "$p = Get-Process -Name python -ErrorAction SilentlyContinue | "
        "Where-Object { $_.Path -and $_.Path.Equals($python, [StringComparison]::OrdinalIgnoreCase) } | "
        "Select-Object -First 1; "
        "if ($p) { $pattern = '^\\s*TCP\\s+127\\.0\\.0\\.1:(\\d+)\\s+\\S+\\s+LISTENING\\s+' + $p.Id + '\\s*$'; "
        "foreach ($line in (& netstat.exe -ano)) { if ($line -match $pattern) { "
        "Write-Output \"$($p.Id)|$($Matches[1])\"; exit 0 } } }; "
        "Start-Sleep -Milliseconds 250 }; exit 1"
    )
    pid = None
    try:
        listener = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", powershell],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=25,
        )
        assert listener.returncode == 0, listener.stderr or listener.stdout
        pid, port = map(int, listener.stdout.strip().splitlines()[-1].split("|"))
        origin = f"http://127.0.0.1:{port}"
        with urllib.request.urlopen(origin + "/", timeout=10) as response:
            page = response.read().decode("utf-8")
        token = re.search(r'<meta name="vc-token" content="([^\"]+)"', page)
        assert token, "launcher did not serve the offline helper page"
        request = urllib.request.Request(
            origin + "/api/catalog?track=junior", headers={"X-VC-Token": token.group(1)})
        with urllib.request.urlopen(request, timeout=10) as response:
            catalog = json.loads(response.read().decode("utf-8"))
        assert len(catalog["units"]) == 29
        request = urllib.request.Request(
            origin + "/api/unit?id=python_01_start&track=junior",
            headers={"X-VC-Token": token.group(1)})
        with urllib.request.urlopen(request, timeout=10) as response:
            unit = json.loads(response.read().decode("utf-8"))
        assert unit["id"] == "python_01_start"
        progress = json.loads((workspace / ".vcomputer" / "progress.json").read_text(encoding="utf-8"))
        assert "python_01_start" in progress["viewed"]
    finally:
        stop = (f"Stop-Process -Id {pid} -Force -ErrorAction SilentlyContinue" if pid else
                f"$python = '{py_path}'; Get-Process -Name python -ErrorAction SilentlyContinue | "
                "Where-Object { $_.Path -and $_.Path.Equals($python, [StringComparison]::OrdinalIgnoreCase) } | "
                "Stop-Process -Force -ErrorAction SilentlyContinue")
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", stop],
                       timeout=10, check=False)


def check_launcher_learning(launcher_exe, python_exe, workspace):
    """Проверить реальную команду launcher.exe learn без открытия браузера."""
    def start(env, folder):
        launched = subprocess.run([str(launcher_exe), "learn", str(folder)], cwd=folder,
                                  env=env, timeout=30)
        assert launched.returncode == 0
    _check_learning_entrypoint(python_exe, workspace, start)


def check_learning_shortcut(shortcut, python_exe, workspace):
    """Запустить установленный .lnk через Windows Shell и проверить его сервер."""
    path = str(Path(shortcut).resolve()).replace("'", "''")
    def start(env, folder):
        command = f"Start-Process -FilePath '{path}' -WindowStyle Hidden"
        launched = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
            cwd=folder, env=env, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=30,
        )
        assert launched.returncode == 0, launched.stderr or launched.stdout
    _check_learning_entrypoint(python_exe, workspace, start)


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

    learn_workspace = tmp_path / "user" / "Обучение E2E"
    learning_script, learning_progress = check_installed_learning(rec["python"], learn_workspace)
    launcher_workspace = tmp_path / "user" / "Обучение через launcher"
    check_launcher_learning(tmp_path / "prog" / "launcher.exe", rec["python"], launcher_workspace)
    shortcut_workspace = tmp_path / "user" / "Обучение"
    learning_link = tmp_path / "menu" / "Virtual Computer" / "Учебный помощник.lnk"
    assert str(learning_link) in rec["shortcuts"]
    check_learning_shortcut(learning_link, rec["python"], shortcut_workspace)
    assert uninstall(tmp_path) == 0
    assert not (tmp_path / "prog").exists()
    assert not list((tmp_path / "menu").rglob("*.lnk"))
    assert (tmp_path / "user" / "Мой компьютер" / "main.py").is_file()     # работы остались
    assert learning_script.is_file() and learning_progress.is_file()            # учебная работа и прогресс остались
    assert "python_01_start" in json.loads(learning_progress.read_text(encoding="utf-8"))["completed"]
    assert "python_01_start" in json.loads(
        (launcher_workspace / ".vcomputer" / "progress.json").read_text(encoding="utf-8"))["viewed"]
    assert "python_01_start" in json.loads(
        (shortcut_workspace / ".vcomputer" / "progress.json").read_text(encoding="utf-8"))["viewed"]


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
