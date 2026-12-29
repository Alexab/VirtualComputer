"""Собрать комплект установщика: payload-full.zip и payload-lite.zip.

    python installer/build/make_payload.py VERSION VCOMPUTER_WHEEL DOCS_DIR OUT_DIR [FULL_SHA256]

Внутри zip:
    manifest.json          описание: версия, Python, колёса (имя, SHA-256, размер, адреса)
    probe.py               проверка Python
    vcomputer/*.whl        пакет vcomputer
    docs/                  документация в HTML
    examples/, lessons/    примеры и уроки (копируются в «Документы»)
    python/*.tar.gz        переносимый Python   — только в полном
    wheels/*.whl           колёса pygame-ce, Markdown, tomli — только в полном

Lite отличается только тем, что тяжёлых файлов внутри нет: установщик скачает их по адресам из
manifest.json (сначала первоисточник, потом зеркало в релизе проекта) и проверит SHA-256.
FULL_SHA256 — сумма полного установщика, чтобы lite мог безопасно скачать его при неудаче.
"""

import json
import sys
import zipfile
from pathlib import Path

from common import CACHE, ROOT, artifacts, load_manifest, say

SRC = ROOT / "src" / "vcomputer"


def build_manifest(manifest, version, wheel_name, wheel_sha, full_sha=None):
    rel = manifest["release"]
    base = rel["mirror_base"].format(version=version)

    def entry(item):
        return {
            "kind": item["kind"],
            "file": item["file"],
            "python": item.get("python") or item.get("tag"),
            "sha256": item["sha256"],
            "size": item["size"],
            "urls": [item["url"], base + item["mirror"]],
        }

    py = manifest["python"]
    result = {
        "version": version,
        "python": {"version": py["version"], "tag": py["tag"], **entry(dict(py, kind="python"))},
        "wheels": [entry(a) for a in artifacts(manifest) if a["kind"] == "wheel"],
        "vcomputer_wheel": {"file": wheel_name, "sha256": wheel_sha},
        "full_installer": {
            "file": rel["full_installer"].format(version=version),
            "url": base + rel["full_installer"].format(version=version),
            "sha256": full_sha,
        },
        "release_page": rel["page"],
    }
    if "vcredist" in manifest:
        vc = dict(manifest["vcredist"], kind="vcredist")
        vc.setdefault("mirror", vc["file"])
        result["vcredist"] = {"version": vc["version"], **entry(vc)}
    return result


def add_tree(z, src, arc_prefix, suffixes):
    for p in sorted(src.rglob("*")):
        rel = p.relative_to(src).as_posix()
        # Лицензии в wheel часто называются LICENSE или COPYING без расширения.
        license_file = arc_prefix == "docs" and rel.startswith("notices/licenses/")
        board_file = arc_prefix == "docs" and rel in {"board/button.py", "board/timer.py", "board/test_logic.py"}
        if p.is_file() and (p.suffix in suffixes or license_file or board_file) and "__pycache__" not in p.parts:
            z.write(p, f"{arc_prefix}/{rel}")


def make_zip(path, man, wheel, docs_dir, heavy):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr("manifest.json", json.dumps(man, ensure_ascii=False, indent=1))
        z.write(Path(__file__).with_name("probe.py"), "probe.py")
        notices = ROOT / "THIRD_PARTY_NOTICES.md"
        if notices.is_file():
            z.write(notices, "THIRD_PARTY_NOTICES.md")
        z.write(wheel, f"vcomputer/{wheel.name}")
        add_tree(z, Path(docs_dir), "docs", {".html", ".md", ".txt", ".json", ".svg", ".png", ".pdf", ".js"})
        add_tree(z, SRC / "examples", "examples", {".py"})
        add_tree(z, SRC / "lessons", "lessons", {".py", ".md"})
        if heavy:
            # уже сжатые файлы кладём без повторного сжатия
            z.write(CACHE / man["python"]["file"], f"python/{man['python']['file']}",
                    compress_type=zipfile.ZIP_STORED)
            for w in man["wheels"]:
                z.write(CACHE / w["file"], f"wheels/{w['file']}", compress_type=zipfile.ZIP_STORED)
            vc = man.get("vcredist")
            if vc:
                z.write(CACHE / vc["file"], f"vcredist/{vc['file']}", compress_type=zipfile.ZIP_STORED)
    say(f"  {path.name}: {path.stat().st_size / 1e6:.1f} МБ")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) not in (4, 5):
        print(__doc__)
        return 2
    version, wheel, docs_dir, out_dir = argv[0], Path(argv[1]), argv[2], Path(argv[3])
    full_sha = argv[4] if len(argv) == 5 else None
    from common import sha256
    manifest = load_manifest()
    man = build_manifest(manifest, version, wheel.name, sha256(wheel), full_sha)
    out_dir.mkdir(parents=True, exist_ok=True)
    say("Комплект:")
    if full_sha is None:
        make_zip(out_dir / "payload-full.zip", man, wheel, docs_dir, heavy=True)
    else:
        make_zip(out_dir / "payload-lite.zip", man, wheel, docs_dir, heavy=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
