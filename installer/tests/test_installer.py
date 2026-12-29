"""Проверка собранных установщиков в тихом режиме (только Windows, нужен installer/dist).

    python -m pytest installer/tests -v

Ставят во временную папку с /startmenu и /noarp: меню «Пуск» и реестр не трогаются.
Lite-тест качает ~60 МБ (или берёт из кэша %LOCALAPPDATA%\\Virtual Computer\\cache);
пропускается без переменной VC_TEST_LITE=1.
"""

import json
import hashlib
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

DIST = Path(os.environ.get("VC_TEST_DIST", Path(__file__).resolve().parents[1] / "dist")).resolve()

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


def run_setup_registered(exe, root, *extra):
    args = [str(exe), "/quiet", f"/dir={root / 'prog'}", f"/user={root / 'user'}",
            f"/startmenu={root / 'menu'}", f"/log={root / 'install.log'}",
            f"/arpkey={arp_key_name(root)}", *extra]
    return subprocess.run(args, timeout=900).returncode


def arp_key_name(root):
    # Registry records from installer integration tests must never replace a real user's ARP entry.
    digest = hashlib.sha256(str(root.resolve()).encode("utf-8")).hexdigest()[:12]
    return f"VirtualComputer-QA-{digest}"


def arp_install_location(key_name):
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{key_name}") as key:
            return winreg.QueryValueEx(key, "InstallLocation")[0]
    except FileNotFoundError:
        return None


