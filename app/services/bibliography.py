"""APA 7, MLA 9, Chicago 17 (author-date), Harvard and IEEE reference
formatting for ``app.models.Item`` (Task 4).

Pure functions: no wx, no database access. Every formatter accepts incomplete
items (missing creators, date, DOI, pages, publisher, university, ...) and
falls back to what the style guides recommend instead of raising.

Output is plain text (no italics), so it can go straight into a wx text
control or the clipboard.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Iterable

from app.models import ITEM_TYPES, Creator, Item

# Canonical item_type values. The single source of truth is app.models.ITEM_TYPES
# (re-exported here); tests check that these names match it.
JOURNAL_ARTICLE = "journalArticle"
BOOK = "book"
WEB_PAGE = "webpage"
THESIS = "thesis"
CONFERENCE_PAPER = "conferencePaper"
BOOK_SECTION = "bookSection"
__all__ = [
    "ITEM_TYPES", "STYLES", "format_apa", "format_mla", "format_chicago", "format_harvard",
    "format_ieee", "format_reference", "format_intext", "format_bibliography",
    "normalize_item_type",
]

# Style keys and names, in the order the UI lists them.
STYLES: dict[str, str] = {
    "apa": "APA 7",
    "mla": "MLA 9",
    "chicago": "Chicago",
    "harvard": "Harvard",
    "ieee": "IEEE",
}

_TYPE_ALIASES = {
    "journalarticle": JOURNAL_ARTICLE,
    "article": JOURNAL_ARTICLE,
    "journal": JOURNAL_ARTICLE,
    "makale": JOURNAL_ARTICLE,
    "book": BOOK,
    "kitap": BOOK,
    "webpage": WEB_PAGE,
    "website": WEB_PAGE,
    "web": WEB_PAGE,
    "online": WEB_PAGE,
    "websayfasi": WEB_PAGE,
    "thesis": THESIS,
    "phdthesis": THESIS,
    "mastersthesis": THESIS,
    "dissertation": THESIS,
    "tez": THESIS,
    "conferencepaper": CONFERENCE_PAPER,
    "inproceedings": CONFERENCE_PAPER,
    "proceedingsarticle": CONFERENCE_PAPER,
    "bildiri": CONFERENCE_PAPER,
    "booksection": BOOK_SECTION,
    "bookchapter": BOOK_SECTION,
    "incollection": BOOK_SECTION,
    "kitapbolumu": BOOK_SECTION,
}

MONTH_NAMES = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)
_IEEE_MONTHS = (
    "Jan.", "Feb.", "Mar.", "Apr.", "May", "Jun.",
    "Jul.", "Aug.", "Sep.", "Oct.", "Nov.", "Dec.",
)
_TURKISH_MONTHS = (
    "ocak", "şubat", "mart", "nisan", "mayıs", "haziran",
    "temmuz", "ağustos", "eylül", "ekim", "kasım", "aralık",
)
_MONTH_LOOKUP: dict[str, int] = {}
for _i, _name in enumerate(MONTH_NAMES, start=1):
    _MONTH_LOOKUP[_name.lower()] = _i
    _MONTH_LOOKUP[_name[:3].lower()] = _i
for _i, _name in enumerate(_TURKISH_MONTHS, start=1):
    _MONTH_LOOKUP[_name] = _i
_MONTH_LOOKUP["sept"] = 9

UNTITLED = "[Untitled]"


# --------------------------------------------------------------------------- #
# Small helpers shared with app/services/bibtex.py
# --------------------------------------------------------------------------- #
def normalize_item_type(value: object) -> str:
    """Map any spelling of a type ('Journal Article', 'journal_article',
    'journalArticle', 'Web Page', ...) to a canonical value, or '' if unknown."""
    key = re.sub(r"[^a-z]", "", str(value or "").lower())
    return _TYPE_ALIASES.get(key, "")


def field_text(item: Item, name: str) -> str:
    """Return an Item attribute as a clean string ('' for missing/None)."""
    value = getattr(item, name, None)
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def parse_date(value: object) -> tuple[int | None, int | None, int | None]:
    """Parse '2020', '2020-05', '2020-05-14', '14.05.2020', 'May 14, 2020',
    '14 Mayıs 2020' ... into (year, month, day); unknown parts are None."""
    text = str(value or "").strip()
    if not text:
        return None, None, None
    year = month = day = None
    iso = re.match(r"^(\d{4})(?:[-/.](\d{1,2}))?(?:[-/.](\d{1,2}))?", text)
    dmy = re.match(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})\b", text)
    if iso:
        year = int(iso.group(1))
        month = int(iso.group(2)) if iso.group(2) else None
        day = int(iso.group(3)) if iso.group(3) else None
    elif dmy:
        day, month, year = int(dmy.group(1)), int(dmy.group(2)), int(dmy.group(3))
    else:
        found = re.search(r"(?<!\d)(\d{4})(?!\d)", text)
        year = int(found.group(1)) if found else None
        for word in re.findall(r"[^\W\d_]+", text.lower()):
            if word in _MONTH_LOOKUP:
                month = _MONTH_LOOKUP[word]
                break
        if month:
            day_match = re.search(r"(?<!\d)(\d{1,2})(?!\d)", text)
            day = int(day_match.group(1)) if day_match else None
    if month is not None and not 1 <= month <= 12:
        month, day = None, None
    if day is not None and not 1 <= day <= 31:
        day = None
    return year, month, day


def normalize_doi(value: str) -> str:
    """Strip 'https://doi.org/', 'dx.doi.org' and 'doi:' prefixes."""
    doi = (value or "").strip()
    doi = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", doi, flags=re.IGNORECASE)
    return doi.strip()


def creators_by_role(item: Item, role: str) -> list[Creator]:
    """Creators with the given role ('author' also matches an empty role)."""
    result = []
    for creator in getattr(item, "creators", None) or []:
        creator_role = (getattr(creator, "role", "") or "author").strip().lower()
        last = (getattr(creator, "last_name", "") or "").strip()
        first = (getattr(creator, "first_name", "") or "").strip()
        if creator_role == role and (last or first):
            result.append(creator)
    return result


def _primary_creators(item: Item) -> tuple[list[Creator], bool]:
    """Authors; else editors (flag True); else any creator at all."""
    authors = creators_by_role(item, "author")
    if authors:
        return authors, False
    editors = creators_by_role(item, "editor")
    if editors:
        return editors, True
    others = [
        c for c in (getattr(item, "creators", None) or [])
        if (getattr(c, "last_name", "") or "").strip() or (getattr(c, "first_name", "") or "").strip()
    ]
    return others, False


def _initials(first: str) -> str:
    """'Sema Nur' -> 'S. N.', 'Jean-Paul' -> 'J.-P.', 'J.R.' -> 'J. R.'"""
    out = []
    for token in re.split(r"[\s.]+", first.strip()):
        pieces = [p for p in token.split("-") if p]
        if pieces:
            out.append("-".join(p[0].upper() + "." for p in pieces))
    return " ".join(out)


def _end(text: str) -> str:
    """Make sure a sentence ends with terminal punctuation."""
    text = text.strip()
    if not text:
        return ""
    return text if text[-1] in ".?!" else text + "."


def _pages(item: Item) -> str:
    pages = field_text(item, "pages")
    return re.sub(r"\s*(?:--|—|–|-)\s*", "–", pages)


def _title(item: Item) -> str:
    return field_text(item, "title") or UNTITLED


def _thesis_kind(thesis_type: str) -> str:
    lower = thesis_type.lower()
    if not lower:
        return "none"
    if re.search(r"master|yüksek\s*lisans|\bm\.?\s?sc?\b|\bm\.?a\b", lower):
        return "master"
    if re.search(r"ph\.?\s?d|doctor|doktora|dissertation", lower):
        return "phd"
    return "other"


# --------------------------------------------------------------------------- #
# APA 7
# --------------------------------------------------------------------------- #
def _apa_name(creator: Creator) -> str:
    last = (creator.last_name or "").strip()
    first = (creator.first_name or "").strip()
    if last and first:
        return f"{last}, {_initials(first)}"
    return last or first


def _apa_author_list(names: list[str]) -> str:
    n = len(names)
    if n == 0:
        return ""
    if n == 1:
        return names[0]
    if n == 2:
        return f"{names[0]}, & {names[1]}"
    if n <= 20:
        return ", ".join(names[:-1]) + ", & " + names[-1]
    return ", ".join(names[:19]) + ", . . . " + names[-1]


def _apa_date(item: Item, full: bool = False) -> str:
    year, month, day = parse_date(field_text(item, "date"))
    if year is None:
        return "(n.d.)"
    if full and month:
        return f"({year}, {MONTH_NAMES[month - 1]}{f' {day}' if day else ''})"
    return f"({year})"


def _apa_head(item: Item, title: str, full_date: bool = False) -> tuple[str, str, bool]:
    """Return (head, author_string, title_already_used)."""
    creators, is_editor = _primary_creators(item)
    authors = _apa_author_list([_apa_name(c) for c in creators])
    date = _apa_date(item, full=full_date)
    if authors:
        if is_editor:
            authors += " (Ed.)" if len(creators) == 1 else " (Eds.)"
        return f"{_end(authors)} {date}.", authors, False
    # APA: with no author, the title moves to the author position.
    return f"{_end(title)} {date}.", "", True


def _apa_link(item: Item) -> str:
    doi = normalize_doi(field_text(item, "doi"))
    if doi:
        return f"https://doi.org/{doi}"
    return field_text(item, "url")


def _apa_journal(item: Item) -> str:
    title = _title(item)
    head, _, title_used = _apa_head(item, title)
    parts = [head]
    if not title_used:
        parts.append(_end(title))
    volume, issue = field_text(item, "volume"), field_text(item, "issue")
    vol_issue = volume + (f"({issue})" if issue else "")
    source = ", ".join(x for x in (field_text(item, "publication"), vol_issue, _pages(item)) if x)
    if source:
        parts.append(_end(source))
    link = _apa_link(item)
    if link:
        parts.append(link)
    return " ".join(parts)


def _apa_book(item: Item) -> str:
    title = _title(item)
    head, authors, title_used = _apa_head(item, title)
    parts = [head]
    if not title_used:
        parts.append(_end(title))
    publisher = field_text(item, "publisher")
    if publisher and publisher != authors:  # APA: omit publisher if same as author
        parts.append(_end(publisher))
    link = _apa_link(item)
    if link:
        parts.append(link)
    return " ".join(parts)


def _format_long_date(value: str) -> str:
    year, month, day = parse_date(value)
    if year and month and day:
        return f"{MONTH_NAMES[month - 1]} {day}, {year}"
    if year and month:
        return f"{MONTH_NAMES[month - 1]} {year}"
    return str(year) if year else value.strip()


def _apa_webpage(item: Item) -> str:
    title = _title(item)
    head, authors, title_used = _apa_head(item, title, full_date=True)
    parts = [head]
    if not title_used:
        parts.append(_end(title))
    site = field_text(item, "publication")
    if site and site != authors:  # APA: omit site name if same as author
        parts.append(_end(site))
    url = field_text(item, "url")
    access = field_text(item, "access_date")
    has_date = parse_date(field_text(item, "date"))[0] is not None
    if url and access and not has_date:
        parts.append(f"Retrieved {_format_long_date(access)}, from {url}")
    elif url:
        parts.append(url)
    return " ".join(parts)


def _apa_thesis(item: Item) -> str:
    title = _title(item)
    head, _, title_used = _apa_head(item, title)
    thesis_type = field_text(item, "thesis_type")
    label = {
        "master": "Master's thesis",
        "phd": "Doctoral dissertation",
        "other": thesis_type,
        "none": "Thesis",
    }[_thesis_kind(thesis_type)]
    university = field_text(item, "university")
    bracket = f"[{label}, {university}]" if university else f"[{label}]"
    parts = [head]
    if title_used:
        parts.append(f"{bracket}.")
    else:
        parts.append(f"{title.rstrip('. ')} {bracket}.")
    publisher = field_text(item, "publisher")  # database / archive, e.g. ProQuest
    if publisher:
        parts.append(_end(publisher))
    link = _apa_link(item)
    if link:
        parts.append(link)
    return " ".join(parts)


def _container_editors(item: Item) -> list[Creator]:
    """Editors of the book or proceedings that contains the item; [] if the
    entry already starts with them because it has no authors."""
    return creators_by_role(item, "editor") if creators_by_role(item, "author") else []


def _full_name(creator: Creator) -> str:
    return f"{creator.first_name or ''} {creator.last_name or ''}".strip()


def _joined(names: list[str], word: str = "and") -> str:
    """'A', 'A and B', 'A, B, and C'."""
    if len(names) <= 2:
        return f" {word} ".join(names)
    return ", ".join(names[:-1]) + f", {word} {names[-1]}"


def _apa_contained(item: Item) -> str:
    """Conference papers and book sections: ... In E. Editor (Ed.), Book (pp. 1-9)."""
    title = _title(item)
    head, _, title_used = _apa_head(item, title)
    parts = [head]
    if not title_used:
        parts.append(_end(title))
    editors = _container_editors(item)
    container = field_text(item, "publication")
    if editors:
        label = "(Ed.)" if len(editors) == 1 else "(Eds.)"
        names = _joined([_ieee_name(c) for c in editors], "&")
        container = ", ".join(x for x in (f"{names} {label}", container) if x)
    volume, pages = field_text(item, "volume"), _pages(item)
    details = ", ".join(x for x in (
        f"Vol. {volume}" if volume else "",
        f"{'pp.' if _is_range(pages) else 'p.'} {pages}" if pages else "",
    ) if x)
    if container:
        parts.append(_end(f"In {container}" + (f" ({details})" if details else "")))
    elif details:
        parts.append(f"({details}).")
    publisher = field_text(item, "publisher")
    if publisher:
        parts.append(_end(publisher))
    link = _apa_link(item)
    if link:
        parts.append(link)
    return " ".join(parts)


def _is_range(pages: str) -> bool:
    return "–" in pages or "," in pages


def _apa_generic(item: Item) -> str:
    title = _title(item)
    head, _, title_used = _apa_head(item, title)
    parts = [head]
    if not title_used:
        parts.append(_end(title))
    source = field_text(item, "publication") or field_text(item, "publisher")
    if source:
        parts.append(_end(source))
    link = _apa_link(item)
    if link:
        parts.append(link)
    return " ".join(parts)


def format_apa(item: Item) -> str:
    """Format one item as an APA 7 reference-list entry (plain text)."""
    kind = normalize_item_type(getattr(item, "item_type", ""))
    formatter = {
        JOURNAL_ARTICLE: _apa_journal,
        BOOK: _apa_book,
        WEB_PAGE: _apa_webpage,
        THESIS: _apa_thesis,
        CONFERENCE_PAPER: _apa_contained,
        BOOK_SECTION: _apa_contained,
    }.get(kind, _apa_generic)
    return formatter(item)


# --------------------------------------------------------------------------- #
# IEEE
# --------------------------------------------------------------------------- #
def _ieee_name(creator: Creator) -> str:
    last = (creator.last_name or "").strip()
    first = (creator.first_name or "").strip()
    return f"{_initials(first)} {last}".strip() if first else last


def _ieee_author_list(names: list[str]) -> str:
    n = len(names)
    if n == 0:
        return ""
    if n == 1:
        return names[0]
    if n == 2:
        return f"{names[0]} and {names[1]}"
    if n <= 6:
        return ", ".join(names[:-1]) + ", and " + names[-1]
    return f"{names[0]} et al."


def _ieee_authors(item: Item) -> str:
    creators, is_editor = _primary_creators(item)
    authors = _ieee_author_list([_ieee_name(c) for c in creators])
    if authors and is_editor:
        authors += ", Ed." if len(creators) == 1 else ", Eds."
    return authors


def _ieee_quote(title: str, more: bool) -> str:
    text = title.strip().rstrip(".,").strip()
    if text and text[-1] in "?!":
        return f'"{text}"'
    return f'"{text},"' if more else f'"{text}."'


def _ieee_date(value: str, with_day: bool = False) -> str:
    year, month, day = parse_date(value)
    if year is None:
        return ""
    if month and day and with_day:
        return f"{_IEEE_MONTHS[month - 1]} {day}, {year}"
    if month:
        return f"{_IEEE_MONTHS[month - 1]} {year}"
    return str(year)


def _ieee_pages(item: Item) -> str:
    pages = _pages(item)
    if not pages:
        return ""
    return f"pp. {pages}" if ("–" in pages or "," in pages) else f"p. {pages}"


def _ieee_online(item: Item) -> str:
    url = field_text(item, "url")
    return f"[Online]. Available: {url}" if url else ""


def _ieee_quoted_entry(item: Item, segments: list[str]) -> str:
    authors = _ieee_authors(item)
    head = f"{authors}, " if authors else ""
    segments = [s for s in segments if s]
    if segments:
        return f"{head}{_ieee_quote(_title(item), True)} {_end(', '.join(segments))}"
    return f"{head}{_ieee_quote(_title(item), False)}"


def _ieee_journal(item: Item) -> str:
    volume, issue = field_text(item, "volume"), field_text(item, "issue")
    doi = normalize_doi(field_text(item, "doi"))
    segments = [
        field_text(item, "publication"),
        f"vol. {volume}" if volume else "",
        f"no. {issue}" if issue else "",
        _ieee_pages(item),
        _ieee_date(field_text(item, "date")),
        f"doi: {doi}" if doi else "",
    ]
    text = _ieee_quoted_entry(item, segments)
    if not doi and field_text(item, "url"):
        text += " " + _ieee_online(item)
    return text


def _ieee_book(item: Item) -> str:
    authors = _ieee_authors(item)
    head = f"{authors}, " if authors else ""
    place, publisher = field_text(item, "place"), field_text(item, "publisher")
    location = ": ".join(x for x in (place, publisher) if x)
    tail = ", ".join(x for x in (location, _ieee_date(field_text(item, "date"))) if x)
    text = f"{head}{_end(_title(item))}"
    if tail:
        text += f" {tail}."
    doi = normalize_doi(field_text(item, "doi"))
    if doi:
        text += f" doi: {doi}."
    elif field_text(item, "url"):
        text += " " + _ieee_online(item)
    return text


def _ieee_webpage(item: Item) -> str:
    authors = _ieee_authors(item)
    head = f"{authors}, " if authors else ""
    site = field_text(item, "publication")
    parts = [f"{head}{_ieee_quote(_title(item), bool(site))}"]
    if site:
        parts.append(_end(site))
    access = field_text(item, "access_date")
    if access:
        parts.append(f"Accessed: {_ieee_date(access, with_day=True) or access}.")
    online = _ieee_online(item)
    if online:
        parts.append(online)
    return " ".join(parts)


def _ieee_thesis(item: Item) -> str:
    thesis_type = field_text(item, "thesis_type")
    label = {
        "master": "M.S. thesis",
        "phd": "Ph.D. dissertation",
        "other": thesis_type,
        "none": "Thesis",
    }[_thesis_kind(thesis_type)]
    segments = [
        label,
        field_text(item, "university"),
        field_text(item, "place"),
        _ieee_date(field_text(item, "date")),
    ]
    text = _ieee_quoted_entry(item, segments)
    if field_text(item, "url"):
        text += " " + _ieee_online(item)
    return text


def _ieee_contained(item: Item) -> str:
    """Conference papers and book sections: "Title," in Book, E. Editor, Ed. ..."""
    editors = _container_editors(item)
    volume = field_text(item, "volume")
    container = field_text(item, "publication")
    place, publisher = field_text(item, "place"), field_text(item, "publisher")
    doi = normalize_doi(field_text(item, "doi"))
    names = _ieee_author_list([_ieee_name(c) for c in editors])
    text = _ieee_quoted_entry(item, [
        f"in {container}" if container else "",
        f"vol. {volume}" if volume else "",
        f"{names}, {'Ed.' if len(editors) == 1 else 'Eds.'}" if names else "",
        ": ".join(x for x in (place, publisher) if x),
        _ieee_date(field_text(item, "date")),
        _ieee_pages(item),
        f"doi: {doi}" if doi else "",
    ])
    if not doi and field_text(item, "url"):
        text += " " + _ieee_online(item)
    return text


def _ieee_generic(item: Item) -> str:
    segments = [
        field_text(item, "publication") or field_text(item, "publisher"),
        _ieee_date(field_text(item, "date")),
    ]
    text = _ieee_quoted_entry(item, segments)
    if field_text(item, "url"):
        text += " " + _ieee_online(item)
    return text


def format_ieee(item: Item) -> str:
    """Format one item as an IEEE reference (without the leading [n])."""
    kind = normalize_item_type(getattr(item, "item_type", ""))
    formatter = {
        JOURNAL_ARTICLE: _ieee_journal,
        BOOK: _ieee_book,
        WEB_PAGE: _ieee_webpage,
        THESIS: _ieee_thesis,
        CONFERENCE_PAPER: _ieee_contained,
        BOOK_SECTION: _ieee_contained,
    }.get(kind, _ieee_generic)
    return formatter(item)


# --------------------------------------------------------------------------- #
# Helpers shared by MLA, Chicago and Harvard
# --------------------------------------------------------------------------- #
def _kind(item: Item) -> str:
    return normalize_item_type(getattr(item, "item_type", ""))


def _inverted_name(creator: Creator) -> str:
    last, first = (creator.last_name or "").strip(), (creator.first_name or "").strip()
    return f"{last}, {first}" if last and first else last or first


def _surname(creator: Creator) -> str:
    return (creator.last_name or "").strip() or (creator.first_name or "").strip()


def _double_quoted(title: str) -> str:
    """The title in quotation marks, with its closing punctuation inside."""
    return f'"{_end(title)}"'


def _sentences(*parts: str) -> str:
    """Join the non-empty parts, each ending with a full stop."""
    return " ".join(_end(part) for part in parts if part)


def _publisher_with_place(item: Item) -> str:
    return ": ".join(x for x in (field_text(item, "place"), field_text(item, "publisher")) if x)


def _year_text(item: Item, missing: str) -> str:
    year = parse_date(field_text(item, "date"))[0]
    return str(year) if year is not None else missing


def _day_month_year(value: str, months: tuple[str, ...] = MONTH_NAMES) -> str:
    """'2020-05-14' -> '14 May 2020'; a date we cannot read stays as typed."""
    year, month, day = parse_date(value)
    if year is None:
        return value.strip()
    return " ".join(x for x in (
        str(day) if day and month else "", months[month - 1] if month else "", str(year)) if x)


# --------------------------------------------------------------------------- #
# MLA 9
# --------------------------------------------------------------------------- #
_MLA_MONTHS = (
    "Jan.", "Feb.", "Mar.", "Apr.", "May", "June",
    "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec.",
)


def _mla_authors(item: Item) -> str:
    creators, is_editor = _primary_creators(item)
    if not creators:
        return ""
    names = _inverted_name(creators[0])
    if len(creators) == 2:
        names += f", and {_full_name(creators[1])}"
    elif len(creators) > 2:
        names += ", et al."
    if is_editor:
        names += ", editor" if len(creators) == 1 else ", editors"
    return names


def format_mla(item: Item) -> str:
    """Format one item as an MLA 9 works-cited entry (plain text)."""
    kind = _kind(item)
    title = _title(item)
    date = _day_month_year(field_text(item, "date"), _MLA_MONTHS)
    pages = _pages(item)
    pages = f"{'pp.' if _is_range(pages) else 'p.'} {pages}" if pages else ""
    volume, issue = field_text(item, "volume"), field_text(item, "issue")
    publisher = field_text(item, "publisher")
    container = field_text(item, "publication")
    doi = normalize_doi(field_text(item, "doi"))
    link = f"https://doi.org/{doi}" if doi else field_text(item, "url")

    if kind == BOOK:
        return _sentences(
            _mla_authors(item), title,
            ", ".join(x for x in (publisher, _year_text(item, "")) if x), link)
    if kind == THESIS:
        label = {
            "master": "Master's thesis", "phd": "PhD dissertation",
            "other": field_text(item, "thesis_type"), "none": "Thesis",
        }[_thesis_kind(field_text(item, "thesis_type"))]
        return _sentences(
            _mla_authors(item), title, _year_text(item, ""),
            ", ".join(x for x in (field_text(item, "university"), label) if x), link)

    editors = _container_editors(item) if kind in (CONFERENCE_PAPER, BOOK_SECTION) else []
    if len(editors) > 2:
        edited_by = f"edited by {_full_name(editors[0])} et al."
    else:
        edited_by = f"edited by {_joined([_full_name(c) for c in editors])}" if editors else ""
    source = ", ".join(x for x in (
        container, edited_by,
        f"vol. {volume}" if volume else "", f"no. {issue}" if issue else "",
        publisher if kind != JOURNAL_ARTICLE else "", date, pages, link) if x)
    access = field_text(item, "access_date") if kind == WEB_PAGE else ""
    parts = [_sentences(_mla_authors(item)), _double_quoted(title), _sentences(source)]
    if access:
        parts.append(f"Accessed {_day_month_year(access, _MLA_MONTHS)}.")
    return " ".join(x for x in parts if x)


# --------------------------------------------------------------------------- #
# Chicago 17, author-date
# --------------------------------------------------------------------------- #
def _chicago_authors(item: Item) -> str:
    creators, is_editor = _primary_creators(item)
    if not creators:
        return ""
    first, others = _inverted_name(creators[0]), [_full_name(c) for c in creators[1:]]
    if len(creators) > 10:  # Chicago lists the first seven of more than ten
        names = ", ".join([first] + others[:6]) + ", et al."
    elif others:
        names = ", ".join([first] + others[:-1]) + f", and {others[-1]}"
    else:
        names = first
    if is_editor:
        names += ", ed." if len(creators) == 1 else ", eds."
    return names


def format_chicago(item: Item) -> str:
    """Format one item as a Chicago author-date reference (plain text)."""
    kind = _kind(item)
    title = _title(item)
    authors, year = _chicago_authors(item), _year_text(item, "n.d.")
    quoted = _double_quoted(title) if kind != BOOK else _end(title)
    # With no author the title moves to the front, as in APA.
    head = [_sentences(authors, year), quoted] if authors else [quoted, _end(year)]
    volume, issue, pages = (
        field_text(item, "volume"), field_text(item, "issue"), _pages(item))
    container = field_text(item, "publication")
    link = _apa_link(item)

    if kind == JOURNAL_ARTICLE:
        source = " ".join(x for x in (container, volume, f"({issue})" if issue else "") if x)
        body = [": ".join(x for x in (source, pages) if x)]
    elif kind == THESIS:
        label = {
            "master": "Master's thesis", "phd": "PhD diss.",
            "other": field_text(item, "thesis_type"), "none": "Thesis",
        }[_thesis_kind(field_text(item, "thesis_type"))]
        body = [", ".join(x for x in (label, field_text(item, "university")) if x)]
    elif kind in (CONFERENCE_PAPER, BOOK_SECTION):
        editors = _container_editors(item)
        source = ", ".join(x for x in (
            f"In {container}" if container else "",
            f"vol. {volume}" if volume else "",
            f"edited by {_joined([_full_name(c) for c in editors])}" if editors else "",
            pages) if x)
        body = [source, _publisher_with_place(item)]
    elif kind == WEB_PAGE:
        access = field_text(item, "access_date")
        body = [container, f"Accessed {_format_long_date(access)}" if access else ""]
    else:
        body = [_publisher_with_place(item) or container]
    return " ".join(x for x in head + [_sentences(*body), _end(link)] if x)


# --------------------------------------------------------------------------- #
# Harvard (as in "Cite Them Right")
# --------------------------------------------------------------------------- #
def _harvard_names(creators: list[Creator]) -> str:
    names = [
        f"{_surname(c)}, {_initials(c.first_name).replace(' ', '')}"
        if (c.first_name or "").strip() and (c.last_name or "").strip() else _surname(c)
        for c in creators
    ]
    if len(names) > 3:
        return f"{names[0]} et al."
    if len(names) == 3:
        return f"{names[0]}, {names[1]} and {names[2]}"
    return " and ".join(names)


def format_harvard(item: Item) -> str:
    """Format one item as a Harvard reference (plain text)."""
    kind = _kind(item)
    title = _title(item).rstrip(".")
    creators, is_editor = _primary_creators(item)
    authors = _harvard_names(creators)
    if authors and is_editor:
        authors += " (ed.)" if len(creators) == 1 else " (eds)"
    year = f"({_year_text(item, 'no date')})"
    in_quotes = kind in (JOURNAL_ARTICLE, CONFERENCE_PAPER, BOOK_SECTION)
    shown = f"'{title}'" if in_quotes else title
    head = f"{authors} {year} {shown}" if authors else f"{shown} {year}"

    volume, issue, pages = (
        field_text(item, "volume"), field_text(item, "issue"), _pages(item))
    pages = f"{'pp.' if _is_range(pages) else 'p.'} {pages}" if pages else ""
    container = field_text(item, "publication")
    if kind == JOURNAL_ARTICLE:
        number = volume + (f"({issue})" if issue else "")
        text = _end(", ".join(x for x in (head, container, number, pages) if x))
    elif kind in (CONFERENCE_PAPER, BOOK_SECTION):
        editors = _container_editors(item)
        label = "(ed.)" if len(editors) == 1 else "(eds)"
        source = " ".join(x for x in (
            f"{_harvard_names(editors)} {label}" if editors else "", container) if x)
        first = ", ".join(x for x in (head, f"in {source}" if source else "") if x)
        text = _sentences(
            first, ", ".join(x for x in (_publisher_with_place(item), pages) if x))
    elif kind == THESIS:
        thesis_type = field_text(item, "thesis_type")
        label = {
            "master": "Master's thesis", "phd": "PhD thesis",
            "other": thesis_type, "none": "Thesis",
        }[_thesis_kind(thesis_type)]
        text = _sentences(head, label, field_text(item, "university"))
    elif kind == WEB_PAGE:
        site = container if container != authors else ""
        text = _sentences(", ".join(x for x in (head, site) if x))
    else:
        text = _sentences(head, _publisher_with_place(item) or container)
    link = _apa_link(item)
    if link:
        text += f" Available at: {link}"
        access = field_text(item, "access_date") if kind == WEB_PAGE else ""
        text += f" (Accessed: {_day_month_year(access)})." if access else "."
    return text


# --------------------------------------------------------------------------- #
# Any style by its key
# --------------------------------------------------------------------------- #
def format_reference(item: Item, style: str = "apa") -> str:
    """Format one item in the given style, one of the keys of STYLES."""
    return _formatter(style)(item)


def _formatter(style: str):
    formatters = {
        "apa": format_apa, "mla": format_mla, "chicago": format_chicago,
        "harvard": format_harvard, "ieee": format_ieee,
    }
    key = style.strip().lower()
    if key not in formatters:
        raise ValueError(f"Unknown citation style: {style!r} (use one of {', '.join(formatters)})")
    return formatters[key]


def format_intext(item: Item, style: str) -> tuple[str, str]:
    """Return (parenthetical, narrative) in-text citations for MLA, Chicago or Harvard."""
    creators, _ = _primary_creators(item)
    names = [_surname(c) for c in creators]
    if not names:
        title = _title(item)
        who = title if _kind(item) == BOOK else f'"{title}"'
    elif len(names) == 1:
        who = names[0]
    elif len(names) == 2:
        who = f"{names[0]} and {names[1]}"
    elif len(names) == 3 and style != "mla":
        who = (f"{names[0]}, {names[1]}, and {names[2]}" if style == "chicago"
               else f"{names[0]}, {names[1]} and {names[2]}")
    else:
        who = f"{names[0]} et al."
    if style == "mla":
        return f"({who})", who
    if style == "chicago":
        year = _year_text(item, "n.d.")
        return f"({who} {year})", f"{who} ({year})"
    if style == "harvard":
        year = _year_text(item, "no date")
        return f"({who}, {year})", f"{who} ({year})"
    raise ValueError(f"No author-date citation for style {style!r}")


# --------------------------------------------------------------------------- #
# Whole bibliography (optional helper for the UI)
# --------------------------------------------------------------------------- #
def _sort_text(text: str) -> str:
    """Accent-insensitive sort key, so 'Şahin' sorts with S and 'Öztürk' with O."""
    text = text.replace("ı", "i").replace("İ", "I")
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).casefold()


def _apa_sort_key(item: Item) -> tuple[str, int, str]:
    creators, _ = _primary_creators(item)
    lead = _apa_name(creators[0]) if creators else _title(item)
    year = parse_date(field_text(item, "date"))[0] or 0
    return _sort_text(lead), year, _sort_text(_title(item))


def format_bibliography(items: Iterable[Item], style: str = "apa") -> str:
    """Format many items: IEEE numbered [1], [2], ..., other styles sorted alphabetically."""
    items = list(items)
    format_one = _formatter(style)
    if format_one is format_ieee:
        return "\n".join(f"[{n}] {format_ieee(i)}" for n, i in enumerate(items, start=1))
    return "\n".join(format_one(i) for i in sorted(items, key=_apa_sort_key))
