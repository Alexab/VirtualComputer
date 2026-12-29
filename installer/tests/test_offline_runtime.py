"""Контроль комплектности Full на инертных архивах. Не запускать Setup или код из комплекта."""

import io
import json
import subprocess
import tarfile
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from installer import verify_offline_runtime as runtime


def _python():
    files = [
        "python.exe", "pythonw.exe", "python313.dll", "vcruntime140.dll",
        "Lib/site-packages/pip/__main__.py", "Lib/idlelib/__main__.py",
        "DLLs/_tkinter.pyd", "Lib/tkinter/__init__.py",
    ]
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w:gz") as tg:
        for name in files:
            data = name.encode()
            info = tarfile.TarInfo(f"python/{name}")
            info.size = len(data)
            tg.addfile(info, io.BytesIO(data))
    return output.getvalue()


def _wheel(name, version, omit):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as wh:
        meta = f"Name: {name}\nVersion: {version}\n"
        if name == "vcomputer":
            meta += ("Requires-Dist: pygame-ce>=2.4\nRequires-Dist: markdown>=3.5\n"
                     "Requires-Dist: tomli; python_version < '3.11'\n"
                     "Requires-Dist: pystray; extra == 'tray'\n")
        wh.writestr(f"{name}-{version}.dist-info/METADATA", meta)
        if name == "pygame_ce":
            for module in ("base", "display", "surface", "font", "mixer"):
                if module != omit:
                    wh.writestr(f"pygame/{module}.cp313-win_amd64.pyd", module)
            if omit != "sdl":
                wh.writestr("pygame/SDL2.dll", "sdl")
    return output.getvalue()


def _full(tmp_path, omit=None):
    full = tmp_path / "test-full.exe"
    app = "vcomputer-0.1.2-py3-none-any.whl"
    markdown_version = "3.2" if omit == "version" else "3.6"
    tag = "cp310" if omit == "tag" else "cp313"
    manifest = {
        "version": "0.1.2-test",
        "python": {"file": "python.tar.gz", "version": "3.13.18", "python": "cp313"},
        "vcredist": {"file": "vc_redist.x64.exe", "version": "14.44"},
        "vcomputer_wheel": {"file": app},
        "wheels": [
            {"python": tag, "file": "pygame_ce-2.5.8-cp313-cp313-win_amd64.whl"},
            {"python": "any", "file": f"markdown-{markdown_version}-py3-none-any.whl"},
        ],
    }
    with zipfile.ZipFile(full, "w") as setup:
        setup.writestr("manifest.json", json.dumps(manifest))
        if omit != "redist":
            setup.writestr("vcredist/vc_redist.x64.exe", "fixture")
        setup.writestr("python/python.tar.gz", _python())
        setup.writestr(f"vcomputer/{app}", _wheel("vcomputer", "0.1.2", omit))
        setup.writestr("wheels/" + manifest["wheels"][0]["file"], _wheel("pygame_ce", "2.5.8", omit))
        setup.writestr("wheels/" + manifest["wheels"][1]["file"], _wheel("markdown", markdown_version, omit))
    return full


def fake_llvm(command, cwd, **kwargs):
    assert command[:2] == ["llvm-readobj", "--coff-imports"]
    lines = []
    for key in command[2:]:
        assert key.endswith(".bin")
        name = (Path(cwd) / key).read_text(encoding="utf-8")
        lines += [f"File: {key}", "Format: COFF-x86-64"]
        if name == "python.exe":
            lines += ["Import {", "  Name: VCRUNTIME140.dll", "}"]
        if name == "display":
            lines += ["DelayImport {", "  Name: SDL2.dll", "}"]
    return subprocess.CompletedProcess(command, 0, stdout="\n".join(lines), stderr="")


@pytest.fixture
def llvm(monkeypatch):
    # Не подменять subprocess.run у platform и packaging при чтении Requires-Dist.
    monkeypatch.setattr(runtime, "subprocess", SimpleNamespace(run=fake_llvm))


def test_full_matches_default_interpreter_and_skips_optional_dependencies(tmp_path, llvm):
    report = runtime.inspect_full(_full(tmp_path))
    assert report["vc_local_importers"] == {"vcruntime140.dll": 1}
    assert report["packages"] == {"vcomputer": "0.1.2", "pygame-ce": "2.5.8", "markdown": "3.6"}
    assert report["mode"] == "static-own-python"


@pytest.mark.parametrize(("omit", "message"), [
    ("redist", "vc_redist"), ("tag", "pygame_ce"), ("version", "markdown>=3.5"),
    ("mixer", "mixer.cp313"), ("sdl", "display.*sdl2.dll"),
])
def test_full_rejects_missing_or_incompatible_components(tmp_path, llvm, omit, message):
    with pytest.raises(ValueError, match=message):
        runtime.inspect_full(_full(tmp_path, omit))


def test_runtime_in_an_unrelated_folder_cannot_satisfy_python():
    imports = {"python/python.exe": {"vcruntime140.dll"}, "pygame/vcruntime140.dll": set()}
    with pytest.raises(ValueError, match="python.exe -> vcruntime140.dll"):
        runtime._check_imports(imports)


def test_optional_media_foundation_is_specific_to_camera():
    camera = {"pygame/_camera.cp313-win_amd64.pyd": {"mf.dll", "user32.dll"}}
    assert runtime._check_imports(camera)["optional_camera_system_dlls"] == ["mf.dll"]
    with pytest.raises(ValueError, match="base.*mf.dll"):
        runtime._check_imports({"pygame/base.pyd": {"mf.dll"}})
