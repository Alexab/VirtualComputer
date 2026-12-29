"""Тесты скриптов сборки установщика (без сети и MSBuild)."""

import shutil
import subprocess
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
    ("0.1.0-5-g17f2bfe-dirty", "0.1.0.5"),
    ("0.1.0-dirty", "0.1.0.0"),
    ("0.2.0.dev1-dirty", "0.2.0.0"),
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


def test_preview_is_distinct_from_the_last_release_tag(tmp_path, monkeypatch):
    source = tmp_path / "src" / "vcomputer" / "_version.py"
    source.parent.mkdir(parents=True)
    source.write_text('__version__ = "0.2.0.dev1"', encoding="utf-8")
    monkeypatch.setattr(version, "git_describe", lambda root: "0.1.1-9-g123abc-dirty")
    assert version.version_string(tmp_path) == "0.2.0.dev1-dirty"
    source.write_text('__version__ = "0.1.3"', encoding="utf-8")
    assert version.version_string(tmp_path) == "0.1.3-dirty"
    monkeypatch.setattr(version, "git_describe", lambda root: "0.1.1-9-g123abc")
    assert version.version_string(tmp_path) == "0.1.3"


def test_version_marks_untracked_worktree(tmp_path):
    git = shutil.which("git")
    if not git:
        pytest.skip("нужен git")
    subprocess.run([git, "-C", str(tmp_path), "init", "-q"], check=True)
    subprocess.run([git, "-C", str(tmp_path), "config", "user.name", "Virtual Computer test"], check=True)
    subprocess.run([git, "-C", str(tmp_path), "config", "user.email", "vc-test@example.invalid"], check=True)
    (tmp_path / "tracked.txt").write_text("release", encoding="utf-8")
    subprocess.run([git, "-C", str(tmp_path), "add", "tracked.txt"], check=True)
    subprocess.run([git, "-C", str(tmp_path), "commit", "-qm", "release"], check=True)
    subprocess.run([git, "-C", str(tmp_path), "tag", "1.2.3"], check=True)
    assert version.git_describe(tmp_path) == "1.2.3"
    (tmp_path / "new-guide.md").write_text("draft", encoding="utf-8")
    assert version.git_describe(tmp_path) == "1.2.3-dirty"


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
    markdown_wheels = [w for w in m["wheels"] if w["file"].startswith("markdown-")]
    assert len(markdown_wheels) == 1 and markdown_wheels[0]["python"] == "any"
    for a in items:
        assert len(a["sha256"]) == 64 and a["size"] > 0 and a["url"].startswith("https://")


def test_offline_build_verifies_cached_files_before_packaging(tmp_path, monkeypatch):
    import fetch
    monkeypatch.setattr(fetch, "CACHE", tmp_path)
    monkeypatch.setattr(fetch.urllib.request, "urlopen", lambda *a, **k: pytest.fail("неожиданное обращение к сети"))
    cached = tmp_path / "vc_redist.x64.exe"
    cached.write_bytes(b"good")
    item = {"file": cached.name, "size": 4, "sha256": common.sha256(cached)}
    assert fetch.fetch(item, offline=True) == cached
    cached.write_bytes(b"oops")
    with pytest.raises(SystemExit):
        fetch.fetch(item, offline=True)
    cached.unlink()
    with pytest.raises(SystemExit):
        fetch.fetch(item, offline=True)


def test_installer_rejects_wheel_missing_course_resources(tmp_path):
    import build as installer_build
    wheel = tmp_path / "vcomputer-test.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("vcomputer/__init__.py", "")
    with pytest.raises(SystemExit):
        installer_build.verify_wheel(wheel)


def test_installer_only_replaces_an_existing_install_at_the_same_path():
    setup = Path(__file__).resolve().parents[1] / "windows" / "Setup"
    program = (setup / "Program.cs").read_text(encoding="utf-8")
    engine = (setup / "Engine.cs").read_text(encoding="utf-8")
    assert "ExistingForPlan(plan) != null && Report.Existing.AllUsers" in program
    assert "engine.Run(plan, ExistingForPlan(plan), cancel)" in program
    assert "existing != null && !SameDirectory(dir, existing.ProgramDir)" in engine


def test_installer_accepts_wheel_with_course_resources(tmp_path):
    import build as installer_build
    wheel = tmp_path / "vcomputer-test.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        for path in installer_build._WHEEL_RESOURCES:
            archive.writestr(path, "data")
    installer_build.verify_wheel(wheel)


def test_installer_rejects_wheel_with_python_bytecode_cache(tmp_path):
    import build as installer_build
    wheel = tmp_path / "vcomputer-cache.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        for path in installer_build._WHEEL_RESOURCES:
            archive.writestr(path, "data")
        archive.writestr("vcomputer/lessons/__pycache__/example.pyc", "bytecode")
    with pytest.raises(SystemExit):
        installer_build.verify_wheel(wheel)


