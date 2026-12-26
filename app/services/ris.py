"""RIS import and export, the format most library databases offer besides BibTeX.

A RIS file is a list of lines such as "TI  - Deep learning". Every record
starts with TY (its type) and ends with ER. Pure functions: no wx, no database.
"""

from __future__ import annotations

import re

from app.models import Creator, Item
from app.services.bibliography import (
    BOOK,
    BOOK_SECTION,
    CONFERENCE_PAPER,
    JOURNAL_ARTICLE,
    THESIS,
    WEB_PAGE,
    normalize_doi,
    normalize_item_type,
    parse_date,
)

# "TI  - text". Some programs leave out one space, or everything after "ER  -".
_LINE = re.compile(r"^([A-Z][A-Z0-9])\s{1,2}-(?:\s(.*))?$")

_IMPORT_TYPES = {
    "JOUR": JOURNAL_ARTICLE, "JFULL": JOURNAL_ARTICLE, "MGZN": JOURNAL_ARTICLE,
    "NEWS": JOURNAL_ARTICLE, "INPR": JOURNAL_ARTICLE, "EJOUR": JOURNAL_ARTICLE,
    "BOOK": BOOK, "EBOOK": BOOK, "EDBOOK": BOOK, "RPRT": BOOK,
    "CHAP": BOOK_SECTION, "ECHAP": BOOK_SECTION,
    "CONF": CONFERENCE_PAPER, "CPAPER": CONFERENCE_PAPER,
    "THES": THESIS,
    "ELEC": WEB_PAGE, "WEB": WEB_PAGE, "BLOG": WEB_PAGE,
}
_EXPORT_TYPES = {
    JOURNAL_ARTICLE: "JOUR", BOOK: "BOOK", BOOK_SECTION: "CHAP",
    CONFERENCE_PAPER: "CPAPER", THESIS: "THES", WEB_PAGE: "ELEC",
}


def import_ris(text: str) -> list[Item]:
    """Parse RIS text into new (unsaved, id=None) Items.

    Unknown tags are ignored and records of an unknown type become web pages
    (if they have a URL) or books. Text without any record gives [].
    """
    return [_record_to_item(record) for record in _read_records(text.lstrip("\ufeff"))]


def _read_records(text: str) -> list[dict[str, list[str]]]:
    records: list[dict[str, list[str]]] = []
    record: dict[str, list[str]] | None = None
    last_tag = ""
    for line in text.splitlines():
        match = _LINE.match(line.rstrip())
        if match is None:
            # A long abstract may continue on the next line without a tag.
            if record is not None and last_tag and line.strip():
                record[last_tag][-1] += "\n" + line.strip()
            continue
        tag, value = match.group(1), (match.group(2) or "").strip()
        if tag == "TY":
            record = {"TY": [value.upper()]}
            records.append(record)
        elif tag == "ER":
            record = None
        elif record is not None:
            record.setdefault(tag, []).append(value)
            last_tag = tag
            continue
        last_tag = ""
    return records


