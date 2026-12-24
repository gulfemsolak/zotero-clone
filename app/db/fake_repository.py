"""In-memory fake of app/db/repository.py.

Same function names, signatures and behaviour as the real repository (see the
docstrings there), stored in plain dicts. Use it to develop and test before the
real database exists. Data is lost when the program exits.

Extra functions, not part of the contract: connect(), reset() and
seed_sample_data(). They exist in both repositories so main.py and the tests
can switch between them.
"""

from __future__ import annotations

import copy
import sys

from app.db import sample_data
from app.db.repository import DEFAULT_DB_PATH
from app.db.text_search import fold_for_search
from app.models import Attachment, Collection, Item, Note

_items: dict[int, Item] = {}
_trashed: set[int] = set()
_collections: dict[int, Collection] = {}
_memberships: set[tuple[int, int]] = set()  # (item_id, collection_id)
_notes: dict[int, Note] = {}
_attachments: dict[int, Attachment] = {}
_next_id: dict[str, int] = {}


def connect(path: str = DEFAULT_DB_PATH) -> None:
    """Does nothing: the fake keeps its data in memory. See repository.connect."""


def reset() -> None:
    """Remove all data. Call this at the start of every test."""
    _items.clear()
    _trashed.clear()
    _collections.clear()
    _memberships.clear()
    _notes.clear()
    _attachments.clear()
    _next_id.clear()


def _new_id(kind: str) -> int:
    _next_id[kind] = _next_id.get(kind, 0) + 1
    return _next_id[kind]


def _require(table: dict, key: int | None, what: str) -> None:
    if key not in table:
        raise KeyError(f"{what} {key} does not exist")


def _normalize_isbn(isbn: str) -> str:
    return isbn.replace("-", "").replace(" ", "")


def _matches_search(item: Item, search: str) -> bool:
    needle = fold_for_search(search)
    fields = [item.title, item.publication]
    for creator in item.creators:
        fields += [creator.first_name, creator.last_name]
    return any(needle in fold_for_search(value) for value in fields)


# --- Items -----------------------------------------------------------------


def add_item(item: Item) -> int:
    """Save a new item and return its id. See repository.add_item."""
    item.id = _new_id("item")
    _items[item.id] = copy.deepcopy(item)
    return item.id


def get_item(item_id: int) -> Item | None:
    """Return the item with this id, or None. See repository.get_item."""
    item = _items.get(item_id)
    return copy.deepcopy(item) if item else None


def update_item(item: Item) -> None:
    """Overwrite a stored item. See repository.update_item."""
    _require(_items, item.id, "Item")
    _items[item.id] = copy.deepcopy(item)


def list_items(
    collection_id: int | None = None, tag: str | None = None, search: str = ""
) -> list[Item]:
    """Return non-trashed items matching the filters. See repository.list_items."""
    result = []
    for item_id in sorted(_items):
        item = _items[item_id]
        if item_id in _trashed:
            continue
        if collection_id is not None and (item_id, collection_id) not in _memberships:
            continue
        if tag is not None and tag not in item.tags:
            continue
        if search and not _matches_search(item, search):
            continue
        result.append(copy.deepcopy(item))
    return result


def find_by_doi(doi: str) -> Item | None:
    """Return a non-trashed item with this DOI. See repository.find_by_doi."""
    if not doi:
        return None
    for item in list_items():
        if item.doi.lower() == doi.lower():
            return item
    return None


def find_by_isbn(isbn: str) -> Item | None:
    """Return a non-trashed item with this ISBN. See repository.find_by_isbn."""
    wanted = _normalize_isbn(isbn)
    if not wanted:
        return None
    for item in list_items():
        if _normalize_isbn(item.isbn) == wanted:
            return item
    return None


# --- Trash -----------------------------------------------------------------


def delete_item(item_id: int) -> None:
    """Move an item to the trash. See repository.delete_item."""
    _require(_items, item_id, "Item")
    _trashed.add(item_id)


def restore_item(item_id: int) -> None:
    """Take an item out of the trash. See repository.restore_item."""
    _require(_items, item_id, "Item")
    _trashed.discard(item_id)

def permanently_delete_item(item_id: int) -> None:
    """Permanently delete a single item and its data. See repository.permanently_delete_item."""
    _require(_items, item_id, "Item")
    _trashed.discard(item_id)
    del _items[item_id]
    for note_id in [n.id for n in _notes.values() if n.item_id == item_id]:
        del _notes[note_id]
    for att_id in [a.id for a in _attachments.values() if a.item_id == item_id]:
        del _attachments[att_id]
    _memberships.difference_update({m for m in _memberships if m[0] == item_id})

