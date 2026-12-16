# zotero-clone

## 1. Project

[Zotero](https://www.zotero.org/) is a free reference manager: researchers use it to collect papers, books and web pages, organize them into collections with tags and notes, attach PDFs, and generate citations and bibliographies. We are building a working desktop clone of its core in Python with wxPython and SQLite, as the team project for our Python Programming course.

## 2. Features

**Core**
- 3-pane main window: collections tree / item list / item detail
- Add, edit and delete items of 4 types: journal article, book, web page, thesis
- Nested collections
- Tags
- Search and filter
- Bibliography output in APA and IEEE styles
- BibTeX import and export

**Highlights**
- Auto-fill an item from a DOI or ISBN
- Drag and drop a PDF to create an item
- Duplicate detection
- Trash with restore
- Notes

**Out of scope:** sync, user accounts, browser connector, Word plugin.

## 3. Tech stack

- Python 3.11+
- wxPython (desktop UI)
- SQLite via `sqlite3` (database)
- requests (Crossref and OpenLibrary APIs)
- bibtexparser (BibTeX)
- pypdf (PDF metadata)
- pytest (tests)

## 4. Setup and run

```bash
python3 -m venv .venv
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
│   ├── models.py             # shared dataclasses: Item, Creator, Collection, Note, Attachment
│   ├── db/
│   │   ├── __init__.py
│   │   ├── repository.py     # the database contract; real SQLite implementation (Task 1)
│   │   └── fake_repository.py  # in-memory version of the same functions, plus sample data
│   ├── services/             # business logic, no wx (Tasks 4 and 5)
│   │   └── __init__.py
│   └── ui/                   # wxPython windows and dialogs (Task 2, Task 3 widgets)
│       └── __init__.py
├── tests/
│   ├── __init__.py
│   ├── test_models.py
│   └── test_fake_repository.py
├── requirements.txt
├── .gitignore
└── README.md
```

## 6. Tasks

| # | Module | Owns | Owner |
|---|--------|------|-------|
| 1 | Database layer: SQLite schema, real `repository.py`, trash | `app/db/` | |
| 2 | Main window: 3-pane layout, item edit form | `app/ui/` (main window, item form), `app/main.py` | |
| 3 | Collections, tags, notes, search and filtering | `app/ui/` (collection tree, tag, note and search widgets), `app/services/search.py` if needed | |
| 4 | Bibliography (APA, IEEE), BibTeX import/export | `app/services/bibliography.py`, `app/services/bibtex.py` | |
| 5 | DOI/ISBN metadata fetch, PDF attachments and metadata extraction, duplicate detection | `app/services/metadata.py`, `app/services/pdf.py`, `app/services/duplicates.py` | |

Tasks 2 and 3 both work in `app/ui/`: use separate files (e.g. `main_window.py`, `item_form.py` for Task 2; `collection_tree.py`, `notes_panel.py` for Task 3).

## 7. How modules talk to each other

- Everything passes `app.models` dataclasses (`Item`, `Creator`, `Collection`, `Note`, `Attachment`).
- Nobody touches the database directly. Use only the functions in `app.db.repository` (see their docstrings for exact behaviour).
- Until Task 1 is done, use `app.db.fake_repository`. It has exactly the same functions and stores data in memory. `seed_sample_data()` fills it with 8 demo items.
- Switching to the real database is one import line in `app/main.py`.

```python
# app/main.py
from app.db import fake_repository as repo   # now
# from app.db import repository as repo      # after Task 1 is done

# any module, e.g. Task 4
from app.models import Item

def format_apa(item: Item) -> str:           # services receive models, not SQL rows
    ...

items = repo.list_items(tag="python", search="numpy")
print([format_apa(i) for i in items])
```

Services should receive the `repo` module or plain `Item` objects as arguments rather than importing a repository themselves, so the switch stays in one place.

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

## 9. Timeline

| Date | Goal |
|------|------|
| Dec 16–17 | Skeleton and shared contract |
| Dec 17–21 | Each module built separately against the fake repository |
| Dec 22–23 | Switch to the real database and integrate |
| Dec 24–26 | Highlights and polish |
| Dec 27 | Feature freeze, testing only |
| Dec 28 | Rehearsal and backup demo video |
| Dec 29 | Presentation |
