"""Проверка отката в изолированных каталогах без запуска установщика Windows."""

import subprocess
import sys
from pathlib import Path

import pytest

INSTALLER = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(sys.platform != "win32", reason="тест .NET Framework и блокировок NTFS")
def test_install_switch_in_temporary_tree(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(INSTALLER / "build"))
    import build as installer_build
    import version

    try:
        msbuild = Path(installer_build.find_msbuild())
    except SystemExit:
        pytest.skip("нужны MSBuild и компилятор C# из Visual Studio")
    compiler = msbuild.parent / "Roslyn" / "csc.exe"
    if not compiler.is_file():
        pytest.skip("не найден компилятор C# из Visual Studio")
    windows = INSTALLER / "windows"
    version_file = tmp_path / "Version.g.cs"
    version.write_cs(version_file, "0.1.2")
    test_exe = tmp_path / "CheckSwitch.exe"
    sources = [*windows.joinpath("Shared").glob("*.cs"), *windows.joinpath("Setup").glob("*.cs"),
               version_file, Path(__file__).with_name("InstallSwitchTest.cs")]
    subprocess.run([compiler, "/nologo", "/codepage:65001", "/langversion:7.3",
                    "/main:VirtualComputer.Setup.InstallSwitchTest", f"/out:{test_exe}",
                    "/r:System.Web.Extensions.dll", "/r:System.IO.Compression.dll",
                    *sources], cwd=tmp_path, check=True, timeout=120)
    subprocess.run([test_exe, tmp_path], cwd=tmp_path, check=True, timeout=60)
