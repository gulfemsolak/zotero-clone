"""Fetch bibliographic metadata for a DOI (Crossref) or an ISBN (Open Library).

Every network problem is turned into one of the exceptions below, so the UI
can show a friendly message instead of crashing when there is no internet.
"""

from __future__ import annotations

import html
import re
from urllib.parse import quote

import requests

from app.models import Creator, Item
from app.services.identifiers import detect_identifier, normalize_isbn

CROSSREF_URL = "https://api.crossref.org/works/{doi}"
OPENLIBRARY_URL = "https://openlibrary.org/api/books?bibkeys=ISBN:{isbn}&format=json&jscmd=data"
# "default=false" makes Open Library answer 404 instead of a blank image.
COVER_URL = "https://covers.openlibrary.org/b/isbn/{isbn}-M.jpg?default=false"

# Public APIs ask clients to say who they are. No personal data in here.
HEADERS = {"User-Agent": "zotero-clone/0.1 (student course project)"}
TIMEOUT_SECONDS = 10

# Our app only knows 4 item types (models.ITEM_TYPES); Crossref has ~30.
# Each Crossref type goes to the closest of ours; unknown types count as articles.
CROSSREF_TYPES = {
    "journal-article": "journalArticle", "proceedings-article": "journalArticle",
    "posted-content": "journalArticle",
    "book": "book", "monograph": "book", "edited-book": "book",
    "reference-book": "book", "book-chapter": "book",
    "dissertation": "thesis",
}
# These map one-to-one, so there is nothing to remember in "extra".
EXACT_CROSSREF_TYPES = ("journal-article", "book", "dissertation")
# Readable names for Crossref types whose own name reads badly; the rest
# are shown as "book-chapter" -> "Book chapter".
CROSSREF_TYPE_NAMES = {"proceedings-article": "Conference paper", "posted-content": "Preprint"}
CROSSREF_TYPE_PREFIX = "Crossref type: "


class MetadataError(Exception):
    """Base class, so the UI can catch every fetch problem with one except."""


class InvalidIdentifier(MetadataError):
    """The text is neither a valid DOI nor a valid ISBN."""


class IdentifierNotFound(MetadataError):
    """The identifier is valid, but the service has no record of it."""


class NetworkError(MetadataError):
    """No connection, a timeout, or an unexpected answer from the server."""


def fetch(identifier_text: str) -> Item:
    """Detect whether the text is a DOI or an ISBN and fetch its metadata."""
    kind, value = detect_identifier(identifier_text)
    if kind == "doi":
        return fetch_by_doi(value)
    if kind == "isbn":
        return fetch_by_isbn(value)
    raise InvalidIdentifier(f"'{identifier_text.strip()}' is not a valid DOI or ISBN.")


def fetch_by_doi(doi: str) -> Item:
    """Return an unsaved Item for this DOI, using the Crossref API."""
    data = _get_json(CROSSREF_URL.format(doi=quote(doi)), not_found_message=f"DOI {doi}")
    return item_from_crossref(data["message"])


def fetch_by_isbn(isbn: str) -> Item:
    """Return an unsaved Item (a book) for this ISBN, using Open Library."""
    data = _get_json(OPENLIBRARY_URL.format(isbn=isbn), not_found_message=f"ISBN {isbn}")
    # Open Library answers 200 with an empty object when it has no such book.
    book = data.get(f"ISBN:{isbn}")
    if not book:
        raise IdentifierNotFound(f"No book found for ISBN {isbn}.")
    return item_from_openlibrary(book, isbn)


def get_cover_url(isbn: str) -> str | None:
    """Return the Open Library cover URL for a valid ISBN, else None."""
    normalized = normalize_isbn(isbn)
    return COVER_URL.format(isbn=normalized) if normalized else None


def fetch_cover_image(isbn: str) -> bytes | None:
    """Download the cover image for the preview, or return None.

    The cover is only a nice extra, so every failure simply means "no cover"
    instead of an error message.
    """
    url = get_cover_url(isbn)
    if url is None:
        return None
    try:
        response = requests.get(url, headers=HEADERS, timeout=TIMEOUT_SECONDS)
    except requests.RequestException:
        return None
    return response.content if response.status_code == 200 else None


def _get_json(url: str, not_found_message: str) -> dict:
    """GET a URL and return its JSON, translating failures into our exceptions."""
    try:
        response = requests.get(url, headers=HEADERS, timeout=TIMEOUT_SECONDS)
    except requests.Timeout:
        raise NetworkError("The server took too long to answer. Please try again.")
    except requests.RequestException:
        raise NetworkError("Could not connect. Please check your internet connection.")
    if response.status_code == 404:
        raise IdentifierNotFound(f"No record found for {not_found_message}.")
    if response.status_code != 200:
        raise NetworkError(f"The server answered with error {response.status_code}.")
    try:
        return response.json()
    except ValueError:
        raise NetworkError("The server sent an answer we could not read.")


