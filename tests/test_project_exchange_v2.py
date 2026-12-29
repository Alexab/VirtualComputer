"""Перенос Python, ассемблера и схем. Запуск всегда отдельное явное действие."""

import hashlib
import io
import json
import os
import subprocess
import sys
import threading
import zipfile
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from vcomputer import cli, project_exchange as exchange
from vcomputer.learning import LearningService, LearningWorkspace, RunSession
from vcomputer.project_exchange import (
    ProjectError, ProjectPortfolio, pack_folder, preview_folder, unpack_folder,
)


def _project(folder, entry="main.asm", isa=None, devices=None):
    source = folder / entry
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text("HALT\n" if entry.endswith(".asm") else "print('hello')\n", encoding="utf-8")
    config = f'[run]\nmain = "{entry}"\n'
    if isa is not None:
        config += f"isa = {isa}\n"
    if devices is not None:
        config += '[lab]\nprofile = 3\ncircuit = "circuit.json"\n'
        modules = [{"id": f"unit{i}", "type": name, "version": 1, "params": {}}
                   for i, name in enumerate(devices)]
        circuit = {"version": 1, "modules": modules, "wires": []}
        (folder / "circuit.json").write_text(json.dumps(circuit), encoding="utf-8")
    (folder / "vcomputer.toml").write_text(config, encoding="utf-8")
    return folder


def _pack(folder):
    return pack_folder(folder, fingerprint=preview_folder(folder)["fingerprint"])


def _manifest(package):
    with zipfile.ZipFile(io.BytesIO(package)) as archive:
        return json.loads(archive.read("manifest.json"))


def _edit(package, *, changes=None, replace=None):
    stream = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(package)) as src, zipfile.ZipFile(stream, "w") as dst:
        manifest = json.loads(src.read("manifest.json"))
        manifest.update(changes or {})
        dst.writestr("manifest.json", json.dumps(manifest))
        for name in src.namelist():
            if name != "manifest.json":
                dst.writestr(name, (replace or {}).get(name, src.read(name)))
    return stream.getvalue()


def test_asm_cli_portfolio_roundtrip_mixed_sources_and_protected_entry(tmp_path, capsys):
    entry = "исходники/Мой экран.asm"
    folder = _project(tmp_path / "Два языка", entry)
    (folder / "main.py").write_text("raise AssertionError('не запускать')\n", encoding="utf-8")
    (folder / "assets").mkdir()
    (folder / "assets" / "map.bin").write_bytes(b"map")
    (folder / "disk").mkdir()
    (folder / "disk" / "save.asm").write_bytes(b"private")
    (folder / "circuit.json").write_bytes(b"unrelated")
    preview = preview_folder(folder)
    required = {f["path"] for f in preview["files"] if f["required"]}
    assert required == {entry, "project.json", "vcomputer.toml"}
    for name in required:
        with pytest.raises(ProjectError, match="дополнительных"):
            pack_folder(folder, fingerprint=preview["fingerprint"], exclude=[name])
    target = tmp_path / "Обмен.vcproject"
    assert cli.main(["pack", str(folder), "--output", str(target)]) == 0
    assert entry in capsys.readouterr().out
    package = target.read_bytes()
    manifest = _manifest(package)
    assert manifest["schema_version"] == 2
    assert manifest["entry"] == entry and manifest["language"] == "asm"
    assert manifest["isa_version"] == 1 and manifest["device_profile"] == 2
    assert manifest["minimum_vcomputer"] == "0.1.2"
    assert manifest["required_devices"] == []
    assert set(manifest["files"]) == required | {"main.py", "assets/map.bin"}
    assert manifest["files"]["assets/map.bin"] == {"size": 3, "sha256": hashlib.sha256(b"map").hexdigest()}
    assert not (folder / "project.json").exists()
    store = ProjectPortfolio(tmp_path, tmp_path / ".vcomputer")
    item = store.import_archive(package)
    ident = item["id"]
    assert item["entry"] == entry
    assert store.entry_path(ident) == store.folder(ident) / entry
    assert store.source(ident, entry).strip() == "HALT"
    assert "AssertionError" in store.source(ident, "main.py")
    store.update(ident, "Компьютер", "Описание", ["память"])
    store.assess(ident, "text_video", "В программе", "Видеопамять")
    assert not store.assessments()[0]["changed"]
    changed = store.export(ident)[1]
    assert _manifest(changed)["entry"] == entry
    assert _manifest(changed)["minimum_vcomputer"] == "0.1.2"
    store.entry_path(ident).write_bytes(b"HALT\nHALT\n")
    assert store.assessments()[0]["changed"]
    target.write_bytes(changed)
    dest = tmp_path / "Импорт"
    assert cli.main(["unpack", str(target), str(dest)]) == 0
    log = capsys.readouterr().out
    assert entry in log and "asm" in log and "не запускалась" in log
    assert (dest / entry).read_bytes() == (folder / entry).read_bytes()
    assert json.loads((dest / "project.json").read_bytes())["entry"] == entry


