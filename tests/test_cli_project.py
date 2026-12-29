"""CLI и портфолио обмениваются пакетами формата 1 без запуска программ."""

import hashlib
import json
import os
import subprocess
import sys
import zipfile

import pytest

from vcomputer import cli, project_exchange
from vcomputer.project_exchange import ProjectPortfolio


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "Мой компьютер"
    root.mkdir()
    files = {
        "main.py": "raise AssertionError('Этот код запускать нельзя')\n",
        "vcomputer.toml": '[run]\nmain = "main.py"\n',
        "README.md": "# Урок\n",
        "LICENSE": "Лицензия",
        "рисунок.py": "цвет = 11\n",
        "черновик.py": "pass\n",
        "assets/цвет фона.txt": "12",
        "assets/набросок.txt": "не передавать",
        ".vcomputer/progress.json": "{}",
        ".env": "local",
        "disk/сохранение.txt": "42",
    }
    for name, value in files.items():
        path = root / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(value, encoding="utf-8")
    return root


def _contents(root):
    return {path.relative_to(root).as_posix(): path.read_bytes() for path in root.rglob("*") if path.is_file()}


def test_preview_is_read_only_and_output_reports_selected_files_before_pack(project, tmp_path, capsys, monkeypatch):
    before = _contents(project)
    original = project_exchange.pack_folder
    printed = []

    def pack(*args, **kwargs):
        printed.append(capsys.readouterr().out)
        return original(*args, **kwargs)

    monkeypatch.setattr(project_exchange, "pack_folder", pack)
    args = ["pack", str(project), "--exclude", r"assets\набросок.txt", "--exclude", "черновик.py"]
    assert cli.main(args) == 0
    assert not printed
    preview = capsys.readouterr().out
    assert "main.py" in preview and "обязательный" in preview and "project.json" in preview
    assert "assets/цвет фона.txt" in preview and "--output" in preview
    assert all(name not in preview for name in (".env", "progress.json", "сохранение", "набросок", "черновик"))
    assert _contents(project) == before

    package = tmp_path / "Первый опыт.vcproject"
    assert cli.main([*args, "--output", str(package)]) == 0
    assert len(printed) == 1 and "рисунок.py" in printed[0] and "черновик.py" not in printed[0]
    assert _contents(project) == before
    with zipfile.ZipFile(package) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["schema_version"] == 1 and manifest["entry"] == "main.py"
        assert set(manifest["files"]) == {
            "main.py", "vcomputer.toml", "project.json", "рисунок.py", "README.md", "LICENSE", "assets/цвет фона.txt",
        }
    portfolio = ProjectPortfolio(tmp_path / "Ученик", tmp_path / "Ученик" / ".vcomputer")
    imported = portfolio.import_archive(package.read_bytes())
    assert imported["title"] == project.name
    assert _contents(portfolio.folder(imported["id"]))["рисунок.py"] == before["рисунок.py"]


def test_pack_current_folder_creates_only_a_new_archive_and_never_replaces_one(project, monkeypatch, capsys):
    monkeypatch.chdir(project)
    before = _contents(project)
    package = project / "Мой урок.vcproject"
    args = ["pack", ".", "--output", package.name]
    assert cli.main(args) == 0
    assert _contents(project) == {**before, package.name: package.read_bytes()}
    package.write_bytes(b"keep existing archive")
    assert cli.main(args) == 2 and package.read_bytes() == b"keep existing archive"
    assert "уже существует" in capsys.readouterr().err
    assert cli.main(["pack", ".", "--output", "source.py"]) == 2
    assert not (project / "source.py").exists()
    assert cli.main(["pack", ".", "--output", "next.vcproject"]) == 0
    with zipfile.ZipFile("next.vcproject") as archive:
        assert "project/" + package.name not in archive.namelist()


@pytest.mark.parametrize("exclude", [
    "main.py", "project.json", "vcomputer.toml", "LICENSE", "неизвестный.py", "../other.py",
])
def test_exclude_requires_optional_relative_file(project, tmp_path, exclude, capsys):
    target = tmp_path / "работа.vcproject"
    for extra in ([], ["--output", str(target)]):
        assert cli.main(["pack", str(project), "--exclude", exclude, *extra]) == 2
        assert "--exclude" in capsys.readouterr().err
    assert not target.exists()


def test_edit_after_preview_requires_another_review(project, tmp_path, monkeypatch, capsys):
    original = project_exchange.preview_folder

    def preview(folder):
        shown = original(folder)
        (folder / "main.py").write_text("print(1)", encoding="utf-8")
        return shown

    monkeypatch.setattr(project_exchange, "preview_folder", preview)
    package = tmp_path / "работа.vcproject"
    assert cli.main(["pack", str(project), "--output", str(package)]) == 2
    assert "изменился" in capsys.readouterr().err
    assert not package.exists()


