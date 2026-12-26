"""Tests for app/services/metadata.py. No real network: requests.get is replaced.

The JSON fixtures are real Crossref / Open Library answers (December 2026),
trimmed to the fields we use.
"""

import json
from pathlib import Path

import pytest
import requests

from app.models import Item
from app.services import metadata
from app.services.metadata import IdentifierNotFound, InvalidIdentifier, NetworkError

FIXTURES = Path(__file__).parent / "fixtures"


class FakeResponse:
    """The few parts of requests.Response that metadata.py uses."""

    def __init__(self, status_code=200, data=None, content=b""):
        self.status_code = status_code
        self._data = data
        self.content = content

    def json(self):
        if self._data is None:
            raise ValueError("not JSON")
        return self._data


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture
def fake_get(monkeypatch):
    """Make requests.get return a prepared answer and remember the call."""
    calls = []

    def install(response=None, error=None):
        def fake(url, headers=None, timeout=None):
            calls.append({"url": url, "headers": headers, "timeout": timeout})
            if error:
                raise error
            return response

        monkeypatch.setattr(metadata.requests, "get", fake)
        return calls

    return install


def test_crossref_journal_article_mapping(fake_get):
    calls = fake_get(FakeResponse(data=load("crossref_deep_learning.json")))
    item = metadata.fetch("https://doi.org/10.1038/NATURE14539")

    assert calls[0]["url"] == "https://api.crossref.org/works/10.1038/nature14539"
    assert calls[0]["timeout"] == 10
    assert "zotero-clone" in calls[0]["headers"]["User-Agent"]
    assert item.item_type == "journalArticle"
    assert item.title == "Deep learning"
    assert [(c.last_name, c.first_name) for c in item.creators] == [
        ("LeCun", "Yann"), ("Bengio", "Yoshua"), ("Hinton", "Geoffrey")]
    assert item.date == "2015-05-27"
    assert item.publication == "Nature"
    assert (item.volume, item.issue, item.pages) == ("521", "7553", "436-444")
    assert item.doi == "10.1038/nature14539"
    assert item.url == "https://doi.org/10.1038/nature14539"
    assert item.extra == ""
    assert item.id is None  # fetched items are not saved yet


def test_crossref_abstract_tags_are_stripped(fake_get):
    fake_get(FakeResponse(data=load("crossref_numpy.json")))
    item = metadata.fetch_by_doi("10.1038/s41586-020-2649-2")

    assert item.abstract.startswith("Array programming provides a powerful")
    assert "<" not in item.abstract and "Abstract" not in item.abstract[:10]
    assert item.creators[0].last_name == "Harris"
    assert len(item.creators) == 26


def test_proceedings_article_maps_to_conference_paper(fake_get):
    fake_get(FakeResponse(data=load("crossref_resnet_proceedings.json")))
    item = metadata.fetch_by_doi("10.1109/cvpr.2016.90")

    assert item.item_type == "conferencePaper"
    assert item.extra == ""
    assert item.date == "2016-06"
    assert item.publication.startswith("2016 IEEE Conference on Computer Vision")


@pytest.mark.parametrize(
    "crossref_type, expected",
    [("book-chapter", "bookSection"), ("monograph", "book"), ("dissertation", "thesis"),
     ("dataset", "journalArticle"), ("book", "book")],
)
def test_every_crossref_type_maps_to_a_known_item_type(crossref_type, expected):
    item = metadata.item_from_crossref({"type": crossref_type, "title": ["T"]})
    assert item.item_type == expected


def test_openlibrary_book_mapping(fake_get):
    calls = fake_get(FakeResponse(data=load("openlibrary_deep_learning_book.json")))
    item = metadata.fetch("978-0-262-03561-3")

    assert "bibkeys=ISBN:9780262035613" in calls[0]["url"]
    assert item.item_type == "book"
    assert item.title == "Deep Learning"
    assert [(c.last_name, c.first_name) for c in item.creators][:2] == [
        ("Goodfellow", "Ian"), ("Bengio", "Yoshua")]
    assert item.publisher == "MIT Press"
    assert item.date == "3 January 2017"
    assert item.isbn == "9780262035613"


def test_unknown_isbn_raises_not_found(fake_get):
    fake_get(FakeResponse(data=load("openlibrary_not_found.json")))
    with pytest.raises(IdentifierNotFound):
        metadata.fetch_by_isbn("9790000000001")