@pytest.mark.parametrize("version", range(1, 6))
def test_legacy_projects_import_and_reexport_without_forcing_format_2(tmp_path, version, monkeypatch):
    monkeypatch.setattr(exchange, "__version__", "0.1.4")
    folder = _project(tmp_path / "Пример", "main.py")
    archive = _edit(_pack(folder), changes={"minimum_vcomputer": f"0.2.0.dev{version}"})
    store = ProjectPortfolio(tmp_path, tmp_path / ".vcomputer")
    imported = store.import_archive(archive)
    assert imported["minimum_vcomputer"] == "0.1.2"
    assert imported["entry"] == "main.py" and imported["language"] == "python"
    renewed = _manifest(store.export(imported["id"])[1])
    assert renewed["schema_version"] == 1 and renewed["minimum_vcomputer"] == "0.1.2"


def test_python_can_be_the_primary_language_in_a_mixed_project(tmp_path):
    src = _project(tmp_path / "Python", "main.py")
    (src / "example.asm").write_bytes(b"HALT\n")
    (src / "project.json").write_bytes(b'{"minimum_vcomputer":"0.1.0"}')
    package = _pack(src)
    manifest = _manifest(package)
    assert manifest["schema_version"] == 2 and manifest["language"] == "python"
    assert manifest["minimum_vcomputer"] == "0.1.2"
    assert "isa_version" not in manifest
    assert "example.asm" in unpack_folder(package, tmp_path / "import")["files"]


@pytest.mark.parametrize("entry,isa,devices,minimum", [
    ("demo.asm", 2, None, "0.1.2"), ("main.asm", 3, None, "0.1.2"),
    ("main.py", None, ["led", "button", "led"], "0.1.2"),
    ("main.asm", 1, ["door", "switch", "traffic"], "0.1.2"),
    ("main.asm", 3, ["knob", "uart", "i2c", "spi"], "0.1.2"),
])
def test_profile_and_isa_are_checked_before_writing_and_before_launch(tmp_path, monkeypatch,
                                                                     entry, isa, devices, minimum):
    monkeypatch.setattr(exchange, "__version__", "0.1.2")
    folder = _project(tmp_path / "Схема", entry, isa, devices)
    preview = preview_folder(folder)
    assert preview["minimum_vcomputer"] == minimum
    if devices:
        assert preview["required_devices"] == sorted(set(devices))
        assert preview["device_profile"] == 3 and preview["circuit"] == "circuit.json"
        with pytest.raises(ProjectError, match="дополнительных"):
            pack_folder(folder, fingerprint=preview["fingerprint"], exclude=["circuit.json"])
    package = _pack(folder)
    store = ProjectPortfolio(tmp_path, tmp_path / ".vcomputer")
    item = store.import_archive(package)
    assert store.entry_path(item["id"]).name == entry
    if devices:
        assert json.loads(store.source(item["id"], "circuit.json"))["modules"][0]["type"] == devices[0]
        store.assess(item["id"], "keyboard_input", "Кнопка", "Сигнал")
        path = store.folder(item["id"]) / "circuit.json"
        path.write_bytes(path.read_bytes() + b"\n")
        assert store.assessments()[0]["changed"]
    monkeypatch.setattr(exchange, "__version__", "0.1.1")
    with pytest.raises(ProjectError, match=minimum):
        unpack_folder(package, tmp_path / "Новая папка")
    assert not (tmp_path / "Новая папка").exists()
    assert minimum in store.list()[0]["compatibility_error"]
    with pytest.raises(ProjectError, match=minimum):
        store.entry_path(item["id"])



