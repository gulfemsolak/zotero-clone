"""Tests for the shared search rule in app/db/text_search.py."""

from __future__ import annotations

import pytest

from app.db.text_search import fold_for_search, text_matches


@pytest.mark.parametrize(
    "text, folded",
    [
        ("İstanbul", "istanbul"),
        ("ISTANBUL", "istanbul"),
        ("ıstanbul", "istanbul"),
        ("Yılmaz", "yilmaz"),
        ("ŞAHİN", "sahin"),
        ("Gödel, Çağlar, Güneş", "godel, caglar, gunes"),
        ("Stéfan", "stefan"),
        ("100% a_b", "100% a_b"),
        ("", ""),
    ],
)
def test_fold_for_search(text, folded):
    assert fold_for_search(text) == folded


def test_text_matches_is_a_substring_match():
    assert text_matches("istanbul", "Notlar: İstanbul'da kütüphaneler")
    assert text_matches("", "anything")
    assert not text_matches("ankara", "İstanbul")
