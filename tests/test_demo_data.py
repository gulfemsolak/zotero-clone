"""Checks that scripts/demo_data.bib stays a good demo library (Task 4)."""
from __future__ import annotations

from pathlib import Path

from app.services.bibliography import format_apa, format_ieee
from app.services.bibtex import export_bibtex, import_bibtex

DEMO_FILE = Path(__file__).resolve().parents[1] / "scripts" / "demo_data.bib"


def load_demo():
    return import_bibtex(DEMO_FILE.read_text(encoding="utf-8"))


def test_demo_file_has_all_four_types():
    items = load_demo()
    assert len(items) >= 12
    assert {i.item_type for i in items} >= {"journalArticle", "book", "webpage", "thesis"}


def test_demo_file_has_turkish_text_and_no_latex_left():
    items = load_demo()
    titles = " ".join(i.title for i in items)
    names = " ".join(c.last_name for i in items for c in i.creators)
    assert "kaynakça" in titles and "Şahin" in names
    assert "\\" not in titles + names and "{" not in titles + names


def test_every_demo_item_formats_in_both_styles():
    for item in load_demo():
        assert format_apa(item) and format_ieee(item)


def test_demo_round_trip():
    items = load_demo()
    restored = import_bibtex(export_bibtex(items))
    assert [(i.title, i.creators) for i in restored] == [(i.title, i.creators) for i in items]
