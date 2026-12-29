import os
import sys
from pathlib import Path

import pytest

# Окно и звук — без настоящего экрана и звуковой карты.
os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
os.environ["VCOMPUTER_WARN_SLOW"] = "0"

ROOT = Path(__file__).resolve().parent.parent
if os.environ.get("VCOMPUTER_TEST_INSTALLED") == "1":
    # Приёмка wheel должна заметить отсутствующий ресурс и случайную
    # подмену установленного пакета редактируемым из текущих исходников.
    import vcomputer

    installed = Path(vcomputer.__file__).resolve()
    if installed.is_relative_to(ROOT / "src"):
        raise pytest.UsageError(f"Вместо установленного wheel загружена рабочая копия {installed}")
else:
    sys.path.insert(0, str(ROOT / "src"))


@pytest.fixture
def vc(tmp_path, monkeypatch):
    """Включённый компьютер в синхронном режиме, без vcomputer.toml."""
    import vcomputer
    from vcomputer import api

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("VCOMPUTER_CONFIG", raising=False)
    api._reset()
    api.start(threaded=False)
    api._machine.config.exit_on_end = True
    yield vcomputer
    api._reset()
