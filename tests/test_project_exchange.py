import hashlib
import io
import json
import os
import struct
import zipfile
import zlib

import pytest

from vcomputer.project_exchange import FORMAT, ProjectError, ProjectPortfolio


def _one_pixel_png():
    def chunk(name, value):
        return (struct.pack(">I", len(value)) + name + value +
                struct.pack(">I", zlib.crc32(name + value) & 0xFFFFFFFF))
    return (b"\x89PNG\r\n\x1a\n" +
            chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00\xff")) +
            chunk(b"IEND", b""))


def test_portfolio_package_excludes_local_state_and_imports_to_a_new_folder(tmp_path):
    source_root = tmp_path / "source"
    source = ProjectPortfolio(source_root, source_root / ".vcomputer")
    item = source.create("Тестовый проект", "Учебная игра", ["графика", "циклы"])
    folder = source.folder(item["id"])
    (folder / "assets").mkdir()
    (folder / "assets" / "sprite.png").write_bytes(b"asset")
    (folder / "private.txt").write_text("не включать", encoding="utf-8")
    (folder / ".env").write_text("secret", encoding="utf-8")
    (folder / "disk").mkdir(exist_ok=True)
    (folder / "disk" / "save.txt").write_text("personal save", encoding="utf-8")

    title, package = source.export(item["id"])
    assert title == "Тестовый проект"
    with zipfile.ZipFile(io.BytesIO(package)) as archive:
        names = set(archive.namelist())
        assert "project/main.py" in names
        assert "project/assets/sprite.png" in names
        assert "project/vcomputer.toml" in names
        assert not any("private" in name or ".env" in name or "/disk/" in name for name in names)
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["format"] == FORMAT
        assert "main.py" in manifest["files"]

    target_root = tmp_path / "target"
    target = ProjectPortfolio(target_root, target_root / ".vcomputer")
    imported = target.import_archive(package)
    imported_folder = target.folder(imported["id"])
    assert imported["title"] == "Тестовый проект"
    assert imported_folder != folder
    assert (imported_folder / "main.py").is_file()
    assert (imported_folder / "assets" / "sprite.png").read_bytes() == b"asset"
    assert not (imported_folder / "disk" / "save.txt").exists()
    assert not (imported_folder / "private.txt").exists()


