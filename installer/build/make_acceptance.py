"""Reproduce the Windows 0.1.2 offline acceptance kit from local, verified Full installers.

No executables are launched. ZIP timestamps and member order do not depend on the host.
"""

import argparse
import hashlib
import json
import re
import sys
import tempfile
import zipfile
from pathlib import Path

from common import DIST, INSTALLER, ROOT, sha256

sys.path.insert(0, str(INSTALLER))
from verify_lifecycle import verify_docs_tree  # noqa: E402

VALIDATION = ROOT / "dist" / "validation" / "0.1.2"
PREVIOUS = DIST / "VirtualComputerSetup-0.1.1-x64.exe"
# The local 0.1.1 Full used in the upgrade rehearsal, not the similarly named -dirty build.
PREVIOUS_SHA = "80ff8b51e531c55ad3ff51df9d7f57ded0d395aebcfd52230130d4524ea2ee0d"
ARCHIVE = "VirtualComputer-0.1.2-clean-windows.zip"


def candidate_from_sums(preview: Path) -> tuple[Path, str]:
    lines = (preview / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
    pattern = re.compile(r"([0-9a-f]{64})  (VirtualComputerSetup-[a-zA-Z0-9.-]+-x64\.exe)")
    matches = [match.groups() for line in lines if (match := pattern.fullmatch(line))]
    if len(matches) != 1:
        raise ValueError("Expected one Full installer in preview/SHA256SUMS.txt")
    digest, filename = matches[0]
    return preview / filename, digest


def inspect_full(exe: Path, expected: str, package: str, wheel: Path | None = None) -> dict:
    if sha256(exe) != expected:
        raise ValueError(f"{exe.name}: SHA-256 mismatch")
    # Setup embeds payload.zip before its final PE resources.
    with zipfile.ZipFile(exe) as payload:
        manifest = json.loads(payload.read("manifest.json"))
        app = manifest["vcomputer_wheel"]
        if app["file"] != f"vcomputer-{package}-py3-none-any.whl":
            raise ValueError(f"{exe.name}: expected package {package}")
        files = [("vcomputer", app), ("python", manifest["python"])]
        files.extend(("wheels", item) for item in manifest["wheels"])
        if wheel is not None:
            if sha256(wheel) != app["sha256"]:
                raise ValueError("The installed wheel differs from the acceptance wheel")
            files.append(("vcredist", manifest["vcredist"]))
            with tempfile.TemporaryDirectory() as temp:
                docs = [name for name in payload.namelist() if name.startswith("docs/")]
                payload.extractall(temp, docs)
                verify_docs_tree(Path(temp) / "docs")
        for folder, item in files:
            name = f"{folder}/{item['file']}"
            if hashlib.sha256(payload.read(name)).hexdigest() != item["sha256"]:
                raise ValueError(f"{exe.name}: invalid payload member {name}")
        if manifest["full_installer"]["file"] != exe.name or payload.testzip():
            raise ValueError(f"Unexpected installer filename or broken payload: {exe.name}")
    return {"file": exe.name, "sha256": expected, "package": package, "setup": manifest["version"],
            "wheel_sha256": app["sha256"], "python": manifest["python"]["version"],
            "runtime": manifest.get("vcredist", {}).get("version")}


def write_kit(out: Path, candidate: dict, previous: dict, sources: list[Path]) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise FileExistsError(f"Choose an empty acceptance directory: {out}")
    manifest = {"schema": 1, "candidate": candidate, "previous": previous,
                "files": {p.name: sha256(p) for p in sources}}
    for spec in (candidate, previous):
        if manifest["files"][spec["file"]] != spec["sha256"]:
            raise ValueError("Installer changed while preparing acceptance kit")
    path = out / ARCHIVE
    with zipfile.ZipFile(path, "x") as archive:
        for source in sorted(sources, key=lambda p: p.name):
            payload = source.read_bytes()
            if hashlib.sha256(payload).hexdigest() != manifest["files"][source.name]:
                raise ValueError(f"{source.name} changed while packaging")
            archive.writestr(zipfile.ZipInfo(source.name), payload)
        archive.writestr(zipfile.ZipInfo("kit.json"), json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    checksum = f"{sha256(path)}  {path.name}\n"
    (out / "SHA256SUMS.txt").write_bytes(checksum.encode("ascii"))
    print(path)
    print(checksum, end="")
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", type=Path, default=DIST / "verified-0.1.2")
    parser.add_argument("--wheel", type=Path,
                        default=VALIDATION / "verified" / "vcomputer-0.1.2-py3-none-any.whl")
    parser.add_argument("--out", type=Path, default=VALIDATION / "clean-windows" / "verified")
    args = parser.parse_args(argv)
    if not __debug__:
        parser.error("Use Python without -O when checking the documentation")
    exe, digest = candidate_from_sums(args.preview)
    candidate = inspect_full(exe, digest, "0.1.2", args.wheel)
    previous = inspect_full(PREVIOUS, PREVIOUS_SHA, "0.1.1")
    write_kit(args.out, candidate, previous, [
        exe, PREVIOUS, INSTALLER / "verify_offline.ps1", INSTALLER / "verify_lifecycle.py",
        INSTALLER / "acceptance" / "README.md",
    ])


if __name__ == "__main__":
    main()