def lock_file_exclusive(path):
    """Keep a Windows file open without FILE_SHARE_DELETE, like a running Python DLL."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create_file = kernel32.CreateFileW
    create_file.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                            wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    create_file.restype = wintypes.HANDLE
    handle = create_file(str(path), 0x80000000, 0, None, 3, 0x80, None)
    if handle in (None, ctypes.c_void_p(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    close_handle = kernel32.CloseHandle
    close_handle.argtypes = (wintypes.HANDLE,)
    close_handle.restype = wintypes.BOOL
    return close_handle, handle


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
    verify_learning_assets(installed_package / "learn_ui")
    help_result = subprocess.run([str(python_exe), "-m", "vcomputer", "learn", "--help"],
                                 capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    assert help_result.returncode == 0 and "--track" in help_result.stdout, help_result.stderr
    links = list((root / "menu").rglob("*.lnk"))
    assert len(links) == 1 and len(links) == len(rec["shortcuts"])
    assert all(link.name == "Virtual Computer.lnk" for link in links)
    return rec


def verify_learning_assets(ui):
    """Модули поставляются отдельными файлами. Проверить импорты установленной версии."""
    page = (ui / "index.html").read_text(encoding="utf-8")
    assert "статистика пилота" in page.casefold() and "ничего не отправляется автоматически" in page.casefold()
    assert 'class="sidebar-tools"' in page and 'id="workspace-path"' in page
    assert 'id="line-numbers-content"' in page
    assert '<a class="skip-link" href="#main">' in page
    assert '<h2 id="title" tabindex="-1">' in page
    styles = (ui / "styles.css").read_text(encoding="utf-8")
    assert "overflow: hidden" in styles and ".skip-link:focus-visible" in styles
    assert "--muted: #5c6874;" in styles
    modules = {}
    pending = [ui / "app.js"]
    while pending:
        path = pending.pop().resolve()
        if path in modules:
            continue
        path.relative_to(ui.resolve())
        modules[path] = path.read_text(encoding="utf-8")
        for imported in re.findall(r'''(?:from|import)\s+["'](\.[^"']+\.js)["']''', modules[path]):
            pending.append(path.parent / imported)
    script = "\n".join(modules.values())
    assert '"/api/workspace/open"' in script and "function syncLineNumbers()" in script
    assert '$("title").focus({ preventScroll: true })' in script
    assert "await loadRoute({ focusTitle: false" in script


def check_installed_catalog(python_exe, origin, headers):
    """Оба HTTP-маршрута должны содержать весь каталог установленного пакета."""
    try:
        import tomllib
    except ModuleNotFoundError:  # Python 3.10
        import tomli as tomllib

    python_exe = Path(python_exe)
    root = python_exe.parent.parent if python_exe.parent.name.lower() == "scripts" else python_exe.parent
    courses = root / "Lib" / "site-packages" / "vcomputer" / "courses"
    ids = [
        row["id"] for name in ("catalog.toml", "labs.toml")
        for row in tomllib.loads((courses / name).read_text(encoding="utf-8"))["units"]
    ]
    assert len(ids) == len(set(ids)), ids
    assert REQUIRED_UNIT_IDS <= set(ids), sorted(REQUIRED_UNIT_IDS - set(ids))
    for track in ("junior", "adult"):
        request = urllib.request.Request(origin + f"/api/catalog?track={track}", headers=headers)
        with urllib.request.urlopen(request, timeout=10) as response:
            catalog = json.loads(response.read().decode("utf-8"))
        assert catalog["track"] == track
        assert sorted(row["id"] for row in catalog["units"]) == sorted(ids), track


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
    output_lines = queue.Queue()

    def read_output():
        for line in process.stdout:
            output_lines.put(line)
        output_lines.put(None)

    reader = threading.Thread(target=read_output, daemon=True)
    reader.start()
    try:
        captured = []
        deadline = time.monotonic() + 30
        match = None
        while time.monotonic() < deadline:
            try:
                line = output_lines.get(timeout=min(0.25, deadline - time.monotonic()))
            except queue.Empty:
                if process.poll() is not None:
                    break
                continue
            if line is None:
                break
            captured.append(line)
            match = re.search(r"http://127\.0\.0\.1:\d+/", "".join(captured))
            if match:
                break
        assert match, (
            f"Installed helper did not start; output: {''.join(captured)!r}; "
            f"exit={process.poll()}"
        )
        origin = match.group(0).rstrip("/")
        with urllib.request.urlopen(origin + "/", timeout=10) as response:
            page = response.read().decode("utf-8")
        token = re.search(r'<meta name="vc-token" content="([^"]+)"', page)
        assert token, "Installed helper did not inject its session token into the offline page"
        headers = {"X-VC-Token": token.group(1)}

        check_installed_catalog(python_exe, origin, headers)
        with urllib.request.urlopen(urllib.request.Request(
                origin + "/api/progress", headers=headers), timeout=10) as response:
            progress_data = json.loads(response.read().decode("utf-8"))
        assert progress_data["workspace_path"] == str(workspace.resolve())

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


def _check_learning_entrypoint(python_exe, workspace, start, exercise=None):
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
    clean_shutdown = False
    try:
        listener = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", powershell],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=25,
        )
        assert listener.returncode == 0, listener.stderr or listener.stdout
        _, port = map(int, listener.stdout.strip().splitlines()[-1].split("|"))
        origin = f"http://127.0.0.1:{port}"
        with urllib.request.urlopen(origin + "/", timeout=10) as response:
            page = response.read().decode("utf-8")
        token = re.search(r'<meta name="vc-token" content="([^\"]+)"', page)
        assert token, "launcher did not serve the offline helper page"
        check_installed_catalog(python_exe, origin, {"X-VC-Token": token.group(1)})
        request = urllib.request.Request(
            origin + "/api/unit?id=python_01_start&track=junior",
            headers={"X-VC-Token": token.group(1)})
        with urllib.request.urlopen(request, timeout=10) as response:
            unit = json.loads(response.read().decode("utf-8"))
        assert unit["id"] == "python_01_start"
        progress = json.loads((workspace / ".vcomputer" / "progress.json").read_text(encoding="utf-8"))
        assert "python_01_start" in progress["viewed"]
        if exercise:
            exercise(origin, token.group(1), env)
            clean_shutdown = True
    finally:
        # Даже при ошибке проверки затрагиваем только изолированный Python установщика.
        stop = (f"$python = '{py_path}'; Get-Process -Name python -ErrorAction SilentlyContinue | "
                "Where-Object { $_.Path -and $_.Path.Equals($python, [StringComparison]::OrdinalIgnoreCase) } | "
                "Stop-Process -Force -ErrorAction SilentlyContinue")
        if not clean_shutdown:
            subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", stop],
                           timeout=10, check=False)


def _check_tray_reopen(launcher, workspace, process, origin, token, env):
    """Повторный learn должен передать open действующему трею. Проверяем и shutdown."""
    def api(path, payload=None):
        body = json.dumps(payload).encode() if payload is not None else None
        request = urllib.request.Request(origin + path, data=body, headers={
            "X-VC-Token": token, "Origin": origin, "Content-Type": "application/json",
        })
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.load(response)

    args = {"id": "python_01_start", "track": "junior"}
    script = Path(api("/api/workspace", args)["script"]).resolve()
    script.relative_to(workspace.resolve())
    script.write_text(
        'import os, time\n'
        'with open("active.txt", "w") as marker:\n'
        '    marker.write(str(os.getpid()))\n'
        '    marker.flush()\n'
        '    time.sleep(60)\n', encoding="utf-8")
    marker = script.with_name("active.txt")
    api("/api/run", args)
    for _ in range(100):
        if marker.is_file() and marker.stat().st_size:
            break
        time.sleep(0.1)
    student_pid = int(marker.read_text())
    # Удерживаемый процессом файл нельзя переименовать на Windows.
    released = marker.with_name("released.txt")
    with pytest.raises(PermissionError):
        marker.rename(released)
    subprocess.run([str(launcher), "learn", str(workspace)], cwd=workspace, env=env,
                   timeout=15, check=True)
    assert process.poll() is None
    status = api("/api/run/status")
    assert status["running"] and Path(status["script"]).resolve() == script
    assert int(marker.read_text()) == student_pid

    # Протокол LearnTrayControl.Send для этой временной папки. Второе подключение
    # возможно, когда первый запрос open уже прочитан треем.
    key = hashlib.sha256(str(workspace.resolve()).upper().encode()).hexdigest()[:20]
    send = (
        "$ErrorActionPreference='Stop'; "
        f"$pipe = [IO.Pipes.NamedPipeClientStream]::new('.', 'VirtualComputerLearn-{key}', "
        "[IO.Pipes.PipeDirection]::Out); "
        "try { $pipe.Connect(10000); $writer = [IO.StreamWriter]::new($pipe); "
        "try { $writer.WriteLine('shutdown') } finally { $writer.Dispose() } "
        "} finally { $pipe.Dispose() }"
    )
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", send],
                   check=True, timeout=15)
    assert process.wait(timeout=15) == 0
    marker.rename(released)
    assert script.exists() and int(released.read_text()) == student_pid


def check_launcher_learning(launcher_exe, python_exe, workspace):
    """Проверить команду learn, завершая после проверки постоянный процесс трея."""
    process = None

    def start(env, folder):
        nonlocal process
        process = subprocess.Popen([str(launcher_exe), "learn", str(folder)], cwd=folder, env=env)
        return process

    def exercise(origin, token, env):
        _check_tray_reopen(launcher_exe, workspace, process, origin, token, env)

    try:
        _check_learning_entrypoint(python_exe, workspace, start, exercise)
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            process.wait(timeout=10)


def check_learning_shortcut(shortcut, python_exe, workspace):
    """Проверить .lnk и запустить его target (headless Windows CI не имеет Shell desktop)."""
    path = str(Path(shortcut).resolve()).replace("'", "''")
    launcher = shortcut.parents[2] / "prog" / "launcher.exe"
    launcher_path = str(launcher.resolve()).replace("'", "''")
    def start(env, folder):
        command = (
            "$ErrorActionPreference = 'Stop'; "
            "$shell = New-Object -ComObject WScript.Shell; "
            f"$shortcut = $shell.CreateShortcut('{path}'); "
            f"if (-not $shortcut.TargetPath.Equals('{launcher_path}', "
            "[StringComparison]::OrdinalIgnoreCase)) { throw 'Unexpected shortcut target' }; "
            "if (-not $shortcut.Arguments.StartsWith('learn ', "
            "[StringComparison]::OrdinalIgnoreCase)) { throw 'Unexpected shortcut arguments' }; "
            "Start-Process -FilePath $shortcut.TargetPath -ArgumentList $shortcut.Arguments "
            "-WorkingDirectory $shortcut.WorkingDirectory -WindowStyle Hidden"
        )
        launched = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
            cwd=folder, env=env, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=30,
        )
        assert launched.returncode == 0, launched.stderr or launched.stdout
    try:
        _check_learning_entrypoint(python_exe, workspace, start)
    finally:
        command = (f"$p = Get-Process -Name launcher -ErrorAction SilentlyContinue | "
                   f"Where-Object {{ $_.Path -and $_.Path.Equals('{launcher_path}', "
                   "[StringComparison]::OrdinalIgnoreCase) }; $p | Stop-Process -Force -ErrorAction SilentlyContinue")
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                       timeout=10, check=False)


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
    learning_link = tmp_path / "menu" / "Virtual Computer" / "Virtual Computer.lnk"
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
    (tmp_path / "prog" / "keep.txt").write_text("моё", encoding="utf-8")
    assert run_setup(installer("full"), tmp_path) == 1
    assert (tmp_path / "prog" / "keep.txt").read_text(encoding="utf-8") == "моё"  # чужое не тронуто


def test_install_record_finds_previous_install_without_arp(tmp_path):
    exe = installer("full")
    assert run_setup(exe, tmp_path) == 0
    first = check_install(tmp_path)
    assert first["registered_arp"] is False

    # Старые версии могли остаться без ARP-записи. Установка по тому же /dir должна
    # распознать собственный install.json и безопасно заменить свои файлы.
    assert run_setup(exe, tmp_path) == 0
    second = check_install(tmp_path)
    assert second["registered_arp"] is False
    assert uninstall(tmp_path) == 0


def test_locked_upgrade_preserves_install_for_retry(tmp_path):
    exe = installer("full")
    default_arp_before = arp_install_location("VirtualComputer")
    key_name = arp_key_name(tmp_path)
    assert run_setup_registered(exe, tmp_path) == 0
    dll = tmp_path / "prog" / "python" / "DLLs" / "libcrypto-3-x64.dll"
    assert dll.is_file()
    close_handle, handle = lock_file_exclusive(dll)
    try:
        try:
            assert run_setup_registered(exe, tmp_path) == 1
            record_path = tmp_path / "prog" / "install.json"
            assert record_path.is_file()
            record = json.loads(record_path.read_text(encoding="utf-8"))
            shortcut = tmp_path / "menu" / "Virtual Computer" / "Virtual Computer.lnk"
            assert shortcut.is_file()
            assert Path(arp_install_location(key_name)) == tmp_path / "prog"
            assert record["program_dir"] == str(tmp_path / "prog")
            assert Path(record["python"]).is_file() and (tmp_path / "prog" / "launcher.exe").is_file()
        finally:
            close_handle(handle)
        assert run_setup_registered(exe, tmp_path) == 0
        check_install(tmp_path)
    finally:
        if (tmp_path / "prog" / "uninstall.exe").is_file():
            assert uninstall(tmp_path) == 0
        assert arp_install_location("VirtualComputer") == default_arp_before
        assert arp_install_location(key_name) is None


@pytest.mark.skipif(os.environ.get("VC_TEST_LITE") != "1", reason="качает из интернета; VC_TEST_LITE=1")
def test_lite_own(tmp_path):
    assert run_setup(installer("lite"), tmp_path) == 0
    check_install(tmp_path)
    assert uninstall(tmp_path) == 0
