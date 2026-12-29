"""Автономная русскоязычная документация и печатные PDF-книги по installer/docs.toml.

    python installer/build/make_docs.py OUT_DIR [--pdf | --no-pdf]

Собирает автономный HTML-сайт (с клиентским поиском, иллюстрациями SVG и заданиями
самопроверки без ключей ответов) и две печатные книги:
  - VirtualComputer-User-Guide-ru.pdf
  - VirtualComputer-Learn-ru.pdf
"""

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import markdown

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib

from common import INSTALLER, ROOT, fail, say

if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from vcomputer.lesson_markup import preprocess_route_markdown  # noqa: E402

DOCS_TOML = INSTALLER / "docs.toml"
COURSES = ROOT / "src" / "vcomputer" / "courses"
LESSONS = ROOT / "src" / "vcomputer" / "lessons"
ILLUSTRATIONS = COURSES / "illustrations"

CSS = r"""
:root { color-scheme: light; --ink:#1d2939; --muted:#5c6874; --line:#d8e0e8; --blue:#1768b2; --surface:#fff; --soft:#f4f7fa; }
* { box-sizing:border-box; }
body { font:16px/1.6 "Segoe UI", system-ui, Arial, sans-serif; max-width:960px; margin:0 auto; padding:24px 18px; color:var(--ink); background:var(--surface); }
nav { border-bottom:1px solid var(--line); padding-bottom:12px; margin-bottom:18px; display:flex; flex-wrap:wrap; gap:8px 14px; font-size:.9rem; }
nav a, a { color:var(--blue); }
h1, h2, h3 { line-height:1.25; }
h1 { border-bottom:2px solid #29adff; padding-bottom:.3em; }
img { max-width:100%; height:auto; display:block; margin:16px auto; border:1px solid var(--line); border-radius:8px; padding:6px; background:#fff; }
code, pre { font-family: Consolas, "Cascadia Mono", monospace; }
code { background:var(--soft); padding:.1em .3em; border-radius:3px; }
pre { background:#182530; color:#edf4fa; padding:14px 16px; overflow-x:auto; white-space:pre-wrap; overflow-wrap:anywhere; border-radius:8px; }
pre code { background:none; padding:0; color:inherit; }
table { border-collapse:collapse; margin:16px 0; width:100%; }
th, td { border:1px solid var(--line); padding:7px 10px; text-align:left; vertical-align:top; }
th { background:var(--soft); }
.route-block { margin:14px 0; padding:12px 14px; border-left:4px solid var(--blue); border-radius:0 8px 8px 0; background:#eef5fc; }
.route-block-title { margin:0 0 6px; font-size:.8rem; font-weight:700; text-transform:uppercase; }
.deep-block { margin:14px 0; padding:10px 14px; border:1px solid var(--line); border-radius:8px; }
.callout { margin:14px 0; padding:12px 14px; border-left:4px solid var(--blue); border-radius:0 8px 8px 0; background:var(--soft); }
.callout-warning { border-left-color:#c78d1b; background:#fff8df; }
.callout-tip { border-left-color:#18764b; background:#edf7ee; }
.callout-important { border-left-color:#a63c35; background:#fdeeee; }
.callout-title { margin:0 0 4px; font-size:.8rem; font-weight:700; text-transform:uppercase; }
.search-panel { margin:0 0 18px; }
#doc-search { width:min(420px, 100%); padding:8px 11px; border:1px solid var(--line); border-radius:8px; font:inherit; }
#doc-search-results { margin-top:6px; display:grid; gap:4px; }
#doc-search-results a { display:block; padding:4px 8px; border-radius:6px; background:var(--soft); text-decoration:none; }
.quiz-print { margin:18px 0; padding:12px 14px; border:1px solid var(--line); border-radius:8px; background:var(--soft); }
.book-cover { padding:64px 20px; min-height:70vh; display:flex; flex-direction:column; justify-content:center; }
@page { size:A4; margin:16mm 15mm 18mm; }
@media print {
  body { max-width:none; padding:0; font-size:10.5pt; }
  nav, .search-panel { display:none !important; }
  h1, h2, h3 { break-after:avoid; }
  pre, table, img, .callout, .route-block, .quiz-print { break-inside:avoid; }
  details:not([open]) > :not(summary) { display:block !important; }
  a { color:inherit; text-decoration:none; }
  .chapter { break-before:page; }
  .book-cover { break-after:page; min-height:245mm; }
}
@media (prefers-color-scheme: dark) {
  body { background:#141b23; color:#e6edf3; }
  code, th { background:#1f2a36; }
  th, td, .deep-block, .quiz-print { border-color:#2f3d4d; }
  .route-block, .callout { background:#1b2836; }
  a { color:#6cb6ff; }
}
"""

