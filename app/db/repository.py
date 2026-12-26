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

Extra functions, not part of the contract: connect(), reset() and
seed_sample_data(). The fake has them too.

Implementation notes:
- One module-level connection, opened on first use (or by connect()).
- Every write runs inside "with conn:", so a failure half-way rolls back.
- Values always go into SQL as ? parameters, never with f-strings.
- Items in the trash keep a row with deleted = 1 (soft delete).
"""

from __future__ import annotations

import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from app.db import sample_data
from app.db.text_search import fold_for_search
from app.models import Attachment, Collection, Creator, Item, Note, SavedSearch

# app/db/repository.py -> parents[2] is the project root. Like the attachments
# folder, the database lives in data/ there, whatever folder the app starts from.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = str(PROJECT_ROOT / "data" / "zotero.db")
SCHEMA_VERSION = 2

# Item fields stored as plain columns in the items table (all except
# creators, tags and id, which live in their own tables or are the key).
ITEM_COLUMNS: tuple[str, ...] = (
    "item_type", "title", "date", "publication", "volume", "issue", "pages",
    "publisher", "place", "university", "thesis_type", "doi", "isbn", "url",
    "access_date", "abstract", "extra",
)

# Tables that version 2 added to version 1 (see _upgrade_to_version_2).
SCHEMA_ADDED_IN_2 = """
-- Added in version 2 ------------------------------------------------------

CREATE TABLE saved_searches (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    name      TEXT NOT NULL,
    query     TEXT NOT NULL,
    item_type TEXT NOT NULL DEFAULT ''
);

-- tag is stored folded (see text_search.py): "Python" and "python" share a colour.
CREATE TABLE tag_colors (
    tag   TEXT PRIMARY KEY,
    color TEXT NOT NULL
);

-- One row per pair, the smaller id first.
CREATE TABLE item_relations (
    item_a INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    item_b INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    PRIMARY KEY (item_a, item_b),
    CHECK (item_a < item_b)
);

-- Text of the PDFs, folded for searching. It is only an index: it can be
-- rebuilt from the files at any time.
CREATE TABLE attachment_texts (
    attachment_id INTEGER PRIMARY KEY REFERENCES attachments(id) ON DELETE CASCADE,
    content       TEXT NOT NULL
);

CREATE INDEX idx_relations_b ON item_relations(item_b);
"""

# AUTOINCREMENT: ids are never reused after a delete (same as the fake).
SCHEMA = """
CREATE TABLE items (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    item_type     TEXT NOT NULL,
    title         TEXT NOT NULL,
    date          TEXT NOT NULL DEFAULT '',
    publication   TEXT NOT NULL DEFAULT '',
    volume        TEXT NOT NULL DEFAULT '',
    issue         TEXT NOT NULL DEFAULT '',
    pages         TEXT NOT NULL DEFAULT '',
    publisher     TEXT NOT NULL DEFAULT '',
    place         TEXT NOT NULL DEFAULT '',
    university    TEXT NOT NULL DEFAULT '',
    thesis_type   TEXT NOT NULL DEFAULT '',
    doi           TEXT NOT NULL DEFAULT '',
    isbn          TEXT NOT NULL DEFAULT '',
    url           TEXT NOT NULL DEFAULT '',
    access_date   TEXT NOT NULL DEFAULT '',
    abstract      TEXT NOT NULL DEFAULT '',
    extra         TEXT NOT NULL DEFAULT '',
    deleted       INTEGER NOT NULL DEFAULT 0,
    date_added    TEXT NOT NULL,
    date_modified TEXT NOT NULL
);

CREATE TABLE creators (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id    INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    position   INTEGER NOT NULL,
    last_name  TEXT NOT NULL,
    first_name TEXT NOT NULL DEFAULT '',
    role       TEXT NOT NULL DEFAULT 'author'
);

