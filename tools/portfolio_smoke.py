"""Перенос собственного проекта между двумя новыми учебными папками через Chromium.

    python tools/portfolio_smoke.py
    python tools/portfolio_smoke.py --wheel dist/vcomputer-0.1.2-py3-none-any.whl

Используйте только собственные сборки. Нужны зависимости проекта и Playwright с Chromium.
"""

import argparse
from contextlib import contextmanager
import hashlib
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import shlex
import sys
from tempfile import TemporaryDirectory
import threading
import time
import zipfile

from playwright.sync_api import expect, sync_playwright


TITLE = "Мой первый фонарь"
MESSAGE = "Фонарь включён"
OPTIONAL = "assets/черновик.txt"
SOURCE = """from pathlib import Path
from lamp import shine

with Path("runs.log").open("a", encoding="utf-8") as log:
    log.write("run\\n")
print(shine())
"""
READER = """from pathlib import Path
import sys

script = Path(sys.argv[1])
script.with_name(".opened").write_bytes(script.read_bytes())
"""


def _configure_editor(workspace):
    # Вместо IDLE командой редактора будет наша программа чтения без исполнения кода.
    exe = Path(sys.executable)
    if os.name == "nt":
        exe = exe.with_name("pythonw.exe")
        if not exe.is_file():
            raise RuntimeError("Для фоновой проверки открытия кода нужен pythonw.exe.")
        editor = exe.name
        os.environ["PATH"] = str(exe.parent) + os.pathsep + os.environ.get("PATH", "")
    else:
        editor = shlex.quote(str(exe))
    command = editor + " -S -m _vc_portfolio_reader"
    (workspace.state_dir / "learning.toml").write_text(
        "editor = " + json.dumps(command, ensure_ascii=False) + "\n", encoding="utf-8")