SEARCH_JS = r"""
(function(){
  var input = document.getElementById("doc-search");
  var out = document.getElementById("doc-search-results");
  if (!input || !out || !window.VC_SEARCH_INDEX) return;
  var up = input.getAttribute("data-up") || "";
  input.addEventListener("input", function(){
    var q = input.value.trim().toLowerCase();
    out.innerHTML = "";
    if (q.length < 2) return;
    var hits = window.VC_SEARCH_INDEX.filter(function(item){
      return item.title.toLowerCase().indexOf(q) >= 0 || item.text.toLowerCase().indexOf(q) >= 0;
    }).slice(0, 10);
    hits.forEach(function(item){
      var a = document.createElement("a");
      a.href = up + item.href;
      a.textContent = item.title;
      out.appendChild(a);
    });
  });
})();
"""

PAGE = """<!doctype html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title><style>{css}</style></head>
<body><nav>{nav}</nav>
<div class="search-panel"><input id="doc-search" type="search" data-up="{up}" placeholder="Поиск по документации и урокам…"><div id="doc-search-results"></div></div>
<main>{body}</main>
<script src="{up}search-index.js"></script><script>{search_js}</script>
</body></html>
"""


def load_docs_config() -> dict:
    return tomllib.loads(DOCS_TOML.read_text(encoding="utf-8"))


def lesson_pages() -> list[Path]:
    return sorted(p for p in LESSONS.iterdir() if (p / "lesson.md").is_file())


def load_quizzes_by_source() -> dict[str, list[dict]]:
    catalog = tomllib.loads((COURSES / "catalog.toml").read_text(encoding="utf-8"))
    labs = tomllib.loads((COURSES / "labs.toml").read_text(encoding="utf-8"))
    quizzes_raw = tomllib.loads((COURSES / "quizzes.toml").read_text(encoding="utf-8"))
    quizzes = {q["unit_id"]: q.get("questions", []) for q in quizzes_raw.get("quizzes", [])}
    by_src: dict[str, list[dict]] = {}
    for u in list(catalog.get("units", [])) + list(labs.get("units", [])):
        src = f"src/vcomputer/{u['source']}"
        if u["id"] in quizzes:
            by_src[src] = quizzes[u["id"]]
    return by_src


def build_map() -> dict[str, str]:
    """Путь исходного .md (относительно корня) -> путь HTML (относительно OUT_DIR)."""
    cfg = load_docs_config()
    m = {
        "README.md": "index.html",
        "docs/guide.md": "guide.html",
        "docs/plan.md": "plan.html",
        "docs/first-run.md": "first-run.html",
        "docs/project-exchange.md": "project-exchange.html",
        "docs/parents.md": "parents.html",
        "docs/teachers.md": "teachers.html",
        "docs/pilot-protocol.md": "pilot.html",
        "docs/experiments/two-letters.md": "two-letters.html",
        "docs/experiments/observation.md": "observation.html",
        "docs/roadmap.md": "roadmap.html",
        "examples/board/README.md": "board/index.html",
        "examples/board/button.py": "board/button.py",
        "examples/board/timer.py": "board/timer.py",
        "examples/board/test_logic.py": "board/test_logic.py",
    }
    for src in cfg.get("user_guide_pages", []):
        m.setdefault(src, f"{Path(src).stem}.html")
    for src in cfg.get("python_pages", []):
        m[src] = f"python/{Path(src).stem}.html"
    for p in lesson_pages():
        m[p.relative_to(ROOT).joinpath("lesson.md").as_posix()] = f"lessons/{p.name}.html"
    for src in cfg.get("lab_pages", []):
        m[src] = f"labs/{Path(src).stem}.html"
    return m


def slugify(value: str, separator: str = "-") -> str:
    """Как GitHub: строчные буквы, пробелы -> «-», убрать знаки."""
    value = value.strip().lower()
    value = re.sub(r"[^\w\- ]", "", value)
    return value.replace(" ", separator)


def rewrite_links(text: str, src_rel: str, out_rel: str, mapping: dict[str, str], for_pdf: bool = False) -> str:
    src_dir = Path(src_rel).parent
    depth = len(Path(out_rel).parent.parts)
    up = "" if for_pdf else "../" * depth

    def repl(match: re.Match[str]) -> str:
        bang, label, target = match.group(1), match.group(2), match.group(3)
        if bang == "!":
            # Иллюстрация: переписываем путь на локальную папку illustrations/
            if target.startswith("illustrations/"):
                return f"![{label}]({up}{target})"
            return match.group(0)
        if re.match(r"^[a-z]+:", target):
            return match.group(0)
        path, _, anchor = target.partition("#")
        if not path:
            return match.group(0)
        resolved = (src_dir / path).as_posix()
        parts = []
        for part in resolved.split("/"):
            if part == "..":
                if parts:
                    parts.pop()
            elif part not in ("", "."):
                parts.append(part)
        resolved = "/".join(parts)
        if resolved in mapping and not for_pdf:
            new = up + mapping[resolved] + (f"#{anchor}" if anchor else "")
            return f"[{label}]({new})"
        return label

    return re.sub(r"(!?)\[([^\]]*)\]\(([^)\s]+)\)", repl, text)


