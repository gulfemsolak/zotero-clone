"""Tests for the checklist shown by the PDF import dialog."""

import pytest

pytest.importorskip("wx")

from app.models import Item  # noqa: E402
from app.services.pdf import PdfImportResult  # noqa: E402
from app.ui.task5.pdf_drop import finished_checklist  # noqa: E402


def result(found_doi="", used_crossref=False):
    return PdfImportResult(Item("journalArticle", "x"), "x.pdf", found_doi, used_crossref)


def test_doi_and_crossref_tick_every_step():
    assert finished_checklist(result("10.1/x", used_crossref=True)) == [
        ("Reading PDF", "done"), ("Searching DOI", "done"),
        ("Fetching metadata", "done"), ("Saving", "done")]


def test_no_doi_says_so_instead_of_ticking():
    assert finished_checklist(result()) == [
        ("Reading PDF", "done"), ("No DOI found", "skipped"),
        ("Used PDF's own info", "skipped"), ("Saving", "done")]


def test_doi_found_but_crossref_offline_says_own_info_was_used():
    checklist = finished_checklist(result("10.1/x", used_crossref=False))
    assert checklist[1] == ("Searching DOI", "done")
    assert checklist[2] == ("Used PDF's own info", "skipped")