def test_unknown_doi_raises_not_found(fake_get):
    fake_get(FakeResponse(status_code=404))
    with pytest.raises(IdentifierNotFound):
        metadata.fetch_by_doi("10.1038/does-not-exist")


@pytest.mark.parametrize("error", [requests.Timeout(), requests.ConnectionError()])
def test_no_internet_or_timeout_raises_network_error(fake_get, error):
    fake_get(error=error)
    with pytest.raises(NetworkError):
        metadata.fetch("10.1038/nature14539")


def test_server_error_and_bad_json_raise_network_error(fake_get):
    fake_get(FakeResponse(status_code=500))
    with pytest.raises(NetworkError):
        metadata.fetch_by_doi("10.1038/nature14539")
    fake_get(FakeResponse(status_code=200, data=None))
    with pytest.raises(NetworkError):
        metadata.fetch_by_doi("10.1038/nature14539")


def test_invalid_text_raises_before_any_request(fake_get):
    calls = fake_get(FakeResponse(data={}))
    with pytest.raises(InvalidIdentifier):
        metadata.fetch("not an identifier")
    assert calls == []


def test_cover_url_and_download(fake_get):
    assert metadata.get_cover_url("0-262-03561-8") == (
        "https://covers.openlibrary.org/b/isbn/9780262035613-M.jpg?default=false")
    assert metadata.get_cover_url("nonsense") is None

    fake_get(FakeResponse(content=b"JPEGDATA"))
    assert metadata.fetch_cover_image("9780262035613") == b"JPEGDATA"
    fake_get(FakeResponse(status_code=404))
    assert metadata.fetch_cover_image("9780262035613") is None
    fake_get(error=requests.ConnectionError())
    assert metadata.fetch_cover_image("9780262035613") is None


def test_approximate_type_name_for_mapped_crossref_types():
    assert metadata.approximate_type_name(
        Item("journalArticle", "T", extra="Crossref type: proceedings-article")) == "Conference paper"
    assert metadata.approximate_type_name(
        Item("book", "T", extra="Crossref type: book-chapter")) == "Book chapter"


def test_approximate_type_name_is_empty_for_exact_or_other_items():
    assert metadata.approximate_type_name(Item("journalArticle", "T")) == ""
    assert metadata.approximate_type_name(Item("book", "T", extra="Signed copy")) == ""


# --- arXiv and PubMed ------------------------------------------------------------


def test_arxiv_mapping(fake_get):
    calls = fake_get(FakeResponse(content=(FIXTURES / "arxiv_attention.xml").read_bytes()))
    for text in ("arXiv:1706.03762v5", "10.48550/arXiv.1706.03762"):
        item = metadata.fetch(text)
        assert calls[-1]["url"].endswith("id_list=1706.03762")
    assert item.item_type == "journalArticle" and item.title == "Attention Is All You Need"
    assert [c.last_name for c in item.creators][:2] == ["Vaswani", "Shazeer"]
    assert item.creators[5].first_name == "Aidan N."
    assert (item.date, item.publication) == ("2017-06-12", "arXiv")
    assert item.doi == "10.48550/arxiv.1706.03762"
    assert item.extra == "arXiv: 1706.03762" and item.abstract.startswith("The dominant")


def test_pubmed_mapping(fake_get):
    calls = fake_get(FakeResponse(content=(FIXTURES / "pubmed_deep_learning.xml").read_bytes()))
    item = metadata.fetch("PMID: 26017442")
    assert "id=26017442&" in calls[0]["url"]
    assert (item.title, item.publication) == ("Deep learning", "Nature")
    assert [(c.last_name, c.first_name) for c in item.creators] == [
        ("LeCun", "Yann"), ("Bengio", "Yoshua"), ("Hinton", "Geoffrey")]
    assert (item.date, item.volume, item.issue, item.pages) == ("2015-05-28", "521", "7553", "436-444")
    assert item.doi == "10.1038/nature14539" and item.extra == "PMID: 26017442"


@pytest.mark.parametrize("text, answer", [
    ("arXiv:2401.99999", b"<feed xmlns='http://www.w3.org/2005/Atom'/>"),
    ("PMID 99999999", b"<PubmedArticleSet></PubmedArticleSet>"),
])
def test_unknown_arxiv_id_or_pmid(fake_get, text, answer):
    fake_get(FakeResponse(content=answer))
    with pytest.raises(IdentifierNotFound):
        metadata.fetch(text)
    fake_get(FakeResponse(content=b"<html><p>busy"))
    with pytest.raises(NetworkError):
        metadata.fetch(text)
