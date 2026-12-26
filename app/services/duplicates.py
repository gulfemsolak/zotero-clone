"""Find and merge duplicate items.

Rules, from strongest to weakest:
1. Same DOI or same ISBN: duplicate. An item without a DOI whose URL is a
   DOI link (https://doi.org/10...) counts as having that DOI.
2. Both have a DOI (or both an ISBN) but different ones: NOT a duplicate,
   e.g. two editions of a book with similar titles.
3. Otherwise: titles at least 90% similar AND (same year OR same first
   author last name).

`repo` is passed in (see README section 7), so the same code works with the
fake and the real database.
"""

from __future__ import annotations

import re
from dataclasses import fields
from difflib import SequenceMatcher

from app.models import Attachment, Item, Note
from app.services.identifiers import normalize_doi, normalize_isbn

TITLE_SIMILARITY = 0.9


def normalize_title(title: str) -> str:
    """Lowercase, drop punctuation and extra spaces: "Deep-Learning!" -> "deeplearning"."""
    without_punctuation = re.sub(r"[^\w\s]", "", title.lower())
    return " ".join(without_punctuation.split())


def title_similarity(a: str, b: str) -> float:
    """Return 0.0-1.0; SequenceMatcher tolerates small typos and word changes."""
    return SequenceMatcher(None, normalize_title(a), normalize_title(b)).ratio()


def is_duplicate(a: Item, b: Item) -> bool:
    """Apply the three rules from the module docstring to two items."""
    doi_a, doi_b = doi_for_comparison(a), doi_for_comparison(b)
    if doi_a and doi_b:
        return doi_a == doi_b
    isbn_a, isbn_b = _clean_isbn(a.isbn), _clean_isbn(b.isbn)
    if isbn_a and isbn_b:
        return isbn_a == isbn_b
    if title_similarity(a.title, b.title) < TITLE_SIMILARITY:
        return False
    same_year = bool(extract_year(a.date)) and extract_year(a.date) == extract_year(b.date)
    same_author = bool(_first_author(a)) and _first_author(a) == _first_author(b)
    return same_year or same_author


def find_duplicate(item: Item, repo) -> Item | None:
    """Return an item already in the library that duplicates `item`, or None.

    Call this before repo.add_item(item).
    """
    # The repository can look identifiers up directly, which is the quick case.
    doi = doi_for_comparison(item)
    if doi:
        match = repo.find_by_doi(doi)
        if match and match.id != item.id:
            return match
    if item.isbn:
        match = repo.find_by_isbn(item.isbn)
        if match and match.id != item.id:
            return match
    for other in repo.list_items():
        if other.id != item.id and is_duplicate(item, other):
            return other
    return None


def find_all_duplicates(repo) -> list[list[Item]]:
    """Return groups of 2+ items that are duplicates of each other.

    Compares every pair, which is fine for a personal library of a few
    thousand items and keeps the code easy to follow.
    """
    items = repo.list_items()
    groups = []
    grouped_ids = set()
    for index, item in enumerate(items):
        if item.id in grouped_ids:
            continue
        group = [item] + [
            other for other in items[index + 1:]
            if other.id not in grouped_ids and is_duplicate(item, other)
        ]
        if len(group) > 1:
            groups.append(group)
            grouped_ids.update(member.id for member in group)
    return groups


def merge_items(keep_id: int, remove_id: int, repo) -> Item:
    """Merge two items: fill gaps in the kept one, then trash the other.

    - Every empty text field of the kept item is filled from the other item.
    - Creators are copied only if the kept item has none.
    - Tags are combined without repeats.
    - Relations of the other item are copied to the kept one.
    - Notes and attachments of the other item move to the kept one (an
      attachment whose file the kept item already has is not added twice).
    The removed item goes to the trash, so its fields can still be seen or
    restored there; its notes and attachments now belong to the kept item.
    Raises KeyError if either id does not exist.
    """
    keep = repo.get_item(keep_id)
    other = repo.get_item(remove_id)
    if keep is None or other is None:
        raise KeyError(f"Item {keep_id if keep is None else remove_id} does not exist")

    for field in fields(Item):
        value = getattr(keep, field.name)
        if isinstance(value, str) and not value.strip():
            setattr(keep, field.name, getattr(other, field.name))
    if not keep.creators:
        keep.creators = other.creators
    keep.tags = keep.tags + [tag for tag in other.tags if tag not in keep.tags]

    repo.update_item(keep)
    _move_notes_and_attachments(remove_id, keep_id, repo)
    for related in repo.list_related(remove_id):
        if related.id != keep_id:
            repo.add_relation(keep_id, related.id)
    repo.delete_item(remove_id)
    return keep


def _move_notes_and_attachments(from_id: int, to_id: int, repo) -> None:
    """Move notes and attachments from one item to another, before the first
    goes to the trash.

    Without this, "Empty Trash" after a merge would delete them for good.
    The repository has no "change item_id" function, so moving means: add a
    copy to the kept item, then delete the original. They are moved, not just
    copied, so restoring the trashed item never shows the same note twice.
    """
    for note in repo.list_notes(from_id):
        repo.add_note(Note(to_id, note.content))
        repo.delete_note(note.id)

    # Both items may point to the same PDF file (e.g. the same PDF imported
    # twice). Paths are stored normalized (see attachments.to_stored_path),
    # so comparing the strings is enough to skip such a second record.
    kept_paths = {attachment.file_path for attachment in repo.list_attachments(to_id)}
    for attachment in repo.list_attachments(from_id):
        if attachment.file_path not in kept_paths:
            repo.add_attachment(Attachment(to_id, attachment.file_path, attachment.title))
            kept_paths.add(attachment.file_path)
        # Delete the old record either way; the file on disk is untouched.
        repo.delete_attachment(attachment.id)


def doi_for_comparison(item: Item) -> str:
    """The item's DOI, else the DOI in its URL, lowercase; "" if neither.

    Only used to compare items: the stored item is not changed.
    """
    return item.doi.strip().lower() or normalize_doi(item.url)


def _clean_isbn(isbn: str) -> str:
    # Converting ISBN-10 to ISBN-13 lets "0-262-03561-8" match "9780262035613".
    return normalize_isbn(isbn) or isbn.replace("-", "").replace(" ", "")


# A 4-digit year 1900-2099 not glued to other digits, so it is found in
# "2015", "2015-05-27", "27.05.2015" and "27/05/2015" alike.
_YEAR_IN_DATE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")


def extract_year(date: str | None) -> str:
    """Return the year in a date string ("27.05.2015" -> "2015"), or ""."""
    match = _YEAR_IN_DATE.search(date or "")
    return match.group(1) if match else ""


def _first_author(item: Item) -> str:
    return item.creators[0].last_name.strip().lower() if item.creators else ""
