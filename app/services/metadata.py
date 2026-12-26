"""Fetch bibliographic metadata for a DOI (Crossref), an ISBN (Open Library),
an arXiv id (arXiv) or a PubMed id (NCBI).

Every network problem is turned into one of the exceptions below, so the UI
can show a friendly message instead of crashing when there is no internet.
"""

from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ElementTree
from urllib.parse import quote

import requests

from app.models import Creator, Item
from app.services.identifiers import detect_identifier, normalize_isbn

CROSSREF_URL = "https://api.crossref.org/works/{doi}"
OPENLIBRARY_URL = "https://openlibrary.org/api/books?bibkeys=ISBN:{isbn}&format=json&jscmd=data"
ARXIV_URL = "https://export.arxiv.org/api/query?id_list={arxiv_id}"
PUBMED_URL = ("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
              "?db=pubmed&id={pmid}&retmode=xml")
# arXiv gives its papers DOIs that Crossref does not know.
ARXIV_DOI_PREFIX = "10.48550/arxiv."
# "default=false" makes Open Library answer 404 instead of a blank image.
COVER_URL = "https://covers.openlibrary.org/b/isbn/{isbn}-M.jpg?default=false"

# Public APIs ask clients to say who they are. No personal data in here.
HEADERS = {"User-Agent": "zotero-clone/0.1 (student course project)"}
TIMEOUT_SECONDS = 10

# Our app only knows 6 item types (models.ITEM_TYPES); Crossref has ~30.
# Each Crossref type goes to the closest of ours; unknown types count as articles.
CROSSREF_TYPES = {
    "journal-article": "journalArticle", "proceedings-article": "conferencePaper",
    "posted-content": "journalArticle",
    "book": "book", "monograph": "book", "edited-book": "book",
    "reference-book": "book", "book-chapter": "bookSection",
    "dissertation": "thesis",
}
# These map one-to-one, so there is nothing to remember in "extra".
EXACT_CROSSREF_TYPES = (
    "journal-article", "book", "dissertation", "proceedings-article", "book-chapter")
# Readable names for Crossref types whose own name reads badly; the rest
# are shown as "book-chapter" -> "Book chapter".
CROSSREF_TYPE_NAMES = {"proceedings-article": "Conference paper", "posted-content": "Preprint"}
CROSSREF_TYPE_PREFIX = "Crossref type: "


class MetadataError(Exception):
    """Base class, so the UI can catch every fetch problem with one except."""


class InvalidIdentifier(MetadataError):
    """The text is not an identifier we know."""


class IdentifierNotFound(MetadataError):
    """The identifier is valid, but the service has no record of it."""


class NetworkError(MetadataError):
    """No connection, a timeout, or an unexpected answer from the server."""


def fetch(identifier_text: str) -> Item:
    """Detect what kind of identifier the text is and fetch its metadata."""
    kind, value = detect_identifier(identifier_text)
    if kind == "doi":
        return fetch_by_doi(value)
    if kind == "isbn":
        return fetch_by_isbn(value)
    if kind == "arxiv":
        return fetch_by_arxiv_id(value)
    if kind == "pmid":
        return fetch_by_pmid(value)
    raise InvalidIdentifier(
        f"'{identifier_text.strip()}' is not a valid DOI, ISBN, arXiv id or PMID.")


def fetch_by_doi(doi: str) -> Item:
    """Return an unsaved Item for this DOI, using the Crossref API."""
    if doi.lower().startswith(ARXIV_DOI_PREFIX):
        return fetch_by_arxiv_id(doi[len(ARXIV_DOI_PREFIX):])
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


def fetch_by_arxiv_id(arxiv_id: str) -> Item:
    """Return an unsaved Item for this arXiv id, using the arXiv API."""
    what = f"arXiv id {arxiv_id}"
    root = _get_xml(ARXIV_URL.format(arxiv_id=quote(arxiv_id)), not_found_message=what)
    # For an unknown id arXiv answers 200 with no entry in the list.
    entry = root.find("atom:entry", ARXIV_NAMES)
    if entry is None:
        raise IdentifierNotFound(f"No record found for {what}.")
    return item_from_arxiv(entry, arxiv_id)


def fetch_by_pmid(pmid: str) -> Item:
    """Return an unsaved Item for this PubMed id, using NCBI E-utilities."""
    what = f"PMID {pmid}"
    root = _get_xml(PUBMED_URL.format(pmid=quote(pmid)), not_found_message=what)
    article = root.find("PubmedArticle")
    if article is None:
        raise IdentifierNotFound(f"No record found for {what}.")
    return item_from_pubmed(article, pmid)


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


