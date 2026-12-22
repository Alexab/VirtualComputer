"""Тесты качества учебного контента, разметки маршрутов, глоссария и квизов (Этап 1)."""

from __future__ import annotations

from http.server import ThreadingHTTPServer
import json
import threading
import urllib.error
import urllib.request

import pytest

from tools.content_lint import lint_course
from vcomputer.learning import LearningService, LearningWorkspace
from vcomputer.lesson_markup import (
    annotate_glossary,
    load_glossary,
    preprocess_route_markdown,
    render_lesson_html,
)


def test_content_lint_passes_with_zero_errors():
    errors = lint_course()
    assert errors == [], "\n".join(errors)


def test_route_markdown_differentiates_junior_and_adult():
    sample = (
        "# Заголовок\n\n"
        ":::junior\nОбъяснение для новичков.\n:::\n\n"
        ":::adult\nПодробности архитектуры.\n:::\n\n"
        ":::deep Глубокая деталь\nСодержимое блока.\n:::\n"
    )
    junior_md = preprocess_route_markdown(sample, "junior")
    adult_md = preprocess_route_markdown(sample, "adult")

    assert "Объяснение для новичков." in junior_md
    assert "Подробности архитектуры." not in junior_md
    assert '<details class="deep-block">' in junior_md
    assert '<details class="deep-block" open>' not in junior_md

    assert "Подробности архитектуры." in adult_md
    assert "Объяснение для новичков." not in adult_md
    assert '<details class="deep-block" open>' in adult_md


def test_callouts_and_glossary_annotation_skip_code():
    sample = (
        "> [!WARNING]\n> Не путайте пиксель и байт.\n\n"
        "Каждый пиксель в `пиксель` видеопамяти хранит один байт.\n\n"
        "![Схема](illustrations/python_flow.svg)\n"
    )
    html = render_lesson_html(sample, track="junior")
    assert 'class="callout callout-warning"' in html
    assert '<abbr class="glossary-term"' in html
    assert "<code>пиксель</code>" in html
    assert 'src="/course-assets/python_flow.svg"' in html


def test_glossary_only_annotates_first_occurrence_per_term():
    terms = load_glossary()
    assert len(terms) >= 20
    html = annotate_glossary("<p>Байт хранит число. Ещё один байт рядом.</p>", terms)
    assert html.count('class="glossary-term"') == 1


def test_learning_workspace_exposes_route_specific_html_and_quiz(tmp_path):
    ws = LearningWorkspace(tmp_path / "learn")
    junior = ws.unit_view("lesson_01_memory", "junior")
    adult = ws.unit_view("lesson_01_memory", "adult")
    assert junior["content_html"] != adult["content_html"]
    assert '<details class="deep-block">' in junior["content_html"]
    assert '<details class="deep-block" open>' in adult["content_html"]
    assert isinstance(junior["quiz"], list)
    assert len(junior["quiz"]) >= 3
    for q in junior["quiz"]:
        assert len(q["options"]) == 4
        assert len(q["explanations"]) == 4


def test_course_assets_and_glossary_endpoints(tmp_path):
    service = LearningService(LearningWorkspace(tmp_path / "learn"))
    server = ThreadingHTTPServer(("127.0.0.1", 0), service.handler())
    server.expected_host = f"127.0.0.1:{server.server_port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with urllib.request.urlopen(f"{base}/course-assets/memory_map_5mib.svg", timeout=5) as resp:
            assert resp.status == 200
            assert "image/svg+xml" in resp.headers.get("Content-Type", "")
            body = resp.read().decode("utf-8")
            assert "<svg" in body

        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(f"{base}/course-assets/..%2Fcatalog.toml", timeout=5)
        assert exc.value.code in (400, 403, 404)

        req = urllib.request.Request(
            f"{base}/api/glossary",
            headers={"X-VC-Token": service.token},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            assert len(payload["terms"]) >= 20
    finally:
        server.shutdown()
        server.server_close()
