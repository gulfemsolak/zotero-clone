"""Find the PDF files attached to an item, so the UI can open them.

Attachment paths are stored relative to the project folder (e.g.
data/attachments/paper.pdf); here they become absolute paths, which is
what the operating system needs to open a file.
"""

from __future__ import annotations

from pathlib import Path


class AttachmentMissing(Exception):
    """The attachment record exists, but its file was moved or deleted."""

    def __init__(self, path: str):
        super().__init__(f"The attached PDF was not found at:\n{path}")
        self.path = path


def list_pdf_paths(item_id: int, repo) -> list[str]:
    """Absolute paths of all PDF attachments of an item, in the order they
    were added. Files are not checked here; see check_pdf_exists."""
    return [
        str(Path(attachment.file_path).resolve())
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
