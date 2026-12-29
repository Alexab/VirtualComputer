"""Exercise the acceptance tools with inert fixtures. Never run Setup or uninstall."""

import io
import json
import os
import runpy
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from tools.course_inventory import REQUIRED_UNIT_IDS

INSTALLER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(INSTALLER / "build"))
import make_acceptance as kit  # noqa: E402


def fixture_kit(tmp_path):
    sources = [INSTALLER / "verify_offline.ps1", INSTALLER / "verify_lifecycle.py",
               INSTALLER / "acceptance" / "README.md"]
    versions = []
    for version in ("0.1.2", "0.1.1"):
        exe = tmp_path / f"VirtualComputerSetup-{version}-x64.exe"
        exe.write_bytes(b"fixture only")
        versions.append(dict(file=exe.name, package=version, sha256=kit.sha256(exe)))
        sources.append(exe)
    return versions[0], versions[1], sources


def test_kit_is_reproducible_and_refuses_changed_inputs(tmp_path):
    args = fixture_kit(tmp_path)
    first = kit.write_kit(tmp_path / "one", *args)
    second = kit.write_kit(tmp_path / "two", *args)
    assert first.read_bytes() == second.read_bytes()
    with pytest.raises(FileExistsError):
        kit.write_kit(first.parent, *args)
    args[-1][-1].write_bytes(b"changed")
    with pytest.raises(ValueError, match="Installer changed"):
        kit.write_kit(tmp_path / "three", *args)


def test_kit_requires_single_full_from_sums(tmp_path):
    sums = tmp_path / "SHA256SUMS.txt"
    digest = "f" * 64
    lite = f"{digest}  VirtualComputerSetup-0.1.2-x64-web.exe\n"
    full = f"{digest}  VirtualComputerSetup-0.1.2-x64.exe\n"
    for text in (lite, full + full, f"{digest}  ../VirtualComputerSetup-0.1.2-x64.exe"):
        sums.write_text(text, encoding="utf-8")
        with pytest.raises(ValueError):
            kit.candidate_from_sums(tmp_path)
    sums.write_text(full + lite, encoding="utf-8")
    path, actual = kit.candidate_from_sums(tmp_path)
    assert actual == digest and path.name == "VirtualComputerSetup-0.1.2-x64.exe"


def test_verify_lifecycle_probe_uses_isolated_interpreter(tmp_path, monkeypatch):
    import verify_lifecycle

    record = {"version": "0.1.2-test", "python": str(tmp_path / "python" / "python.exe")}
    (tmp_path / "install.json").write_text(json.dumps(record), encoding="utf-8")

    def pretend(command, **_):
        assert command[0] == record["python"] and "-I" in command
        assert command[command.index("verify") + 1:] == sorted(REQUIRED_UNIT_IDS)
        compile(command[command.index("-c") + 1], "probe", "exec")
        return subprocess.CompletedProcess(command, 0, stdout='banner\n{"package":"0.1.2"}\n')

    monkeypatch.setattr(verify_lifecycle.subprocess, "run", pretend)
    assert verify_lifecycle.check_learning(tmp_path, tmp_path) == {"package": "0.1.2", "setup": "0.1.2-test"}


@pytest.mark.parametrize("filename", ["verify_lifecycle.py", "tests/test_installer.py"])
def test_standalone_probes_share_required_unit_ids(tmp_path, filename):
    standalone = shutil.copy(INSTALLER / filename, tmp_path)
    probe = "import runpy, sys; print(' '.join(sorted(runpy.run_path(sys.argv[1])['REQUIRED_UNIT_IDS'])))"
    result = subprocess.run([sys.executable, "-I", "-c", probe, standalone], cwd=tmp_path,
                            capture_output=True, text=True, timeout=30, check=True)
    assert result.stdout.split() == sorted(REQUIRED_UNIT_IDS)