# --- Crossref --------------------------------------------------------------


def item_from_crossref(message: dict) -> Item:
    """Map a Crossref 'message' object onto our Item dataclass."""
    crossref_type = message.get("type", "")
    item_type = CROSSREF_TYPES.get(crossref_type, "journalArticle")
    item = Item(
        item_type=item_type,
        title=_join_title(_first(message.get("title")), _first(message.get("subtitle"))),
        creators=_crossref_creators(message),
        date=_crossref_date(message.get("issued", {})),
        volume=message.get("volume", ""),
        issue=message.get("issue", ""),
        pages=message.get("page", ""),
        publisher=message.get("publisher", ""),
        place=message.get("publisher-location", ""),
        doi=message.get("DOI", "").lower(),
        isbn=normalize_isbn(_first(message.get("ISBN"))),
        url=message.get("URL", ""),
        abstract=strip_tags(message.get("abstract", "")),
    )
    # For books and theses the container title is a series, not a journal.
    if item_type == "journalArticle":
        item.publication = _first(message.get("container-title"))
    if item_type == "thesis":
        item.university = _first([i.get("name", "") for i in message.get("institution", [])])
    if crossref_type not in EXACT_CROSSREF_TYPES:
        item.extra = f"{CROSSREF_TYPE_PREFIX}{crossref_type}"
    return item


def approximate_type_name(item: Item) -> str:
    """The real Crossref type, e.g. "Conference paper", when item_type is only
    the closest match; "" when the type fits exactly or is not known."""
    if not item.extra.startswith(CROSSREF_TYPE_PREFIX):
        return ""
    crossref_type = item.extra[len(CROSSREF_TYPE_PREFIX):].strip()
    if not crossref_type:
        return ""
    return CROSSREF_TYPE_NAMES.get(crossref_type, crossref_type.replace("-", " ").capitalize())


def _crossref_creators(message: dict) -> list[Creator]:
    # Crossref lists people in citation order; we keep that order.
    creators = []
    for role, key in (("author", "author"), ("editor", "editor")):
        for person in message.get(key, []):
            if "family" in person:
                creators.append(Creator(person["family"], person.get("given", ""), role))
            elif "name" in person:  # organisations have one "name" only
                creators.append(Creator(person["name"], "", role))
    return creators


def _crossref_date(issued: dict) -> str:
    # date-parts looks like [[2015, 5, 27]], [[2016, 6]] or [[2017]].
    parts = (issued.get("date-parts") or [[]])[0]
    parts = [p for p in parts if p is not None]
    if not parts:
        return ""
    return "-".join([str(parts[0])] + [f"{p:02d}" for p in parts[1:]])


def strip_tags(text: str) -> str:
    """Turn a JATS/HTML abstract into plain text."""
    # Crossref abstracts often start with a "<jats:title>Abstract</jats:title>"
    # heading, which would repeat the field name, so it is dropped entirely.
    text = re.sub(r"<jats:title>.*?</jats:title>", " ", text, flags=re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", text)
    return " ".join(html.unescape(text).split())


# --- Open Library ----------------------------------------------------------


def item_from_openlibrary(book: dict, isbn: str) -> Item:
    """Map an Open Library 'jscmd=data' record onto our Item dataclass."""
    return Item(
        item_type="book",
        title=_join_title(book.get("title", ""), book.get("subtitle", "")),
        creators=[_creator_from_full_name(a.get("name", "")) for a in book.get("authors", [])],
        date=book.get("publish_date", ""),
        publisher=_first([p.get("name", "") for p in book.get("publishers", [])]),
        place=_first([p.get("name", "") for p in book.get("publish_places", [])]),
        isbn=isbn,
        url=book.get("url", ""),
    )


def _creator_from_full_name(name: str) -> Creator:
    # Open Library only gives "Ian Goodfellow"; the last word is the best
    # simple guess for the family name.
    first, _, last = name.strip().rpartition(" ")
    return Creator(last_name=last, first_name=first)


# --- Small helpers ---------------------------------------------------------


def _first(values: list[str] | None) -> str:
    # Crossref gives many fields as lists, e.g. "title": ["Deep learning"].
    return values[0].strip() if values else ""


def _join_title(title: str, subtitle: str) -> str:
    return f"{title}: {subtitle}" if subtitle else title