def test_docs_links(tmp_path):
    pytest.importorskip("markdown")
    import make_docs
    assert make_docs.main([str(tmp_path)]) == 0
    index = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert 'href="guide.html#api-для-программ"' in index
    assert 'href="first-run.html"' in index
    assert 'href="parents.html"' in index and 'href="teachers.html"' in index
    assert 'href="pilot.html"' in index
    for topic in ("lab", "processor"):
        assert f'href="{topic}.html"' in index
        assert (tmp_path / f"{topic}.html").is_file()
    board = (tmp_path / "board-practice.html").read_text(encoding="utf-8")
    assert 'href="board/index.html"' in board
    for source in ("button.py", "timer.py", "test_logic.py"):
        assert (tmp_path / "board" / source).is_file()
    assert 'href="lessons/01_memory.html"' in index
    assert "docs/implementation.md" not in index     # документы для разработчика — просто текст
    assert 'src="http' not in index and 'href="LICENSE"' not in index
    guide = (tmp_path / "guide.html").read_text(encoding="utf-8")
    assert 'id="api-для-программ"' in guide           # якорь совпадает со ссылкой
    lesson = (tmp_path / "lessons" / "01_memory.html").read_text(encoding="utf-8")
    assert 'href="../index.html"' in lesson
    assert (tmp_path / "first-run.html").is_file()
    parents = (tmp_path / "parents.html").read_text(encoding="utf-8")
    teachers = (tmp_path / "teachers.html").read_text(encoding="utf-8")
    assert "правами текущего пользователя" in parents.casefold()
    assert "общей панели класса" in teachers.casefold()
    assert 'href="teachers.html"' in parents
    roadmap = (tmp_path / "roadmap.html").read_text(encoding="utf-8")
    assert 'href="first-run.html"' in roadmap
    pilot = (tmp_path / "pilot.html").read_text(encoding="utf-8")
    assert "Пустой лист наблюдений" in pilot


def test_payload_lite_has_no_heavy_files(tmp_path):
    pytest.importorskip("markdown")
    import make_docs
    import make_notices
    import make_payload
    docs = tmp_path / "docs"
    make_docs.main([str(docs)])
    make_notices.build_notices(docs, wheel_dirs=())
    (docs / "board" / "unrelated.py").write_text("pass", encoding="utf-8")
    license_path = docs / "notices" / "licenses" / "vcomputer" / "LICENSE"
    license_path.parent.mkdir(parents=True)
    license_path.write_text("MIT", encoding="utf-8")
    wheel = tmp_path / "vcomputer-0.1.0-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as z:
        z.writestr("vcomputer/__init__.py", "")
    assert make_payload.main(["1.2.3", str(wheel), str(docs), str(tmp_path), "ab" * 32]) == 0
    with zipfile.ZipFile(tmp_path / "payload-lite.zip") as z:
        names = z.namelist()
        for name in ("button.py", "timer.py", "test_logic.py"):
            assert z.read(f"docs/board/{name}") == (common.ROOT / "examples" / "board" / name).read_bytes()
        assert "docs/board/unrelated.py" not in names
        import json
        man = json.loads(z.read("manifest.json"))
    assert "manifest.json" in names and "probe.py" in names
    assert "THIRD_PARTY_NOTICES.md" in names
    assert "docs/notices/index.html" in names and "docs/notices/THIRD_PARTY_NOTICES.md" in names
    assert "docs/notices/licenses/vcomputer/LICENSE" in names
    assert not any(n.startswith(("python/", "wheels/", "vcredist/")) for n in names)
    assert any(n.startswith("examples/") for n in names) and any(n.startswith("lessons/") for n in names)
    assert man["full_installer"]["sha256"] == "ab" * 32
    assert man["python"]["urls"][1].endswith("/1.2.3/" + common.load_manifest()["python"]["mirror"])
    assert man["vcredist"]["file"] == "vc_redist.x64.exe"
    assert len(man["vcredist"]["sha256"]) == 64


def test_offline_docs_include_search_svgs_and_no_answer_keys(tmp_path):
    pytest.importorskip("markdown")
    import make_docs
    assert make_docs.main([str(tmp_path), "--no-pdf"]) == 0
    assert (tmp_path / "search-index.js").is_file()
    expected = {p.name for p in make_docs.ILLUSTRATIONS.glob("*.svg")}
    assert expected and {p.name for p in (tmp_path / "illustrations").glob("*.svg")} == expected
    assert (tmp_path / "python" / "python_01.html").is_file()
    assert (tmp_path / "labs" / "01_line.html").is_file()
    lesson_html = (tmp_path / "lessons" / "01_memory.html").read_text(encoding="utf-8")
    assert "Вопросы для самопроверки" in lesson_html
    assert ":::junior" not in lesson_html and ":::adult" not in lesson_html
    assert "file://" not in lesson_html
    assert '"correct":' not in lesson_html
    assert "route-junior" in lesson_html and "route-adult" in lesson_html
    book = (tmp_path / "VirtualComputer-Learn-ru.print.html").read_text(encoding="utf-8")
    assert "route-junior" in book and "route-adult" in book


def test_pdf_build_reports_missing_required_book(tmp_path, monkeypatch):
    pytest.importorskip("markdown")
    import make_docs
    monkeypatch.setattr(make_docs, "_render_pdf", lambda *args: False)
    with pytest.raises(SystemExit):
        make_docs.main([str(tmp_path), "--pdf"])


def test_installer_hardening_components_present():
    win = Path(__file__).resolve().parents[1] / "windows"
    assert (win / "Shared" / "LongPathPolicy.cs").is_file()
    assert (win / "Shared" / "DpiBootstrap.cs").is_file()
    assert (win / "Setup" / "InstallSwitch.cs").is_file()
    engine = (win / "Setup" / "Engine.cs").read_text(encoding="utf-8")
    assert "EnsureVcRedist" in engine
    assert "LongPathPolicy.EnsureSupportedForInstall" in engine
    assert "new InstallSwitch(dir)" in engine
    assert "ExampleTitle(" not in engine
    launcher = (win / "Launcher" / "Program.cs").read_text(encoding="utf-8")
    assert 'case "docs":' in launcher
    assert "LearnTrayControl.IsRunning(rec.LauncherExe)" in launcher
    assert "request.Timeout = 5000" in launcher