@pytest.mark.parametrize("failure", [None, "junior", "adult", "duplicate", "rename"])
def test_installed_catalog_checks_both_routes_against_installed_files(tmp_path, monkeypatch, failure):
    inspect = runpy.run_path(str(INSTALLER / "tests" / "test_installer.py"))["check_installed_catalog"]
    courses = tmp_path / "Lib" / "site-packages" / "vcomputer" / "courses"
    courses.mkdir(parents=True)
    ids = sorted(REQUIRED_UNIT_IDS) + ["new_block"]
    if failure == "rename":
        ids[0] = "replacement"
    if failure == "duplicate":
        ids.append(ids[0])
    for name, entries in (("catalog", ids[:-1]), ("labs", ids[-1:])):
        (courses / f"{name}.toml").write_text(
            "".join(f'[[units]]\nid = "{key}"\n' for key in entries), encoding="utf-8")
    requested = []

    def get(request, timeout):
        track = request.full_url.split("track=")[1]
        requested.append(track)
        route = ids[:-1] + ["replacement"] if track == failure else ids
        return io.BytesIO(json.dumps({"track": track, "units": [{"id": k} for k in route]}).encode())

    monkeypatch.setattr("urllib.request.urlopen", get)
    args = (str(tmp_path / "Scripts" / "python.exe"), "http://127.0.0.1", {})
    if failure:
        with pytest.raises(AssertionError):
            inspect(*args)
    else:
        inspect(*args)
        assert sorted(requested) == ["adult", "junior"]


def run_ps(script, *args):
    powershell = shutil.which("powershell.exe")
    if not powershell:
        pytest.skip("Windows PowerShell required")
    # A Python process spawned by pwsh may pass PowerShell 7 modules to Windows
    # PowerShell 5.1. Use that interpreter's own default module directories.
    env = {key: value for key, value in os.environ.items() if key.upper() != "PSMODULEPATH"}
    return subprocess.run([powershell, "-NoProfile", "-NonInteractive", "-File", script, *args],
                          env=env, capture_output=True, timeout=90)


def test_powershell_files_only_rejects_mismatch(tmp_path):
    archive = kit.write_kit(tmp_path / "kit", *fixture_kit(tmp_path))
    extracted = tmp_path / "unpacked"
    with zipfile.ZipFile(archive) as source:
        source.extractall(extracted)
    for name, code, status in (("normal", 0, "files_verified"), ("corrupt", 1, "failed")):
        results = tmp_path / name
        result = run_ps(extracted / "verify_offline.ps1", "-FilesOnly", "-OutputDirectory", results)
        assert result.returncode == code, (result.stdout, result.stderr)
        report = json.loads((results / "report.json").read_text(encoding="utf-8"))
        assert report["status"] == status and not report["run_requested"] and not report["steps"]
        (extracted / "verify_lifecycle.py").write_text("changed", encoding="utf-8")


def test_powershell_captures_exit_codes_and_both_streams(tmp_path):
    # Isolate the child-process helper. Only the test interpreter can be invoked.
    runner = (INSTALLER / "verify_offline.ps1").read_text(encoding="utf-8")
    helper = runner[runner.index("function Invoke-Stage"):runner.index("function Invoke-Setup")]
    script = tmp_path / "stage.ps1"
    script.write_text("""
param([string]$Python, [int]$Code)
$ErrorActionPreference = 'Stop'
$root = $OutputDirectory = $PSScriptRoot
$report = @{steps=@{}}
function Save-Report {}
function Record-Network {}
""" + helper + """
Invoke-Stage 'sample' $Python @('-I', '-c', ('"import sys;print(12);print(34,file=sys.stderr);sys.exit(' + $Code + ')"'))
""", encoding="ascii")
    for code in (0, 7):
        result = run_ps(script, sys.executable, str(code))
        assert result.returncode == int(code != 0), (result.stdout, result.stderr)
        assert (tmp_path / "sample.stdout.log").read_text().strip() == "12"
        assert (tmp_path / "sample.stderr.log").read_text().strip() == "34"
        if code:
            assert b"exited with 7" in result.stderr