@contextmanager
def _session(browser, folder):
    from vcomputer.learning import LearningService, LearningWorkspace, desktop

    workspace = LearningWorkspace(folder)
    _configure_editor(workspace)
    service = LearningService(workspace)
    errors = []
    runs = []
    server_type = getattr(desktop, "_LearningHTTPServer", ThreadingHTTPServer)
    with server_type(("127.0.0.1", 0), service.handler()) as server:
        server.expected_host = f"127.0.0.1:{server.server_port}"
        server.origin = f"http://{server.expected_host}"

        def restrict(route):
            request = route.request
            if not request.url.startswith(server.origin + "/"):
                errors.append(f"Внешний запрос: {request.url}")
                route.abort()
                return
            if request.url in (server.origin + "/api/run", server.origin + "/api/portfolio/run"):
                runs.append(request.url)
            route.continue_()

        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        context = browser.new_context(accept_downloads=True, service_workers="block")
        context.route("**/*", restrict)
        page = context.new_page()
        page.set_default_timeout(12000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("response", lambda r: errors.append(f"{r.status} {r.url}")
                if r.status >= 400 and r.request.resource_type == "script" else None)
        try:
            page.goto(server.origin, wait_until="networkidle")
            assert not errors, errors
            page.locator("#portfolio-tab").click()
            expect(page.locator(".portfolio-empty")).to_be_visible()
            yield page, runs
            assert not errors, errors
        finally:
            context.close()
            server.shutdown()
            thread.join()
            service.run_session.stop()


def _post(page, name, click):
    with page.expect_response(lambda r: r.request.method == "POST"
                              and r.url.endswith("/api/portfolio/" + name)) as result:
        click()
    response = result.value
    assert response.ok, (name, response.status, response.text())
    return response.json()


def _folder(root, item):
    folder = (root / item["path"]).resolve()
    assert folder.is_relative_to(root / "projects"), folder
    return folder


def _check_fit(dialog):
    sizes = dialog.evaluate("""dialog => {
        const box = dialog.getBoundingClientRect();
        return {
          viewport: [innerWidth, innerHeight],
          outside: box.left < -1 || box.right > innerWidth + 1 || box.top < -1 || box.bottom > innerHeight + 1,
          overflow: dialog.scrollWidth - dialog.clientWidth,
          clipped: [...dialog.querySelectorAll('button, label, input, small, span')].filter(item => {
            const rect = item.getBoundingClientRect();
            return rect.width && (rect.left < box.left - 1 || rect.right > box.right + 1);
          }).map(item => item.id || item.textContent)
        };
    }""")
    assert not sizes["outside"] and sizes["overflow"] <= 1 and not sizes["clipped"], sizes


def _review_export(page, export, folder, files, downloads, screenshots):
    dialog = page.locator("#export-dialog")
    checks = dialog.locator('#export-files input[type="checkbox"]')
    cancel = dialog.locator("#export-cancel")
    confirm = dialog.locator("#export-confirm")
    optional = dialog.locator(f'input[value="{OPTIONAL}"]')

    def show():
        export.click()
        expect(dialog).to_be_visible()
        expect(checks).to_have_count(len(files))
        names = checks.evaluate_all("inputs => inputs.map(i => i.value)")
        assert sorted(names) == sorted(files), names
        locked = checks.evaluate_all("inputs => inputs.filter(i => i.disabled).map(i => i.value)")
        assert set(locked) == {"main.py", "project.json", "vcomputer.toml"}, locked
        expect(dialog.locator('input[type="checkbox"]:checked')).to_have_count(len(files))

    show()
    initial = page.viewport_size
    for width, height in ((320, 640), (390, 844), (1280, 1000)):
        page.set_viewport_size({"width": width, "height": height})
        _check_fit(dialog)
        if screenshots:
            # Не включать в снимок локальные пути в фоне диалога.
            page.screenshot(path=screenshots / f"export-{width}.png", clip=dialog.bounding_box())
        if dialog.evaluate("d => d.scrollHeight > d.clientHeight"):
            dialog.evaluate("d => d.scrollTop = d.scrollHeight")
            if screenshots:
                page.screenshot(path=screenshots / f"export-{width}-buttons.png", clip=dialog.bounding_box())
        expect(confirm).to_be_in_viewport(ratio=0.98)
        expect(cancel).to_be_in_viewport(ratio=0.98)
        dialog.evaluate("d => d.scrollTop = 0")
    print("dialog fit: PASS; widths 320, 390, 1280")
    page.set_viewport_size(initial)
    optional.uncheck()
    cancel.click()
    expect(dialog).to_be_hidden()
    assert not downloads
    show()
    # Старый список имён и размеров остаётся тем же, меняется только содержимое файла.
    code = folder / "lamp.py"
    before = code.read_bytes()
    after = before.replace(b"# A", b"# B")
    assert before != after and len(before) == len(after)
    code.write_bytes(after)
    with page.expect_response(lambda r: r.url.endswith("/api/portfolio/export")) as stale:
        confirm.click()
    assert 400 <= stale.value.status < 500, stale.value.status
    expect(dialog.locator("#export-error")).to_contain_text("изменился")
    assert not downloads
    cancel.click()
    expect(dialog).to_be_hidden()
    show()
    optional.uncheck()
    expect(optional).not_to_be_checked()
    expect(page.locator("#export-size")).to_contain_text(f"{len(files) - 1} из {len(files)}")
    print("confirmation: PASS; cancel, required files, stale preview rejected, optional resource excluded")
    return confirm


def _export(page, root, package, private, screenshots):
    page.locator("#new-project-title").fill(TITLE)
    page.locator("#new-project-description").fill("Лампа с подписью из файла")
    page.locator("#new-project-skills").fill("файлы, функции")
    item = _post(page, "create", page.locator("#create-project-form button").click)
    card = page.locator(".portfolio-card")
    expect(card).to_have_count(1)
    folder = _folder(root, item)
    (folder / "main.py").write_text(SOURCE, encoding="utf-8")
    (folder / "lamp.py").write_text(
        'from pathlib import Path\n\n# A\ndef shine():\n    return Path("assets/свет.txt").read_text(encoding="utf-8")\n',
        encoding="utf-8")
    (folder / "assets").mkdir()
    (folder / "assets/свет.txt").write_text(MESSAGE, encoding="utf-8")
    for name in (".env", ".vcomputer/progress.json", "activity.jsonl", "runs.log.bak",
                 "disk/private.py", "screenshots/notes.py", ".private.py"):
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(private, encoding="utf-8")
    (folder.parent / "neighbour.py").write_text(private, encoding="utf-8")
    if card.locator(".assessment-open").count():
        card.locator(".assessment-open").click()
        page.locator("#assessment-skill").select_option(index=1)
        page.locator("#assessment-where").fill("Своё объяснение " + private)
        page.locator("#assessment-why").fill("Для проверки " + private)
        page.locator("#assessment-save").click()
        expect(page.locator("#assessment-status")).to_contain_text("Самооценка сохранена")
        page.locator("#assessment-close").click()
        print("assessment: saved private answers")

    files = {"main.py", "lamp.py", "README.md", "vcomputer.toml", "project.json", "assets/свет.txt"}
    review = bool(page.locator("#export-dialog").count())
    if review:
        (folder / OPTIONAL).write_text(private, encoding="utf-8")
        files.add(OPTIONAL)
    page.locator("#portfolio-refresh").click()
    expect(card.locator("details li")).to_have_count(len(files))
    card.locator("details summary").click()
    listed = card.locator("details li").all_inner_texts()
    assert set(listed) == files, listed
    export = card.get_by_role("button", name="Экспортировать .vcproject")
    downloads = []
    page.on("download", lambda file: downloads.append(file))
    if review:
        export = _review_export(page, export, folder, files, downloads, screenshots)
        files.remove(OPTIONAL)
    else:
        print("confirmation: legacy direct download, checked the expandable file list")
    with page.expect_download() as downloaded:
        export.click()
    assert downloaded.value.suggested_filename.endswith(".vcproject")
    downloaded.value.save_as(package)
    assert len(downloads) == 1
    with zipfile.ZipFile(package) as archive:
        members = ["manifest.json", *("project/" + name for name in files)]
        assert sorted(archive.namelist()) == sorted(members), archive.namelist()
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["title"] == TITLE and manifest["entry"] == "main.py"
        assert set(manifest["files"]) == files
        for member in members:
            contents = archive.read(member)
            assert private.encode() not in contents and root.name.encode() not in contents, member
        for name, info in manifest["files"].items():
            contents = archive.read("project/" + name)
            assert info["size"] == len(contents) and info["sha256"] == hashlib.sha256(contents).hexdigest()
            if name != "project.json":  # Описание генерируется при упаковке.
                assert contents == (folder / name).read_bytes(), name
    assert not (folder / "runs.log").exists()
    assert not review or (folder / OPTIONAL).read_text(encoding="utf-8") == private
    print("export: PASS; private markers absent; files=" + ", ".join(sorted(files)))


def _import(page, root, package, count):
    with page.expect_file_chooser() as chooser:
        page.locator(".file-import-label").click()
    item = _post(page, "import", lambda: chooser.value.set_files(package))
    expect(page.locator("#portfolio-feedback")).to_contain_text("импортирован в новую папку")
    expect(page.locator(".portfolio-card")).to_have_count(count)
    folder = _folder(root, item)
    assert (folder / "main.py").read_text(encoding="utf-8") == SOURCE
    assert (folder / "assets/свет.txt").read_text(encoding="utf-8") == MESSAGE
    assert not (folder / OPTIONAL).exists()
    assert not (folder / "runs.log").exists()
    return folder


def _receive(page, root, runs, package):
    folder = _import(page, root, package, 1)
    card = page.locator(".portfolio-card")
    expect(card).to_contain_text(TITLE)
    expect(card).to_contain_text(folder.name)
    if page.locator("#export-dialog").count():
        viewer = card.locator(".project-source")
        expect(viewer).to_be_visible()
        expect(card.locator(".project-version")).to_contain_text("Virtual Computer")
        expect(viewer.locator("pre")).to_contain_text("from lamp import shine")
        viewer.locator("select").select_option("lamp.py")
        expect(viewer.locator("pre")).to_contain_text("def shine")
        viewer.locator("select").select_option("main.py")
        expect(viewer.locator("pre")).to_contain_text("from lamp import shine")
        print("read-only preview: PASS; main.py, lamp.py, compatibility")
    opened = _post(page, "open", card.get_by_role("button", name="Открыть код").click)
    assert Path(opened["script"]).resolve() == folder / "main.py"
    deadline = time.monotonic() + 8
    while not (folder / ".opened").exists() and time.monotonic() < deadline:
        page.wait_for_timeout(50)
    assert (folder / ".opened").read_bytes() == (folder / "main.py").read_bytes()
    assert not runs and not (folder / "runs.log").exists()
    print("open: PASS; reader received main.py; no automatic run")

    started = _post(page, "run", card.get_by_role("button", name="Запустить", exact=True).click)
    assert Path(started["path"]).resolve() == folder / "main.py"
    output = page.locator("#portfolio-run-output code")
    expect(output).to_be_visible()
    expect(output).to_contain_text(MESSAGE)
    expect(page.locator("#portfolio-feedback")).to_have_text("Программа завершилась.")
    assert (folder / "runs.log").read_text(encoding="utf-8") == "run\n"
    print("explicit run: PASS; output=" + output.inner_text().strip())

    changed = SOURCE + "\n# Мои изменения\n"
    (folder / "main.py").write_text(changed, encoding="utf-8")
    second = _import(page, root, package, 2)
    assert second != folder and (folder / "main.py").read_text(encoding="utf-8") == changed
    assert len(runs) == 1 and (folder / "runs.log").read_text(encoding="utf-8") == "run\n"
    print("repeat import: PASS; two folders; original edits preserved; one run")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, help="Доверенный wheel вместо src/")
    parser.add_argument("--screenshots-dir", type=Path, help="Сохранить вид окна экспорта")
    args = parser.parse_args()
    if args.screenshots_dir:
        args.screenshots_dir.mkdir(parents=True, exist_ok=True)
    if not __debug__:
        parser.error("Включите проверки assert в Python.")
    with TemporaryDirectory(prefix="vc-portfolio-") as directory:
        base = Path(directory).resolve()
        source = Path(__file__).resolve().parents[1] / "src"
        if args.wheel:
            source = base / "src"
            print(f"wheel={args.wheel.name} sha256={hashlib.sha256(args.wheel.read_bytes()).hexdigest()}")
            with zipfile.ZipFile(args.wheel) as archive:
                archive.extractall(source)
        (base / "_vc_portfolio_reader.py").write_text(READER, encoding="utf-8")
        sys.path.insert(0, str(source))
        os.environ.update(PYTHONPATH=os.pathsep.join(map(str, (source, base))), PYTHONDONTWRITEBYTECODE="1",
                          SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy")
        import vcomputer
        assert Path(vcomputer.__file__).resolve().is_relative_to(source)
        sender, receiver = base / "Автор работы", base / "Получатель работы"
        package = base / "Мой проект.vcproject"
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                print(f"vcomputer={vcomputer.__version__}; Chromium={browser.version}; headless")
                with _session(browser, sender) as (page, runs):
                    _export(page, sender, package, secrets.token_hex(16), args.screenshots_dir)
                    assert not runs
                with _session(browser, receiver) as (page, runs):
                    _receive(page, receiver, runs, package)
            finally:
                browser.close()
    print("portfolio: PASS; two empty workspaces; local requests only; no JS errors")


if __name__ == "__main__":
    main()
