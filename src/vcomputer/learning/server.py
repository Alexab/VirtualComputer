"""Локальный HTTP-сервер учебного помощника (localhost-only, CSP, токен, async check)."""

from __future__ import annotations

import base64
import json
import re
import secrets
import sys
import threading
from http.server import BaseHTTPRequestHandler
from importlib import resources
from pathlib import Path
from typing import ClassVar
from urllib.parse import parse_qs, urlsplit

from ..lesson_markup import load_glossary, render_lesson_html
from ..project_exchange import ProjectError
from . import desktop as _desktop
from .catalog import (
    _MAX_BODY,
    _MAX_CODE_BODY,
    _MAX_PACKAGE_BODY,
    _MAX_PREVIEW_BODY,
    ACHIEVEMENTS,
    LearningError,
)
from .cpu import ProcessorWorkshop
from .experiment import CourseExperiment, ExperimentConflict, LetterExperiment
from .laboratory import Laboratory
from .runner import RunSession


def _resolve_desktop(name):
    pkg = sys.modules.get("vcomputer.learning")
    if pkg is not None and hasattr(pkg, name):
        return getattr(pkg, name)
    return getattr(_desktop, name)


class LearningService:
    _UI_STATIC_FILES: ClassVar[dict[str, tuple[str, str, str]]] = {
        "/app.js": ("learn_ui", "app.js", "text/javascript; charset=utf-8"),
        "/js/startup.js": ("learn_ui/js", "startup.js", "text/javascript; charset=utf-8"),
        "/styles.css": ("learn_ui", "styles.css", "text/css; charset=utf-8"),
        "/js/dom.js": ("learn_ui/js", "dom.js", "text/javascript; charset=utf-8"),
        "/js/api.js": ("learn_ui/js", "api.js", "text/javascript; charset=utf-8"),
        "/js/theme.js": ("learn_ui/js", "theme.js", "text/javascript; charset=utf-8"),
        "/js/editor.js": ("learn_ui/js", "editor.js", "text/javascript; charset=utf-8"),
        "/js/project-review.js": ("learn_ui/js", "project-review.js", "text/javascript; charset=utf-8"),
        "/js/study.js": ("learn_ui/js", "study.js", "text/javascript; charset=utf-8"),
        "/js/pathway.js": ("learn_ui/js", "pathway.js", "text/javascript; charset=utf-8"),
        "/js/experiment.js": ("learn_ui/js", "experiment.js", "text/javascript; charset=utf-8"),
        "/js/workshop.js": ("learn_ui/js", "workshop.js", "text/javascript; charset=utf-8"),
        "/js/cpu.js": ("learn_ui/js", "cpu.js", "text/javascript; charset=utf-8"),
        "/js/lab.js": ("learn_ui/js", "lab.js", "text/javascript; charset=utf-8"),
        "/js/lab-board.js": ("learn_ui/js", "lab-board.js", "text/javascript; charset=utf-8"),
        "/js/results.js": ("learn_ui/js", "results.js", "text/javascript; charset=utf-8"),
        "/js/quiz.js": ("learn_ui/js", "quiz.js", "text/javascript; charset=utf-8"),
        "/js/catalog.js": ("learn_ui/js", "catalog.js", "text/javascript; charset=utf-8"),
        "/js/inspector.js": ("learn_ui/js", "inspector.js", "text/javascript; charset=utf-8"),
        "/js/portfolio.js": ("learn_ui/js", "portfolio.js", "text/javascript; charset=utf-8"),
        "/js/project-export.js": ("learn_ui/js", "project-export.js", "text/javascript; charset=utf-8"),
        "/js/service.js": ("learn_ui/js", "service.js", "text/javascript; charset=utf-8"),
    }

    def __init__(self, workspace):
        self.workspace = workspace
        self.workspace.record_activity("session_start", track=self.workspace.load_progress()["track"])
        self.token = secrets.token_urlsafe(32)
        self.instance_id = secrets.token_hex(8)
        self.run_session = RunSession(workspace.state_dir / "inspector.json")
        self.letters = LetterExperiment(workspace)
        self.cpu = ProcessorWorkshop(workspace)
        self.lab = Laboratory(workspace)
        self.workshops = {uid: CourseExperiment(workspace, uid) for uid, unit in workspace.units.items()
                          if unit.get("workshop_version")}
        self._guide_html_cache = None
        self._check_lock = threading.Lock()
        self._check_job = {"running": False, "job_id": None, "result": None, "error": None}

    def workshop(self, ident):
        if not isinstance(ident, str) or ident not in self.workshops:
            raise LearningError("Для этого занятия нет опыта.")
        return self.workshops[ident]

    def _run_unit_check(self, ident, track, expected_task=None, expected_script=None):
        unit = self.workspace.get_unit(ident)
        progress = self.workspace.load_progress()
        in_transfer = self.workspace._verify_selection(unit, track, progress, expected_task, expected_script)
        task = unit.get("transfer_task") if in_transfer else unit.get("task")
        if not task:
            raise LearningError("Для этого блока пока нет автоматической проверки.")
        folder = self.workspace.project_dir(unit["id"], track, progress)
        if folder is None:
            folder, _ = self.workspace.create_project(unit["id"], track)
        from ..checking import check_task
        script = folder / "main.py"
        result = check_task(task, script, folder)
        self.workspace.record_check(unit["id"], result, track, script)
        return result

    def start_async_check(self, ident, track):
        with self._check_lock:
            if self._check_job["running"]:
                raise LearningError("Предыдущая проверка ещё выполняется. Дождитесь её завершения.")
            job_id = secrets.token_hex(6)
            self._check_job = {"running": True, "job_id": job_id, "result": None, "error": None}

        def worker():
            try:
                result = self._run_unit_check(ident, track)
                with self._check_lock:
                    self._check_job = {"running": False, "job_id": job_id, "result": result, "error": None}
            except Exception as exc:  # noqa: BLE001
                with self._check_lock:
                    self._check_job = {"running": False, "job_id": job_id, "result": None, "error": str(exc)}

        threading.Thread(target=worker, daemon=True, name="vcomputer-check").start()
        return {"started": True, "job_id": job_id}

    def check_status(self):
        with self._check_lock:
            return dict(self._check_job)

    def _render_guide_html(self):
        if self._guide_html_cache is not None:
            return self._guide_html_cache
        guide_res = resources.files("vcomputer").joinpath("courses", "guide.md")
        if guide_res.is_file():
            raw = guide_res.read_text(encoding="utf-8")
        else:
            fallback = Path(__file__).resolve().parents[3] / "docs" / "guide.md"
            raw = fallback.read_text(encoding="utf-8") if fallback.is_file() else "# Справка по API\n\nФайл справки не найден."
        body = render_lesson_html(raw, track="adult")
        self._guide_html_cache = (
            "<!doctype html>\n<html lang=\"ru\">\n<head>\n"
            "  <meta charset=\"utf-8\">\n"
            "  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
            "  <title>Virtual Computer — справка по API</title>\n"
            "  <link rel=\"stylesheet\" href=\"/styles.css\">\n"
            "</head>\n<body class=\"guide-page\">\n"
            "  <header class=\"topbar\">\n"
            "    <div><p class=\"eyebrow\">VIRTUAL COMPUTER</p><h1>Справка по API и памяти</h1></div>\n"
            "    <nav class=\"top-navigation\"><a class=\"button quiet\" href=\"/\">← Вернуться в курс</a></nav>\n"
            "  </header>\n"
            "  <main class=\"main guide-main\"><article class=\"lesson-content\">"
            f"{body}</article></main>\n</body>\n</html>\n"
        )
        return self._guide_html_cache

    def handler(self):
        service = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "VirtualComputerLearning/1"
            sys_version = ""

            def log_message(self, fmt, *args):
                return

            def _host_ok(self):
                return self.headers.get("Host") == self.server.expected_host

            def _auth_ok(self, origin_required=False):
                if not self._host_ok() or self.headers.get("X-VC-Token") != service.token:
                    return False
                return not origin_required or self.headers.get("Origin") == self.server.origin

            def _send(self, status, content_type, body, extra_headers=None):
                if isinstance(body, str):
                    body = body.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header(
                    "Content-Security-Policy",
                    "default-src 'self'; connect-src 'self'; "
                    "style-src 'self'; script-src 'self'; img-src 'self' data:; "
                    "object-src 'none'; frame-ancestors 'none'",
                )
                for name, value in (extra_headers or {}).items():
                    self.send_header(name, value)
                try:
                    self.end_headers()
                    self.wfile.write(body)
                except ConnectionError:
                    # При F5 браузер закрывает прежний запрос. Результат уже сохранён.
                    self.close_connection = True

            def _json(self, status, data):
                self._send(
                    status,
                    "application/json; charset=utf-8",
                    json.dumps(data, ensure_ascii=False).encode("utf-8"),
                )

            def do_GET(self):
                if not self._host_ok():
                    self._send(403, "text/plain; charset=utf-8", "Доступ запрещён")
                    return
                path = urlsplit(self.path).path
                if path == "/":
                    page = resources.files("vcomputer").joinpath("learn_ui", "index.html").read_text(encoding="utf-8")
                    self._send(200, "text/html; charset=utf-8", page.replace("__VC_TOKEN__", service.token))
                    return
                if path in service._UI_STATIC_FILES:
                    subdir, name, ctype = service._UI_STATIC_FILES[path]
                    item = resources.files("vcomputer").joinpath(*subdir.split("/"), name)
                    if not item.is_file():
                        self._send(404, "text/plain; charset=utf-8", "Не найдено")
                        return
                    self._send(200, ctype, item.read_text(encoding="utf-8"))
                    return
                if path.startswith("/course-assets/"):
                    asset_name = path[len("/course-assets/"):]
                    if not re.fullmatch(r"[A-Za-z0-9_.-]+\.(?:svg|png)", asset_name) or ".." in asset_name:
                        self._send(404, "text/plain; charset=utf-8", "Не найдено")
                        return
                    item = resources.files("vcomputer").joinpath("courses", "illustrations", asset_name)
                    if not item.is_file():
                        self._send(404, "text/plain; charset=utf-8", "Не найдено")
                        return
                    ctype = "image/svg+xml; charset=utf-8" if asset_name.endswith(".svg") else "image/png"
                    self._send(200, ctype, item.read_bytes())
                    return
                if path == "/docs/guide.html":
                    self._send(200, "text/html; charset=utf-8", service._render_guide_html())
                    return
                if path.startswith("/docs/board"):
                    from . import practicum
                    try:
                        asset = practicum.resource(path)
                    except OSError:
                        asset = None
                    if asset is None:
                        self._send(404, "text/plain; charset=utf-8", "Файл практикума не найден.")
                    else:
                        self._send(200, *asset)
                    return
                if not path.startswith("/api/"):
                    self._json(404, {"error": "Страница не найдена."})
                    return
                if not self._auth_ok():
                    code = "token_invalid" if self._host_ok() and self.headers.get("X-VC-Token") else "forbidden"
                    self._json(403, {"error": "Доступ к API запрещён.", "code": code})
                    return
                query = parse_qs(urlsplit(self.path).query)

                def requested_track():
                    # Most requests already carry the route. Avoid a redundant
                    # progress-file lock and read for every one of them.
                    return query["track"][0] if "track" in query else service.workspace.load_progress()["track"]

                try:
                    if path == "/api/experiment":
                        track = requested_track()
                        self._json(200, service.letters.view(track))
                    elif path == "/api/workshop":
                        self._json(200, service.workshop(query.get("id", [""])[0]).view(requested_track()))
                    elif path == "/api/lab":
                        self._json(200, service.lab.view(requested_track(), query.get("id", [None])[0],
                                                        query.get("stage", ["practice"])[0],
                                                        query.get("language", ["python"])[0]))
                    elif path == "/api/cpu":
                        self._json(200, service.cpu.view(requested_track(), query.get("id", [None])[0],
                                                        query.get("stage", [None])[0]))
                    elif path == "/api/code":
                        ident = query.get("id", [""])[0]
                        track = requested_track()
                        code = service.workspace.read_code(ident, track)
                        code["verification"] = service.workspace.verification_info(ident, track)
                        if ident == "lesson_17_project":
                            from .project_review import view
                            code["review"] = view(service.workspace, Path(code["script"]), code["verification"])
                        self._json(200, code)
                    elif path == "/api/attempts":
                        ident = query.get("id", [""])[0]
                        track = requested_track()
                        self._json(200, {"attempts": service.workspace.list_attempts(ident, track)})
                    elif path == "/api/glossary":
                        self._json(200, {"terms": load_glossary()})
                    elif path == "/api/catalog":
                        track = requested_track()
                        self._json(200, {"track": track, "units": service.workspace.list_units(track)})
                    elif path == "/api/progress":
                        from .. import asm_course, lab_course
                        from . import evidence, hardware_progress
                        progress = service.workspace.load_progress()
                        progress["pathway"] = {
                            "cpu": {k: v[0] for k, v in asm_course.LESSONS.items()},
                            "lab": lab_course.LESSONS,
                        }
                        progress["instance_id"] = service.instance_id
                        progress["workspace_path"] = str(service.workspace.root)
                        progress["skill_names"] = service.workspace._catalog_data.get("skill_names", {})
                        progress["project_assessments"] = service.workspace.portfolio.assessments()
                        progress["evidence"] = (evidence.summary(progress, service.workspace.units)
                                                + hardware_progress.summary(progress))
                        progress.pop("explanations", None)
                        progress["achievement_catalog"] = ACHIEVEMENTS
                        progress["activity_event_count"] = service.workspace.activity_journal.count()
                        progress["activity_summary"] = service.workspace.activity_journal.summary()
                        self._json(200, progress)
                    elif path == "/api/activity/export":
                        self._json(200, service.workspace.activity_journal.export())
                    elif path == "/api/portfolio":
                        portfolio = service.workspace.portfolio
                        projects = portfolio.list()
                        by_project = {}
                        for row in portfolio.assessments(answers=True):
                            by_project.setdefault(row["project_id"], []).append(row)
                        for project in projects:
                            project["assessments"] = by_project.get(project["id"], [])
                        self._json(200, {"projects": projects,
                                         "skill_names": service.workspace._catalog_data["skill_names"]})
                    elif path == "/api/portfolio/samples":
                        self._json(200, {"samples": service.workspace.portfolio.samples()})
                    elif path == "/api/unit":
                        ident = query.get("id", [""])[0]
                        track = requested_track()
                        self._json(200, service.workspace.unit_view(ident, track))
                    elif path == "/api/run/status":
                        self._json(200, service.run_session.status())
                    elif path == "/api/check/status":
                        self._json(200, service.check_status())
                    elif path == "/api/inspector":
                        trace = service.run_session.trace_path
                        if trace is None or not trace.is_file():
                            self._json(200, {
                                "version": 1,
                                "run_id": service.run_session.trace_run_id,
                                "script": None,
                                "snapshots": [],
                            })
                        else:
                            try:
                                data = json.loads(trace.read_text(encoding="utf-8"))
                                after = int(query.get("after", ["-1"])[0])
                                requested_run = query.get("run_id", [None])[0]
                                if requested_run and requested_run != service.run_session.trace_run_id:
                                    after = -1
                                data["snapshots"] = [
                                    snap for snap in data.get("snapshots", [])
                                    if int(snap.get("frame", -1)) > after
                                ]
                                data["run_id"] = service.run_session.trace_run_id or data.get("run_id")
                                self._json(200, data)
                            except (OSError, json.JSONDecodeError):
                                self._json(200, {
                                    "version": 1,
                                    "run_id": service.run_session.trace_run_id,
                                    "snapshots": [],
                                    "updating": True,
                                })
                            except ValueError:
                                self._json(400, {"error": "Номер кадра должен быть целым числом."})
                    else:
                        self._json(404, {"error": "Страница не найдена."})
                except LearningError as e:
                    self._json(400, {"error": str(e)})
                except Exception as e:  # noqa: BLE001 — ошибка остаётся локальной и видимой в помощнике
                    self._json(500, {"error": f"Не удалось открыть учебный блок: {e}"})

            def do_POST(self):
                if not self._auth_ok(origin_required=True):
                    code = "token_invalid" if self._host_ok() and self.headers.get("X-VC-Token") else "forbidden"
                    self._json(403, {"error": "Доступ к действию запрещён.", "code": code})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    length = _MAX_PACKAGE_BODY + 1
                path = urlsplit(self.path).path
                body_limit = (
                    _MAX_PACKAGE_BODY if path == "/api/portfolio/import"
                    else _MAX_CODE_BODY if path in ("/api/code/save", "/api/project-review", "/api/experiment", "/api/workshop", "/api/cpu", "/api/lab")
                    else _MAX_PREVIEW_BODY if path == "/api/portfolio/preview"
                    else _MAX_BODY
                )
                if length < 0 or length > body_limit:
                    self._json(413, {"error": "Запрос слишком большой."})
                    return
                if self.headers.get_content_type() != "application/json":
                    self._json(415, {"error": "Ожидается запрос application/json."})
                    return
                try:
                    payload = json.loads(self.rfile.read(length) or b"{}")
                except ValueError:
                    payload = None
                if not isinstance(payload, dict):
                    self._json(400, {"error": "Не удалось прочитать запрос."})
                    return
                try:
                    if path == "/api/experiment":
                        self._json(200, service.letters.action(payload))
                    elif path == "/api/workshop":
                        self._json(200, service.workshop(payload.get("id")).action(payload))
                    elif path == "/api/cpu":
                        self._json(200, service.cpu.action(payload))
                    elif path == "/api/lab":
                        self._json(200, service.lab.action(payload))
                    elif path == "/api/project-review":
                        from .project_review import update
                        self._json(200, update(service.workspace, payload))
                    elif path == "/api/code/save":
                        result = service.workspace.save_code(
                            payload.get("id"), payload.get("track"),
                            payload.get("content"), payload.get("expected_sha256"),
                            payload.get("expected_script"),
                        )
                        status = 409 if result.get("conflict") else 200
                        if status == 200:
                            result["verification"] = service.workspace.verification_info(
                                payload.get("id"), payload.get("track"))
                        self._json(status, result)
                    elif path == "/api/attempts/select":
                        result = service.workspace.select_attempt(
                            payload.get("id"), payload.get("track"), payload.get("folder")
                        )
                        self._json(200, result)
                    elif path == "/api/run/input":
                        service.run_session.send_input(payload.get("value"))
                        self._json(200, {"sent": True})
                    elif path == "/api/session/shutdown":
                        self._json(200, {"stopping": True})
                        threading.Thread(target=self.server.shutdown, daemon=True).start()
                    elif path == "/api/activity/settings":
                        self._json(200, service.workspace.set_activity_enabled(payload.get("enabled")))
                    elif path == "/api/workspace/open":
                        _resolve_desktop("_open_workspace_folder")(service.workspace.root)
                        self._json(200, {"path": str(service.workspace.root)})
                    elif path == "/api/activity":
                        action = payload.get("action")
                        fields = {
                            key: payload.get(key)
                            for key in ("screen", "unit_id", "track", "seconds", "outcome")
                            if key in payload
                        }
                        if action not in ("screen_opened", "active_time", "run_result"):
                            raise LearningError("Неизвестный тип локального события.")
                        recorded = service.workspace.record_activity(action, **fields)
                        self._json(200, {
                            "recorded": recorded,
                            "event_count": service.workspace.activity_journal.count(),
                            "summary": service.workspace.activity_journal.summary(),
                        })
                    elif path == "/api/hint":
                        self._json(200, service.workspace.record_hint(
                            payload.get("id"), payload.get("track"), payload.get("task"), payload.get("script")))
                    elif path == "/api/study":
                        self._json(200, service.workspace.update_study(payload))
                    elif path == "/api/track":
                        self._json(200, service.workspace.set_track(payload.get("track")))
                    elif path == "/api/workspace":
                        folder, created = service.workspace.create_project(payload.get("id"), payload.get("track"))
                        self._json(200, {"path": str(folder), "script": str(folder / "main.py"), "created": created})
                    elif path == "/api/new-attempt":
                        folder, _ = service.workspace.create_project(payload.get("id"), payload.get("track"), fresh=True)
                        self._json(200, {"path": str(folder), "script": str(folder / "main.py")})
                    elif path in ("/api/portfolio/assess", "/api/portfolio/unassess"):
                        project_id, skill = payload.get("id"), payload.get("skill_id")
                        if not isinstance(skill, str) or skill not in service.workspace._catalog_data["skill_names"]:
                            raise LearningError("Выберите навык из карты курса.")
                        portfolio = service.workspace.portfolio
                        if path == "/api/portfolio/assess":
                            portfolio.assess(project_id, skill, payload.get("where"), payload.get("why"))
                            self._json(200, {"saved": True})
                        else:
                            portfolio.unassess(project_id, skill)
                            self._json(200, {"removed": True})
                    elif path == "/api/portfolio/add":
                        unit = service.workspace.get_unit(payload.get("id"))
                        track = payload.get("track")
                        folder = service.workspace.project_dir(unit["id"], track)
                        if folder is None:
                            folder, _ = service.workspace.create_project(unit["id"], track)
                        item = service.workspace.portfolio.add(
                            folder, payload.get("title") or unit["title"],
                            payload.get("description") or unit["objective"],
                            payload.get("skills") or unit.get("skills", []),
                        )
                        self._json(200, item)
                    elif path == "/api/portfolio/create":
                        skills = payload.get("skills", [])
                        if isinstance(skills, str):
                            skills = [item.strip() for item in skills.split(",") if item.strip()]
                        self._json(200, service.workspace.portfolio.create(
                            payload.get("title"), payload.get("description", ""), skills
                        ))
                    elif path == "/api/portfolio/update":
                        skills = payload.get("skills", [])
                        if isinstance(skills, str):
                            skills = [item.strip() for item in skills.split(",") if item.strip()]
                        self._json(200, service.workspace.portfolio.update(
                            payload.get("id"), payload.get("title"), payload.get("description", ""), skills
                        ))
                    elif path == "/api/portfolio/preview":
                        encoded = payload.get("image")
                        if not isinstance(encoded, str):
                            raise ProjectError("Не найдено изображение PNG.")
                        try:
                            preview = base64.b64decode(encoded, validate=True)
                        except (ValueError, base64.binascii.Error):
                            raise ProjectError("Не удалось прочитать изображение PNG.") from None
                        service.workspace.portfolio.set_preview(payload.get("id"), preview)
                        self._json(200, {"saved": True})
                    elif path == "/api/portfolio/export-preview":
                        self._json(200, service.workspace.portfolio.export_preview(payload.get("id")))
                    elif path == "/api/portfolio/export":
                        _, package = service.workspace.portfolio.export(
                            payload.get("id"), fingerprint=payload.get("fingerprint"), exclude=payload.get("exclude", []))
                        self._send(
                            200,
                            "application/vnd.virtualcomputer.project+zip",
                            package,
                            {"Content-Disposition": 'attachment; filename="virtual-computer-project.vcproject"'},
                        )
                    elif path == "/api/portfolio/import":
                        encoded = payload.get("package")
                        if not isinstance(encoded, str):
                            raise ProjectError("Не найдено содержимое .vcproject пакета.")
                        try:
                            package = base64.b64decode(encoded, validate=True)
                        except (ValueError, base64.binascii.Error):
                            raise ProjectError("Не удалось прочитать содержимое .vcproject.") from None
                        self._json(200, service.workspace.portfolio.import_archive(package))
                    elif path == "/api/portfolio/sample":
                        self._json(200, service.workspace.portfolio.import_sample(payload.get("id")))
                    elif path == "/api/portfolio/source":
                        text = service.workspace.portfolio.source(payload.get("id"), payload.get("name"))
                        self._json(200, {"text": text})
                    elif path == "/api/portfolio/lab":
                        self._json(200, service.workspace.portfolio.lab_example(payload.get("id")))
                    elif path == "/api/portfolio/open":
                        script = service.workspace.portfolio.entry_path(payload.get("id"))
                        _resolve_desktop("_open_editor")(script, service.workspace.root)
                        self._json(200, {"script": str(script)})
                    elif path == "/api/portfolio/run":
                        portfolio = service.workspace.portfolio
                        folder = portfolio.folder(payload.get("id"))
                        script = portfolio.entry_path(payload.get("id"))
                        pid = service.run_session.start(folder, inspector=bool(payload.get("inspector", False)),
                                                        entry=script.relative_to(folder).as_posix())
                        self._json(200, {"pid": pid, "path": str(script)})
                    elif path == "/api/open":
                        folder = service.workspace.project_dir(payload.get("id"), payload.get("track"))
                        if folder is None:
                            folder, _ = service.workspace.create_project(payload.get("id"), payload.get("track"))
                        _resolve_desktop("_open_editor")(folder / "main.py", service.workspace.root)
                        self._json(200, {"script": str(folder / "main.py")})
                    elif path == "/api/run":
                        ident, track = payload.get("id"), payload.get("track")
                        folder = service.workspace.project_dir(ident, track)
                        if folder is None:
                            folder, _ = service.workspace.create_project(ident, track)
                        service.workspace.record_first_edit(ident, track, folder / "main.py")
                        pid = service.run_session.start(folder, inspector=bool(payload.get("inspector", False)))
                        self._json(200, {
                            "pid": pid,
                            "path": str(folder / "main.py"),
                            "activity_event_count": service.workspace.activity_journal.count(),
                        })
                    elif path == "/api/stop":
                        self._json(200, {"stopped": service.run_session.stop()})
                    elif path == "/api/check":
                        result = service._run_unit_check(payload.get("id"), payload.get("track"),
                                                         payload.get("task"), payload.get("script"))
                        self._json(200, result)
                    elif path == "/api/check/start":
                        self._json(202, service.start_async_check(payload.get("id"), payload.get("track")))
                    else:
                        self._json(404, {"error": "Действие не найдено."})
                except ExperimentConflict as e:
                    self._json(409, {"error": str(e)})
                except LearningError as e:
                    self._json(400, {"error": str(e)})
                except ProjectError as e:
                    self._json(400, {"error": str(e)})
                except Exception as e:  # noqa: BLE001
                    self._json(500, {"error": f"Не удалось выполнить действие: {e}"})

            def do_OPTIONS(self):
                self._send(403, "text/plain; charset=utf-8", "Доступ запрещён")

        return Handler
