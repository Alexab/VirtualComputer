"""Разметка учебных материалов: маршруты junior/adult, блоки «Глубже», выноски и глоссарий."""

from __future__ import annotations

import html
import re
from importlib import resources

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib

import markdown

_FENCE_START = re.compile(r"^:::(junior|adult|deep)(?:\s+(.*))?\s*$")
_FENCE_END = re.compile(r"^:::\s*$")
_CALLOUT_START = re.compile(r"^>\s*\[!(NOTE|TIP|WARNING|IMPORTANT)\]\s*(.*)$", re.IGNORECASE)
_CALLOUT_TITLES = {
    "NOTE": "Обратите внимание",
    "TIP": "Совет",
    "WARNING": "Осторожно",
    "IMPORTANT": "Важно",
}
_SKIP_GLOSSARY_TAGS = {"code", "pre", "a", "abbr", "h1", "h2", "h3", "h4", "h5", "h6", "summary"}


def load_glossary() -> list[dict]:
    """Загрузить глоссарий терминов из пакета courses/glossary.toml."""
    try:
        raw = resources.files("vcomputer").joinpath("courses", "glossary.toml").read_text(encoding="utf-8")
    except (FileNotFoundError, OSError):
        return []
    data = tomllib.loads(raw)
    terms = []
    for item in data.get("terms", []):
        if isinstance(item, dict) and item.get("term") and item.get("definition"):
            terms.append({
                "term": str(item["term"]).strip(),
                "aliases": [str(a).strip() for a in item.get("aliases", []) if str(a).strip()],
                "definition": str(item["definition"]).strip(),
            })
    return terms


def _convert_callouts(text: str) -> str:
    """Преобразовать выноски `> [!NOTE|TIP|WARNING|IMPORTANT]` в HTML-блоки."""
    lines = text.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        m = _CALLOUT_START.match(lines[i])
        if not m:
            out.append(lines[i])
            i += 1
            continue
        kind = m.group(1).upper()
        title = m.group(2).strip() or _CALLOUT_TITLES.get(kind, "Заметка")
        body_lines: list[str] = []
        i += 1
        while i < len(lines) and lines[i].startswith(">"):
            body_lines.append(re.sub(r"^>\s?", "", lines[i]))
            i += 1
        inner_html = markdown.markdown("\n".join(body_lines), extensions=["fenced_code", "tables", "sane_lists"])
        out.append(
            f'<div class="callout callout-{kind.lower()}" role="note">'
            f'<p class="callout-title">{html.escape(title)}</p>'
            f'{inner_html}</div>'
        )
    return "\n".join(out)


def preprocess_route_markdown(source: str, track: str = "adult", *, for_print: bool = False) -> str:
    """Отфильтровать блоки `:::junior` / `:::adult` и развернуть `:::deep` под выбранный маршрут.

    - В `junior`: показываются блоки `:::junior`, скрываются `:::adult`, блоки `:::deep` свёрнуты.
    - В `adult`: показываются блоки `:::adult`, скрываются `:::junior`, блоки `:::deep` раскрыты.
    - При `for_print=True` (PDF/офлайн-книга): включаются оба пояснения с явными подписями и раскрытые `:::deep`.
    """
    lines = source.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        m = _FENCE_START.match(lines[i])
        if not m:
            out.append(lines[i])
            i += 1
            continue
        kind = m.group(1)
        heading = (m.group(2) or "").strip()
        block: list[str] = []
        i += 1
        while i < len(lines) and not _FENCE_END.match(lines[i]):
            block.append(lines[i])
            i += 1
        if i < len(lines) and _FENCE_END.match(lines[i]):
            i += 1
        content = "\n".join(block).strip()
        if not content:
            continue
        if kind in ("junior", "adult"):
            if for_print:
                label = heading or ("Наглядная подсказка (детский маршрут)" if kind == "junior" else "Подробный разбор (взрослый маршрут)")
                inner_html = markdown.markdown(_convert_callouts(content), extensions=["fenced_code", "tables", "sane_lists"])
                out.append(
                    f'<div class="route-block route-{kind}">'
                    f'<p class="route-block-title">{html.escape(label)}</p>{inner_html}</div>'
                )
            elif kind == track:
                label = heading or ("Шаг за шагом" if kind == "junior" else "Подробный разбор")
                inner_html = markdown.markdown(_convert_callouts(content), extensions=["fenced_code", "tables", "sane_lists"])
                out.append(
                    f'<div class="route-block route-{kind}">'
                    f'<p class="route-block-title">{html.escape(label)}</p>{inner_html}</div>'
                )
        elif kind == "deep":
            summary = heading or "Как это устроено внутри"
            open_attr = " open" if (track == "adult" or for_print) else ""
            inner_html = markdown.markdown(_convert_callouts(content), extensions=["fenced_code", "tables", "sane_lists"])
            out.append(
                f'<details class="deep-block"{open_attr}>'
                f'<summary>{html.escape(summary)}</summary>'
                f'<div class="deep-block-body">{inner_html}</div></details>'
            )
    return "\n".join(out)


