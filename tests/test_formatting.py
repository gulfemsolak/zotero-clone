"""Tests for the type note shown next to the badge in the preview card."""

import pytest

pytest.importorskip("wx")

from app.models import Item  # noqa: E402
from app.ui.task5.formatting import format_type_note  # noqa: E402


def test_conference_paper_note_says_how_it_is_saved():
    item = Item("journalArticle", "Deep Residual Learning",
                extra="Crossref type: proceedings-article")
    assert format_type_note(item) == "Conference paper · saved as Journal Article"


def test_no_note_when_the_type_fits_exactly():
    assert format_type_note(Item("journalArticle", "Deep learning")) == ""
