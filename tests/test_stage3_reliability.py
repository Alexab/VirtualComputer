"""Тесты надёжности Stage 3: межпроцессные блокировки, Job Object, doctor, pilot, попытки."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

import pytest

from vcomputer.activity import ActivityJournal
from vcomputer.cli import main as cli_main
from vcomputer.learning import LearningService, LearningWorkspace
from vcomputer.proc_tree import ProcessJob, kill_process_tree, popen_tree_kwargs
from vcomputer.project_exchange import ProjectPortfolio


def test_concurrent_progress_and_activity_writes_do_not_corrupt(tmp_path):
    ws = LearningWorkspace(tmp_path / "learn")
    ws.set_activity_enabled(True)

    def worker(idx: int):
        ws.set_current_unit("python_01_start", "junior")
        ws.record_activity("screen_opened", screen="lesson", unit_id="python_01_start", track="junior")
        data = ws.load_progress()
        data["hints_used"][f"junior:python_01_start"] = idx % 3
        ws.save_progress(data)

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(worker, range(32)))

    progress = ws.load_progress()
    assert progress["schema_version"] == 1
    assert progress["current_unit"] == "python_01_start"
    events = ws.activity_journal.events()
    assert len(events) >= 32


def test_concurrent_portfolio_writes_stay_consistent(tmp_path):
    portfolio = ProjectPortfolio(tmp_path, tmp_path / ".vcomputer")

    def create_one(idx: int):
        portfolio.create(f"Проект {idx}", f"Описание {idx}", ["графика"])

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(create_one, range(12)))

    items = portfolio.list()
    assert len(items) == 12


def test_process_tree_kills_child_and_grandchild(tmp_path):
    pid_file = tmp_path / "grandchild.pid"
    script = (
        "import subprocess, sys, time, pathlib\n"
        f"p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        f"pathlib.Path({str(pid_file)!r}).write_text(str(p.pid), encoding='utf-8')\n"
        "time.sleep(60)\n"
    )
    kwargs = popen_tree_kwargs()
    proc = subprocess.Popen([sys.executable, "-c", script], **kwargs)
    job = ProcessJob()
    job.assign(proc)
    try:
        deadline = time.monotonic() + 10
        while not pid_file.is_file() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert pid_file.is_file(), "grandchild did not start in time"
        grandchild_pid = int(pid_file.read_text(encoding="utf-8").strip())
        kill_process_tree(proc, job=job)
        assert proc.poll() is not None

        # Проверим, что внучатый процесс тоже завершён
        time.sleep(0.25)
        if os.name == "nt":
            probe = subprocess.run(
                ["tasklist", "/FI", f"PID eq {grandchild_pid}", "/NH"],
                capture_output=True, text=True, timeout=5, check=False,
            )
            assert str(grandchild_pid) not in probe.stdout
        else:
            with pytest.raises(ProcessLookupError):
                os.kill(grandchild_pid, 0)
    finally:
        kill_process_tree(proc, job=job)


def test_cli_doctor_json_and_pilot_commands(tmp_path, capsys):
    ws_dir = tmp_path / "learn"
    code = cli_main(["doctor", str(ws_dir), "--json"])
    assert code == 0
    report = json.loads(capsys.readouterr().out)
    assert report["ok"] is True
    names = {c["name"]: c["ok"] for c in report["checks"]}
    assert names["python"] is True
    assert names["course_resources"] is True
    assert names["workspace_writable"] is True

    journal = ActivityJournal(ws_dir / ".vcomputer" / "activity.jsonl")
    journal.append({
        "timestamp": time.time(),
        "session_id": "s1",
        "event": "screen_opened",
        "screen": "lesson",
        "unit_id": "python_01_start",
        "track": "junior",
    })
    assert cli_main(["pilot", "summary", str(ws_dir), "--json"]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["event_count"] == 1
    assert summary["lesson_openings"] == 1

    out_file = tmp_path / "pilot-export.json"
    assert cli_main(["pilot", "export", str(ws_dir), "--output", str(out_file)]) == 0
    exported = json.loads(out_file.read_text(encoding="utf-8"))
    assert len(exported["events"]) == 1


def test_attempts_api_and_async_check_and_token_invalid(tmp_path):
    ws = LearningWorkspace(tmp_path / "learn")
    service = LearningService(ws)
    server = ThreadingHTTPServer(("127.0.0.1", 0), service.handler())
    server.expected_host = f"127.0.0.1:{server.server_port}"
    server.origin = f"http://{server.expected_host}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = server.origin

    def api(path, method="GET", body=None, token=service.token):
        headers = {"X-VC-Token": token}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            headers["Origin"] = base
            data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    try:
        # 1. token_invalid возвращается с явным кодом при неверном токене
        with pytest.raises(urllib.error.HTTPError) as exc:
            api("/api/progress", token="wrong-token")
        assert exc.value.code == 403
        err_body = json.loads(exc.value.read().decode("utf-8"))
        assert err_body["code"] == "token_invalid"

        # 2. Создаём основную попытку и вторую попытку, переключаемся обратно
        _, first = api("/api/workspace", "POST", {"id": "python_01_start", "track": "junior"})
        _, second = api("/api/new-attempt", "POST", {"id": "python_01_start", "track": "junior"})
        assert first["path"] != second["path"]

        _, attempts = api("/api/attempts?id=python_01_start&track=junior")
        assert len(attempts["attempts"]) == 2
        assert sum(1 for a in attempts["attempts"] if a["active"]) == 1

        _, selected = api("/api/attempts/select", "POST", {
            "id": "python_01_start",
            "track": "junior",
            "folder": "python_01_start",
        })
        assert selected["name"] == "python_01_start"

        # Path traversal блокируется
        with pytest.raises(urllib.error.HTTPError) as exc:
            api("/api/attempts/select", "POST", {
                "id": "python_01_start",
                "track": "junior",
                "folder": "../secret",
            })
        assert exc.value.code == 400

        # 3. Async check (/api/check/start + /api/check/status)
        status, started = api("/api/check/start", "POST", {"id": "python_01_start", "track": "junior"})
        assert status == 202 and started["started"] is True
        deadline = time.monotonic() + 20
        job = None
        while time.monotonic() < deadline:
            _, job = api("/api/check/status")
            if not job["running"]:
                break
            time.sleep(0.1)
        assert job is not None and job["running"] is False
        assert job["result"] is not None
        assert "passed" in job["result"]
    finally:
        server.shutdown()
        server.server_close()
