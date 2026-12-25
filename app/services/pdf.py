"""Create an item from a PDF file, the way Zotero does it.

1. Read the text of the first pages and look for a DOI.
2. If there is one, fetch the full metadata from Crossref.
3. Otherwise use the title/author stored inside the PDF, and finally the
   file name as the title. A year (19xx/20xx) on the first page becomes
   the date.
"""

from __future__ import annotations

import datetime
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from pypdf import PdfReader
from pypdf.errors import DependencyError, PyPdfError

from app.models import Attachment, Creator, Item
from app.services.attachments import (
    ATTACHMENTS_DIR,
    remove_attachment,
    to_absolute_path,
    to_stored_path,
)
from app.services.duplicates import find_duplicate
from app.services.identifiers import find_doi_in_text
from app.services.metadata import MetadataError, fetch_by_doi

PAGES_TO_SEARCH = 2  # the DOI is almost always on the first page or two

# The UI shows these steps as a checklist, in this order.
STEP_READ = "Reading PDF"
STEP_SEARCH = "Searching DOI"
STEP_FETCH = "Fetching metadata"
STEP_SAVE = "Saving"
STEPS = (STEP_READ, STEP_SEARCH, STEP_FETCH, STEP_SAVE)
# Shown instead of a tick when a step could not do its job.
STEP_NO_DOI = "No DOI found"
STEP_OWN_INFO = "Used PDF's own info"

# A whole word 1900-2099, e.g. "2015" but not the "2015" in "12015".
YEAR_PATTERN = re.compile(r"\b(19|20)\d{2}\b")

StepCallback = Callable[[str], None]


class PdfImportError(Exception):
    """The file is missing or is not a readable PDF."""


@dataclass
class PdfImportResult:
    """What we learned from a PDF. The item is not saved yet."""

    item: Item
    source_path: str
    found_doi: str = ""  # empty if the PDF had no DOI
    used_crossref: bool = False


@dataclass
class PdfAddOutcome:
    """Result of add_pdf_to_library."""

    item: Item  # the new saved item, or the existing duplicate
    added: bool  # False means the item was already in the library


def add_pdf_to_library(
    path: str, repo, on_step: StepCallback | None = None, folder: Path = ATTACHMENTS_DIR
) -> PdfAddOutcome:
    """Import a PDF and save it as a new item with the PDF attached.

    If the item is already in the library nothing is saved or copied, so a
    PDF dropped twice does not leave a second copy in the attachments folder.
    """
    report = on_step or (lambda step: None)
    result = import_pdf(path, report)
    report(STEP_SAVE)
    return save_imported_pdf(result, repo, folder)


def save_imported_pdf(
    result: PdfImportResult, repo, folder: Path = ATTACHMENTS_DIR
) -> PdfAddOutcome:
    """Save an imported PDF's item and attachment, unless it is a duplicate.

    Kept separate from import_pdf so a dialog can read and fetch in a
    background thread, but use the database only from the main thread.
    """
    existing = find_duplicate(result.item, repo)
    if existing:
        return PdfAddOutcome(existing, added=False)
    stored_path = copy_to_attachments(result.source_path, folder)
    item_id = repo.add_item(result.item)
    repo.add_attachment(Attachment(item_id, stored_path, title="Full Text PDF"))
    return PdfAddOutcome(result.item, added=True)


def attach_pdf_to_item(
    path: str, item_id: int, repo, folder: Path = ATTACHMENTS_DIR
) -> Attachment:
    """Copy a PDF into the attachments folder and attach it to an existing item.

    Only the attachment is added: the item's own fields are not changed and
    nothing is looked up online. Raises PdfImportError if the file is not a
    readable PDF, and KeyError if the item does not exist.
    """
    _check_attachable(path)
    stored_path = copy_to_attachments(path, folder)
    attachment = Attachment(item_id, stored_path, title="Full Text PDF")
    try:
        repo.add_attachment(attachment)
    except Exception:
        # Without a record nobody could find the copy again.
        Path(to_absolute_path(stored_path)).unlink(missing_ok=True)
        raise
    return attachment

def replace_pdf_attachment(
    old_attachment: Attachment,
    new_path: str,
    repo,
    folder: Path = ATTACHMENTS_DIR,
) -> Attachment:
    """Attach `new_path` to the item, then remove `old_attachment` and its managed file."""
    if old_attachment.id is None:
        raise ValueError("Cannot replace an unsaved attachment.")
    new_attachment = attach_pdf_to_item(
        new_path, old_attachment.item_id, repo, folder=folder
    )
    remove_attachment(old_attachment, repo, folder=folder)
    return new_attachment

