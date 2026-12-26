"""Demo library for presentations: a full, organised library on first start.

load_demo_library() fills an EMPTY library with the 17 references from
scripts/demo_data.bib (prepared by Task 4), puts them into nested collections
and adds a few notes. It never deletes anything unless reset=True is passed.

This is different from seed_sample_data(), which always replaces all data with
8 fixed items. The tests rely on that known state, so it stays as it is and is
meant for tests and the standalone UI previews, not for the real app.

Run it by hand with:  python -m scripts.seed_demo
"""

from __future__ import annotations

from pathlib import Path
from types import ModuleType

from app.models import Attachment, Collection, Note
from app.services.attachments import to_stored_path
from app.services.bibtex import import_bibtex

# app/db/demo_library.py -> parents[2] is the project root.
DEMO_FILE = Path(__file__).resolve().parents[2] / "scripts" / "demo_data.bib"
# The PDFs are not in git; scripts/demo_pdfs/README.md lists the expected files.
DEMO_PDF_DIR = DEMO_FILE.parent / "demo_pdfs"

# (collection name, parent collection name or None, start of each item title).
# Parents must come before their children. An item may be in several collections.
DEMO_COLLECTIONS: list[tuple[str, str | None, list[str]]] = [
    ("Thesis Research", None, [
        "Kaynak yönetim yazılımlarında",
        "Python ile masaüstü uygulama",
    ]),
    ("Machine Learning", "Thesis Research", [
        "Deep learning",
        "Long Short-Term Memory",
        "Attention Is All You Need",
    ]),
    ("Information Theory", "Thesis Research", [
        "A Mathematical Theory of Communication",
        "A Symbolic Analysis of Relay",
    ]),
    ("Algorithms", None, [
        "A note on two problems",
        "A method for obtaining digital signatures",
        "The Art of Computer Programming",
    ]),
    ("Software Engineering", None, [
        "The Art of Software Testing",
        "Design Patterns",
        "Go To Statement Considered Harmful",
        "PEP 8",
    ]),
    ("Course Project", None, [
        "sqlite3",
        "Zotero",
        "A Relational Model of Data",
        "Python ile masaüstü uygulama",
    ]),
]

# (start of the item title, note text)
DEMO_NOTES: list[tuple[str, str]] = [
    ("Attention Is All You Need",
     "Introduces the Transformer. Key paper for the related work chapter."),
    ("Deep learning", "Good overview to cite in the introduction."),
    ("Kaynak yönetim yazılımlarında",
     "Türkçe kaynak: otomatik kaynakça üretimini Zotero ile karşılaştırıyor."),
    ("Python ile masaüstü uygulama",
     "Uses the same stack as our project (wxPython + SQLite)."),
]

# (start of the item title, file name in DEMO_PDF_DIR)
DEMO_PDFS: list[tuple[str, str]] = [
    ("Attention Is All You Need", "attention.pdf"),
    ("A Mathematical Theory of Communication", "shannon-1948.pdf"),
    ("A Symbolic Analysis of Relay", "shannon-1940.pdf"),
    ("PEP 8", "pep8.pdf"),
]


def library_is_empty(repo: ModuleType) -> bool:
    """True if repo has no items (also none in the trash), collections or standalone notes."""
    return not (repo.list_items() or repo.list_trash() or repo.list_collections()
                or repo.list_standalone_notes())


def load_demo_library(
    repo: ModuleType, reset: bool = False, pdf_folder: Path = DEMO_PDF_DIR
) -> int:
    """Fill the library with the demo references and return how many were added.

    If the library already has data, nothing is changed and 0 is returned,
    so calling this on every app start is safe. With reset=True all existing
    data is deleted first.

    The DEMO_PDFS found in pdf_folder are attached where they are, not copied,
    so repeated resets leave no extra files. Missing PDFs are skipped.
    """
    if reset:
        repo.reset()
    elif not library_is_empty(repo):
        return 0

    items = import_bibtex(DEMO_FILE.read_text(encoding="utf-8"))
    ids_by_title = {item.title: repo.add_item(item) for item in items}

    collection_ids: dict[str, int] = {}
    for name, parent_name, title_starts in DEMO_COLLECTIONS:
        parent_id = collection_ids[parent_name] if parent_name else None
        collection_id = repo.add_collection(Collection(name, parent_id=parent_id))
        collection_ids[name] = collection_id
        for start in title_starts:
            repo.add_item_to_collection(_find_item(ids_by_title, start), collection_id)

    for start, text in DEMO_NOTES:
        repo.add_note(Note(_find_item(ids_by_title, start), text))

    for start, file_name in DEMO_PDFS:
        pdf = pdf_folder / file_name
        if pdf.is_file():
            repo.add_attachment(Attachment(
                _find_item(ids_by_title, start), to_stored_path(pdf), title="Full Text PDF"))

    return len(items)


def _find_item(ids_by_title: dict[str, int], title_start: str) -> int:
    """Return the id of the demo item whose title starts with title_start."""
    for title, item_id in ids_by_title.items():
        if title.startswith(title_start):
            return item_id
    raise ValueError(f"No item in {DEMO_FILE.name} starts with {title_start!r}")