def _get(url: str, not_found_message: str) -> requests.Response:
    """GET a URL, translating failures into our exceptions."""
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
    return response


def _get_xml(url: str, not_found_message: str) -> ElementTree.Element:
    response = _get(url, not_found_message)
    try:
        return ElementTree.fromstring(response.content)
    except ElementTree.ParseError:
        raise NetworkError("The server sent an answer we could not read.")


def _get_json(url: str, not_found_message: str) -> dict:
    response = _get(url, not_found_message)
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
    if item_type in ("journalArticle", "conferencePaper", "bookSection"):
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


# --- arXiv -----------------------------------------------------------------

ARXIV_NAMES = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}


def item_from_arxiv(entry: ElementTree.Element, arxiv_id: str) -> Item:
    """Map an entry of the arXiv answer onto our Item dataclass."""
    def text(path: str) -> str:
        return " ".join((entry.findtext(path, "", ARXIV_NAMES)).split())

    extra = [f"arXiv: {arxiv_id}"]
    if text("arxiv:journal_ref"):
        extra.append(f"Published in: {text('arxiv:journal_ref')}")
    return Item(
        item_type="journalArticle",
        title=text("atom:title"),
        creators=[
            _creator_from_full_name(" ".join(name.text.split()))
            for name in entry.findall("atom:author/atom:name", ARXIV_NAMES) if name.text
        ],
        date=text("atom:published")[:10],
        publication="arXiv",
        doi=(text("arxiv:doi") or ARXIV_DOI_PREFIX + arxiv_id).lower(),
        url=f"https://arxiv.org/abs/{arxiv_id}",
        abstract=text("atom:summary"),
        extra="\n".join(extra),
    )


# --- PubMed ----------------------------------------------------------------

_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun",
           "jul", "aug", "sep", "oct", "nov", "dec")


def item_from_pubmed(record: ElementTree.Element, pmid: str) -> Item:
    """Map a PubmedArticle element onto our Item dataclass."""
    article = record.find("MedlineCitation/Article")
    if article is None:
        raise NetworkError("The server sent an answer we could not read.")

    def text(path: str) -> str:
        # itertext(): titles and abstracts may contain <i>, <sup>, ...
        node = article.find(path)
        return " ".join("".join(node.itertext()).split()) if node is not None else ""

    creators = []
    for author in article.findall("AuthorList/Author"):
        name = author.findtext("LastName") or author.findtext("CollectiveName") or ""
        if name:
            creators.append(Creator(name, author.findtext("ForeName") or ""))
    abstract = []
    for part in article.findall("Abstract/AbstractText"):
        heading, body = part.get("Label"), " ".join("".join(part.itertext()).split())
        abstract.append(f"{heading}: {body}" if heading else body)
    start, end = text("Pagination/StartPage"), text("Pagination/EndPage")
    return Item(
        item_type="journalArticle",
        title=text("ArticleTitle").removesuffix("."),
        creators=creators,
        date=_pubmed_date(article.find("Journal/JournalIssue/PubDate")),
        publication=text("Journal/Title"),
        volume=text("Journal/JournalIssue/Volume"),
        issue=text("Journal/JournalIssue/Issue"),
        pages=f"{start}-{end}" if start and end else start or text("Pagination/MedlinePgn"),
        doi=text("ELocationID[@EIdType='doi']").lower(),
        url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
        abstract="\n".join(abstract),
        extra=f"PMID: {pmid}",
    )


def _pubmed_date(node: ElementTree.Element | None) -> str:
    """Year/Month/Day elements ("2015", "May", "28") -> "2015-05-28"."""
    if node is None:
        return ""
    year = node.findtext("Year")
    if not year:  # e.g. "2015 May-Jun"
        return node.findtext("MedlineDate") or ""
    month = (node.findtext("Month") or "")[:3].lower()
    number = _MONTHS.index(month) + 1 if month in _MONTHS else int(month) if month.isdigit() else 0
    if not number:
        return year
    day = node.findtext("Day") or ""
    return f"{year}-{number:02d}" + (f"-{int(day):02d}" if day.isdigit() else "")


# --- Small helpers ---------------------------------------------------------


def _creator_from_full_name(name: str) -> Creator:
    # Open Library and arXiv only give "Ian Goodfellow"; the last word is the best
    # simple guess for the family name.
    first, _, last = name.strip().rpartition(" ")
    return Creator(last_name=last, first_name=first)


def _first(values: list[str] | None) -> str:
    # Crossref gives many fields as lists, e.g. "title": ["Deep learning"].
    return values[0].strip() if values else ""


def _join_title(title: str, subtitle: str) -> str:
    return f"{title}: {subtitle}" if subtitle else title
