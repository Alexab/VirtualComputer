"""Проверка текстов, которые получит ученик, после обработки разметки."""

import re
from collections import Counter
from html.parser import HTMLParser

from vcomputer.learning import LearningWorkspace
from vcomputer.lesson_markup import annotate_glossary


class Reading(HTMLParser):
    def __init__(self):
        super().__init__()
        self.terms = {}
        self.images = []
        self.text = []

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        if tag == "abbr" and data.get("class") == "glossary-term":
            assert data["title"] and "<abbr" not in data["title"]
            assert data["data-term"] not in self.terms
            self.terms[data["data-term"]] = data["title"]
        if tag == "img":
            assert data["alt"].strip() and data["src"].startswith("/course-assets/")
            self.images.append(data["src"])

    def handle_data(self, data):
        self.text.append(data)


def test_definitions_never_modify_other_definitions():
    terms = [{"term": "адрес", "definition": 'Где хранится байт "А"?'},
             {"term": "байт", "definition": "8 бит"}, {"term": "бит", "definition": "0 или 1"}]
    reader = Reading()
    reader.feed(annotate_glossary("<p>Адрес и байт. Ещё байт.</p>", terms))
    assert reader.terms == {"адрес": terms[0]["definition"], "байт": "8 бит"}
    assert "".join(reader.text) == "Адрес и байт. Ещё байт."


def test_readable_formulas_and_glossary_in_both_routes(tmp_path):
    ws = LearningWorkspace(tmp_path)
    for ident, unit in ws.units.items():
        for track in unit["tracks"]:
            reader = Reading()
            reader.feed(ws.unit_view(ident, track)["content_html"])
            assert reader.images, (ident, track)
            assert not re.search(r"\$[^$\n]+\$|\\(?:frac|pi|sin|approx|sqrt)\b", "".join(reader.text)), (ident, track)


def test_quiz_feedback_and_variety(tmp_path):
    quizzes = LearningWorkspace(tmp_path)._quizzes
    counts = Counter()
    for ident, questions in quizzes.items():
        assert len({q["id"] for q in questions}) == len(questions)
        assert len({q["correct"] for q in questions}) >= 2, ident
        for question in questions:
            assert question["version"] > 0
            counts[question["correct"]] += 1
            assert len(set(question["options"])) == len(set(question["explanations"])) == 4
            for i, why in enumerate(question["explanations"]):
                assert len(why.strip()) > 10
                if why.lower().startswith(("верно", "неверно")):
                    assert why.lower().startswith("верно") == (i == question["correct"]), (ident, question)
    assert len(counts) == 4 and max(counts.values()) - min(counts.values()) <= 3, counts