def _offline_quiz_html(questions: list[dict]) -> str:
    """Добавить вопросы самопроверки без ключей правильных ответов и пояснений."""
    if not questions:
        return ""
    blocks = ['<section class="quiz-print"><h2>Вопросы для самопроверки</h2>',
              "<p><em>В печатной и автономной справочной версии приведены только вопросы и варианты без ключей ответов.</em></p>"]
    for idx, q in enumerate(questions, 1):
        blocks.append(f"<p><strong>{idx}. {html.escape(str(q.get('prompt', '')))}</strong></p><ul>")
        for opt in q.get("options", []):
            blocks.append(f"<li>☐ {html.escape(str(opt))}</li>")
        blocks.append("</ul>")
    blocks.append("</section>")
    return "\n".join(blocks)


def _render_markdown_body(raw: str, src_rel: str, out_rel: str, mapping: dict[str, str],
                          quizzes_by_src: dict[str, list[dict]], for_pdf: bool = False) -> tuple[str, str]:
    # У автономной книги нет переключателя маршрута. Оба пояснения должны
    # остаться доступными, в том числе при печати.
    if src_rel == "README.md":
        raw = re.sub(r"(?m)^\[!\[[^]]*\]\(https?://[^)]+\)\]\([^)]+\)[ \t]*$", "", raw)
    text = preprocess_route_markdown(raw, for_print=True)
    text = rewrite_links(text, src_rel, out_rel, mapping, for_pdf=for_pdf)
    body = markdown.markdown(
        text,
        extensions=["tables", "fenced_code", "toc", "sane_lists"],
        extension_configs={"toc": {"slugify": slugify}},
    )
    if src_rel in quizzes_by_src:
        body += "\n" + _offline_quiz_html(quizzes_by_src[src_rel])
    m = re.search(r"^#\s+(.+)$", raw, re.M)
    title = m.group(1).strip() if m else "Virtual Computer"
    return title, body


def _find_browser_for_pdf() -> str | None:
    for candidate in (
        shutil.which("msedge"),
        shutil.which("chrome"),
        shutil.which("chromium"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    ):
        if candidate and Path(candidate).is_file():
            return str(candidate)
    return None


def _render_pdf(html_path: Path, pdf_path: Path) -> bool:
    browser = _find_browser_for_pdf()
    pdf_path.unlink(missing_ok=True)
    if browser:
        # Отдельный профиль не передаёт задание печати открытому браузеру ученика.
        with tempfile.TemporaryDirectory(prefix="vc-pdf-", ignore_cleanup_errors=True) as profile:
            try:
                res = subprocess.run(
                    [
                        browser,
                        "--headless=new",
                        "--disable-gpu",
                        "--disable-background-networking",
                        "--no-first-run",
                        f"--user-data-dir={profile}",
                        f"--print-to-pdf={pdf_path.resolve()}",
                        "--no-pdf-header-footer",
                        html_path.resolve().as_uri(),
                    ],
                    capture_output=True,
                    timeout=120,
                    check=False,
                )
                if res.returncode == 0 and pdf_path.is_file() and pdf_path.stat().st_size > 1024:
                    return True
            except (OSError, subprocess.TimeoutExpired):
                pass  # Попробовать Chromium из Playwright ниже.
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True)
            try:
                page = b.new_page()
                page.goto(html_path.resolve().as_uri(), wait_until="load", timeout=60000)
                page.pdf(path=str(pdf_path), format="A4", print_background=True)
            finally:
                b.close()
        return pdf_path.is_file() and pdf_path.stat().st_size > 1024
    except Exception:  # noqa: BLE001
        return False


