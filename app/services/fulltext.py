"""Read the text of attached PDFs, so the search can look inside them.

extract_text() is slow and touches no database: run it in a background thread.
store it with repo.set_attachment_text() in the main thread.
"""

from __future__ import annotations

import re

from pypdf import PdfReader

from app.models import Attachment
from app.services.attachments import AttachmentMissing, check_pdf_exists, to_absolute_path

MAX_PAGES = 100  # like Zotero: enough for papers, and huge books stay quick


def extract_text(stored_path: str) -> str | None:
    """Return the text of an attached PDF's first MAX_PAGES pages.

    "" means that the PDF has no text we can read (scanned, damaged or locked
    with a password), None that the file is not there right now.
    """
    try:
        check_pdf_exists(to_absolute_path(stored_path))
    except AttachmentMissing:
        return None
    pages = []
    try:
        reader = PdfReader(to_absolute_path(stored_path))
        for page in reader.pages[:MAX_PAGES]:
            try:
                pages.append(page.extract_text() or "")
            except Exception:  # one odd page must not hide the others
                continue
    except Exception:  # damaged files can fail inside pypdf in many ways
        return ""
    return join_broken_words("\n".join(pages))


def join_broken_words(text: str) -> str:
    """Undo hyphenation at line ends: "compu-\\ntation" -> "computation"."""
    return re.sub(r"(?<=[^\W\d_])-[ \t]*\n[ \t]*(?=[a-zçğıöşü])", "", text)


def pending_attachments(repo) -> list[Attachment]:
    """The PDFs whose text has not been read yet."""
    return [a for a in repo.list_attachments_without_text() if a.file_path.lower().endswith(".pdf")]
