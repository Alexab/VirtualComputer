from html.parser import HTMLParser
from pathlib import Path
import re


UI = Path(__file__).parents[1] / "src" / "vcomputer" / "learn_ui"


def _all_js() -> str:
    parts = [(UI / "app.js").read_text(encoding="utf-8")]
    js_dir = UI / "js"
    if js_dir.is_dir():
        for file in sorted(js_dir.glob("*.js")):
            parts.append(file.read_text(encoding="utf-8"))
    return "\n".join(parts)


class Elements(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items = []

    def handle_starttag(self, tag, attrs):
        self.items.append((tag, dict(attrs)))


def test_project_import_is_keyboard_reachable_and_named():
    parser = Elements()
    parser.feed((UI / "index.html").read_text(encoding="utf-8"))
    file_inputs = [attrs for tag, attrs in parser.items
                   if tag == "input" and attrs.get("type") == "file"]
    assert len(file_inputs) == 1
    file_input = file_inputs[0]
    assert "hidden" not in file_input
    assert "visually-hidden-file" in file_input.get("class", "").split()
    assert any(tag == "label" and attrs.get("for") == file_input.get("id")
               for tag, attrs in parser.items)
    css = (UI / "styles.css").read_text(encoding="utf-8")
    assert ".visually-hidden-file:focus-visible + .file-import-label" in css
    assert ":focus-visible" in css


def test_lesson_navigation_moves_focus_to_the_lesson_heading():
    parser = Elements()
    parser.feed((UI / "index.html").read_text(encoding="utf-8"))
    heading = next(attrs for tag, attrs in parser.items
                   if tag == "h2" and attrs.get("id") == "title")
    assert heading.get("tabindex") == "-1"
    script = _all_js()
    assert '$("title").focus({ preventScroll: true })' in script
    assert 'if (focusTitle) $("title").focus({ preventScroll: true })' in script
    assert "loadRoute({ focusTitle: false" in script


def test_lesson_and_route_controls_wait_for_course_data():
    script = _all_js()
    assert "routeLoading: false" in script
    assert "button.disabled = state.codeLoading || state.routeLoading" in script
    # Обе загрузки управляют одной группой действий. Их наложение
    # дополнительно проверяется в tests/js/editor_save.test.mjs.
    editor = (UI / "js" / "editor.js").read_text(encoding="utf-8")
    assert editor.count("updateEditorAvailability();") == 2
    controls = editor.split("function updateEditorAvailability()", 1)[1].split("\n}", 1)[0]
    assert "const busy = state.codeLoading || state.routeLoading" in controls
    for name in ("code-editor", "track", "switch-stage", "resume-work", "hint-button"):
        assert f'"{name}"' in controls
    assert "button.disabled = busy" in controls
    assert '$("units").setAttribute("aria-busy", String(loading))' in script
    assert "await loadRoute({ managedLoading: true" in script


def test_helper_can_only_be_ended_from_tray_and_stale_tabs_explain_shutdown():
    parser = Elements()
    parser.feed((UI / "index.html").read_text(encoding="utf-8"))
    ids = {attrs.get("id") for _, attrs in parser.items}
    assert "shutdown" not in ids
    offline = next(attrs for tag, attrs in parser.items
                   if tag == "section" and attrs.get("id") == "service-offline")
    assert "alertdialog" == offline.get("role")
    assert offline.get("aria-modal") == "true"
    source = (UI / "index.html").read_text(encoding="utf-8")
    assert "Учебный помощник остановлен" in source
    assert "Эту вкладку можно закрыть" in source
    script = _all_js()
    assert "function markServiceOffline(" in script
    assert "element.inert = true" in script
    assert "heading.focus()" in script
    assert '$("shutdown")' not in script


def test_first_tab_stop_skips_header_and_course_navigation():
    parser = Elements()
    parser.feed((UI / "index.html").read_text(encoding="utf-8"))
    skip = next(attrs for tag, attrs in parser.items
                if tag == "a" and "skip-link" in attrs.get("class", "").split())
    main = next(attrs for tag, attrs in parser.items
                if tag == "main" and attrs.get("id") == "main")
    assert skip.get("href") == "#main"
    assert main.get("tabindex") == "-1"
    css = (UI / "styles.css").read_text(encoding="utf-8")
    assert ".skip-link:focus-visible" in css


def test_lesson_text_and_hints_precede_the_editor_and_actions():
    parser = Elements()
    parser.feed((UI / "index.html").read_text(encoding="utf-8"))
    positions = {attrs.get("id"): index for index, (_, attrs) in enumerate(parser.items)
                 if attrs.get("id")}
    gutter = next(index for index, (_, attrs) in enumerate(parser.items)
                  if "line-numbers" in attrs.get("class", "").split())
    work = next(index for index, (_, attrs) in enumerate(parser.items)
                if "work-panel" in attrs.get("class", "").split())
    assert positions["content"] < positions["quiz-panel"] < positions["hint-panel"] < work
    assert gutter < positions["code-editor"]
    css = (UI / "styles.css").read_text(encoding="utf-8")
    assert re.search(r"\.line-numbers\s*\{[^}]*overflow:\s*hidden", css)


def test_skills_and_pilot_statistics_are_inside_a_secondary_sidebar_control():
    parser = Elements()
    parser.feed((UI / "index.html").read_text(encoding="utf-8"))
    tags = [(tag, attrs) for tag, attrs in parser.items]
    menu = next(index for index, (tag, attrs) in enumerate(tags)
                if tag == "details" and "sidebar-tools" in attrs.get("class", "").split())
    skills = next(index for index, (_, attrs) in enumerate(tags) if attrs.get("id") == "skills")
    activity = next(index for index, (tag, attrs) in enumerate(tags)
                    if tag == "details" and "activity-panel" in attrs.get("class", "").split())
    export = next(index for index, (_, attrs) in enumerate(tags)
                  if attrs.get("id") == "activity-export")
    assert menu < skills < activity < export
    assert any(attrs.get("id") == "open-workspace" for _, attrs in tags)
    assert any(attrs.get("id") == "workspace-path" for _, attrs in tags)


def _luminance(color):
    channels = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
              for value in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def test_muted_text_contrast_meets_wcag_aa_on_light_and_dark_surfaces():
    css = (UI / "styles.css").read_text(encoding="utf-8")
    light_block = re.search(r":root\s*\{([^}]+)\}", css).group(1)
    muted_light = re.search(r"--muted:\s*(#[0-9a-fA-F]{6})", light_block).group(1)
    for background in ("#ffffff", "#f3f6f8", "#eaf0f4", "#f1f3f4", "#e4eaee", "#f5f7f8"):
        fg = _luminance(muted_light)
        bg = _luminance(background)
        ratio = (max(fg, bg) + 0.05) / (min(fg, bg) + 0.05)
        assert ratio >= 4.5, f"{muted_light} on {background} has contrast {ratio:.2f}:1"

    dark_block = re.search(r':root\[data-theme="dark"\]\s*\{([^}]+)\}', css).group(1)
    muted_dark = re.search(r"--muted:\s*(#[0-9a-fA-F]{6})", dark_block).group(1)
    for background in ("#0f1720", "#16212c", "#131d27", "#1b2836"):
        fg = _luminance(muted_dark)
        bg = _luminance(background)
        ratio = (max(fg, bg) + 0.05) / (min(fg, bg) + 0.05)
        assert ratio >= 4.5, f"{muted_dark} on {background} has contrast {ratio:.2f}:1"


def test_inspector_canvas_supports_keyboard_selection_and_editor_escape_tab():
    parser = Elements()
    parser.feed((UI / "index.html").read_text(encoding="utf-8"))
    canvas = next(attrs for tag, attrs in parser.items
                  if tag == "canvas" and attrs.get("id") == "screen-canvas")
    assert canvas.get("tabindex") == "0"
    assert all(key in canvas.get("aria-keyshortcuts", "")
               for key in ("ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"))
    assert "клавиши со стрелками" in canvas.get("aria-label", "")
    described_by = canvas.get("aria-describedby", "").split()
    assert {"inspector-note", "pixel-info"}.issubset(described_by)
    pixel_info = next(attrs for tag, attrs in parser.items
                      if attrs.get("id") == "pixel-info")
    assert pixel_info.get("aria-live") == "polite"
    assert pixel_info.get("aria-atomic") == "true"
    script = _all_js()
    assert 'addEventListener("keydown"' in script
    assert "moveInspectorSelection(event.key)" in script
    assert "editorEscapeTab" in script
    assert len((UI / "app.js").read_text(encoding="utf-8").splitlines()) < 500