def annotate_glossary(rendered_html: str, glossary: list[dict] | None = None) -> str:
    """Подсветить первое вхождение терминов глоссария тегом `<abbr>` вне кода и заголовков."""
    terms = load_glossary() if glossary is None else glossary
    if not terms:
        return rendered_html
    aliases: dict[str, tuple[str, str]] = {}
    for entry in terms:
        for variant in [entry["term"], *entry.get("aliases", [])]:
            if variant:
                aliases.setdefault(variant.casefold(), (entry["term"], entry["definition"]))
    if not aliases:
        return rendered_html
    alternatives = "|".join(re.escape(v) for v in sorted(aliases, key=len, reverse=True))
    pattern = re.compile(rf"(?<!\w)(?:{alternatives})(?!\w)", re.IGNORECASE)

    seen: set[str] = set()

    def annotate(match):
        word = match.group()
        entry = aliases.get(word.casefold())
        if not entry or entry[0] in seen:
            return word
        term, definition = entry
        seen.add(term)
        title = html.escape(definition, quote=True)
        return f'<abbr class="glossary-term" title="{title}" data-term="{html.escape(term, quote=True)}">{word}</abbr>'

    tokens = re.split(r"(<[^>]+>)", rendered_html)
    stack: list[str] = []
    result: list[str] = []
    for token in tokens:
        if token.startswith("<"):
            tag_match = re.match(r"^<\s*(/?)\s*([a-zA-Z0-9]+)", token)
            if tag_match:
                closing, name = tag_match.group(1) == "/", tag_match.group(2).lower()
                if closing:
                    if name in stack:
                        for idx in range(len(stack) - 1, -1, -1):
                            if stack[idx] == name:
                                del stack[idx:]
                                break
                elif not token.endswith("/>") and name not in {"img", "br", "hr", "input", "meta", "link"}:
                    stack.append(name)
            result.append(token)
            continue
        if any(tag in _SKIP_GLOSSARY_TAGS for tag in stack) or not token.strip():
            result.append(token)
            continue
        # Один проход по исходному тексту. Вставлять новый термин внутрь
        # уже сгенерированного title нельзя, даже если он есть в определении.
        result.append(pattern.sub(annotate, token))
    return "".join(result)


def render_lesson_html(source: str, track: str = "adult", *, for_print: bool = False,
                       asset_prefix: str = "/course-assets/", glossary: bool = True) -> str:
    """Собрать HTML урока: фильтрация маршрута, выноски, Markdown, иллюстрации и глоссарий."""
    prepared = preprocess_route_markdown(source, track=track, for_print=for_print)
    prepared = _convert_callouts(prepared)
    if asset_prefix:
        prepared = re.sub(
            r"!\[([^\]]*)\]\(illustrations/([A-Za-z0-9_.-]+\.(?:svg|png))\)",
            rf"![\1]({asset_prefix}\2)",
            prepared,
        )
    rendered = markdown.markdown(prepared, extensions=["fenced_code", "tables", "sane_lists"])
    return annotate_glossary(rendered) if glossary else rendered