@pytest.mark.parametrize("entry,version", [("main.py", "0.1.3"), ("main.asm", "0.1.4"), ("main.asm", "0.1.14")])
def test_internal_preview_versions_require_explicit_migration(tmp_path, monkeypatch, entry, version):
    monkeypatch.setattr(exchange, "__version__", "0.1.2")
    monkeypatch.delenv("VCOMPUTER_PREVIEW_PROJECTS", raising=False)
    folder = _project(tmp_path / "Пример", entry)
    package = _edit(_pack(folder), changes={"minimum_vcomputer": version})
    store = ProjectPortfolio(tmp_path, tmp_path / ".vcomputer")
    with pytest.raises(ProjectError, match=version):
        store.import_archive(package)
    monkeypatch.setenv("VCOMPUTER_PREVIEW_PROJECTS", "1")
    imported = store.import_archive(package)
    assert imported["minimum_vcomputer"] == "0.1.2"
    assert _manifest(store.export(imported["id"])[1])["minimum_vcomputer"] == "0.1.2"
    with pytest.raises(ProjectError, match="0.1.15"):
        store.import_archive(_edit(package, changes={"minimum_vcomputer": "0.1.15"}))


@pytest.mark.parametrize("changes", [
    {"schema_version": 1}, {"schema_version": 3}, {"schema_version": True}, {"entry": "../main.asm"},
    {"entry": "other.py"}, {"language": "python"}, {"isa_version": True}, {"isa_version": 4},
    {"device_profile": 3}, {"circuit": "circuit.json"}, {"required_devices": ["lamp"]},
    {"minimum_vcomputer": "0.1.1"},
])
def test_conflicting_manifests_do_not_create_output(tmp_path, changes):
    folder = _project(tmp_path / "Исходник")
    (folder / "other.py").write_bytes(b"pass")
    with pytest.raises(ProjectError):
        unpack_folder(_edit(_pack(folder), changes=changes), tmp_path / "import")
    assert not (tmp_path / "import").exists()


def test_integrity_of_sources_config_and_circuit(tmp_path, monkeypatch):
    monkeypatch.setattr(exchange, "__version__", "0.1.8")
    folder = _project(tmp_path / "Схема", devices=["led"])
    archive = _pack(folder)
    for name in ("circuit.json", "vcomputer.toml", "main.asm"):
        with pytest.raises(ProjectError, match="Контрольная сумма"):
            unpack_folder(_edit(archive, replace={"project/" + name: b"altered"}), tmp_path / "import")
    with pytest.raises(ProjectError, match="required_devices"):
        unpack_folder(_edit(archive, changes={"required_devices": []}), tmp_path / "import")
    (folder / "circuit.json").unlink()
    with pytest.raises(ProjectError, match="circuit.json"):
        preview_folder(folder)
    _project(folder, devices=["unknown"])
    with pytest.raises(ProjectError, match="Тип устройства"):
        preview_folder(folder)


