"""Find and manage the PDF files attached to an item.

Attachment paths are stored relative to the project folder (e.g.
data/attachments/paper.pdf); here they become absolute paths, which is
what the operating system needs to open a file. Both directions use
PROJECT_ROOT, never the folder the app was started from, so the PDFs are
found whatever the current working directory is.
"""

from __future__ import annotations

from pathlib import Path

from app.models import Attachment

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


def list_pdf_attachments(item_id: int, repo) -> list[Attachment]:
    """All PDF Attachment records of an item, in the order they were added."""
    return [
        attachment
        for attachment in repo.list_attachments(item_id)
        if attachment.file_path.lower().endswith(".pdf")
    ]


def list_pdf_paths(item_id: int, repo) -> list[str]:
    """Absolute paths of all PDF attachments of an item, in the order they
    were added. Files are not checked here; see check_pdf_exists."""
    return [
        to_absolute_path(attachment.file_path)
        for attachment in list_pdf_attachments(item_id, repo)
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


def is_managed_attachment(stored_path: str, folder: Path = ATTACHMENTS_DIR) -> bool:
    """True only when `stored_path` resolves inside the managed attachments folder.

    Prevents ever deleting demo PDFs (scripts/demo_pdfs/) or external user files.
    """
    try:
        target = Path(to_absolute_path(stored_path)).resolve()
        managed_root = folder.resolve()
        return target != managed_root and target.is_relative_to(managed_root)
    except OSError:
        return False


def _is_path_still_referenced(target: Path, repo) -> bool:
    """True if any remaining item (in library or trash) still points to `target`."""
    items = list(repo.list_items())
    if hasattr(repo, "list_trash"):
        items.extend(repo.list_trash())
    for item in items:
        if item.id is None:
            continue
        for att in repo.list_attachments(item.id):
            if Path(to_absolute_path(att.file_path)).resolve() == target:
                return True
    return False


def delete_managed_file(
    stored_path: str, repo=None, folder: Path = ATTACHMENTS_DIR
) -> bool:
    """Delete a physical file ONLY if it is inside `folder` and no longer referenced.

    Returns True if a file was actually deleted, False otherwise. Never raises
    if the file is already missing or temporarily locked by a PDF viewer.
    """
    if not is_managed_attachment(stored_path, folder):
        return False
    target = Path(to_absolute_path(stored_path)).resolve()
    if repo is not None and _is_path_still_referenced(target, repo):
        return False
    # The window's repository keeps the file while "Undo" could still need it
    # (see app/ui/undo.py) and deletes it when the app closes.
    keep_for_undo = getattr(repo, "keep_file_for_undo", None)
    if keep_for_undo is not None and keep_for_undo(stored_path, folder):
        return False
    try:
        if target.is_file():
            target.unlink()
            return True
    except OSError:
        return False
    return False


def remove_attachment(
    attachment: Attachment, repo, folder: Path = ATTACHMENTS_DIR
) -> bool:
    """Delete an attachment record from `repo` and clean up its managed file.

    Returns True if the managed physical file was also removed from disk.
    """
    if attachment.id is None:
        raise ValueError("Cannot remove an attachment without an id.")
    repo.delete_attachment(attachment.id)
    return delete_managed_file(attachment.file_path, repo=repo, folder=folder)


def permanently_delete_item_with_files(
    item_id: int, repo, folder: Path = ATTACHMENTS_DIR
) -> int:
    """Permanently delete an item and remove its managed attachment files from disk.

    Returns the number of physical files deleted.
    """
    paths = [att.file_path for att in repo.list_attachments(item_id)]
    repo.permanently_delete_item(item_id)
    return sum(
        1 for path in paths if delete_managed_file(path, repo=repo, folder=folder)
    )


def empty_trash_with_files(repo, folder: Path = ATTACHMENTS_DIR) -> int:
    """Empty the trash and delete all managed attachment files of trashed items.

    Returns the number of physical files deleted.
    """
    paths = [
        att.file_path
        for item in repo.list_trash()
        if item.id is not None
        for att in repo.list_attachments(item.id)
    ]
    repo.empty_trash()
    return sum(
        1 for path in paths if delete_managed_file(path, repo=repo, folder=folder)
    )