"""Real database repository (SQLite). Owned by Task 1.

This file is the shared contract. Every other module talks to the database
only through these functions. Task 1 implements the bodies and may add new
functions, but must not rename or change the signatures of the existing ones.

app/db/fake_repository.py implements the same functions in memory; its
behaviour must stay identical to the docstrings below.

General rules:
- Functions that take an id of something that does not exist raise KeyError.
- Returned objects are copies: changing them does not change stored data
  until you call the matching update_* function.
- add_* functions store the object, set its .id, and return the new id.
"""

from __future__ import annotations

from app.models import Attachment, Collection, Item, Note

# --- Items -----------------------------------------------------------------


def add_item(item: Item) -> int:
    """Save a new item (including its creators and tags) and return its id.

    item.id is ignored on input and set to the new id.
    """
    raise NotImplementedError("Task 1")


def get_item(item_id: int) -> Item | None:
    """Return the item with this id (even if it is in the trash), or None."""
    raise NotImplementedError("Task 1")


def update_item(item: Item) -> None:
    """Overwrite the stored item with item.id, including creators and tags.

    Raises KeyError if item.id does not exist.
    """
    raise NotImplementedError("Task 1")


def list_items(
    collection_id: int | None = None, tag: str | None = None, search: str = ""
) -> list[Item]:
    """Return items that are not in the trash, ordered by id.

    Filters are combined (AND):
    - collection_id: only items directly in that collection (not subcollections).
    - tag: only items that have exactly this tag.
    - search: case-insensitive substring match against the title, creator
      first/last names and publication. Empty string means no search filter.
    """
    raise NotImplementedError("Task 1")


def find_by_doi(doi: str) -> Item | None:
    """Return a non-trashed item with this DOI (case-insensitive), or None."""
    raise NotImplementedError("Task 1")


def find_by_isbn(isbn: str) -> Item | None:
    """Return a non-trashed item with this ISBN, or None.

    Comparison ignores hyphens and spaces ("978-0-13-110362-7" == "9780131103627").
    """
    raise NotImplementedError("Task 1")


# --- Trash -----------------------------------------------------------------


def delete_item(item_id: int) -> None:
    """Move an item to the trash. It keeps its notes, attachments and collections.

    Raises KeyError if the item does not exist.
    """
    raise NotImplementedError("Task 1")


def restore_item(item_id: int) -> None:
    """Take an item out of the trash. Raises KeyError if the item does not exist."""
    raise NotImplementedError("Task 1")


def list_trash() -> list[Item]:
    """Return all items in the trash, ordered by id."""
    raise NotImplementedError("Task 1")


def empty_trash() -> None:
    """Permanently delete all trashed items with their notes, attachments
    and collection memberships."""
    raise NotImplementedError("Task 1")


# --- Collections -----------------------------------------------------------


def add_collection(collection: Collection) -> int:
    """Save a new collection and return its id.

    Raises KeyError if collection.parent_id is set but does not exist.
    """
    raise NotImplementedError("Task 1")


def list_collections() -> list[Collection]:
    """Return all collections (all nesting levels), ordered by id.

    Build the tree yourself using parent_id.
    """
    raise NotImplementedError("Task 1")


def rename_collection(collection_id: int, name: str) -> None:
    """Rename a collection. Raises KeyError if it does not exist."""
    raise NotImplementedError("Task 1")


def delete_collection(collection_id: int) -> None:
    """Delete a collection and all its subcollections.

    Items are NOT deleted; they are only removed from these collections.
    Raises KeyError if the collection does not exist.
    """
    raise NotImplementedError("Task 1")


def add_item_to_collection(item_id: int, collection_id: int) -> None:
    """Put an item in a collection. Adding it twice has no effect.

    Raises KeyError if the item or collection does not exist.
    """
    raise NotImplementedError("Task 1")


def remove_item_from_collection(item_id: int, collection_id: int) -> None:
    """Remove an item from a collection. Does nothing if it was not in it."""
    raise NotImplementedError("Task 1")


# --- Tags ------------------------------------------------------------------
# Tags are saved through Item.tags in add_item / update_item.


def list_tags() -> list[str]:
    """Return all distinct tags used by non-trashed items, sorted alphabetically."""
    raise NotImplementedError("Task 1")


# --- Notes -----------------------------------------------------------------


def add_note(note: Note) -> int:
    """Save a new note and return its id. Raises KeyError if note.item_id does not exist."""
    raise NotImplementedError("Task 1")


def list_notes(item_id: int) -> list[Note]:
    """Return the notes of an item, ordered by id."""
    raise NotImplementedError("Task 1")


def update_note(note: Note) -> None:
    """Overwrite the content of the note with note.id. Raises KeyError if it does not exist."""
    raise NotImplementedError("Task 1")


def delete_note(note_id: int) -> None:
    """Permanently delete a note. Raises KeyError if it does not exist."""
    raise NotImplementedError("Task 1")


# --- Attachments -----------------------------------------------------------


def add_attachment(attachment: Attachment) -> int:
    """Save a new attachment record and return its id.

    Only the path is stored; the file itself is not copied.
    Raises KeyError if attachment.item_id does not exist.
    """
    raise NotImplementedError("Task 1")


def list_attachments(item_id: int) -> list[Attachment]:
    """Return the attachments of an item, ordered by id."""
    raise NotImplementedError("Task 1")


def delete_attachment(attachment_id: int) -> None:
    """Delete an attachment record (not the file on disk). Raises KeyError if it does not exist."""
    raise NotImplementedError("Task 1")