@pytest.mark.parametrize("kind,version", [("meter", 1), ("led", 2)])
def test_unknown_device_opens_verified_sources_only_without_installing_project(tmp_path, monkeypatch, kind, version):
    monkeypatch.setattr(exchange, "__version__", "0.1.8")
    source = _project(tmp_path / "Пример", devices=["led"])
    (source / "README.md").write_bytes(b"Read me")
    (source / "main.py").write_bytes(b"raise AssertionError()")
    (source / "assets").mkdir()
    (source / "assets" / "data.bin").write_bytes(b"not a source")
    package = _pack(source)
    circuit = json.loads((source / "circuit.json").read_bytes())
    circuit["modules"][0].update(type=kind, version=version)
    raw = json.dumps(circuit).encode()
    files = _manifest(package)["files"]
    files["circuit.json"] = {"size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    archive = _edit(package, changes={"files": files, "minimum_vcomputer": "0.1.9", "required_devices": [kind]},
                    replace={"project/circuit.json": raw})
    root = tmp_path / "Ученик"
    store = ProjectPortfolio(root, root / ".vcomputer")
    result = store.import_archive(archive)
    assert result["read_only"] and "id" not in result and "path" not in result
    assert kind in result["compatibility_error"] and f"версия {version}" in result["compatibility_error"]
    assert "0.1.9" in result["compatibility_error"]
    assert set(result["sources"]) == {"main.asm", "main.py", "README.md", "circuit.json", "vcomputer.toml"}
    assert result["sources"]["main.asm"].strip() == "HALT"
    assert json.loads(result["sources"]["circuit.json"]) == circuit
    assert not (root / "projects").exists() and store.list() == []
    with pytest.raises(ProjectError, match="Тип устройства"):
        unpack_folder(archive, tmp_path / "unpacked")
    assert not (tmp_path / "unpacked").exists()
    with pytest.raises(ProjectError, match="Контрольная сумма"):
        store.import_archive(_edit(archive, replace={"project/main.asm": b"changed"}))
    with pytest.raises(ProjectError, match="required_devices"):
        store.import_archive(_edit(archive, changes={"required_devices": []}))


def test_invalid_known_wiring_is_rejected_before_export(tmp_path, monkeypatch):
    monkeypatch.setattr(exchange, "__version__", "0.1.8")
    folder = _project(tmp_path / "Цепь", devices=["led"])
    circuit = json.loads((folder / "circuit.json").read_bytes())
    circuit["wires"] = [["unit0.in", "P9"]]
    (folder / "circuit.json").write_text(json.dumps(circuit), encoding="utf-8")
    with pytest.raises(ProjectError, match="контакта"):
        preview_folder(folder)


@pytest.mark.parametrize("setting", [
    'main = "../main.asm"', 'main = "disk/main.asm"', 'main = "missing.asm"',
    'main = "main.asm"\nisa = 0', 'main = "main.asm"\nisa = true', 'main = "main.asm"\nisa = 4',
    'main = "main.asm"\n[lab]\ncircuit = "circuit.json"',
    'main = "main.asm"\n[lab]\nprofile = 2\ncircuit = "circuit.json"',
    'main = "main.asm"\n[lab]\nprofile = 3\ncircuit = "../circuit.json"',
])
def test_changed_configuration_blocks_launch_and_export(tmp_path, setting):
    store = ProjectPortfolio(tmp_path, tmp_path / ".vcomputer")
    folder = _project(tmp_path / "Лампа")
    project = store.add(folder, "Лампа")
    (folder / "vcomputer.toml").write_text("[run]\n" + setting, encoding="utf-8")
    with pytest.raises(ProjectError):
        store.entry_path(project["id"])
    with pytest.raises(ProjectError):
        store.export(project["id"])
    assert store.list()[0]["compatibility_error"]
    assert store.source(project["id"], "main.asm").strip() == "HALT"


