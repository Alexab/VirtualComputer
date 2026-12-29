"""Статическая проверка Full в режиме «Свой Python», без сети и запуска кода комплекта.

python installer/verify_offline_runtime.py FULL.exe [FULL.exe ...]
Нужны packaging из окружения сборки и llvm-readobj из LLVM (только на машине проверки).
Результат не доказывает запуск на чистой Windows. Импорты PE не охватывают LoadLibrary,
права на установку системного VC++ Runtime, наличие компонентов Windows и работу устройств.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import subprocess
import tarfile
import tempfile
import zipfile
from collections import Counter
from email.parser import BytesHeaderParser
from pathlib import Path, PurePosixPath

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name, parse_wheel_filename

# Закрытый список ожидаемых системных импортов. Не сверять с System32 машины сборки:
# установленная на ней библиотека не гарантирует её наличия на учебной машине.
WINDOWS_DLLS = {
    "advapi32.dll", "bcrypt.dll", "comctl32.dll", "comdlg32.dll", "crypt32.dll",
    "gdi32.dll", "imm32.dll", "iphlpapi.dll", "kernel32.dll", "msvcrt.dll", "netapi32.dll",
    "ole32.dll", "oleaut32.dll", "propsys.dll", "rpcrt4.dll", "setupapi.dll", "shell32.dll",
    "shlwapi.dll", "user32.dll", "userenv.dll", "version.dll", "winmm.dll", "ws2_32.dll",
}
MEDIA_FOUNDATION = {"mf.dll", "mfplat.dll", "mfreadwrite.dll"}


def _check_requirements(metadata, python):
    """Проверить реальные Requires-Dist для Windows и целевой версии, без extras."""
    env = {
        "extra": "", "os_name": "nt", "platform_system": "Windows", "sys_platform": "win32",
        "platform_machine": "AMD64", "python_version": ".".join(python.split(".")[:2]),
        "python_full_version": python, "implementation_name": "cpython",
        "implementation_version": python, "platform_python_implementation": "CPython",
    }
    for name, info in metadata.items():
        if python not in SpecifierSet(info.get("Requires-Python", "")):
            raise ValueError(f"{name}: несовместим с Python {python}")
        for line in info.get_all("Requires-Dist", []):
            req = Requirement(line)
            if req.marker and not req.marker.evaluate(env):
                continue
            dep = metadata.get(canonicalize_name(req.name))
            if req.url or not dep or dep["Version"] not in req.specifier:
                raise ValueError(f"{name}: комплект не удовлетворяет {line}")


def _selected_wheels(manifest):
    """Повторить выбор Setup.Engine.GetWheels. Нельзя учитывать лишние файлы в ZIP."""
    tag = manifest["python"]["python"]
    wheels = manifest["wheels"]
    yield "vcomputer/" + manifest["vcomputer_wheel"]["file"]
    prefixes = ["pygame_ce", "markdown-"]
    if tag == "cp310":
        prefixes.append("tomli")
    for prefix in prefixes:
        entry = next((w for w in wheels if w["file"].lower().startswith(prefix)
                      and (prefix != "pygame_ce" or w["python"] == tag)), None)
        if not entry:
            raise ValueError(f"В манифесте нет {prefix} для {tag}")
        yield "wheels/" + entry["file"]


def _native_files(payload, manifest, metadata):
    python = manifest["python"]
    tag = "cp" + "".join(python["version"].split(".")[:2])
    if python["python"] != tag:
        raise ValueError(f"Неверный тег встроенного Python, нужен {tag}")
    required = {
        "python/python.exe", "python/pythonw.exe", f"python/python{tag[2:]}.dll",
        "python/Lib/site-packages/pip/__main__.py", "python/Lib/idlelib/__main__.py",
        "python/DLLs/_tkinter.pyd", "python/Lib/tkinter/__init__.py",
    }
    with payload.open("python/" + python["file"]) as raw, tarfile.open(fileobj=raw, mode="r|gz") as tg:
        for file in tg:
            if not file.isfile():
                continue
            required.discard(file.name)
            # В pip хранятся ещё шаблоны для x86 и ARM. Они не входят в этот сценарий.
            if file.name.endswith((".dll", ".pyd")) or file.name in ("python/python.exe", "python/pythonw.exe"):
                yield file.name, tg.extractfile(file).read()
    if required:
        raise ValueError(f"Переносимый Python неполон: {sorted(required)}")
    for path in _selected_wheels(manifest):
        name, version, _, tags = parse_wheel_filename(PurePosixPath(path).name)
        with zipfile.ZipFile(io.BytesIO(payload.read(path))) as wheel:
            (info,) = [p for p in wheel.namelist() if p.endswith(".dist-info/METADATA")]
            headers = BytesHeaderParser().parsebytes(wheel.read(info))
            if name != canonicalize_name(headers["Name"]) or str(version) != headers["Version"]:
                raise ValueError(f"{path}: метаданные не совпадают с именем wheel")
            accepted = {"py3-none-any", f"{tag}-{tag}-win_amd64"}
            if not accepted.intersection(map(str, tags)):
                raise ValueError(f"{path}: не подходит для {tag} x64")
            metadata[name] = headers
            if name == "pygame-ce":
                needed = {f"pygame/{module}.{tag}-win_amd64.pyd" for module in
                          ("base", "display", "surface", "font", "mixer")}
                missing = needed - set(wheel.namelist())
                if missing:
                    raise ValueError(f"В pygame отсутствуют модули: {sorted(missing)}")
            for file in wheel.namelist():
                if file.lower().endswith((".dll", ".pyd")):
                    yield file, wheel.read(file)
    if not {"vcomputer", "pygame-ce", "markdown"} <= metadata.keys():
        raise ValueError("Нет обязательного пакета Python")
    _check_requirements(metadata, python["version"])


def _read_imports(files, llvm):
    """Передать LLVM локальные копии с числовыми именами, ничего из них не запускать."""
    with tempfile.TemporaryDirectory() as temp:
        names = {}
        for name, data in files:
            path = Path(temp) / f"{len(names)}.bin"
            path.write_bytes(data)
            names[path.name] = name.lower()
        result = subprocess.run(
            [llvm, "--coff-imports", *names], cwd=temp, capture_output=True, timeout=90,
            encoding="utf-8", errors="replace", check=False,
        )
        if result.returncode or result.stderr.strip():
            raise ValueError(f"llvm-readobj: {result.stderr.strip()}")
        imports = {}
        for block in re.split("^File: ", result.stdout, flags=re.MULTILINE)[1:]:
            key = block.splitlines()[0].strip()
            name = names.pop(key)
            if "Format: COFF-x86-64" not in block or name in imports:
                raise ValueError(f"{name}: неверная архитектура или повтор файла")
            # llvm-readobj печатает и Import, и DelayImport.
            imports[name] = set(re.findall(r"^  name: (\S+)", block.lower(), re.MULTILINE))
        if names or not imports.get("python/python.exe"):
            raise ValueError("LLVM не прочитал таблицы импортов всех файлов")
        return imports


def _check_imports(imports):
    runtime = Counter()
    camera = set()
    unresolved = []
    for owner, dependencies in imports.items():
        folders = {"python", str(PurePosixPath(owner).parent)}
        if owner.startswith("pygame/"):
            folders.add("pygame")  # pygame/__init__.py добавляет её через os.add_dll_directory.
        for name in sorted(dependencies):
            if name in WINDOWS_DLLS or name.startswith("api-ms-win-"):
                continue
            if name in MEDIA_FOUNDATION and owner.startswith("pygame/_camera."):
                camera.add(name)
                continue
            if not any(f"{folder}/{name}" in imports for folder in folders):
                unresolved.append(f"{owner} -> {name}")
            elif name.startswith(("vcruntime", "msvcp", "concrt")):
                runtime[name] += 1
    if unresolved:
        raise ValueError("Нет локальной DLL или требуется проверка системного импорта: " + ", ".join(unresolved))
    return {"vc_local_importers": dict(runtime), "optional_camera_system_dlls": sorted(camera)}


def inspect_full(exe: Path, llvm="llvm-readobj"):
    with zipfile.ZipFile(exe) as payload:
        manifest = json.loads(payload.read("manifest.json"))
        runtime = manifest.get("vcredist")
        if not runtime or "vcredist/" + runtime["file"] not in payload.namelist():
            raise ValueError("Для чистой Windows в Full нужен встроенный vc_redist.x64.exe")
        metadata = {}
        imports = _read_imports(_native_files(payload, manifest, metadata), llvm)
        return {
            "mode": "static-own-python", "setup": manifest["version"], "package": metadata["vcomputer"]["Version"],
            "python": manifest["python"]["version"], "vc_redist": runtime["version"],
            "packages": {k: v["Version"] for k, v in metadata.items()},
            "native_files": len(imports), **_check_imports(imports),
        }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("installer", nargs="+", type=Path)
    parser.add_argument("--llvm", default="llvm-readobj", help="путь к llvm-readobj")
    args = parser.parse_args(argv)
    failed = False
    for exe in args.installer:
        try:
            print(json.dumps(inspect_full(exe, args.llvm), ensure_ascii=False))
        except (ValueError, KeyError, OSError, subprocess.TimeoutExpired, zipfile.BadZipFile, tarfile.TarError) as exc:
            print(json.dumps({"file": exe.name, "error": str(exc)}, ensure_ascii=False))
            failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
