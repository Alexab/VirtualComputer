"""Тесты скриптов сборки установщика (без сети и MSBuild)."""

import sys
import zipfile
from pathlib import Path

import pytest

BUILD = Path(__file__).resolve().parents[1] / "build"
sys.path.insert(0, str(BUILD))

import common  # noqa: E402
import version  # noqa: E402


@pytest.mark.parametrize("text, numeric", [
    ("0.1.0", "0.1.0.0"),
    ("v1.2.3", "1.2.3.0"),
    ("0.1.0-5-g17f2bfe", "0.1.0.5"),
    ("17f2bfe", "0.0.0.0"),
    ("unknown", "0.0.0.0"),
])
def test_numeric(text, numeric):
    assert version.numeric(text) == numeric


def test_version_from_git_and_fallback(tmp_path):
    v = version.version_string()
    assert v and v != "unknown"                     # в репозитории есть тег
    (tmp_path / "VERSION").write_text("9.9.9\n", encoding="utf-8")
    assert version.version_string(tmp_path) == "9.9.9"
    assert version.version_string(tmp_path / "nothing") == "unknown"


def test_version_cs(tmp_path):
    out = tmp_path / "Version.g.cs"
    version.write_cs(out, "0.1.0-3-gabc")
    text = out.read_text(encoding="utf-8")
    assert 'AssemblyInformationalVersion("0.1.0-3-gabc")' in text
    assert 'AssemblyFileVersion("0.1.0.3")' in text


def test_manifest_is_consistent():
    m = common.load_manifest()
    items = common.artifacts(m)
    assert items[0]["kind"] == "python" and "{version}" in m["release"]["mirror_base"]
    tags = {w["python"] for w in m["wheels"] if w["file"].startswith("pygame_ce")}
    assert tags == {"cp310", "cp311", "cp312", "cp313", "cp314"}
    for a in items:
        assert len(a["sha256"]) == 64 and a["size"] > 0 and a["url"].startswith("https://")


def test_docs_links(tmp_path):
    pytest.importorskip("markdown")
    import make_docs
    assert make_docs.main([str(tmp_path)]) == 0
    index = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert 'href="guide.html#api-для-программ"' in index
    assert 'href="lessons/01_memory.html"' in index
    assert "docs/implementation.md" not in index     # документы для разработчика — просто текст
    guide = (tmp_path / "guide.html").read_text(encoding="utf-8")
    assert 'id="api-для-программ"' in guide           # якорь совпадает со ссылкой
    lesson = (tmp_path / "lessons" / "01_memory.html").read_text(encoding="utf-8")
    assert 'href="../index.html"' in lesson


def test_payload_lite_has_no_heavy_files(tmp_path):
    pytest.importorskip("markdown")
    import make_docs
    import make_payload
    docs = tmp_path / "docs"
    make_docs.main([str(docs)])
    wheel = tmp_path / "vcomputer-0.1.0-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as z:
        z.writestr("vcomputer/__init__.py", "")
    assert make_payload.main(["1.2.3", str(wheel), str(docs), str(tmp_path), "ab" * 32]) == 0
    with zipfile.ZipFile(tmp_path / "payload-lite.zip") as z:
        names = z.namelist()
        import json
        man = json.loads(z.read("manifest.json"))
    assert "manifest.json" in names and "probe.py" in names
    assert not any(n.startswith(("python/", "wheels/")) for n in names)
    assert any(n.startswith("examples/") for n in names) and any(n.startswith("lessons/") for n in names)
    assert man["full_installer"]["sha256"] == "ab" * 32
    assert man["python"]["urls"][1].endswith("/1.2.3/" + common.load_manifest()["python"]["mirror"])
