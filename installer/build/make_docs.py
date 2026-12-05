"""Документация для ярлыков установщика: Markdown -> HTML.

    python installer/build/make_docs.py OUT_DIR

Собирает index.html (README), guide.html (руководство программиста), plan.html
(концепция курса), first-run.html, parents.html, teachers.html, pilot.html, roadmap.html и lessons/NN_тема.html.
Ссылки между документами переписываются на
HTML-файлы, ссылки на то, чего в комплекте нет (документы для разработчика, исходники),
превращаются в обычный текст. Нужен пакет markdown (installer/build/requirements.txt).
"""

import html
import re
import sys
from pathlib import Path

import markdown

from common import ROOT, say

LESSONS = ROOT / "src" / "vcomputer" / "lessons"

CSS = """
body { font-family: "Segoe UI", system-ui, sans-serif; max-width: 920px; margin: 2em auto;
       padding: 0 1em; line-height: 1.55; color: #1d1d1f; background: #fff; }
h1, h2, h3 { line-height: 1.25; }
h1 { border-bottom: 2px solid #29adff; padding-bottom: .3em; }
code, pre { font-family: Consolas, "Cascadia Mono", monospace; }
code { background: #f2f4f7; padding: .1em .3em; border-radius: 3px; }
pre { background: #1d2b53; color: #fff1e8; padding: .8em 1em; overflow-x: auto; border-radius: 6px; }
pre code { background: none; padding: 0; color: inherit; }
table { border-collapse: collapse; margin: 1em 0; }
th, td { border: 1px solid #d0d4da; padding: .35em .6em; text-align: left; vertical-align: top; }
th { background: #f2f4f7; }
a { color: #0a64c8; }
nav { font-size: .9em; margin-bottom: 1em; }
@media (prefers-color-scheme: dark) {
  body { background: #16181d; color: #e6e6e6; }
  code, th { background: #252830; }
  th, td { border-color: #3a3e48; }
  a { color: #6cb6ff; }
}
"""

PAGE = """<!doctype html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title><style>{css}</style></head>
<body><nav>{nav}</nav>
{body}
</body></html>
"""


def lesson_pages():
    return sorted(p for p in LESSONS.iterdir() if (p / "lesson.md").is_file())


def build_map():
    """Путь исходного .md (относительно корня) -> путь HTML (относительно OUT_DIR)."""
    m = {
        "README.md": "index.html",
        "docs/guide.md": "guide.html",
        "docs/plan.md": "plan.html",
        "docs/first-run.md": "first-run.html",
        "docs/parents.md": "parents.html",
        "docs/teachers.md": "teachers.html",
        "docs/pilot-protocol.md": "pilot.html",
        "docs/roadmap.md": "roadmap.html",
    }
    for p in lesson_pages():
        m[p.relative_to(ROOT).joinpath("lesson.md").as_posix()] = f"lessons/{p.name}.html"
    return m


def rewrite_links(text, src_rel, out_rel, mapping):
    src_dir = Path(src_rel).parent
    depth = len(Path(out_rel).parent.parts)
    up = "../" * depth

    def repl(match):
        label, target = match.group(1), match.group(2)
        if re.match(r"^[a-z]+:", target):
            return match.group(0)                      # внешняя ссылка
        path, _, anchor = target.partition("#")
        if not path:
            return match.group(0)                      # якорь на этой странице
        resolved = (src_dir / path).as_posix()
        parts = []
        for part in resolved.split("/"):
            if part == "..":
                if parts:
                    parts.pop()
            elif part not in ("", "."):
                parts.append(part)
        resolved = "/".join(parts)
        if resolved in mapping:
            new = up + mapping[resolved] + (f"#{anchor}" if anchor else "")
            return f"[{label}]({new})"
        return label                                   # в комплекте нет — просто текст

    return re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", repl, text)


def convert(src, out_dir, out_rel, mapping, nav):
    text = src.read_text(encoding="utf-8")
    text = rewrite_links(text, src.relative_to(ROOT).as_posix(), out_rel, mapping)
    body = markdown.markdown(text, extensions=["tables", "fenced_code", "toc", "sane_lists"],
                             extension_configs={"toc": {"slugify": slugify}})
    m = re.search(r"^#\s+(.+)$", text, re.M)
    title = html.escape(m.group(1).strip()) if m else "Virtual Computer"
    dest = out_dir / out_rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(PAGE.format(title=title, css=CSS, nav=nav(out_rel), body=body), encoding="utf-8")
    return dest


def slugify(value, separator="-"):
    """Как GitHub: строчные буквы, пробелы -> «-», убрать знаки (якоря совпадают с README)."""
    value = value.strip().lower()
    value = re.sub(r"[^\w\- ]", "", value)
    return value.replace(" ", separator)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print(__doc__)
        return 2
    out_dir = Path(argv[0])
    mapping = build_map()

    def nav(out_rel):
        up = "../" * len(Path(out_rel).parent.parts)
        return (f'<a href="{up}index.html">Virtual Computer</a> · '
                f'<a href="{up}guide.html">Руководство программиста</a> · '
                f'<a href="{up}plan.html#6-учебный-трек">Уроки</a> · '
                f'<a href="{up}first-run.html">Первый запуск</a> · '
                f'<a href="{up}parents.html">Родителям</a> · '
                f'<a href="{up}teachers.html">Преподавателям</a> · '
                f'<a href="{up}pilot.html">Пилот</a> · '
                f'<a href="{up}roadmap.html">Дорожная карта</a>')

    for src_rel, out_rel in mapping.items():
        convert(ROOT / src_rel, out_dir, out_rel, mapping, nav)
    say(f"Документация: {len(mapping)} страниц -> {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
