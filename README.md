# zotero-clone

## 1. Project

[Zotero](https://www.zotero.org/) is a free reference manager: researchers use it to collect papers, books and web pages, organize them into collections with tags and notes, attach PDFs, and generate citations and bibliographies. We are building a working desktop clone of its core in Python with wxPython and SQLite, as the team project for our Python Programming course.

## 2. Features

**Core**
- 3-pane main window: collections tree / item list / item detail
- Add, edit and delete items of 6 types: journal article, book, web page, thesis, conference paper, book section
- Nested collections that can be moved into each other
- Tags, with colours
- Search with filters, also inside attached PDFs; advanced search dialog; saved searches
- Adding, opening, replacing and removing an item's PDFs
- Bibliography output in APA, MLA, Chicago, Harvard and IEEE styles
- BibTeX and RIS import and export
- Undo and redo
- Adjustable font size

**Highlights**
- Auto-fill an item from a DOI, ISBN, arXiv id or PubMed id
- Scan a book's ISBN barcode with a phone
- Drag and drop a PDF to create an item
- Duplicate detection
- Trash with restore
- Notes with formatting, also notes that belong to no item
- Related items

**Out of scope:** sync, user accounts, browser connector, Word plugin.

## 3. Tech stack

- Python 3.12
- wxPython (desktop UI)
- SQLite via `sqlite3` (database)
- requests (Crossref, OpenLibrary, arXiv and PubMed APIs)
- bibtexparser (BibTeX)
- pypdf (PDF metadata and text)
- qrcode and zxing-cpp (QR code and barcode reading for Phone Scan)
- pytest (tests)

## 4. Setup and run

```bash
python3.12 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m app.main                 # start the app
pytest                             # run the tests
```

## 5. Project structure

```
zotero-clone/
├── app/
│   ├── __init__.py
│   ├── main.py               # entry point; chooses fake or real repository
│   ├── models.py             # shared dataclasses: Item, Creator, Collection, Note, Attachment, SavedSearch
│   ├── db/
│   │   ├── __init__.py
│   │   ├── repository.py     # the database contract; real SQLite implementation (Task 1)
│   │   ├── fake_repository.py  # in-memory version of the same functions, for tests and previews
│   │   ├── sample_data.py    # 8 fixed items loaded by seed_sample_data() in both repositories
│   │   ├── demo_library.py   # load_demo_library(): fills an empty library for the app and demos
│   │   └── text_search.py    # fold_for_search(): the search rule shared by every search
│   ├── services/             # business logic, no wx (Tasks 4 and 5)
│   │   └── __init__.py
│   └── ui/                   # wxPython windows and dialogs (Task 2, Task 3 widgets)
│       └── __init__.py
├── scripts/                  # demo scripts (e.g. python -m scripts.demo_task5) and seed_demo.py
├── tests/
│   ├── __init__.py
│   ├── test_models.py
│   ├── test_repository.py    # contract tests, run on both the fake and the real repository
│   └── test_<module>.py      # one test file per module
├── requirements.txt
├── .gitignore
└── README.md
```

## 6. Tasks

| # | Module | Owns | Owner |
|---|--------|------|-------|
| 1 | Database layer: SQLite schema, real `repository.py`, trash, demo library, search text rule | `app/db/` | Rozerin Yaşar |
| 2 | Main window: 3-pane layout, item edit form | `app/ui/main_window.py`, `app/ui/item_form.py`, `app/ui/advanced_search.py`, `app/ui/undo.py`, `app/main.py` | Melda Güngör |
| 3 | Collections, tags, notes, search and filtering | `app/ui/` (collection tree, tag, note, related items and cite widgets), `app/services/search.py`, `app/services/note_format.py` | Feyza Özdemir |
| 4 | Bibliography (APA, MLA, Chicago, Harvard, IEEE), BibTeX and RIS import/export | `app/services/bibliography.py`, `app/services/bibtex.py`, `app/services/ris.py` | Berkay Altunbağ |
| 5 | DOI/ISBN/arXiv/PubMed metadata fetch, PDF attachments, metadata and text extraction, open an item's PDF, duplicate detection, Phone Scan | `app/services/identifiers.py`, `app/services/metadata.py`, `app/services/pdf.py`, `app/services/attachments.py`, `app/services/fulltext.py`, `app/services/duplicates.py`, `app/services/phone_bridge.py`, `app/ui/task5/` | Gülfem Solak |

Tasks 2 and 3 both work in `app/ui/`: use separate files (e.g. `main_window.py`, `item_form.py` for Task 2; `collection_tree.py`, `notes_panel.py` for Task 3).

## 7. How modules talk to each other

- Everything passes `app.models` dataclasses (`Item`, `Creator`, `Collection`, `Note`, `Attachment`, `SavedSearch`).
- Nobody touches the database directly. Use only the functions in `app.db.repository` (see their docstrings for exact behaviour).
- The app uses the real SQLite database (`app.db.repository`), chosen by one import line in `app/main.py`.
- `app.db.fake_repository` has exactly the same functions but keeps data in memory. Tests and standalone UI previews use it; `seed_sample_data()` fills it with 8 fixed items.

```python
# app/main.py
from app.db import repository as repo        # real SQLite database
# tests and UI previews: from app.db import fake_repository as repo

# any module, e.g. Task 4
from app.models import Item

def format_apa(item: Item) -> str:           # services receive models, not SQL rows
    ...

items = repo.list_items(tag="python", search="numpy")
print([format_apa(i) for i in items])
```

Services should receive the `repo` module or plain `Item` objects as arguments rather than importing a repository themselves, so the switch stays in one place.

### Task 5 integration (for Task 2)

Each Task 5 feature needs one line in the main window (`from app.ui.task5 import ...`):

```python
new_id = add_item_by_identifier(self, repo)
open_phone_scanner(self, repo, on_added=self._refresh_keeping_edits)
self.item_list.SetDropTarget(PdfDropTarget(self, repo, on_added=self.refresh,
                                           find_item=..., on_attach=...))
import_pdfs_with_progress(self, repo, paths, on_added=self.refresh)
merged = show_duplicates(self, repo)
open_item_pdf(self, repo, item_id)
added = attach_pdf_with_dialog(self, repo, item_id)
replaced = replace_pdf_with_dialog(self, repo, item_id)
removed = remove_pdf_with_dialog(self, repo, item_id)
```

- `add_item_by_identifier` opens the "Add Item by Identifier" dialog, fetches metadata for a DOI, ISBN, arXiv id or PubMed id, and returns the new item's id (or `None` if cancelled).
- `PdfDropTarget` lets the user drop PDFs onto the item list; each one becomes an item with the PDF attached, and `on_added` refreshes the list. With `find_item(x, y)` and `on_attach(item_id, paths)`, PDFs dropped on an existing item's row are attached to that item instead (`attach_pdfs`).
- `import_pdfs_with_progress` does the same for paths chosen in a file dialog (e.g. a File → Import PDF… menu item), showing a progress checklist.
- `show_duplicates` opens the duplicates dialog where the user can merge items, and returns how many merges were made, so the list only needs refreshing if it is above 0.
- `open_item_pdf` opens the item's PDF in the system's viewer (call it on item double-click or from an "Open PDF" menu item); it asks which one if there are several and shows a message if there is none or the file is missing.
- `attach_pdf_with_dialog` lets the user choose a PDF for an item that is already in the library and returns `True` if it was attached (refresh the list then).
- `replace_pdf_with_dialog` and `remove_pdf_with_dialog` do the same for a PDF the item already has; they ask which one if there are several.

#### Phone Scan

- `open_phone_scanner` opens a window with a QR code. While it is open, `app/services/phone_bridge.py` runs a small web server on the computer; closing the window stops it.
- The phone must be on the same Wi-Fi (or the computer on the phone's hotspot). Scan the QR code, then take a photo of the book's ISBN barcode or type an ISBN / DOI. The book is added to the library, or reported if it is already there. Windows may ask to allow Python through the firewall the first time: allow private networks.
- The window stays open next to the main window, so `on_added(item_id)` must not close an edit form the user is filling in.
- The address contains a random code (`http://<ip>:<port>/<code>/`) that changes every time the window is opened, so others on the same network cannot add books. If the phone says the link is no longer valid, scan the QR code again.
- The connection is plain HTTP, so on a shared network it is not encrypted.

### Task 3 integration (for Task 2)

Wire the left sidebar and the right notes/tags/collections pane into `app/ui/main_window.py`:

```python
from app.ui.collection_tree import CollectionSidebarPanel
from app.ui.notes_panel import NotesPanel

self.sidebar = CollectionSidebarPanel(left_pane, repo, on_items_changed=self.update_item_list)
self.notes_panel = NotesPanel(
    right_pane,
    repo,
    on_tags_changed=self.sidebar.refresh_tags,
    on_collections_changed=self.sidebar.refresh,
)
self.sidebar.on_collections_changed = self.notes_panel.refresh_collections
self.notes_panel.set_item(selected_item)
self.sidebar.refresh()
self.notes_panel.refresh_collections()
self.notes_panel.save_pending_note()
```

### Task 2 – Main window & item form

- `app/main.py` starts the `wx.App` and opens `MainWindow(repo)`.
- `app/ui/main_window.py` implements the 3-pane layout (menu bar, toolbar, center item list, context menus, add/delete/restore flow) and wires Task 3 (`CollectionSidebarPanel`, `NotesPanel`) and Task 5 (`add_item_by_identifier`, `PdfDropTarget`, `import_pdfs_with_progress`, `show_duplicates`, `open_item_pdf`).
- The right pane has four tabs: `Info` (`ItemFormPanel`), `Notes` (`NotesPanel`, with notes, tags and collections), `Cite` (`CitePanel` in `app/ui/cite_panel.py`: preview and copy citations and BibTeX for the selected items) and `Related` (`RelatedPanel` in `app/ui/related_panel.py`: items linked to the selected one).
- `app/ui/advanced_search.py` (Edit → Advanced Search…, Ctrl+Shift+F) is a form that writes a query with the search filters below into the search box.
- View → Increase / Decrease / Reset Font Size (Ctrl++, Ctrl+-, Ctrl+0).
- `app/ui/item_form.py` implements `ItemFormPanel` with dynamic fields per item type (`journalArticle`, `book`, `webpage`, `thesis`, `conferencePaper`, `bookSection`), creator rows, validation, save, and revert.

- `CollectionSidebarPanel` provides search, item-type filtering, the nested collection tree (`My Library`, `Unfiled Items`, `Trash`), context menus, and the tag selector; it calls `on_items_changed(items, in_trash)` whenever the active filter changes.
- Items dragged from the item list can be dropped on the tree (`app/ui/item_drag.py`): on a collection to add them to it, on `Trash` to delete them, and from the trash on `My Library` to restore them. The sidebar calls `on_items_dropped(action, item_ids, collection_id)` and the main window makes the change.
- `NotesPanel` is a tabbed `wx.Panel` (`Notes`, `Tags`, `Collections`) that sits in the `Notes` tab of the right-pane `wx.Notebook`; `on_tags_changed` and `on_collections_changed` keep the sidebar counts in sync.
- `set_item(selected_item)` loads the selected item's notes, tags, and collection memberships (pass `None` when no item is selected) and auto-saves any unsaved note edits before switching.
- `sidebar.refresh()` and `notes_panel.refresh_collections()` should be called after adding, editing, deleting, or restoring items in the main window; call `save_pending_note()` before closing the app.
- Search filters (`app/services/search.py`) can be combined with each other and with plain words. Put values with spaces in quotes, and `-` in front of a filter to exclude its matches (e.g. `-tag:python`):

  | Filter | Finds |
  |--------|-------|
  | `author:shannon` | items by this author or editor |
  | `title:"deep learning"` | words in the title |
  | `tag:python` | items with a matching tag |
  | `type:book` | items whose type contains the word |
  | `year:2015`, `year:>2010`, `year:1990-2020` | a year or a range of years |
  | `has:pdf`, `has:note`, `has:doi` | items that have it; also `isbn`, `url`, `tag`, `year`, `author` |
  | `fulltext:neuron` | words inside attached PDFs |

- Standalone previews: `python -m app.ui.collection_tree` and `python -m app.ui.notes_panel`.

### Task 4 – Bibliography, BibTeX & RIS

- `app/services/bibliography.py`: `format_apa(item) -> str` and `format_ieee(item) -> str` return one plain-text reference; `format_reference(item, style)` does so for every style in `STYLES` (`apa`, `mla`, `chicago`, `harvard`, `ieee`); `format_bibliography(items, style)` returns a whole list (sorted alphabetically, IEEE numbered `[1]`, `[2]`, …).
- `app/services/ris.py`: `import_ris(text)` and `export_ris(items)` do the same for RIS files as the BibTeX functions below.
- `app/services/bibtex.py`: `import_bibtex(text) -> list[Item]` returns new items (`id=None`; the caller saves them through `repo`), and `export_bibtex(items) -> str` returns BibTeX text.
- Type mapping: `@article` ↔ `journalArticle`, `@book` ↔ `book`, `@misc`/`@online` ↔ `webpage`, `@phdthesis`/`@mastersthesis` ↔ `thesis`, `@inproceedings` ↔ `conferencePaper`, `@incollection` ↔ `bookSection`. `item_type` is normalised, so `Journal Article` or `journal_article` also work.
- Missing authors, dates, DOI, pages, publisher or university never raise: the APA/IEEE fallbacks are used (`(n.d.)`, title in the author position, URL instead of DOI, `[Untitled]`).
- Read and write `.bib` files with `encoding="utf-8"`. Turkish characters are kept as they are, LaTeX escapes (`{\c{S}}`, `\&`, …) are decoded on import, and duplicate citation keys get `a`, `b`, … suffixes.
- Works with bibtexparser 1.x and 2.x, and falls back to a built-in parser if the package is missing.
- Main window: File → Import / Export BibTeX… and Import / Export RIS…, Tools → Create Bibliography from Selection (copies the list to the clipboard; also in the context menu when several items are selected), and the `Cite` tab to copy single citations.

### Task 1 – Database & demo library

- `app/db/repository.py` stores everything in SQLite at `data/zotero.db` (project root, created on first use, ignored by git). Delete that file to start from an empty database.
- Demo library: `python -m scripts.seed_demo` fills an **empty** library with the 13 references from `scripts/demo_data.bib`, 6 collections (2 nested) and a few notes. It never deletes data; `--reset` replaces everything after asking for confirmation.
- For the app: `load_demo_library(repo)` from `app.db.demo_library` does the same and returns 0 when the library already has data, so it is safe to call on every start.
- `seed_sample_data()` still replaces all data with 8 fixed items: the tests rely on that state, so use it only in tests and standalone UI previews, not in `main.py`.
- `tests/test_repository.py` runs the same contract tests on the fake and the real repository, so the two always behave the same.
- Search text: `list_items(search=...)` ignores case, Turkish i forms and accent marks, so "istanbul" finds "İstanbul" and "sahin" finds "Şahin". Any other search should use the same rule: `fold_for_search()` / `text_matches()` from `app/db/text_search.py`.

### Undo, notes, PDF text and saved searches

- **Undo:** the main window wraps `repo` in `UndoableRepository` (`app/ui/undo.py`). Everything one click changes becomes one step; pass the window's `self.repo` on, never the module, or the change cannot be undone. A new repository function that changes data also needs a name in `CHANGE_LABELS`. The history ends when the app closes and after a permanent delete; until then the files of removed PDFs are kept.
- **Notes:** a note without formatting is stored as plain text, a formatted one as simple HTML (`app/services/note_format.py`). Use `plain_text(note.content)` to show or search a note. `Note.item_id` is `None` for a standalone note.
- **PDF text:** `app/services/fulltext.py` reads the first 100 pages of each PDF in a background thread after a refresh, and the text is stored in the database. Scanned PDFs have no text, so only their metadata is found. `fulltext:word` searches only the PDFs.
- **Saved searches** keep the query, the tags and the item type, and always search the whole library.
- **Database version:** `repository.py` upgrades an older `data/zotero.db` when it is opened and first copies it to `data/zotero.db.v1.bak`.

## 8. Team rules

We push directly to `main`, so these rules keep `main` working.

- Work only in the folders of your own task. If you need something from another module, ask its owner.
- Do not change `app/models.py` or the function names/signatures in `app/db/repository.py` without agreeing with the team first. Adding a new optional field with a default value is OK after telling the team.
- Only Task 1 writes SQL or touches the schema.
- Always `git pull --rebase` before you push.
- Run `pytest` before every push. Never push code that breaks the app or the tests.
- Small, frequent commits with clear messages in the format `task<N>: what changed` (e.g. `task5: add DOI fetch`).
- Write tests for your own module under `tests/`, named `test_<module>.py`.
- Add any new library to `requirements.txt`.
- English names, `snake_case` for functions and variables, `PascalCase` for classes, type hints and short docstrings on public functions.
- UI code must not contain business logic. Services must not import `wx`.
- Services that use the internet must handle no connection and timeouts without crashing (timeout about 10 s).
- Never commit `.db` files, PDFs, the venv or secrets.