def list_trash() -> list[Item]:
    """Return all trashed items. See repository.list_trash."""
    return [copy.deepcopy(_items[i]) for i in sorted(_trashed)]


def empty_trash() -> None:
    """Permanently delete trashed items and their data. See repository.empty_trash."""
    for item_id in list(_trashed):
        del _items[item_id]
        for note_id in [n.id for n in _notes.values() if n.item_id == item_id]:
            del _notes[note_id]
        for att_id in [a.id for a in _attachments.values() if a.item_id == item_id]:
            del _attachments[att_id]
        _memberships.difference_update({m for m in _memberships if m[0] == item_id})
    _trashed.clear()


# --- Collections -----------------------------------------------------------


def add_collection(collection: Collection) -> int:
    """Save a new collection and return its id. See repository.add_collection."""
    if collection.parent_id is not None:
        _require(_collections, collection.parent_id, "Collection")
    collection.id = _new_id("collection")
    _collections[collection.id] = copy.deepcopy(collection)
    return collection.id


def list_collections() -> list[Collection]:
    """Return all collections. See repository.list_collections."""
    return [copy.deepcopy(_collections[i]) for i in sorted(_collections)]


def rename_collection(collection_id: int, name: str) -> None:
    """Rename a collection. See repository.rename_collection."""
    _require(_collections, collection_id, "Collection")
    _collections[collection_id].name = name


def delete_collection(collection_id: int) -> None:
    """Delete a collection and its subcollections, keeping items.
    See repository.delete_collection."""
    _require(_collections, collection_id, "Collection")
    to_delete = {collection_id}
    changed = True
    while changed:
        children = {c.id for c in _collections.values() if c.parent_id in to_delete}
        changed = not children <= to_delete
        to_delete |= children
    for cid in to_delete:
        del _collections[cid]
    _memberships.difference_update({m for m in _memberships if m[1] in to_delete})


def add_item_to_collection(item_id: int, collection_id: int) -> None:
    """Put an item in a collection. See repository.add_item_to_collection."""
    _require(_items, item_id, "Item")
    _require(_collections, collection_id, "Collection")
    _memberships.add((item_id, collection_id))


def remove_item_from_collection(item_id: int, collection_id: int) -> None:
    """Remove an item from a collection. See repository.remove_item_from_collection."""
    _memberships.discard((item_id, collection_id))


# --- Tags ------------------------------------------------------------------


def list_tags() -> list[str]:
    """Return all distinct tags of non-trashed items. See repository.list_tags."""
    return sorted({tag for item in list_items() for tag in item.tags})


# --- Notes -----------------------------------------------------------------


def add_note(note: Note) -> int:
    """Save a new note and return its id. See repository.add_note."""
    _require(_items, note.item_id, "Item")
    note.id = _new_id("note")
    _notes[note.id] = copy.deepcopy(note)
    return note.id


def list_notes(item_id: int) -> list[Note]:
    """Return the notes of an item. See repository.list_notes."""
    return [copy.deepcopy(n) for _, n in sorted(_notes.items()) if n.item_id == item_id]


def update_note(note: Note) -> None:
    """Overwrite a note's content. See repository.update_note."""
    _require(_notes, note.id, "Note")
    _notes[note.id].content = note.content


def delete_note(note_id: int) -> None:
    """Permanently delete a note. See repository.delete_note."""
    _require(_notes, note_id, "Note")
    del _notes[note_id]


# --- Attachments -----------------------------------------------------------


def add_attachment(attachment: Attachment) -> int:
    """Save a new attachment record and return its id. See repository.add_attachment."""
    _require(_items, attachment.item_id, "Item")
    attachment.id = _new_id("attachment")
    _attachments[attachment.id] = copy.deepcopy(attachment)
    return attachment.id


def list_attachments(item_id: int) -> list[Attachment]:
    """Return the attachments of an item. See repository.list_attachments."""
    return [
        copy.deepcopy(a) for _, a in sorted(_attachments.items()) if a.item_id == item_id
    ]


def delete_attachment(attachment_id: int) -> None:
    """Delete an attachment record. See repository.delete_attachment."""
    _require(_attachments, attachment_id, "Attachment")
    del _attachments[attachment_id]


# --- Sample data -----------------------------------------------------------
# --- Sample data -----------------------------------------------------------


def seed_sample_data() -> None:
    """Replace all data with ~8 realistic items, nested collections, tags and notes."""
    reset()
    sample_data.load(sys.modules[__name__])