def _record_to_item(record: dict[str, list[str]]) -> Item:
    def first(*tags: str) -> str:
        return next((v for tag in tags for v in record.get(tag, []) if v), "")

    url = first("UR", "L2", "LK")
    item_type = _IMPORT_TYPES.get(first("TY"), WEB_PAGE if url else BOOK)
    # ED always means editor. A2 does too, except in theses (the advisor).
    editors = record.get("ED", []) + (record.get("A2", []) if item_type != THESIS else [])
    creators = [_creator(name, "author") for name in record.get("AU", []) + record.get("A1", [])]
    creators += [_creator(name, "editor") for name in editors]

    start, end = first("SP"), first("EP")
    number = first("SN")  # holds an ISBN for books, but an ISSN for journals
    extra = [value for tag in ("N1", "RN") for value in record.get(tag, []) if value]
    publication = first("T2", "JO", "JF", "BT", "JA", "J2") if item_type != THESIS else ""
    if item_type == JOURNAL_ARTICLE and number:
        extra.append(f"ISSN: {number}")
    return Item(
        item_type=item_type,
        title=first("TI", "T1", "CT") or (first("BT") if item_type == BOOK else ""),
        creators=[c for c in creators if c.last_name or c.first_name],
        date=_date(first("DA", "PY", "Y1")) or _date(first("PY", "Y1")),
        publication=publication,
        volume=first("VL"),
        issue=first("IS"),
        pages=f"{start}-{end}" if start and end and "-" not in start else start,
        publisher=first("PB") if item_type != THESIS else "",
        place=first("CY", "PP"),
        university=first("PB") if item_type == THESIS else "",
        thesis_type=first("M3") if item_type == THESIS else "",
        doi=normalize_doi(first("DO")),
        isbn=number if item_type != JOURNAL_ARTICLE else "",
        url=url,
        access_date=_date(first("Y2")),
        abstract=first("AB", "N2"),
        extra="\n".join(extra),
        tags=list(dict.fromkeys(v for v in record.get("KW", []) if v)),
    )


def _creator(name: str, role: str) -> Creator:
    """RIS names are written "Last, First, Suffix"."""
    if "," in name:
        last, _, first = name.partition(",")
        return Creator(last.strip(), " ".join(first.replace(",", " ").split()), role)
    first, _, last = name.strip().rpartition(" ")
    return Creator(last, first, role)


def _date(value: str) -> str:
    """RIS dates are "2015/05/28/" with empty parts allowed: "2015///"."""
    parts = [part.strip() for part in value.split("/")[:3]]
    if not re.fullmatch(r"\d{4}", parts[0]):
        return value.strip(" /")
    numbers = []
    for part in parts[1:]:
        if not part.isdigit():
            break
        numbers.append(f"{int(part):02d}")
    return "-".join([parts[0]] + numbers)


def export_ris(items: list[Item]) -> str:
    """Write items as RIS text."""
    return "\n".join(_item_to_record(item) for item in items)


def _item_to_record(item: Item) -> str:
    kind = normalize_item_type(item.item_type)
    lines = [f"TY  - {_EXPORT_TYPES.get(kind, 'GEN')}"]

    def add(tag: str, value: str) -> None:
        value = " ".join((value or "").split())  # a line break would end the field
        if value:
            lines.append(f"{tag}  - {value}")

    add("TI", item.title)
    for creator in item.creators:
        name = ", ".join(x for x in (creator.last_name.strip(), creator.first_name.strip()) if x)
        add("AU" if creator.role != "editor" else "ED", name)
    year, month, day = parse_date(item.date)
    if year is not None:
        add("PY", str(year))
        if month:
            add("DA", f"{year}/{month:02d}/" + (f"{day:02d}/" if day else "/"))
    else:
        add("DA", item.date)
    add("T2", item.publication)
    add("VL", item.volume)
    add("IS", item.issue)
    start, _, end = re.sub(r"\s*(?:--|–|—|-)\s*", "-", item.pages.strip()).partition("-")
    if "-" in end or "," in item.pages:  # "A-1-A-9" or "3-5, 9": keep it as it is
        start, end = item.pages, ""
    add("SP", start)
    add("EP", end)
    add("PB", item.university if kind == THESIS else item.publisher)
    add("CY", item.place)
    if kind == THESIS:
        add("M3", item.thesis_type)
    add("DO", normalize_doi(item.doi))
    add("SN", item.isbn)
    add("UR", item.url)
    year, month, day = parse_date(item.access_date)
    if year and month and day:
        add("Y2", f"{year}/{month:02d}/{day:02d}/")
    add("AB", item.abstract)
    for line in item.extra.splitlines():
        add("N1", line)
    for tag in item.tags:
        add("KW", tag)
    lines.append("ER  - ")
    return "\n".join(lines) + "\n"
