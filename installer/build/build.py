"""Собрать установщики Virtual Computer одной командой.

    python installer/build/build.py [--msbuild ПУТЬ] [--skip-fetch]

Шаги: версия (git describe) -> колесо vcomputer -> артефакты из payload.toml (с проверкой SHA-256)
-> документация в HTML -> значок -> launcher.exe -> полный комплект и установщик -> lite-комплект
(с SHA-256 полного) и установщик -> файлы зеркала и SHA256SUMS.txt.

Результат в installer/dist/ (не в git):
    VirtualComputerSetup-<версия>-x64.exe        полный (≈ 100 МБ, интернет не нужен)
    VirtualComputerSetup-<версия>-x64-web.exe    lite (качает Python и колёса)
    mirror/                                      файлы для зеркала в релизе проекта
    SHA256SUMS.txt

Нужны: Python 3.10+ с пакетом markdown (installer/build/requirements.txt), git и MSBuild
(Visual Studio 2022 или Build Tools) с .NET Framework 4.7.2.
"""

import argparse
import glob
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import fetch
import make_docs
import make_icon
import make_notices
import make_payload
import version as version_mod
from common import CACHE, DIST, INSTALLER, ROOT, WORK, artifacts, fail, load_manifest, say, sha256

WINDOWS = INSTALLER / "windows"
_PACKAGE_DATA_DIRS = (
    ROOT / "src" / "vcomputer" / "courses",
    ROOT / "src" / "vcomputer" / "learn_ui",
    ROOT / "src" / "vcomputer" / "lessons",
    ROOT / "src" / "vcomputer" / "examples" / "projects",
)
_WHEEL_RESOURCES = {
    path.relative_to(ROOT / "src").as_posix()
    for data_dir in _PACKAGE_DATA_DIRS
    for path in data_dir.rglob("*")
    if path.is_file() and "__pycache__" not in path.parts and path.suffix not in {".pyc", ".pyo"}
}


def find_msbuild(explicit=None):
    if explicit:
        return explicit
    found = shutil.which("msbuild")
    if found:
        return found
    vswhere = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                   "Microsoft Visual Studio", "Installer", "vswhere.exe")
    if vswhere.exists():
        r = subprocess.run([str(vswhere), "-latest", "-products", "*", "-requires",
                            "Microsoft.Component.MSBuild", "-find", r"MSBuild\**\Bin\MSBuild.exe"],
                           capture_output=True, text=True)
        lines = [x for x in r.stdout.splitlines() if x.strip()]
        if lines:
            return lines[0]
    for pattern in (r"C:\Program Files\Microsoft Visual Studio\*\*\MSBuild\Current\Bin\MSBuild.exe",
                    r"C:\Program Files (x86)\Microsoft Visual Studio\*\*\MSBuild\Current\Bin\MSBuild.exe"):
        hits = sorted(glob.glob(pattern))
        if hits:
            return hits[-1]
    fail("MSBuild не найден. Установите Visual Studio 2022 или Build Tools, либо укажите --msbuild.")


def run(cmd, **kw):
    say("> " + " ".join(str(c) for c in cmd))
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    for v in ("PYTHONHOME", "PYTHONPATH"):
        env.pop(v, None)
    r = subprocess.run([str(c) for c in cmd], env=env, **kw)
    if r.returncode != 0:
        fail(f"команда завершилась с кодом {r.returncode}")


def msbuild(msb, project, **props):
    args = [msb, str(project), "-nologo", "-v:minimal", "-p:Configuration=Release",
            f"-p:PythonExe={sys.executable}"]
    args += [f"-p:{k}={v}" for k, v in props.items()]
    run(args)


def build_wheel():
    out = WORK / "wheel"
    shutil.rmtree(out, ignore_errors=True)
    run([sys.executable, "-m", "pip", "wheel", str(ROOT), "--no-index", "--no-deps", "--no-build-isolation",
         "-q", "-w", str(out)])
    wheels = list(out.glob("vcomputer-*.whl"))
    if len(wheels) != 1:
        fail("не удалось собрать колесо vcomputer")
    verify_wheel(wheels[0])
    return wheels[0]