def _check_attachable(path: str) -> None:
    """Raise PdfImportError unless `path` is a .pdf file whose pages can be read.

    Password-protected PDFs are accepted: we cannot read their pages, but the
    system's PDF viewer asks for the password when the user opens them.
    """
    name = Path(path).name
    if Path(path).suffix.lower() != ".pdf":
        # Attachments are recognised as PDFs by this extension.
        raise PdfImportError(f"'{name}' is not a .pdf file.")
    try:
        reader = _open_pdf(path)
        has_pages = reader.is_encrypted or len(reader.pages) > 0
    except PdfImportError:
        raise
    except DependencyError:
        # AES-encrypted: pypdf needs an extra package only to decrypt it.
        return
    except Exception as error:
        # Damaged files can fail inside pypdf in many ways, not only PyPdfError.
        raise PdfImportError(f"Could not read '{name}' as a PDF.") from error
    if not has_pages:
        raise PdfImportError(f"'{name}' has no pages.")


def import_pdf(path: str, on_step: StepCallback | None = None) -> PdfImportResult:
    """Build an unsaved Item for the PDF at `path`.

    on_step(name) is called at the start of each step so a dialog can show
    progress. It is optional, so tests and scripts can ignore it.
    """
    report = on_step or (lambda step: None)

    report(STEP_READ)
    reader = _open_pdf(path)
    text = read_first_pages_text(reader)

    report(STEP_SEARCH)
    doi = find_doi_in_text(text) or ""

    report(STEP_FETCH)
    if doi:
        try:
            item = fetch_by_doi(doi)
            return PdfImportResult(item, path, found_doi=doi, used_crossref=True)
        except MetadataError:
            # Offline or unknown DOI: still create the item from the PDF
            # itself, so dropping a file never ends with nothing.
            pass
    item = item_from_pdf_metadata(reader, path)
    item.doi = doi
    item.date = find_year(read_first_pages_text(reader, pages=1))
    return PdfImportResult(item, path, found_doi=doi)


def _open_pdf(path: str) -> PdfReader:
    try:
        return PdfReader(path)
    except (PyPdfError, OSError) as error:
        raise PdfImportError(f"Could not read '{Path(path).name}' as a PDF.") from error


def read_first_pages_text(reader: PdfReader, pages: int = PAGES_TO_SEARCH) -> str:
    """Return the extracted text of the first `pages` pages."""
    texts = []
    for page in reader.pages[:pages]:
        try:
            texts.append(page.extract_text() or "")
        except PyPdfError:
            # A page we cannot decode (e.g. a scanned image) has no usable
            # text; the other pages or the fallback can still work.
            continue
    return "\n".join(texts)


def item_from_pdf_metadata(reader: PdfReader, path: str) -> Item:
    """Build an Item from the PDF's embedded title/author, else the file name."""
    info = reader.metadata
    title = (info.title or "").strip() if info else ""
    author = (info.author or "").strip() if info else ""
    if not title:
        title = Path(path).stem.replace("_", " ").strip()
    # Most PDFs people collect are papers, so "journal article" is the best
    # default; the user can change the type afterwards.
    return Item(item_type="journalArticle", title=title, creators=parse_authors(author))


def find_year(text: str) -> str:
    """Return the first year 1900..this year in the text, or "".

    Years in the future are skipped: they are more likely page or
    report numbers than a publication date.
    """
    for match in YEAR_PATTERN.finditer(text):
        if int(match.group(0)) <= datetime.date.today().year:
            return match.group(0)
    return ""


def parse_authors(author_field: str) -> list[Creator]:
    """Split a PDF author field like "Smith, John; Jane Doe" into Creators."""
    creators = []
    for name in author_field.split(";"):
        name = name.strip()
        if not name:
            continue
        if "," in name:  # "Last, First"
            last, _, first = name.partition(",")
        else:  # "First Last"
            first, _, last = name.rpartition(" ")
        creators.append(Creator(last_name=last.strip(), first_name=first.strip()))
    return creators


def copy_to_attachments(path: str, folder: Path = ATTACHMENTS_DIR) -> str:
    """Copy the PDF into the attachments folder and return the path to store:
    relative to the project root when the folder is inside it (see
    attachments.to_stored_path).

    If a file with the same name exists we add _1, _2, ... so that importing
    two different "paper.pdf" files never overwrites one of them.
    """
    folder.mkdir(parents=True, exist_ok=True)
    source = Path(path)
    target = folder / source.name
    counter = 1
    while target.exists():
        target = folder / f"{source.stem}_{counter}{source.suffix}"
        counter += 1
    shutil.copy2(source, target)
    return to_stored_path(target)
