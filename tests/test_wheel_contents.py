"""Проверка целостности ресурсов, попадающих в wheel-пакет vcomputer."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import zipfile


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "vcomputer"


def test_wheel_contains_all_course_ui_and_assets_without_bytecode(tmp_path):
    res = subprocess.run(
        [sys.executable, "-m", "pip", "wheel", str(ROOT), "--no-deps", "--no-build-isolation", "-q", "-w", str(tmp_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        check=False,
    )
    assert res.returncode == 0, f"pip wheel failed:\n{res.stdout}\n{res.stderr}"
    wheels = list(tmp_path.glob("vcomputer-*.whl"))
    assert len(wheels) == 1
    with zipfile.ZipFile(wheels[0]) as archive:
        names = set(archive.namelist())

    required = {
        "vcomputer/_version.py",
        "vcomputer/file_lock.py",
        "vcomputer/proc_tree.py",
        "vcomputer/lesson_markup.py",
        "vcomputer/learning/__init__.py",
        "vcomputer/learning/catalog.py",
        "vcomputer/learning/workspace.py",
        "vcomputer/learning/runner.py",
        "vcomputer/learning/server.py",
        "vcomputer/learning/desktop.py",
        "vcomputer/courses/catalog.toml",
        "vcomputer/courses/labs.toml",
        "vcomputer/courses/checks.toml",
        "vcomputer/courses/glossary.toml",
        "vcomputer/courses/quizzes.toml",
        "vcomputer/courses/guide.md",
        "vcomputer/learn_ui/index.html",
        "vcomputer/learn_ui/styles.css",
        "vcomputer/learn_ui/app.js",
        "vcomputer/learn_ui/js/api.js",
        "vcomputer/learn_ui/js/editor.js",
        "vcomputer/learn_ui/js/quiz.js",
        "vcomputer/learn_ui/js/results.js",
        "vcomputer/learn_ui/js/theme.js",
    }
    missing = sorted(required - names)
    assert not missing, f"В wheel отсутствуют обязательные файлы: {missing}"

    svgs = [n for n in names if n.startswith("vcomputer/courses/illustrations/") and n.endswith(".svg")]
    assert len(svgs) >= 29, f"Ожидалось >= 29 SVG-иллюстраций в wheel, найдено {len(svgs)}"

    bad_cache = [n for n in names if "__pycache__" in n.split("/") or n.endswith((".pyc", ".pyo"))]
    assert not bad_cache, f"В wheel попал байт-код: {bad_cache}"
