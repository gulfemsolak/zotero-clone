"""Tests for the type note shown next to the badge in the preview card."""

import pytest

pytest.importorskip("wx")

from app.models import Item  # noqa: E402
from app.ui.task5.formatting import format_source, format_type_note  # noqa: E402


def test_conference_paper_note_says_how_it_is_saved():
    item = Item("journalArticle", "Deep Residual Learning",
                extra="Crossref type: proceedings-article")
    assert format_type_note(item) == "Conference paper · saved as Journal Article"


def test_no_note_when_the_type_fits_exactly():
    assert format_type_note(Item("journalArticle", "Deep learning")) == ""


@pytest.mark.parametrize("date", ["2015", "2015-05-27", "27.05.2015", "27/05/2015"])
def test_source_shows_year_for_all_date_formats(date):
    item = Item("journalArticle", "Deep learning", publication="Nature", date=date)
    assert format_source(item) == "Nature · 2015"


def test_source_keeps_date_as_typed_when_it_has_no_year():
    assert format_source(Item("journalArticle", "X", publication="Nature", date="n.d.")) == "Nature · n.d."
