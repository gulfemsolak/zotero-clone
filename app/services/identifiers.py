"""Recognise DOIs, ISBNs, arXiv ids and PubMed ids in text typed by the user or found in a PDF.

No network and no wx here: these are pure string functions, so they are easy
to test and the dialog can call them on every keystroke.
"""

from __future__ import annotations

import re

# A DOI always starts with "10.", a 4-9 digit registrant code and a slash.
# The part after the slash may contain almost anything, so we only stop at
# whitespace and at characters that never appear in a DOI inside text.
DOI_PATTERN = re.compile(r"10\.\d{4,9}/[^\s\"<>]+", re.IGNORECASE)

# Ways people paste a DOI; we remove these before checking the DOI itself.
DOI_PREFIXES = ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/",
                "http://dx.doi.org/", "doi.org/", "doi:")

# Text often has a DOI at the end of a sentence or inside brackets, e.g.
# "(doi:10.1000/xyz)." The final ".", ")" etc. belong to the sentence.
TRAILING_PUNCTUATION = ".,;:'\""


# New arXiv ids look like 1706.03762 (year, month, number), those from before
# April 2007 like hep-th/9901001. "v2" at the end is the version.
ARXIV_ID_PATTERN = re.compile(
    r"(\d{2}(?:0[1-9]|1[0-2])\.\d{4,5}|[a-z][a-z-]*(?:\.[a-z]{2})?/\d{7})(?:v\d+)?", re.IGNORECASE)
ARXIV_PREFIX = re.compile(
    r"(?:arxiv:\s*|(?:https?://)?(?:www\.)?arxiv\.org/(?:abs|pdf)/)", re.IGNORECASE)
# A bare number is not enough for a PubMed id: it could be anything, for
# example an ISBN that is still being typed.
PMID_PATTERN = re.compile(
    r"(?:pmid:?\s*|(?:https?://)?pubmed\.ncbi\.nlm\.nih\.gov/)(\d{1,8})/?", re.IGNORECASE)


def detect_identifier(text: str) -> tuple[str | None, str]:
    """Return ("doi", doi), ("isbn", isbn13), ("arxiv", id), ("pmid", id) or (None, "").

    DOIs are returned in lowercase (DOIs are case-insensitive), ISBN-10s are
    converted to ISBN-13 so that the same book always has the same value.
    """
    doi = normalize_doi(text)
    if doi:
        return "doi", doi
    isbn = normalize_isbn(text)
    if isbn:
        return "isbn", isbn
    arxiv_id = normalize_arxiv_id(text)
    if arxiv_id:
        return "arxiv", arxiv_id
    pmid = PMID_PATTERN.fullmatch(text.strip())
    if pmid:
        return "pmid", pmid.group(1)
    return None, ""


def normalize_arxiv_id(text: str) -> str:
    """Return the arXiv id without its version if the whole text is one, else ""."""
    value = ARXIV_PREFIX.sub("", text.strip(), count=1)
    match = ARXIV_ID_PATTERN.fullmatch(re.sub(r"\.pdf$", "", value, flags=re.IGNORECASE))
    return match.group(1) if match else ""


def normalize_doi(text: str) -> str:
    """Return the bare lowercase DOI if the whole text is one DOI, else ""."""
    value = text.strip()
    for prefix in DOI_PREFIXES:
        if value.lower().startswith(prefix):
            value = value[len(prefix):].strip()
            break
    if DOI_PATTERN.fullmatch(value):
        return value.lower()
    return ""


def normalize_isbn(text: str) -> str:
    """Return the ISBN-13 if the text is a valid ISBN-10 or ISBN-13, else ""."""
    value = text.strip().upper()
    if value.startswith("ISBN"):
        value = value[4:].lstrip(":").strip()
    # Hyphens and spaces only group the digits for humans.
    digits = value.replace("-", "").replace(" ", "")
    if is_valid_isbn13(digits):
        return digits
    if is_valid_isbn10(digits):
        return isbn10_to_isbn13(digits)
    return ""


def is_valid_isbn10(isbn: str) -> bool:
    """Check length, characters and the ISBN-10 checksum (last digit may be X)."""
    if len(isbn) != 10 or not isbn[:9].isdigit():
        return False
    if not (isbn[9].isdigit() or isbn[9] == "X"):
        return False
    # Weights 10, 9, ..., 1; "X" stands for 10. A valid total divides by 11.
    values = [int(ch) for ch in isbn[:9]] + [10 if isbn[9] == "X" else int(isbn[9])]
    total = sum(value * weight for value, weight in zip(values, range(10, 0, -1)))
    return total % 11 == 0


def is_valid_isbn13(isbn: str) -> bool:
    """Check length, the 978/979 prefix and the ISBN-13 checksum."""
    if len(isbn) != 13 or not isbn.isdigit() or isbn[:3] not in ("978", "979"):
        return False
    return _isbn13_check_digit(isbn[:12]) == isbn[12]


def isbn10_to_isbn13(isbn10: str) -> str:
    """Convert a valid ISBN-10 to ISBN-13: prefix 978 and recompute the check digit."""
    first12 = "978" + isbn10[:9]
    return first12 + _isbn13_check_digit(first12)


def _isbn13_check_digit(first12: str) -> str:
    # Weights alternate 1, 3, 1, 3, ... The check digit tops the total up to
    # the next multiple of 10.
    total = sum(int(ch) * (1 if i % 2 == 0 else 3) for i, ch in enumerate(first12))
    return str((10 - total % 10) % 10)


def find_doi_in_text(text: str) -> str | None:
    """Return the first DOI found anywhere in a longer text (e.g. a PDF page)."""
    match = DOI_PATTERN.search(text)
    if not match:
        return None
    return _strip_trailing_punctuation(match.group(0)).lower()


def _strip_trailing_punctuation(doi: str) -> str:
    doi = doi.rstrip(TRAILING_PUNCTUATION)
    # Some DOIs contain brackets, e.g. 10.1016/S0140-6736(20)30183-5, so we
    # only drop a closing bracket that has no matching opening bracket.
    while doi.endswith(")") and doi.count(")") > doi.count("("):
        doi = doi[:-1].rstrip(TRAILING_PUNCTUATION)
    while doi.endswith("]") and doi.count("]") > doi.count("["):
        doi = doi[:-1].rstrip(TRAILING_PUNCTUATION)
    return doi
