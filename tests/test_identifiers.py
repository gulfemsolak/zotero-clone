"""Tests for app/services/identifiers.py."""

import pytest

from app.services.identifiers import (
    detect_identifier,
    find_doi_in_text,
    is_valid_isbn10,
    is_valid_isbn13,
    isbn10_to_isbn13,
)


@pytest.mark.parametrize(
    "text",
    [
        "10.1038/nature14539",
        "  10.1038/NATURE14539  ",
        "doi:10.1038/nature14539",
        "DOI: 10.1038/nature14539",
        "https://doi.org/10.1038/nature14539",
        "http://dx.doi.org/10.1038/nature14539",
    ],
)
def test_detects_doi_in_common_forms(text):
    assert detect_identifier(text) == ("doi", "10.1038/nature14539")


def test_doi_with_brackets_is_kept_whole():
    assert detect_identifier("10.1016/S0140-6736(20)30183-5") == (
        "doi",
        "10.1016/s0140-6736(20)30183-5",
    )


@pytest.mark.parametrize(
    "text",
    ["9780262035613", "978-0-262-03561-3", "978 0 262 03561 3", "ISBN: 978-0-262-03561-3"],
)
def test_detects_isbn13_with_hyphens_and_spaces(text):
    assert detect_identifier(text) == ("isbn", "9780262035613")


def test_isbn10_is_converted_to_isbn13():
    # "The C Programming Language", 2nd ed.
    assert detect_identifier("0-13-110362-8") == ("isbn", "9780131103627")


def test_isbn10_with_x_check_digit():
    assert is_valid_isbn10("080442957X")
    assert isbn10_to_isbn13("080442957X") == "9780804429573"


@pytest.mark.parametrize(
    "text",
    ["", "hello", "10.1038", "10.12/abc", "9780262035614", "0-13-110362-9", "1234567890123"],
)
def test_rejects_invalid_text(text):
    assert detect_identifier(text) == (None, "")


def test_isbn13_needs_978_or_979_prefix():
    assert is_valid_isbn13("9790000000001") is True
    assert is_valid_isbn13("1230000000001") is False


def test_finds_doi_in_running_text_and_strips_punctuation():
    text = "Published in Nature (doi:10.1038/nature14539). All rights reserved."
    assert find_doi_in_text(text) == "10.1038/nature14539"


def test_finds_doi_with_internal_brackets_in_text():
    text = "Lancet 2020; https://doi.org/10.1016/S0140-6736(20)30183-5, accessed"
    assert find_doi_in_text(text) == "10.1016/s0140-6736(20)30183-5"


def test_no_doi_in_text_returns_none():
    assert find_doi_in_text("No identifier here, only 10.5 percent.") is None


@pytest.mark.parametrize("text, expected", [
    ("1706.03762", ("arxiv", "1706.03762")),
    ("arXiv: 1706.03762v7", ("arxiv", "1706.03762")),
    ("https://arxiv.org/pdf/1706.03762v7.pdf", ("arxiv", "1706.03762")),
    ("hep-th/9901001", ("arxiv", "hep-th/9901001")),
    ("arxiv.org/abs/math.GT/0309136", ("arxiv", "math.GT/0309136")),
    ("PMID: 26017442", ("pmid", "26017442")),
    ("https://pubmed.ncbi.nlm.nih.gov/26017442/", ("pmid", "26017442")),
    ("26017442", (None, "")),  # could be anything
    ("1713.03762", (None, "")),  # there is no month 13
    ("10.48550/arXiv.1706.03762", ("doi", "10.48550/arxiv.1706.03762")),
])
def test_arxiv_ids_and_pmids(text, expected):
    assert detect_identifier(text) == expected