def test_unpack_portfolio_format_into_new_directory_only(project, tmp_path, capsys):
    portfolio = ProjectPortfolio(tmp_path, tmp_path / ".vcomputer")
    item = portfolio.add(project, "Новый экран", "Описание", ["память"])
    _, data = portfolio.export(item["id"])
    package = tmp_path / "Урок из портфолио.vcproject"
    package.write_bytes(data)
    destination = tmp_path / "Полученный проект"
    args = ["unpack", str(package), str(destination)]
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert "Новый экран" in out and "не запускалась" in out
    assert "рисунок.py" in out and "main.py" in out
    assert (destination / "assets" / "цвет фона.txt").read_bytes() == b"12"
    assert (destination / "main.py").read_bytes() == (project / "main.py").read_bytes()
    assert json.loads((destination / "project.json").read_text(encoding="utf-8"))["skills"] == ["память"]
    assert not (destination / ".vcomputer").exists()
    (destination / "main.py").write_bytes(b"my new work")
    before = _contents(destination)
    assert cli.main(args) == 2 and _contents(destination) == before
    empty = tmp_path / "Пустая папка"
    empty.mkdir()
    assert cli.main([*args[:2], str(empty)]) == 2
    assert list(empty.iterdir()) == [] and package.read_bytes() == data


def test_real_cli_roundtrip_with_relative_paths_and_linked_destination(project, tmp_path):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")

    def invoke(*args):
        return subprocess.run([sys.executable, "-m", "vcomputer", *args], cwd=tmp_path, env=env,
                              text=True, encoding="utf-8", capture_output=True, timeout=30)

    package = "Спрайт с тенью.vcproject"
    result = invoke("pack", project.name, "--output", package)
    assert result.returncode == 0 and "цвет фона" in result.stdout, result.stderr
    result = invoke("unpack", package, "Пример из архива")
    assert result.returncode == 0 and "не запускалась" in result.stdout, result.stderr
    destination = tmp_path / "Пример из архива"
    assert (destination / "main.py").read_bytes() == (project / "main.py").read_bytes()
    existing = tmp_path / "Мои файлы"
    existing.mkdir()
    link = tmp_path / "Ссылка"
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(existing), str(link))
    else:
        link.symlink_to(existing, target_is_directory=True)
    try:
        assert invoke("unpack", package, link.name).returncode == 2
        assert list(existing.iterdir()) == []
    finally:
        if os.name == "nt":
            link.rmdir()
        else:
            link.unlink()


@pytest.mark.parametrize("minimum, expected", [("0.1.0", 0), ("99.0.0", 2)])
def test_v1_archive_without_config_and_required_version(tmp_path, minimum, expected, capsys):
    package = tmp_path / "Пакет.vcproject"
    source = b"raise AssertionError()\n"
    manifest = {
        "format": "virtual-computer-project", "schema_version": 1, "title": "Урок",
        "entry": "main.py", "minimum_vcomputer": minimum,
        "files": {"main.py": {"size": len(source), "sha256": hashlib.sha256(source).hexdigest()}},
    }
    with zipfile.ZipFile(package, "w") as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
        archive.writestr("project/main.py", source)
    destination = tmp_path / "Урок"
    assert cli.main(["unpack", str(package), str(destination)]) == expected
    output = capsys.readouterr()
    assert minimum in (output.err if expected else output.out)
    if expected:
        assert not destination.exists()
    else:
        assert (destination / "main.py").read_bytes() == source
        repacked = tmp_path / "Копия.vcproject"
        assert cli.main(["pack", str(destination), "--output", str(repacked)]) == 0
        with zipfile.ZipFile(repacked) as archive:
            assert json.loads(archive.read("manifest.json"))["minimum_vcomputer"] == minimum


def test_invalid_or_oversized_package_does_not_create_destination(tmp_path, capsys):
    package = tmp_path / "broken.vcproject"
    destination = tmp_path / "Из пакета"
    args = ["unpack", str(package), str(destination)]
    assert cli.main(args) == 2
    package.write_bytes(b"bad")
    assert cli.main(args) == 2
    with package.open("wb") as stream:
        stream.truncate(project_exchange.MAX_PACKAGE_BYTES + 1)
    assert cli.main(args) == 2
    assert "МиБ" in capsys.readouterr().err
    assert not destination.exists()
