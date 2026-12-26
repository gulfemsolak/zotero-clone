"""Shared data models: the contract between all modules.

These are plain dataclasses with no database logic. Every module passes these
objects around. Do not change existing fields without agreeing with the team;
adding a new optional field with a default value is OK after telling the team.
"""

from __future__ import annotations

from dataclasses import dataclass, field

ITEM_TYPES: tuple[str, ...] = (
    "journalArticle", "book", "webpage", "thesis", "conferencePaper", "bookSection",
)
CREATOR_ROLES: tuple[str, ...] = ("author", "editor")


@dataclass
class Creator:
    """A person who created an item."""

    last_name: str
    first_name: str = ""
    role: str = "author"  # "author" | "editor"


@dataclass
class Item:
    """A bibliographic item (article, book, web page, thesis, paper or chapter)."""

    item_type: str  # one of ITEM_TYPES
    title: str
    creators: list[Creator] = field(default_factory=list)
    date: str = ""
    # "publication" = journal name for articles, website name for web pages,
    # proceedings title for conference papers, book title for book sections.
    publication: str = ""
    volume: str = ""
    issue: str = ""
    pages: str = ""
    publisher: str = ""
    place: str = ""
    university: str = ""  # theses only
    thesis_type: str = ""  # theses only, e.g. "PhD thesis"
    doi: str = ""
    isbn: str = ""
    url: str = ""
    access_date: str = ""  # web pages, e.g. "2026-12-16"
    abstract: str = ""
    extra: str = ""
    tags: list[str] = field(default_factory=list)
    id: int | None = None  # None until saved
    # Set by the repository, e.g. "2026-12-26T14:05:09". Not part of the
    # bibliographic data, so two items may be equal with different dates.
    date_added: str = field(default="", compare=False)


@dataclass
class Collection:
    """A folder of items. parent_id makes collections nested."""

    name: str
    parent_id: int | None = None
    id: int | None = None


@dataclass
class Note:
    """A note on an item, or a standalone note when item_id is None.

    content is plain text or, for a formatted note, the HTML written by
    app/services/note_format.py. Use note_format.plain_text() to read it.
    """

    item_id: int | None
    content: str
    id: int | None = None


@dataclass
class Attachment:
    """A file (usually a PDF) attached to an item."""

    item_id: int
    file_path: str
    title: str = ""
    id: int | None = None


@dataclass
class SavedSearch:
    """A search kept in the sidebar; it is run again every time it is opened."""

    name: str
    query: str  # same syntax as the search box, e.g. "author:smith year:>2010"
    item_type: str = ""  # one of ITEM_TYPES, or "" for all types
    id: int | None = None
