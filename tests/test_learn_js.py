"""Запуск unit-тестов клиентских ES-модулей Learn UI через node --test."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]


def test_learn_ui_js_modules():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js не установлен в окружении.")
    result = subprocess.run(
        [node, "--test", *map(str, sorted((ROOT / "tests" / "js").glob("*.test.mjs")))],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, f"node --test failed:\n{result.stdout}\n{result.stderr}"