def build_books(out_dir: Path, mapping: dict[str, str], quizzes_by_src: dict[str, list[dict]], render_pdfs: bool) -> list[Path]:
    cfg = load_docs_config()
    books_cfg = cfg["books"]
    lesson_sources = [p.relative_to(ROOT).joinpath("lesson.md").as_posix() for p in lesson_pages()]
    specs = [
        (
            books_cfg["user_guide_title"],
            books_cfg["user_guide_pdf"],
            cfg["user_guide_pages"],
        ),
        (
            books_cfg["learn_title"],
            books_cfg["learn_pdf"],
            list(cfg.get("python_pages", [])) + lesson_sources + list(cfg.get("lab_pages", [])),
        ),
    ]
    created: list[Path] = []
    for title, pdf_name, sources in specs:
        chapters = [
            f'<section class="book-cover"><h1>{html.escape(title)}</h1>'
            f"<p>Автономное издание · Virtual Computer</p></section>"
        ]
        for src_rel in sources:
            raw = (ROOT / src_rel).read_text(encoding="utf-8")
            _, body = _render_markdown_body(raw, src_rel, "book.html", mapping, quizzes_by_src, for_pdf=True)
            chapters.append(f'<article class="chapter">{body}</article>')
        book_html = (
            f'<!doctype html><html lang="ru"><head><meta charset="utf-8">'
            f"<title>{html.escape(title)}</title><style>{CSS}</style></head>"
            f"<body>{''.join(chapters)}</body></html>"
        )
        # Проверка качества печатной книги: нет file:// и нет нераскрытых директив :::
        assert "file://" not in book_html
        assert ":::junior" not in book_html and ":::adult" not in book_html and ":::deep" not in book_html
        html_path = out_dir / (Path(pdf_name).stem + ".print.html")
        html_path.write_text(book_html, encoding="utf-8")
        if render_pdfs:
            pdf_path = out_dir / pdf_name
            if _render_pdf(html_path, pdf_path):
                created.append(pdf_path)
                html_path.unlink(missing_ok=True)
                say(f"  PDF: {pdf_path.name} ({pdf_path.stat().st_size / 1024:.0f} КиБ)")
            else:
                fail(f"не удалось напечатать {pdf_name}. Проверьте Chromium, Edge или Playwright.")
    return created


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Сборка автономной документации и PDF-книг")
    parser.add_argument("out_dir", type=Path)
    parser.add_argument("--pdf", action="store_true", help="собрать печатные PDF-книги через Chromium/Edge")
    parser.add_argument("--no-pdf", action="store_true", help="не собирать PDF-книги")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)

    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    if ILLUSTRATIONS.is_dir():
        dest_illust = out_dir / "illustrations"
        dest_illust.mkdir(parents=True, exist_ok=True)
        for svg in ILLUSTRATIONS.glob("*.svg"):
            shutil.copy2(svg, dest_illust / svg.name)

    mapping = build_map()
    quizzes_by_src = load_quizzes_by_source()

    def nav(out_rel: str) -> str:
        up = "../" * len(Path(out_rel).parent.parts)
        return (
            f'<a href="{up}index.html">Virtual Computer</a> · '
            f'<a href="{up}guide.html">Руководство программиста</a> · '
            f'<a href="{up}processor.html">Процессор</a> · '
            f'<a href="{up}lab.html">Лаборатория</a> · '
            f'<a href="{up}plan.html#6-учебный-трек">Уроки</a> · '
            f'<a href="{up}first-run.html">Первый запуск</a> · '
            f'<a href="{up}parents.html">Родителям</a> · '
            f'<a href="{up}teachers.html">Преподавателям</a> · '
            f'<a href="{up}pilot.html">Пилот</a> · '
            f'<a href="{up}two-letters.html">Опыт с буквами</a> · '
            f'<a href="{up}roadmap.html">Дорожная карта</a>'
        )

    search_index = []
    for src_rel, out_rel in mapping.items():
        if src_rel.endswith(".py"):
            target = out_dir / out_rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / src_rel, target)
            continue
        raw = (ROOT / src_rel).read_text(encoding="utf-8")
        title, body = _render_markdown_body(raw, src_rel, out_rel, mapping, quizzes_by_src, for_pdf=False)
        up = "../" * len(Path(out_rel).parent.parts)
        dest = out_dir / out_rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(
            PAGE.format(title=html.escape(title), css=CSS, nav=nav(out_rel), up=up, body=body, search_js=SEARCH_JS),
            encoding="utf-8",
        )
        plain = re.sub(r"<[^>]+>", " ", body)
        plain = re.sub(r"\s+", " ", plain).strip()[:600]
        search_index.append({"title": title, "href": out_rel, "text": plain})

    (out_dir / "search-index.js").write_text(
        "window.VC_SEARCH_INDEX = " + json.dumps(search_index, ensure_ascii=False) + ";\n",
        encoding="utf-8",
    )

    render_pdfs = bool(args.pdf) and not bool(args.no_pdf)
    books = build_books(out_dir, mapping, quizzes_by_src, render_pdfs=render_pdfs)
    if books:
        index = out_dir / "index.html"
        links = " · ".join(f'<a href="{book.name}">{title} (PDF)</a>'
                           for book, title in zip(books, ("Руководство", "Курс и лабораторные работы")))
        index.write_text(index.read_text(encoding="utf-8").replace("</nav>", f" · {links}</nav>", 1), encoding="utf-8")
    say(f"Документация: {len(mapping)} страниц -> {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
