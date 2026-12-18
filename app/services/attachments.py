"""Find the PDF files attached to an item, so the UI can open them.

Attachment paths are stored relative to the project folder (e.g.
data/attachments/paper.pdf); here they become absolute paths, which is
what the operating system needs to open a file. Both directions use
PROJECT_ROOT, never the folder the app was started from, so the PDFs are
found whatever the current working directory is.
"""

from __future__ import annotations

from pathlib import Path

# app/services/attachments.py -> parents[2] is the project root.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
ATTACHMENTS_DIR = PROJECT_ROOT / "data" / "attachments"


def to_stored_path(path: str | Path) -> str:
    """The path to save in the database: relative to PROJECT_ROOT (with
    forward slashes) when the file is inside the project, else absolute."""
    absolute = Path(path).resolve()
    try:
        return absolute.relative_to(PROJECT_ROOT.resolve()).as_posix()
    except ValueError:
        return str(absolute)


def to_absolute_path(stored_path: str) -> str:
    """Turn a stored attachment path back into an absolute path."""
    path = Path(stored_path)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return str(path.resolve())


class AttachmentMissing(Exception):
    """The attachment record exists, but its file was moved or deleted."""

    def __init__(self, path: str):
        super().__init__(f"The attached PDF was not found at:\n{path}")
        self.path = path


def list_pdf_paths(item_id: int, repo) -> list[str]:
    """Absolute paths of all PDF attachments of an item, in the order they
    were added. Files are not checked here; see check_pdf_exists."""
    return [
        to_absolute_path(attachment.file_path)
        for attachment in repo.list_attachments(item_id)
        if attachment.file_path.lower().endswith(".pdf")
    ]


def check_pdf_exists(path: str) -> str:
    """Return `path` unchanged, or raise AttachmentMissing if the file is gone."""
    if not Path(path).is_file():
        raise AttachmentMissing(path)
    return path


def get_pdf_path(item_id: int, repo) -> str | None:
    """Path of the item's first PDF, or None if it has no PDF.

    Raises AttachmentMissing if the PDF is recorded but the file is gone.
    """
    paths = list_pdf_paths(item_id, repo)
    if not paths:
        return None
    return check_pdf_exists(paths[0])
