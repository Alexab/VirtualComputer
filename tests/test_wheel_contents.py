"""Проверка целостности ресурсов, попадающих в wheel-пакет vcomputer."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import zipfile
from xml.etree import ElementTree

from tools.content_lint import IMAGE_RE, load_course, tomllib
from tools.course_inventory import catalog_errors


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "vcomputer"


def test_helper_serves_every_packaged_javascript_module():
    from vcomputer.learning import LearningService
    for file in (SRC / "learn_ui" / "js").glob("*.js"):
        folder, name, mime = LearningService._UI_STATIC_FILES[f"/js/{file.name}"]
        assert SRC / folder / name == file
        assert mime.startswith("text/javascript")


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
        units = [
            unit for name in ("catalog", "labs")
            for unit in tomllib.loads(archive.read(f"vcomputer/courses/{name}.toml").decode("utf-8"))["units"]
        ]
        assert not catalog_errors(units)
        assert units == load_course()[0]
        for unit in units:
            lesson = archive.read(f"vcomputer/{unit['source']}").decode("utf-8")
            images = IMAGE_RE.findall(lesson)
            assert images, unit["id"]
            for _, target in images:
                assert f"vcomputer/courses/{target}" in names, (unit["id"], target)
                if target.endswith(".svg"):
                    root = ElementTree.fromstring(archive.read(f"vcomputer/courses/{target}"))
                    assert root.tag == "{http://www.w3.org/2000/svg}svg", target

    required = {
        "vcomputer/_version.py",
        "vcomputer/processor.py",
        "vcomputer/assembly.py",
        "vcomputer/asm_course.py",
        "vcomputer/asm_runtime.py",
        "vcomputer/learning/cpu.py",
        "vcomputer/learning/laboratory.py",
        "vcomputer/lab.py",
        "vcomputer/lab_course.py",
        "vcomputer/lab_runtime.py",
        "vcomputer/experiment_tasks.py",
        "vcomputer/python_experiments.py",
        "vcomputer/device_experiments.py",
        "vcomputer/advanced_experiments.py",
        "vcomputer/practicum/docs/board-practice.md",
        "vcomputer/practicum/examples/board/README.md",
        "vcomputer/practicum/examples/board/button.py",
        "vcomputer/practicum/examples/board/timer.py",
        "vcomputer/practicum/examples/board/test_logic.py",
        "vcomputer/file_lock.py",
        "vcomputer/proc_tree.py",
        "vcomputer/lesson_markup.py",
        "vcomputer/learning/__init__.py",
        "vcomputer/learning/catalog.py",
        "vcomputer/learning/experiment.py",
        "vcomputer/learning/snapshots.py",
        "vcomputer/learning/verification.py",
        "vcomputer/experiments.py",
        "vcomputer/frame_scenario.py",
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
        "vcomputer/learn_ui/js/startup.js",
        "vcomputer/learn_ui/js/api.js",
        "vcomputer/learn_ui/js/editor.js",
        "vcomputer/learn_ui/js/experiment.js",
        "vcomputer/learn_ui/js/quiz.js",
        "vcomputer/learn_ui/js/results.js",
        "vcomputer/learn_ui/js/theme.js",
    }
    missing = sorted(required - names)
    assert not missing, f"В wheel отсутствуют обязательные файлы: {missing}"

    # Удаление даже одного стартового файла или модуля JS ломает автономный сценарий.
    packaged = {
        p.relative_to(SRC.parent).as_posix()
        for directory in ("courses", "lessons", "learn_ui", "templates")
        for p in (SRC / directory).rglob("*")
        if p.is_file() and p.suffix in {".md", ".py", ".toml", ".svg", ".js", ".css", ".html"}
    }
    assert not (packaged - names), sorted(packaged - names)
    assert (ROOT / "docs" / "guide.md").read_text(encoding="utf-8") == (
        SRC / "courses" / "guide.md"
    ).read_text(encoding="utf-8")

    bad_cache = [n for n in names if "__pycache__" in n.split("/") or n.endswith((".pyc", ".pyo"))]
    assert not bad_cache, f"В wheel попал байт-код: {bad_cache}"