def verify_wheel(wheel):
    """Не дать собрать установщик, если учебный помощник выпал из wheel."""
    try:
        with zipfile.ZipFile(wheel) as archive:
            contents = set(archive.namelist())
    except (OSError, zipfile.BadZipFile) as e:
        fail(f"колесо vcomputer не читается: {e}")
    missing = sorted(_WHEEL_RESOURCES - contents)
    if missing:
        fail("в колесе vcomputer отсутствуют учебные файлы: " + ", ".join(missing))
    cache_files = sorted(name for name in contents
                         if "__pycache__" in name.split("/") or name.endswith((".pyc", ".pyo")))
    if cache_files:
        fail("в колесе vcomputer не должны находиться кэши Python: " + ", ".join(cache_files))


def make_mirror(version, manifest, out_dir):
    """Файлы для зеркала в релизе: имена как в payload.toml (поле mirror)."""
    mirror = out_dir / "mirror"
    shutil.rmtree(mirror, ignore_errors=True)
    mirror.mkdir(parents=True)
    for a in artifacts(manifest):
        shutil.copy(CACHE / a["file"], mirror / a["mirror"])
    return mirror


def main(argv=None):
    p = argparse.ArgumentParser(description="Сборка установщиков Virtual Computer")
    p.add_argument("--msbuild")
    p.add_argument("--skip-fetch", action="store_true", help="проверить артефакты только в кэше, без сети")
    args = p.parse_args(argv)

    version = version_mod.version_string()
    version_mod.check_package(version)
    say(f"Версия: {version} ({version_mod.numeric(version)})")
    manifest = load_manifest()
    msb = find_msbuild(args.msbuild)
    WORK.mkdir(parents=True, exist_ok=True)

    wheel = build_wheel()
    say(f"Колесо: {wheel.name}")
    fetch.main(offline=args.skip_fetch)
    docs = WORK / "docs"
    shutil.rmtree(docs, ignore_errors=True)
    make_docs.main([str(docs), "--pdf"])
    make_notices.build_notices(docs, wheel_dirs=(CACHE, wheel.parent))
    icon = WORK / "app.ico"
    make_icon.main([str(icon)])

    msbuild(msb, WINDOWS / "Launcher" / "Launcher.csproj", IconFile=icon)
    launcher = WINDOWS / "Launcher" / "bin" / "Release" / "launcher.exe"

    rel = manifest["release"]
    DIST.mkdir(parents=True, exist_ok=True)
    full_name = rel["full_installer"].format(version=version)
    lite_name = rel["lite_installer"].format(version=version)
    setup_exe = WINDOWS / "Setup" / "bin" / "Release" / "VirtualComputerSetup.exe"

    # полный
    make_payload.main([version, str(wheel), str(docs), str(WORK)])
    msbuild(msb, WINDOWS / "Setup" / "Setup.csproj", PayloadZip=WORK / "payload-full.zip",
            LauncherExe=launcher, IconFile=icon)
    full = DIST / full_name
    shutil.copy(setup_exe, full)
    full_sha = sha256(full)

    # lite: знает SHA-256 полного, чтобы безопасно скачать его при неудаче
    make_payload.main([version, str(wheel), str(docs), str(WORK), full_sha])
    msbuild(msb, WINDOWS / "Setup" / "Setup.csproj", PayloadZip=WORK / "payload-lite.zip",
            LauncherExe=launcher, IconFile=icon)
    lite = DIST / lite_name
    shutil.copy(setup_exe, lite)

    mirror = make_mirror(version, manifest, DIST)
    sums = [(sha256(f), f.name) for f in (full, lite)]
    sums += [(sha256(f), "mirror/" + f.name) for f in sorted(mirror.iterdir())]
    (DIST / "SHA256SUMS.txt").write_text("".join(f"{h}  {n}\n" for h, n in sums), encoding="utf-8")

    say("")
    say("Готово:")
    for f in (full, lite):
        say(f"  {f.relative_to(ROOT)}  {f.stat().st_size / 1e6:.1f} МБ")
    say(f"  {mirror.relative_to(ROOT)}  ({len(list(mirror.iterdir()))} файлов)")
    say(f"  {(DIST / 'SHA256SUMS.txt').relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