def test_portfolio_http_run_uses_project_entry_and_revalidates_current_config(tmp_path, monkeypatch):
    workspace = LearningWorkspace(tmp_path)
    service = LearningService(workspace)
    folder = _project(tmp_path / "Программы", "src/лампа.asm", devices=["led"])
    project = workspace.portfolio.add(folder, "Лампа")
    calls = []

    def fake_start(root, inspector=False, *, entry):
        calls.append((root, inspector, entry))
        return 34

    monkeypatch.setattr(service.run_session, "start", fake_start)
    with ThreadingHTTPServer(("127.0.0.1", 0), service.handler()) as server:
        server.expected_host = f"127.0.0.1:{server.server_port}"
        server.origin = f"http://{server.expected_host}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def run(action="run"):
            req = Request(server.origin + "/api/portfolio/" + action,
                          data=json.dumps({"id": project["id"], "inspector": True}).encode(),
                          headers={"X-VC-Token": service.token, "Origin": server.origin,
                                   "Content-Type": "application/json"})
            with urlopen(req, timeout=5) as response:
                return json.load(response)

        try:
            sample = run("lab")
            assert sample["language"] == "asm" and sample["code"].strip() == "HALT"
            assert sample["circuit"] == json.loads((folder / "circuit.json").read_bytes())
            assert not calls
            assert run() == {"pid": 34, "path": str(folder / "src/лампа.asm")}
            (folder / "project.json").write_bytes(b'{"minimum_vcomputer":"99.0.0"}')
            with pytest.raises(HTTPError) as error:
                run("lab")
            assert error.value.code == 400
            with pytest.raises(HTTPError) as error:
                run()
            assert error.value.code == 400
            assert calls == [(folder, True, "src/лампа.asm")]
        finally:
            server.shutdown()
            thread.join(5)


@pytest.mark.parametrize("entry,language", [("опыт/лампа.py", "python"), ("main.asm", "asm")])
def test_imported_circuit_is_read_as_a_copy_without_starting_or_changing_source(tmp_path, entry, language):
    source = _project(tmp_path / "Оригинал", entry, devices=["button", "led"])
    circuit = json.loads((source / "circuit.json").read_bytes())
    circuit["wires"] = [["unit0.out", "P2"], ["P5", "unit1.in"]]
    (source / "circuit.json").write_text(json.dumps(circuit), encoding="utf-8")
    store = ProjectPortfolio(tmp_path, tmp_path / ".vcomputer")
    item = store.import_archive(_pack(source))
    ident = item["id"]
    before = store.export_preview(ident)["fingerprint"]
    sample = store.lab_example(ident)
    assert sample == {"language": language, "code": (source / entry).read_bytes().decode(), "circuit": circuit}
    sample["circuit"]["wires"].clear()
    assert store.lab_example(ident)["circuit"] == circuit
    assert store.export_preview(ident)["fingerprint"] == before
    (store.folder(ident) / "circuit.json").write_bytes(b"invalid")
    with pytest.raises(ProjectError, match="circuit.json"):
        store.lab_example(ident)
    ordinary = store.create("Python")
    with pytest.raises(ProjectError, match="нет схемы"):
        store.lab_example(ordinary["id"])


def test_nonstandard_python_entry_runs_in_its_project_root(tmp_path):
    entry = "исходники/экран.py"
    folder = _project(tmp_path / "Папка", entry)
    (folder / "main.py").write_bytes(b"raise AssertionError()")
    store = ProjectPortfolio(tmp_path, tmp_path / ".vcomputer")
    item = store.import_archive(_pack(folder))
    session = RunSession()
    try:
        session.start(store.folder(item["id"]), entry=item["entry"])
        session.process.wait(timeout=15)
        state = session.status()
        assert state["script"] == str(store.entry_path(item["id"]))
        assert state["returncode"] == 0 and "hello" in state["output"]
    finally:
        session.stop()


def test_cli_runs_imported_asm_without_using_python_sibling(tmp_path):
    source = _project(tmp_path / "Программа", "источник/лампа.asm")
    (source / "main.py").write_bytes(b"raise AssertionError()")
    store = ProjectPortfolio(tmp_path, tmp_path / ".vcomputer")
    item = store.import_archive(_pack(source))
    env = dict(os.environ, SDL_AUDIODRIVER="dummy", SDL_VIDEODRIVER="dummy", VCOMPUTER_EXIT="1",
               PYTHONIOENCODING="utf-8")
    result = subprocess.run([sys.executable, "-m", "vcomputer", "run", "--", item["entry"]],
                            cwd=store.folder(item["id"]), env=env, timeout=20,
                            capture_output=True, encoding="utf-8")
    assert result.returncode == 0, (result.stdout, result.stderr)
