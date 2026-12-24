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
from app.models import Attachment, Collection, Creator, Item, Note

# app/db/repository.py -> parents[2] is the project root. Like the attachments
# folder, the database lives in data/ there, whatever folder the app starts from.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = str(PROJECT_ROOT / "data" / "zotero.db")
SCHEMA_VERSION = 1

# Item fields stored as plain columns in the items table (all except
# creators, tags and id, which live in their own tables or are the key).
ITEM_COLUMNS: tuple[str, ...] = (
    "item_type", "title", "date", "publication", "volume", "issue", "pages",
    "publisher", "place", "university", "thesis_type", "doi", "isbn", "url",
    "access_date", "abstract", "extra",
)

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

CREATE TABLE notes (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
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
"""

_connection: sqlite3.Connection | None = None


# --- Connection ------------------------------------------------------------


def connect(path: str = DEFAULT_DB_PATH) -> None:
    """Open (and if needed create) the database file at path.

    Called automatically with DEFAULT_DB_PATH on first use. Call it yourself
    to use another file, or ":memory:" for a temporary database in tests.
    Closes any connection opened before.
    """
    global _connection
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
    _create_or_upgrade_schema(conn)
    _connection = conn


def reset() -> None:
    """Delete all data (tables stay). Ids start again from 1."""
    conn = _db()
    with conn:
        for table in ("collection_items", "item_tags", "notes", "attachments",
                      "creators", "tags", "items", "collections"):
            conn.execute(f"DELETE FROM {table}")  # fixed names, not user input
        conn.execute("DELETE FROM sqlite_sequence")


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
    return new_id


def get_item(item_id: int) -> Item | None:
    """Return the item with this id (even if it is in the trash), or None."""
    row = _db().execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    return _row_to_item(row) if row else None


def update_item(item: Item) -> None:
    """Overwrite the stored item with item.id, including creators and tags.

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


# --- Notes -----------------------------------------------------------------


def add_note(note: Note) -> int:
    """Save a new note and return its id. Raises KeyError if note.item_id does not exist."""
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


# --- Private helpers -------------------------------------------------------

_TABLES_WITH_ID = {"items", "collections", "notes", "attachments"}


def _db() -> sqlite3.Connection:
    """Return the open connection, opening the default database if needed."""
    if _connection is None:
        connect()
    return _connection


def _create_or_upgrade_schema(conn: sqlite3.Connection) -> None:
    """Create the tables in a new database; later, upgrade old versions here."""
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version == 0:
        conn.executescript(SCHEMA)
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        conn.commit()
    # Example for later: if version < 2: conn.execute("ALTER TABLE items ADD ...")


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
    )