def _package(files, **extra):
    manifest_files = {name: {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                      for name, data in files.items()}
    manifest = {"format": FORMAT, "schema_version": 1, "title": "Пакет", "description": "",
                "skills": [], "entry": "main.py", "minimum_vcomputer": "0.1.0",
                "files": manifest_files, **extra}
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
        for name, data in files.items():
            archive.writestr("project/" + name, data)
    return stream.getvalue()


def test_import_rejects_path_traversal_and_preserves_workspace(tmp_path):
    root = tmp_path / "learner"
    portfolio = ProjectPortfolio(root, root / ".vcomputer")
    package = _package({"main.py": b"print('ok')\n", "../escaped.py": b"print('bad')"})
    with pytest.raises(ProjectError):
        portfolio.import_archive(package)
    assert not (tmp_path / "escaped.py").exists()
    assert portfolio.list() == []


def test_import_rejects_future_version_before_writing_files(tmp_path):
    root = tmp_path / "learner"
    portfolio = ProjectPortfolio(root, root / ".vcomputer")
    package = _package({"main.py": b"print('ok')\n"}, minimum_vcomputer="99.0.0")
    with pytest.raises(ProjectError, match="требует Virtual Computer"):
        portfolio.import_archive(package)
    assert not (root / "projects").exists()


def test_read_only_source_and_minimum_version_survive_reexport(tmp_path, monkeypatch):
    import vcomputer.project_exchange as exchange
    monkeypatch.setattr(exchange, "__version__", "0.2.0.dev3")
    store = ProjectPortfolio(tmp_path, tmp_path / ".vcomputer")
    files = {"main.py": b"raise SystemExit(1)", "lib/map.py": b"pass", "README.md": b"notes"}
    for bad in ["0.2.0", "0.2.0.dev4", "0.2.0.dev2 junk", "0.1.1\n"]:
        with pytest.raises(ProjectError, match="Virtual Computer"):
            store.import_archive(_package(files, minimum_vcomputer=bad))
    project = store.import_archive(_package(files, minimum_vcomputer="0.1.1"))
    key = project["id"]
    assert project["minimum_vcomputer"] == "0.1.1"
    for name in files:
        assert store.source(key, name) == files[name].decode()
    for name in (None, "project.json", "../main.py", "disk/main.py", "nope.py"):
        with pytest.raises(ProjectError):
            store.source(key, name)
    store.update(key, "Другая вывеска")
    with zipfile.ZipFile(io.BytesIO(store.export(key)[1])) as package:
        assert json.loads(package.read("manifest.json"))["minimum_vcomputer"] == "0.1.1"


def test_export_requires_current_preview_and_preserves_original_files(tmp_path):
    collection = ProjectPortfolio(tmp_path, tmp_path / ".vcomputer")
    key = collection.create("Луна", "Вид из окна")["id"]
    folder = collection.folder(key)
    asset = folder / "assets" / "note.txt"
    asset.parent.mkdir()
    asset.write_bytes(b"first")
    preview = collection.export_preview(key)
    assert preview["title"] == "Луна"
    assert {row["path"] for row in preview["files"] if row["required"]} == {
        "main.py", "vcomputer.toml", "project.json"}
    assert {row["path"] for row in preview["files"]} == set(collection.list()[0]["files"])
    asset.write_bytes(b"other")
    with pytest.raises(ProjectError, match="изменился"):
        collection.export(key, fingerprint=preview["fingerprint"])
    preview = collection.export_preview(key)
    for bad in (["project.json"], ["main.py"], ["vcomputer.toml"], ["private.txt"], "README.md", [None]):
        with pytest.raises(ProjectError, match="дополнительных"):
            collection.export(key, fingerprint=preview["fingerprint"], exclude=bad)
    _, package = collection.export(key, fingerprint=preview["fingerprint"], exclude=["assets/note.txt"])
    with zipfile.ZipFile(io.BytesIO(package)) as archive:
        assert "project/assets/note.txt" not in archive.namelist()
        assert "assets/note.txt" not in json.loads(archive.read("manifest.json"))["files"]
    assert asset.read_bytes() == b"other"
    collection.update(key, "Солнце")
    with pytest.raises(ProjectError, match="изменился"):
        collection.export(key, fingerprint=preview["fingerprint"])


def test_import_destination_is_inside_the_chosen_workspace(tmp_path):
    root = tmp_path / "Занятие"
    collection = ProjectPortfolio(root, root / ".vcomputer")
    elsewhere = tmp_path / "Мои файлы"
    elsewhere.mkdir()
    try:
        (root / "projects").symlink_to(elsewhere, target_is_directory=True)
    except OSError:
        pytest.skip("нет прав на символьные ссылки")
    _assert_linked_projects_rejected(collection, elsewhere)


@pytest.mark.skipif(os.name != "nt", reason="NTFS junction")
def test_import_destination_rejects_windows_junction(tmp_path):
    import _winapi

    root = tmp_path / "Занятие"
    collection = ProjectPortfolio(root, root / ".vcomputer")
    elsewhere = tmp_path / "Мои файлы"
    elsewhere.mkdir()
    link = root / "projects"
    _winapi.CreateJunction(str(elsewhere), str(link))
    try:
        _assert_linked_projects_rejected(collection, elsewhere)
    finally:
        link.rmdir()


def _assert_linked_projects_rejected(collection, elsewhere):
    with pytest.raises(ProjectError, match="ссылкой"):
        collection.import_archive(_package({"main.py": b"pass"}))
    with pytest.raises(ProjectError, match="ссылкой"):
        collection.create("Тест")
    assert not list(elsewhere.iterdir())


def test_import_rejects_hash_mismatch_and_windows_unsafe_names(tmp_path):
    root = tmp_path / "learner"
    portfolio = ProjectPortfolio(root, root / ".vcomputer")
    bad_hash = _package({"main.py": b"print('ok')\n"})
    with zipfile.ZipFile(io.BytesIO(bad_hash), "a") as archive:
        manifest = json.loads(archive.read("manifest.json"))
        manifest["files"]["main.py"]["sha256"] = "0" * 64
        altered = io.BytesIO()
        with zipfile.ZipFile(altered, "w") as replacement:
            replacement.writestr("manifest.json", json.dumps(manifest))
            replacement.writestr("project/main.py", b"print('ok')\n")
    with pytest.raises(ProjectError, match="Контрольная сумма"):
        portfolio.import_archive(altered.getvalue())

    unsafe = _package({"main.py": b"print('ok')\n", "assets/CON.txt": b"bad"})
    with pytest.raises(ProjectError, match="Windows"):
        portfolio.import_archive(unsafe)


def test_update_changes_metadata_and_export_sanitizes_project_json(tmp_path):
    root = tmp_path / "learner"
    portfolio = ProjectPortfolio(root, root / ".vcomputer")
    item = portfolio.create("Первое название", "Описание", ["циклы"])
    folder = portfolio.folder(item["id"])
    (folder / "project.json").write_text('{"private_progress": "не переносить"}', encoding="utf-8")
    updated = portfolio.update(item["id"], "Новое название", "Обновлено", ["звук"])
    assert updated["title"] == "Новое название"
    _, package = portfolio.export(item["id"])
    with zipfile.ZipFile(io.BytesIO(package)) as archive:
        project_meta = json.loads(archive.read("project/project.json"))
    assert project_meta["title"] == "Новое название"
    assert "private_progress" not in project_meta


def test_preview_is_validated_displayed_and_transferred(tmp_path):
    root = tmp_path / "learner"
    portfolio = ProjectPortfolio(root, root / ".vcomputer")
    item = portfolio.create("Снимок", "", [])
    png = _one_pixel_png()
    portfolio.set_preview(item["id"], png)
    listed = portfolio.list()[0]
    assert listed["preview"]
    _, package = portfolio.export(item["id"])
    target_root = tmp_path / "second"
    target = ProjectPortfolio(target_root, target_root / ".vcomputer")
    imported = target.import_archive(package)
    assert (target.folder(imported["id"]) / "preview.png").read_bytes() == png
    with pytest.raises(ProjectError):
        portfolio.set_preview(item["id"], b"\x89PNG\r\n\x1a\n" + bytes(32))


def test_bundled_samples_import_as_complete_projects(tmp_path):
    root = tmp_path / "learner"
    portfolio = ProjectPortfolio(root, root / ".vcomputer")
    samples = portfolio.samples()
    assert {item["id"] for item in samples} == {"snake", "ball", "paint"}

    for sample in samples:
        imported = portfolio.import_sample(sample["id"])
        folder = portfolio.folder(imported["id"])
        assert (folder / "main.py").is_file()
        assert (folder / "README.md").is_file()
        assert (folder / "vcomputer.toml").is_file()
        assert "MIT License" in (folder / "LICENSE").read_text(encoding="utf-8")
        assert imported["title"] == sample["title"]
        assert str(folder).startswith(str((root / "projects").resolve()))
        title, package = portfolio.export(imported["id"])
        assert title == sample["title"]
        with zipfile.ZipFile(io.BytesIO(package)) as archive:
            assert "project/LICENSE" in archive.namelist()

    with pytest.raises(ProjectError, match="не найден"):
        portfolio.import_sample("../outside")
