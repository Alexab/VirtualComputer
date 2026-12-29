"""Smoke-тесты: каждый пример и каждый урок отрабатывает 60 кадров без окна."""

import os
import subprocess
import sys
from importlib import resources

import pytest

from tools.content_lint import load_course
from vcomputer import cli

EXAMPLES = sorted(p.name[:-3] for p in resources.files("vcomputer").joinpath("examples").iterdir()
                  if p.name.endswith(".py"))
LESSONS = [int(p.name[:2]) for p in cli._lessons()]


@pytest.fixture
def pc(tmp_path):
    cli.main(["init", str(tmp_path / "pc")])
    return tmp_path / "pc"


def run(args, cwd):
    env = dict(os.environ, VCOMPUTER_MAX_FRAMES="60", PYTHONIOENCODING="utf-8")
    env.pop("VCOMPUTER_CONFIG", None)
    return subprocess.run([sys.executable, "-m", "vcomputer", *args], cwd=cwd, env=env,
                          capture_output=True, text=True, encoding="utf-8", timeout=120)


@pytest.mark.parametrize("name", EXAMPLES)
def test_example_runs(pc, name):
    r = run(["examples", "--copy", name], pc)
    assert r.returncode == 0, r.stderr
    r = run(["run", f"{name}.py"], pc)
    assert r.returncode == 0, r.stderr


@pytest.mark.parametrize("number", LESSONS)
def test_lesson_runs(pc, number):
    r = run(["lesson", str(number)], pc)
    assert r.returncode == 0, r.stderr
    folder = pc / f"lesson_{number:02d}"
    assert (folder / "lesson.md").is_file()
    r = run(["run", f"lesson_{number:02d}/start.py"], pc)
    assert r.returncode == 0, r.stderr


def test_lists(pc):
    assert "snake" in run(["examples"], pc).stdout
    assert "Урок 1" in run(["lesson"], pc).stdout
    assert len(EXAMPLES) >= 5
    units, *_ = load_course()
    expected = sorted(u["id"] for u in units if u["id"].startswith("lesson_"))
    assert sorted(f"lesson_{path.name}" for path in cli._lessons()) == expected
