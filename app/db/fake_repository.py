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
from datetime import datetime

from app.db import sample_data
from app.db.repository import DEFAULT_DB_PATH
from app.db.text_search import fold_for_search
from app.models import Attachment, Collection, Item, Note, SavedSearch

_items: dict[int, Item] = {}
_trashed: set[int] = set()
_collections: dict[int, Collection] = {}
_memberships: set[tuple[int, int]] = set()  # (item_id, collection_id)
_notes: dict[int, Note] = {}
_attachments: dict[int, Attachment] = {}
_saved_searches: dict[int, SavedSearch] = {}
_tag_colors: dict[str, str] = {}  # folded tag -> colour
_relations: set[tuple[int, int]] = set()  # (smaller id, larger id)
_attachment_texts: dict[int, str] = {}  # attachment id -> folded text
_next_id: dict[str, int] = {}

# Everything undo() can bring back (not the text index, like the real one).
_UNDO_STATE = (_items, _trashed, _collections, _memberships, _notes, _attachments,
               _saved_searches, _tag_colors, _relations)
_undo_enabled = False
_undo_base: tuple = ()  # the state after the last finished step
_undo_stack: list[tuple[str, tuple]] = []  # (label, state before the step)
_redo_stack: list[tuple[str, tuple]] = []  # (label, state after the step)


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
    _saved_searches.clear()
    _tag_colors.clear()
    _relations.clear()
    _attachment_texts.clear()
    _next_id.clear()
    if _undo_enabled:
        clear_undo()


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
    item.date_added = datetime.now().isoformat(timespec="seconds")
    _items[item.id] = copy.deepcopy(item)
    return item.id


def get_item(item_id: int) -> Item | None:
    """Return the item with this id, or None. See repository.get_item."""
    item = _items.get(item_id)
    return copy.deepcopy(item) if item else None


def update_item(item: Item) -> None:
    """Overwrite a stored item. See repository.update_item."""
    _require(_items, item.id, "Item")
    date_added = _items[item.id].date_added
    _items[item.id] = copy.deepcopy(item)
    _items[item.id].date_added = date_added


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
    _erase_item(item_id)


def _erase_item(item_id: int) -> None:
    del _items[item_id]
    for note_id in [n.id for n in _notes.values() if n.item_id == item_id]:
        del _notes[note_id]
    for att_id in [a.id for a in _attachments.values() if a.item_id == item_id]:
        delete_attachment(att_id)
    _memberships.difference_update({m for m in _memberships if m[0] == item_id})
    _relations.difference_update({r for r in _relations if item_id in r})


def list_trash() -> list[Item]:
    """Return all trashed items. See repository.list_trash."""
    return [copy.deepcopy(_items[i]) for i in sorted(_trashed)]


def empty_trash() -> None:
    """Permanently delete trashed items and their data. See repository.empty_trash."""
    for item_id in list(_trashed):
        _erase_item(item_id)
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


def move_collection(collection_id: int, parent_id: int | None) -> None:
    """Move a collection into another one. See repository.move_collection."""
    _require(_collections, collection_id, "Collection")
    if parent_id is not None:
        _require(_collections, parent_id, "Collection")
    ancestor = parent_id
    while ancestor is not None:
        if ancestor == collection_id:
            raise ValueError("A collection cannot be moved into itself")
        ancestor = _collections[ancestor].parent_id
    _collections[collection_id].parent_id = parent_id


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


def set_tag_color(tag: str, color: str | None) -> None:
    """Set or remove a tag's colour. See repository.set_tag_color."""
    key = fold_for_search(tag.strip())
    _tag_colors.pop(key, None)
    if color:
        _tag_colors[key] = color


def get_tag_colors() -> dict[str, str]:
    """Return {folded tag: colour}. See repository.get_tag_colors."""
    return dict(sorted(_tag_colors.items()))


# --- Saved searches --------------------------------------------------------


def add_saved_search(search: SavedSearch) -> int:
    """Save a new search and return its id. See repository.add_saved_search."""
    search.id = _new_id("saved_search")
    _saved_searches[search.id] = copy.deepcopy(search)
    return search.id


def list_saved_searches() -> list[SavedSearch]:
    """Return all saved searches. See repository.list_saved_searches."""
    return [copy.deepcopy(s) for _, s in sorted(_saved_searches.items())]


def update_saved_search(search: SavedSearch) -> None:
    """Overwrite a saved search. See repository.update_saved_search."""
    _require(_saved_searches, search.id, "Saved search")
    _saved_searches[search.id] = copy.deepcopy(search)


def delete_saved_search(search_id: int) -> None:
    """Delete a saved search. See repository.delete_saved_search."""
    _require(_saved_searches, search_id, "Saved search")
    del _saved_searches[search_id]


