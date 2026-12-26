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