CREATE TABLE tags (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE item_tags (
    item_id  INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    tag_id   INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    PRIMARY KEY (item_id, position)
);

CREATE TABLE collections (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    name      TEXT NOT NULL,
    parent_id INTEGER REFERENCES collections(id) ON DELETE CASCADE
);

CREATE TABLE collection_items (
    item_id       INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    collection_id INTEGER NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
    PRIMARY KEY (item_id, collection_id)
);

-- item_id is NULL for standalone notes.
CREATE TABLE notes (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id INTEGER REFERENCES items(id) ON DELETE CASCADE,
    content TEXT NOT NULL
);

CREATE TABLE attachments (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id   INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    file_path TEXT NOT NULL,
    title     TEXT NOT NULL DEFAULT ''
);

CREATE INDEX idx_creators_item     ON creators(item_id);
CREATE INDEX idx_item_tags_tag     ON item_tags(tag_id);
CREATE INDEX idx_collection_items  ON collection_items(collection_id);
CREATE INDEX idx_collections_parent ON collections(parent_id);
CREATE INDEX idx_notes_item        ON notes(item_id);
CREATE INDEX idx_attachments_item  ON attachments(item_id);
""" + SCHEMA_ADDED_IN_2

_connection: sqlite3.Connection | None = None


# --- Connection ------------------------------------------------------------


def connect(path: str = DEFAULT_DB_PATH) -> None:
    """Open (and if needed create) the database file at path.

    Called automatically with DEFAULT_DB_PATH on first use. Call it yourself
    to use another file, or ":memory:" for a temporary database in tests.
    Closes any connection opened before.
    """
    global _connection, _undo_enabled
    _undo_enabled = False
    _undo_stack.clear()
    _redo_stack.clear()
    if _connection is not None:
        _connection.close()
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")  # off by default in SQLite!
    # SQL lower()/LIKE only handle ASCII. py_lower is Python's lower() (for DOIs);
    # py_fold is the search rule of app/db/text_search.py ("istanbul" finds "İstanbul").
    conn.create_function("py_lower", 1, _py_lower, deterministic=True)
    conn.create_function("py_fold", 1, _py_fold, deterministic=True)
    _create_or_upgrade_schema(conn, path)
    _connection = conn


def reset() -> None:
    """Delete all data (tables stay). Ids start again from 1."""
    conn = _db()
    with conn:
        for table in ("collection_items", "item_tags", "notes", "attachments",
                      "creators", "tags", "items", "collections",
                      "saved_searches", "tag_colors"):
            conn.execute(f"DELETE FROM {table}")  # fixed names, not user input
        conn.execute("DELETE FROM sqlite_sequence")
    if _undo_enabled:
        clear_undo()


def seed_sample_data() -> None:
    """Replace all data with ~8 realistic items, nested collections, tags and notes."""
    reset()
    sample_data.load(sys.modules[__name__])


# --- Items -----------------------------------------------------------------


def add_item(item: Item) -> int:
    """Save a new item (including its creators and tags) and return its id.

    item.id is ignored on input and set to the new id.
    """
    conn = _db()
    now = _now()
    with conn:
        cursor = conn.execute(
            f"INSERT INTO items ({', '.join(ITEM_COLUMNS)}, date_added, date_modified) "
            f"VALUES ({', '.join('?' * len(ITEM_COLUMNS))}, ?, ?)",
            [getattr(item, c) for c in ITEM_COLUMNS] + [now, now],
        )
        new_id = cursor.lastrowid
        _write_creators_and_tags(conn, new_id, item)
    item.id = new_id
    item.date_added = now
    return new_id


def get_item(item_id: int) -> Item | None:
    """Return the item with this id (even if it is in the trash), or None."""
    row = _db().execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    return _row_to_item(row) if row else None


def update_item(item: Item) -> None:
    """Overwrite the stored item with item.id, including creators and tags.

    item.date_added is ignored: the date an item was added never changes.
    Raises KeyError if item.id does not exist.
    """
    conn = _db()
    _require("items", item.id, "Item")
    with conn:
        conn.execute(
            f"UPDATE items SET {', '.join(c + ' = ?' for c in ITEM_COLUMNS)}, "
            "date_modified = ? WHERE id = ?",
            [getattr(item, c) for c in ITEM_COLUMNS] + [_now(), item.id],
        )
        conn.execute("DELETE FROM creators WHERE item_id = ?", (item.id,))
        conn.execute("DELETE FROM item_tags WHERE item_id = ?", (item.id,))
        _write_creators_and_tags(conn, item.id, item)
        _delete_unused_tags(conn)


def list_items(
    collection_id: int | None = None, tag: str | None = None, search: str = ""
) -> list[Item]:
    """Return items that are not in the trash, ordered by id.

    Filters are combined (AND):
    - collection_id: only items directly in that collection (not subcollections).
    - tag: only items that have exactly this tag.
    - search: case-insensitive substring match against the title, creator
      first/last names and publication. Turkish i forms and accent marks are
      ignored too (see app/db/text_search.py): "istanbul" finds "İstanbul".
      Empty string means no search filter.
    """
    conditions = ["i.deleted = 0"]
    params: list = []
    if collection_id is not None:
        conditions.append(
            "EXISTS (SELECT 1 FROM collection_items ci "
            "WHERE ci.item_id = i.id AND ci.collection_id = ?)"
        )
        params.append(collection_id)
    if tag is not None:
        conditions.append(
            "EXISTS (SELECT 1 FROM item_tags it JOIN tags t ON t.id = it.tag_id "
            "WHERE it.item_id = i.id AND t.name = ?)"
        )
        params.append(tag)
    if search:
        # instr() instead of LIKE: "%" or "_" typed by the user are just text.
        conditions.append(
            "(instr(py_fold(i.title), ?) > 0"
            " OR instr(py_fold(i.publication), ?) > 0"
            " OR EXISTS (SELECT 1 FROM creators c WHERE c.item_id = i.id"
            " AND (instr(py_fold(c.first_name), ?) > 0"
            " OR instr(py_fold(c.last_name), ?) > 0)))"
        )
        params += [fold_for_search(search)] * 4
    rows = _db().execute(
        f"SELECT i.* FROM items i WHERE {' AND '.join(conditions)} ORDER BY i.id",
        params,
    ).fetchall()
    return [_row_to_item(row) for row in rows]


def find_by_doi(doi: str) -> Item | None:
    """Return a non-trashed item with this DOI (case-insensitive), or None."""
    if not doi:
        return None
    row = _db().execute(
        "SELECT * FROM items WHERE deleted = 0 AND py_lower(doi) = ? ORDER BY id LIMIT 1",
        (doi.lower(),),
    ).fetchone()
    return _row_to_item(row) if row else None


def find_by_isbn(isbn: str) -> Item | None:
    """Return a non-trashed item with this ISBN, or None.

    Comparison ignores hyphens and spaces ("978-0-13-110362-7" == "9780131103627").
    """
    wanted = _normalize_isbn(isbn)
    if not wanted:
        return None
    row = _db().execute(
        "SELECT * FROM items WHERE deleted = 0 "
        "AND replace(replace(isbn, '-', ''), ' ', '') = ? ORDER BY id LIMIT 1",
        (wanted,),
    ).fetchone()
    return _row_to_item(row) if row else None


# --- Trash -----------------------------------------------------------------


def delete_item(item_id: int) -> None:
    """Move an item to the trash. It keeps its notes, attachments and collections.

    Raises KeyError if the item does not exist.
    """
    _set_deleted(item_id, True)


def restore_item(item_id: int) -> None:
    """Take an item out of the trash. Raises KeyError if the item does not exist."""
    _set_deleted(item_id, False)


def list_trash() -> list[Item]:
    """Return all items in the trash, ordered by id."""
    rows = _db().execute("SELECT * FROM items WHERE deleted = 1 ORDER BY id").fetchall()
    return [_row_to_item(row) for row in rows]


def empty_trash() -> None:
    """Permanently delete all trashed items with their notes, attachments
    and collection memberships."""
    conn = _db()
    with conn:
        # ON DELETE CASCADE removes creators, tags links, notes, attachments
        # and collection memberships of these items.
        conn.execute("DELETE FROM items WHERE deleted = 1")
        _delete_unused_tags(conn)


# --- Collections -----------------------------------------------------------


def add_collection(collection: Collection) -> int:
    """Save a new collection and return its id.

    Raises KeyError if collection.parent_id is set but does not exist.
    """
    conn = _db()
    if collection.parent_id is not None:
        _require("collections", collection.parent_id, "Collection")
    with conn:
        cursor = conn.execute(
            "INSERT INTO collections (name, parent_id) VALUES (?, ?)",
            (collection.name, collection.parent_id),
        )
    collection.id = cursor.lastrowid
    return collection.id


def list_collections() -> list[Collection]:
    """Return all collections (all nesting levels), ordered by id.

    Build the tree yourself using parent_id.
    """
    rows = _db().execute("SELECT * FROM collections ORDER BY id").fetchall()
    return [Collection(row["name"], row["parent_id"], row["id"]) for row in rows]


def rename_collection(collection_id: int, name: str) -> None:
    """Rename a collection. Raises KeyError if it does not exist."""
    _require("collections", collection_id, "Collection")
    conn = _db()
    with conn:
        conn.execute("UPDATE collections SET name = ? WHERE id = ?", (name, collection_id))


def move_collection(collection_id: int, parent_id: int | None) -> None:
    """Put a collection inside another one, or at the top level (parent_id None).

    Its subcollections and items move along with it. Raises KeyError if either
    collection does not exist, and ValueError if parent_id is the collection
    itself or one of its own subcollections.
    """
    _require("collections", collection_id, "Collection")
    if parent_id is not None:
        _require("collections", parent_id, "Collection")
    conn = _db()
    ancestor = parent_id
    while ancestor is not None:
        if ancestor == collection_id:
            raise ValueError("A collection cannot be moved into itself")
        ancestor = conn.execute(
            "SELECT parent_id FROM collections WHERE id = ?", (ancestor,)
        ).fetchone()[0]
    with conn:
        conn.execute(
            "UPDATE collections SET parent_id = ? WHERE id = ?", (parent_id, collection_id)
        )


def delete_collection(collection_id: int) -> None:
    """Delete a collection and all its subcollections.

    Items are NOT deleted; they are only removed from these collections.
    Raises KeyError if the collection does not exist.
    """
    _require("collections", collection_id, "Collection")
    conn = _db()
    with conn:
        # parent_id ... ON DELETE CASCADE deletes the whole subtree, and
        # collection_items rows go with it. The items themselves stay.
        conn.execute("DELETE FROM collections WHERE id = ?", (collection_id,))


def add_item_to_collection(item_id: int, collection_id: int) -> None:
    """Put an item in a collection. Adding it twice has no effect.

    Raises KeyError if the item or collection does not exist.
    """
    _require("items", item_id, "Item")
    _require("collections", collection_id, "Collection")
    conn = _db()
    with conn:
        conn.execute(
            "INSERT OR IGNORE INTO collection_items (item_id, collection_id) VALUES (?, ?)",
            (item_id, collection_id),
        )


def remove_item_from_collection(item_id: int, collection_id: int) -> None:
    """Remove an item from a collection. Does nothing if it was not in it."""
    conn = _db()
    with conn:
        conn.execute(
            "DELETE FROM collection_items WHERE item_id = ? AND collection_id = ?",
            (item_id, collection_id),
        )


# --- Tags ------------------------------------------------------------------
# Tags are saved through Item.tags in add_item / update_item.


def list_tags() -> list[str]:
    """Return all distinct tags used by non-trashed items, sorted alphabetically."""
    rows = _db().execute(
        "SELECT DISTINCT t.name FROM tags t"
        " JOIN item_tags it ON it.tag_id = t.id"
        " JOIN items i ON i.id = it.item_id"
        " WHERE i.deleted = 0 ORDER BY t.name"
    ).fetchall()
    return [row["name"] for row in rows]


def set_tag_color(tag: str, color: str | None) -> None:
    """Give a tag a colour such as "#C0392B"; None removes the colour.

    Upper/lower case and accents do not matter: "Python" and "python" are the
    same tag here, as they are in the tag filter.
    """
    key = fold_for_search(tag.strip())
    conn = _db()
    with conn:
        conn.execute("DELETE FROM tag_colors WHERE tag = ?", (key,))
        if color:
            conn.execute("INSERT INTO tag_colors (tag, color) VALUES (?, ?)", (key, color))


def get_tag_colors() -> dict[str, str]:
    """Return {tag: colour}. The keys are folded: look up fold_for_search(tag)."""
    rows = _db().execute("SELECT tag, color FROM tag_colors ORDER BY tag").fetchall()
    return {row["tag"]: row["color"] for row in rows}


# --- Saved searches --------------------------------------------------------


def add_saved_search(search: SavedSearch) -> int:
    """Save a new search and return its id."""
    conn = _db()
    with conn:
        cursor = conn.execute(
            "INSERT INTO saved_searches (name, query, item_type) VALUES (?, ?, ?)",
            (search.name, search.query, search.item_type),
        )
    search.id = cursor.lastrowid
    return search.id


def list_saved_searches() -> list[SavedSearch]:
    """Return all saved searches, ordered by id."""
    rows = _db().execute("SELECT * FROM saved_searches ORDER BY id").fetchall()
    return [SavedSearch(r["name"], r["query"], r["item_type"], r["id"]) for r in rows]


def update_saved_search(search: SavedSearch) -> None:
    """Overwrite the saved search with search.id. Raises KeyError if it does not exist."""
    _require("saved_searches", search.id, "Saved search")
    conn = _db()
    with conn:
        conn.execute(
            "UPDATE saved_searches SET name = ?, query = ?, item_type = ? WHERE id = ?",
            (search.name, search.query, search.item_type, search.id),
        )


def delete_saved_search(search_id: int) -> None:
    """Delete a saved search (not the items it finds). Raises KeyError if it does not exist."""
    _require("saved_searches", search_id, "Saved search")
    conn = _db()
    with conn:
        conn.execute("DELETE FROM saved_searches WHERE id = ?", (search_id,))


# --- Related items ---------------------------------------------------------


def add_relation(item_id: int, other_id: int) -> None:
    """Mark two items as related, in both directions. Doing it twice has no effect.

    Raises KeyError if an item does not exist, ValueError for an item with itself.
    """
    _require("items", item_id, "Item")
    _require("items", other_id, "Item")
    if item_id == other_id:
        raise ValueError("An item cannot be related to itself")
    conn = _db()
    with conn:
        conn.execute(
            "INSERT OR IGNORE INTO item_relations (item_a, item_b) VALUES (?, ?)",
            sorted((item_id, other_id)),
        )


def remove_relation(item_id: int, other_id: int) -> None:
    """Remove the relation between two items. Does nothing if there was none."""
    conn = _db()
    with conn:
        conn.execute(
            "DELETE FROM item_relations WHERE item_a = ? AND item_b = ?",
            sorted((item_id, other_id)),
        )


def list_related(item_id: int) -> list[Item]:
    """Return the non-trashed items related to this one, ordered by id."""
    rows = _db().execute(
        "SELECT * FROM items WHERE deleted = 0 AND id IN ("
        " SELECT item_b FROM item_relations WHERE item_a = ?"
        " UNION SELECT item_a FROM item_relations WHERE item_b = ?) ORDER BY id",
        (item_id, item_id),
    ).fetchall()
    return [_row_to_item(row) for row in rows]


# --- Notes -----------------------------------------------------------------


def add_note(note: Note) -> int:
    """Save a new note and return its id.

    item_id None makes a standalone note. Raises KeyError if note.item_id is
    set but does not exist.
    """
    if note.item_id is not None:
        _require("items", note.item_id, "Item")
    conn = _db()
    with conn:
        cursor = conn.execute(
            "INSERT INTO notes (item_id, content) VALUES (?, ?)", (note.item_id, note.content)
        )
    note.id = cursor.lastrowid
    return note.id


def list_notes(item_id: int) -> list[Note]:
    """Return the notes of an item, ordered by id."""
    rows = _db().execute(
        "SELECT * FROM notes WHERE item_id = ? ORDER BY id", (item_id,)
    ).fetchall()
    return [Note(row["item_id"], row["content"], row["id"]) for row in rows]


def list_standalone_notes() -> list[Note]:
    """Return the notes that belong to no item, ordered by id."""
    rows = _db().execute("SELECT * FROM notes WHERE item_id IS NULL ORDER BY id").fetchall()
    return [Note(None, row["content"], row["id"]) for row in rows]


def update_note(note: Note) -> None:
    """Overwrite the content of the note with note.id. Raises KeyError if it does not exist."""
    _require("notes", note.id, "Note")
    conn = _db()
    with conn:
        conn.execute("UPDATE notes SET content = ? WHERE id = ?", (note.content, note.id))


def delete_note(note_id: int) -> None:
    """Permanently delete a note. Raises KeyError if it does not exist."""
    _require("notes", note_id, "Note")
    conn = _db()
    with conn:
        conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))


# --- Attachments -----------------------------------------------------------


def add_attachment(attachment: Attachment) -> int:
    """Save a new attachment record and return its id.

    Only the path is stored; the file itself is not copied.
    Raises KeyError if attachment.item_id does not exist.
    """
    _require("items", attachment.item_id, "Item")
    conn = _db()
    with conn:
        cursor = conn.execute(
            "INSERT INTO attachments (item_id, file_path, title) VALUES (?, ?, ?)",
            (attachment.item_id, attachment.file_path, attachment.title),
        )
    attachment.id = cursor.lastrowid
    return attachment.id


def list_attachments(item_id: int) -> list[Attachment]:
    """Return the attachments of an item, ordered by id."""
    rows = _db().execute(
        "SELECT * FROM attachments WHERE item_id = ? ORDER BY id", (item_id,)
    ).fetchall()
    return [Attachment(row["item_id"], row["file_path"], row["title"], row["id"]) for row in rows]


def delete_attachment(attachment_id: int) -> None:
    """Delete an attachment record (not the file on disk). Raises KeyError if it does not exist."""
    _require("attachments", attachment_id, "Attachment")
    conn = _db()
    with conn:
        conn.execute("DELETE FROM attachments WHERE id = ?", (attachment_id,))


# --- Text inside PDFs ------------------------------------------------------
# An index for searching, filled by app/services/fulltext.py.


def set_attachment_text(attachment_id: int, text: str) -> None:
    """Store the text of an attachment for searching ("" if it has none).

    Raises KeyError if the attachment does not exist.
    """
    _require("attachments", attachment_id, "Attachment")
    conn = _db()
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO attachment_texts (attachment_id, content) VALUES (?, ?)",
            (attachment_id, _fold_document(text)),
        )


def list_attachments_without_text() -> list[Attachment]:
    """Return the attachments set_attachment_text was not called for yet."""
    rows = _db().execute(
        "SELECT * FROM attachments WHERE id NOT IN"
        " (SELECT attachment_id FROM attachment_texts) ORDER BY id"
    ).fetchall()
    return [Attachment(row["item_id"], row["file_path"], row["title"], row["id"]) for row in rows]


def find_items_by_attachment_text(search: str) -> set[int]:
    """Return the ids of the items with an attachment whose text contains search.

    Same rule as every search (see text_search.py); line breaks count as spaces.
    """
    needle = _fold_document(search)
    if not needle:
        return set()
    rows = _db().execute(
        "SELECT DISTINCT a.item_id FROM attachments a"
        " JOIN attachment_texts t ON t.attachment_id = a.id"
        " WHERE instr(t.content, ?) > 0",
        (needle,),
    ).fetchall()
    return {row["item_id"] for row in rows}


# --- Undo ------------------------------------------------------------------
# SQLite writes the reverse of every change into a temporary table by itself
# (triggers), so no function above has to know about undo. The history lives
# only as long as the connection. Idea: https://sqlite.org/undoredo.html

# attachment_texts is left out: it is an index, not something the user did.
_UNDO_TABLES = ("items", "creators", "tags", "item_tags", "collections",
                "collection_items", "notes", "attachments", "saved_searches",
                "tag_colors", "item_relations")

_undo_enabled = False
# (label, first log row, last log row) of each step, newest last.
_undo_stack: list[tuple[str, int, int]] = []
_redo_stack: list[tuple[str, int, int]] = []


def clear_undo() -> None:
    """Forget the undo history and record changes from now on.

    Nothing is recorded before the first call, so scripts and tests that never
    undo pay nothing for it.
    """
    global _undo_enabled
    conn = _db()
    if not _undo_enabled:
        _create_undo_triggers(conn)
        _undo_enabled = True
    with conn:
        conn.execute("DELETE FROM undo_log")
    _undo_stack.clear()
    _redo_stack.clear()


def finish_undo_step(label: str) -> bool:
    """Make everything changed since the last call one step for undo().

    Returns False (and adds no step) if nothing was changed.
    """
    if not _undo_enabled:
        return False
    last = _last_undo_row()
    done = max([step[2] for step in _undo_stack + _redo_stack], default=0)
    if last <= done:
        return False
    _undo_stack.append((label, done + 1, last))
    _redo_stack.clear()
    return True


def undo() -> str | None:
    """Reverse the last step and return its label, or None if there is none."""
    finish_undo_step("Change")
    return _replay(_undo_stack, _redo_stack)


def redo() -> str | None:
    """Do the last undone step again and return its label, or None if there is none."""
    finish_undo_step("Change")
    return _replay(_redo_stack, _undo_stack)


def undo_labels() -> tuple[str | None, str | None]:
    """Return the labels of the steps undo() and redo() would act on (None: nothing)."""
    return (
        _undo_stack[-1][0] if _undo_stack else None,
        _redo_stack[-1][0] if _redo_stack else None,
    )


# --- Private helpers -------------------------------------------------------

_TABLES_WITH_ID = {"items", "collections", "notes", "attachments", "saved_searches"}


def _create_undo_triggers(conn: sqlite3.Connection) -> None:
    """Log the SQL that reverses each insert, update and delete."""
    statements = [
        # AUTOINCREMENT: row numbers keep growing, so the steps stay in order.
        "CREATE TEMP TABLE undo_log (seq INTEGER PRIMARY KEY AUTOINCREMENT, sql TEXT NOT NULL)"
    ]
    for table in _UNDO_TABLES:
        columns = [row["name"] for row in conn.execute(f"PRAGMA table_info({table})")]
        assignments = " || ', ' || ".join(f"'{c} = ' || quote(old.{c})" for c in columns)
        values = " || ', ' || ".join(f"quote(old.{c})" for c in columns)
        reverse = {
            "INSERT": f"'DELETE FROM {table} WHERE rowid = ' || new.rowid",
            "UPDATE": f"'UPDATE {table} SET ' || {assignments} || ' WHERE rowid = ' || new.rowid",
            "DELETE": f"'INSERT INTO {table} (rowid, {', '.join(columns)}) VALUES ('"
                      f" || old.rowid || ', ' || {values} || ')'",
        }
        for event, sql in reverse.items():
            statements.append(
                f"CREATE TEMP TRIGGER undo_{table}_{event.lower()} AFTER {event} ON main.{table} "
                f"BEGIN INSERT INTO undo_log (sql) VALUES ({sql}); END"
            )
    for statement in statements:
        conn.execute(statement)


def _last_undo_row() -> int:
    return _db().execute("SELECT max(seq) FROM undo_log").fetchone()[0] or 0


def _replay(source: list[tuple[str, int, int]], target: list[tuple[str, int, int]]) -> str | None:
    """Run the reversing SQL of source's last step. The triggers log the
    reverse of that again, which becomes the step for target."""
    if not source:
        return None
    label, first, last = source[-1]
    conn = _db()
    rows = conn.execute(
        "SELECT sql FROM undo_log WHERE seq BETWEEN ? AND ? ORDER BY seq DESC", (first, last)
    ).fetchall()
    before = _last_undo_row()
    with conn:
        conn.execute("BEGIN")
        # Rows can come back before the row they refer to; check at the end.
        conn.execute("PRAGMA defer_foreign_keys = ON")
        for row in rows:
            conn.execute(row["sql"])
    source.pop()
    target.append((label, before + 1, _last_undo_row()))
    return label


def _fold_document(text: str) -> str:
    return " ".join(fold_for_search(text).split())


def _db() -> sqlite3.Connection:
    """Return the open connection, opening the default database if needed."""
    if _connection is None:
        connect()
    return _connection


def _create_or_upgrade_schema(conn: sqlite3.Connection, path: str) -> None:
    """Create the tables in a new database, or upgrade one made by an older version."""
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version == 0:
        conn.executescript(SCHEMA)
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        conn.commit()
    elif version < 2:
        _back_up(conn, f"{path}.v{version}.bak")
        _upgrade_to_version_2(conn)


def _back_up(conn: sqlite3.Connection, backup_path: str) -> None:
    """Copy the whole database to a new file next to it."""
    copy = sqlite3.connect(backup_path)
    try:
        conn.backup(copy)
    finally:
        copy.close()


def _upgrade_to_version_2(conn: sqlite3.Connection) -> None:
    """Add the new tables and allow notes without an item. Keeps all data.

    SQLite cannot drop NOT NULL from a column, so the notes table is rebuilt.
    One transaction: if anything fails, the old database stays as it was.
    """
    script = (
        "BEGIN;"
        """
        CREATE TABLE notes_new (
            id      INTEGER PRIMARY KEY AUTOINCREMENT,
            item_id INTEGER REFERENCES items(id) ON DELETE CASCADE,
            content TEXT NOT NULL
        );
        INSERT INTO notes_new (id, item_id, content) SELECT id, item_id, content FROM notes;
        DROP TABLE notes;
        ALTER TABLE notes_new RENAME TO notes;
        CREATE INDEX idx_notes_item ON notes(item_id);
        """
        + SCHEMA_ADDED_IN_2
        + "PRAGMA user_version = 2; COMMIT;"
    )
    try:
        conn.executescript(script)
    except sqlite3.Error:
        conn.rollback()
        raise


def _py_lower(value: str | None) -> str | None:
    return value.lower() if value is not None else None


def _py_fold(value: str | None) -> str | None:
    return fold_for_search(value) if value is not None else None


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _normalize_isbn(isbn: str) -> str:
    return isbn.replace("-", "").replace(" ", "")


def _require(table: str, row_id: int | None, what: str) -> None:
    """Raise KeyError if table has no row with this id."""
    assert table in _TABLES_WITH_ID  # table names never come from users
    found = _db().execute(f"SELECT 1 FROM {table} WHERE id = ?", (row_id,)).fetchone()
    if found is None:
        raise KeyError(f"{what} {row_id} does not exist")


def _set_deleted(item_id: int, deleted: bool) -> None:
    _require("items", item_id, "Item")
    conn = _db()
    with conn:
        conn.execute("UPDATE items SET deleted = ? WHERE id = ?", (int(deleted), item_id))


def _write_creators_and_tags(conn: sqlite3.Connection, item_id: int, item: Item) -> None:
    """Insert the creators and tags of item, keeping their order (position column).

    Tags are stored exactly as given, like the fake does, so the UI decides
    whether duplicates are allowed.
    """
    for position, creator in enumerate(item.creators):
        conn.execute(
            "INSERT INTO creators (item_id, position, last_name, first_name, role) "
            "VALUES (?, ?, ?, ?, ?)",
            (item_id, position, creator.last_name, creator.first_name, creator.role),
        )
    for position, name in enumerate(item.tags):
        conn.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (name,))
        tag_id = conn.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()[0]
        conn.execute(
            "INSERT INTO item_tags (item_id, tag_id, position) VALUES (?, ?, ?)",
            (item_id, tag_id, position),
        )


def _delete_unused_tags(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM tags WHERE id NOT IN (SELECT tag_id FROM item_tags)")

def permanently_delete_item(item_id: int) -> None:
        """Permanently delete a single item (and its related records) from the database."""
        conn = _db()
        with conn: 
            cur = conn.execute("DELETE FROM items WHERE id = ?", (item_id,))
            if cur.rowcount == 0:
                raise KeyError(f"Item {item_id} does not exist")
            _delete_unused_tags(conn)


def _row_to_item(row: sqlite3.Row) -> Item:
    """Build an Item (with creators and tags) from a row of the items table."""
    conn = _db()
    creators = [
        Creator(r["last_name"], r["first_name"], r["role"])
        for r in conn.execute(
            "SELECT * FROM creators WHERE item_id = ? ORDER BY position", (row["id"],)
        )
    ]
    tags = [
        r["name"]
        for r in conn.execute(
            "SELECT t.name FROM item_tags it JOIN tags t ON t.id = it.tag_id "
            "WHERE it.item_id = ? ORDER BY it.position",
            (row["id"],),
        )
    ]
    return Item(
        **{column: row[column] for column in ITEM_COLUMNS},
        creators=creators,
        tags=tags,
        id=row["id"],
        date_added=row["date_added"],
    )