# --- Related items ---------------------------------------------------------


def add_relation(item_id: int, other_id: int) -> None:
    """Mark two items as related. See repository.add_relation."""
    _require(_items, item_id, "Item")
    _require(_items, other_id, "Item")
    if item_id == other_id:
        raise ValueError("An item cannot be related to itself")
    _relations.add((min(item_id, other_id), max(item_id, other_id)))


def remove_relation(item_id: int, other_id: int) -> None:
    """Remove a relation. See repository.remove_relation."""
    _relations.discard((min(item_id, other_id), max(item_id, other_id)))


def list_related(item_id: int) -> list[Item]:
    """Return the non-trashed related items. See repository.list_related."""
    related = {b if a == item_id else a for a, b in _relations if item_id in (a, b)}
    return [copy.deepcopy(_items[i]) for i in sorted(related - _trashed)]


# --- Notes -----------------------------------------------------------------


def add_note(note: Note) -> int:
    """Save a new note and return its id. See repository.add_note."""
    if note.item_id is not None:
        _require(_items, note.item_id, "Item")
    note.id = _new_id("note")
    _notes[note.id] = copy.deepcopy(note)
    return note.id


def list_notes(item_id: int) -> list[Note]:
    """Return the notes of an item. See repository.list_notes."""
    return [copy.deepcopy(n) for _, n in sorted(_notes.items()) if n.item_id == item_id]


def list_standalone_notes() -> list[Note]:
    """Return the notes that belong to no item. See repository.list_standalone_notes."""
    return [copy.deepcopy(n) for _, n in sorted(_notes.items()) if n.item_id is None]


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
    _attachment_texts.pop(attachment_id, None)


# --- Text inside PDFs ------------------------------------------------------


def set_attachment_text(attachment_id: int, text: str) -> None:
    """Store an attachment's text for searching. See repository.set_attachment_text."""
    _require(_attachments, attachment_id, "Attachment")
    _attachment_texts[attachment_id] = _fold_document(text)


def list_attachments_without_text() -> list[Attachment]:
    """Return the attachments not indexed yet. See repository.list_attachments_without_text."""
    return [copy.deepcopy(a) for i, a in sorted(_attachments.items()) if i not in _attachment_texts]


def find_items_by_attachment_text(search: str) -> set[int]:
    """Return the items whose files contain search. See
    repository.find_items_by_attachment_text."""
    needle = _fold_document(search)
    if not needle:
        return set()
    return {_attachments[i].item_id for i, text in _attachment_texts.items() if needle in text}


def _fold_document(text: str) -> str:
    return " ".join(fold_for_search(text).split())


# --- Undo ------------------------------------------------------------------
# The real repository logs single changes; here copying everything is enough.


def _copy_state() -> tuple:
    return copy.deepcopy(_UNDO_STATE)


def clear_undo() -> None:
    """Forget the undo history and record from now on. See repository.clear_undo."""
    global _undo_enabled, _undo_base
    _undo_enabled = True
    _undo_base = _copy_state()
    _undo_stack.clear()
    _redo_stack.clear()


def finish_undo_step(label: str) -> bool:
    """Make the changes since the last call one step. See repository.finish_undo_step."""
    global _undo_base
    if not _undo_enabled or _undo_base == _UNDO_STATE:
        return False
    _undo_stack.append((label, _undo_base))
    _redo_stack.clear()
    _undo_base = _copy_state()
    return True


def undo() -> str | None:
    """Reverse the last step and return its label. See repository.undo."""
    finish_undo_step("Change")
    return _swap_state(_undo_stack, _redo_stack)


def redo() -> str | None:
    """Do the last undone step again. See repository.redo."""
    finish_undo_step("Change")
    return _swap_state(_redo_stack, _undo_stack)


def undo_labels() -> tuple[str | None, str | None]:
    """Return the labels of the next undo and redo. See repository.undo_labels."""
    return (
        _undo_stack[-1][0] if _undo_stack else None,
        _redo_stack[-1][0] if _redo_stack else None,
    )


def _swap_state(source: list[tuple[str, tuple]], target: list[tuple[str, tuple]]) -> str | None:
    global _undo_base
    if not source:
        return None
    label, state = source.pop()
    target.append((label, _undo_base))
    for current, wanted in zip(_UNDO_STATE, copy.deepcopy(state)):
        current.clear()
        current.update(wanted)
    for attachment_id in set(_attachment_texts) - set(_attachments):
        del _attachment_texts[attachment_id]
    _undo_base = _copy_state()
    return label


# --- Sample data -----------------------------------------------------------


def seed_sample_data() -> None:
    """Replace all data with ~8 realistic items, nested collections, tags and notes."""
    reset()
    sample_data.load(sys.modules[__name__])
