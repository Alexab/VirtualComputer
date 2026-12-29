"""Запуск учебного помощника, открытие внешнего редактора и папки работ."""

from __future__ import annotations

import json
import logging
import os
import shlex
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import ThreadingHTTPServer
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib

from ..util import say
from .catalog import LearningError

logger = logging.getLogger(__name__)


class _LearningHTTPServer(ThreadingHTTPServer):
    # Browsers request the module tree in parallel, sometimes from two tabs.
    # Leave room for pending local connections before accept() dispatches them.
    request_queue_size = max(32, ThreadingHTTPServer.request_queue_size)


def _launch_idle(script):
    executable = sys.executable
    options = {}
    if os.name == "nt":
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        if pythonw.is_file():
            executable = str(pythonw)
        options["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen([executable, "-m", "idlelib", str(script)], cwd=str(script.parent), **options)


def _open_workspace_folder(folder):
    """Open this learner's fixed workspace root in the platform file manager."""
    folder = Path(folder).resolve()
    try:
        if os.name == "nt":
            os.startfile(str(folder))
        elif sys.platform == "darwin":
            subprocess.Popen(
                ["open", str(folder)],
                cwd=str(folder),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        else:
            subprocess.Popen(
                ["xdg-open", str(folder)],
                cwd=str(folder),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
    except (OSError, subprocess.SubprocessError) as error:
        raise LearningError(f"Не удалось открыть папку с работами: {error}") from None


def _open_editor(script, workspace_root):
    script = Path(script).resolve()
    settings_path = workspace_root / ".vcomputer" / "learning.toml"
    editor = "auto"
    if settings_path.is_file():
        try:
            settings = tomllib.loads(settings_path.read_text(encoding="utf-8"))
            editor = str(settings.get("editor", "auto"))
        except (OSError, tomllib.TOMLDecodeError) as e:
            raise LearningError(f"Ошибка в .vcomputer/learning.toml: {e}") from None
    if editor in ("auto", "idle"):
        try:
            import idlelib  # noqa: F401
        except ImportError:
            if editor == "idle":
                raise LearningError("IDLE не установлен. Укажите редактор в .vcomputer/learning.toml.") from None
            editor = "system"
        else:
            _launch_idle(script)
            return
    if editor == "system":
        if os.name == "nt":
            os.startfile(str(script))
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(script)], cwd=str(script.parent))
        else:
            subprocess.Popen(["xdg-open", str(script)], cwd=str(script.parent))
        return
    try:
        argv = shlex.split(editor, posix=os.name != "nt")
    except ValueError as e:
        raise LearningError(f"Не удалось разобрать команду редактора: {e}") from None
    if not argv:
        raise LearningError("Команда редактора пуста.")
    subprocess.Popen([*argv, str(script)], cwd=str(script.parent))


def start_learning(root, track=None, open_browser=True, launcher_ready=False, desktop=False):
    from .server import LearningService
    from .workspace import LearningWorkspace

    workspace = LearningWorkspace(root)
    desktop_lock = None
    desktop_state = workspace.state_dir / "desktop-session.json"
    tray_icon = None
    if desktop and sys.platform.startswith("linux"):
        try:
            import fcntl
            desktop_lock = (workspace.state_dir / "desktop-session.lock").open("a+")
            try:
                fcntl.flock(desktop_lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                deadline = time.monotonic() + 5
                existing_url = None
                while time.monotonic() < deadline:
                    try:
                        existing_url = json.loads(desktop_state.read_text(encoding="utf-8")).get("url")
                    except (OSError, json.JSONDecodeError):
                        time.sleep(0.1)
                        continue
                    break
                desktop_lock.close()
                if existing_url:
                    webbrowser.open(existing_url)
                    return
                raise LearningError("Учебный помощник уже запускается, но адрес страницы пока недоступен.")
        except ImportError:
            raise LearningError("Блокировка учебного сеанса недоступна на этой системе.") from None
    if track:
        workspace.set_track(track)
    service = LearningService(workspace)
    server = _LearningHTTPServer(("127.0.0.1", 0), service.handler())
    server.daemon_threads = True
    _, port = server.server_address
    server.expected_host = f"127.0.0.1:{port}"
    server.origin = f"http://{server.expected_host}"
    url = server.origin + "/"
    if desktop and sys.platform.startswith("linux"):
        temp_state = desktop_state.with_suffix(".tmp")
        temp_state.write_text(json.dumps({"pid": os.getpid(), "url": url}, ensure_ascii=False), encoding="utf-8")
        try:
            temp_state.chmod(0o600)
        except OSError:
            pass
        os.replace(temp_state, desktop_state)
    if launcher_ready:
        print(f"VC_LEARN_READY\t{url}\t{service.token}", flush=True)
    else:
        say(f"Учебный помощник: {url}\nПапка работ: {workspace.root}\nОстановить: Ctrl+C", sys.stdout)
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            logger.debug("Не удалось открыть браузер", exc_info=True)
    if desktop and sys.platform.startswith("linux"):
        try:
            import pystray
            from PIL import Image, ImageDraw
            tray_image = Image.new("RGBA", (64, 64), (28, 83, 130, 255))
            draw = ImageDraw.Draw(tray_image)
            draw.rectangle((12, 12, 52, 52), outline=(255, 255, 255, 255), width=4)
            draw.line((20, 42, 30, 22, 43, 42), fill=(255, 255, 255, 255), width=4)
            tray_icon = pystray.Icon(
                "Virtual Computer",
                tray_image,
                "Virtual Computer",
                menu=pystray.Menu(
                    pystray.MenuItem("Открыть помощник", lambda icon, item: webbrowser.open(url)),
                    pystray.MenuItem("Завершить", lambda icon, item: server.shutdown()),
                ),
            )
            threading.Thread(target=tray_icon.run, daemon=True, name="vcomputer-tray").start()
        except Exception:
            logger.debug("Не удалось запустить значок в трее", exc_info=True)
            tray_icon = None
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        say("\nУчебный помощник остановлен.", sys.stdout)
    finally:
        service.cpu.close()
        service.lab.close()
        service.run_session.stop()
        server.server_close()
        if tray_icon is not None:
            try:
                tray_icon.stop()
            except Exception:
                logger.debug("Не удалось остановить значок в трее", exc_info=True)
        if desktop_lock is not None:
            try:
                desktop_state.unlink(missing_ok=True)
            except OSError:
                pass
            desktop_lock.close()
