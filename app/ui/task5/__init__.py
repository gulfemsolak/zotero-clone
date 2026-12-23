"""Task 5 UI: add by DOI/ISBN, drop PDFs, open and attach PDFs, find and merge duplicates.

Each entry point needs one line in the main window (Task 2):
    new_id = add_item_by_identifier(self, repo)
    self.item_list.SetDropTarget(PdfDropTarget(self, repo, on_added=self.refresh))
    import_pdfs_with_progress(self, repo, paths, on_added=self.refresh)
    merged = show_duplicates(self, repo)
    open_item_pdf(self, repo, item_id)  # on item double-click or "Open PDF"
    added = attach_pdf_with_dialog(self, repo, item_id)  # "Add PDF" on an existing item
"""

from app.ui.task5.add_by_identifier import AddByIdentifierDialog, add_item_by_identifier
from app.ui.task5.attach_pdf import attach_pdf_with_dialog
from app.ui.task5.duplicates_dialog import DuplicatesDialog, show_duplicates
from app.ui.task5.open_pdf import open_item_pdf
from app.ui.task5.pdf_drop import PdfDropTarget, PdfImportDialog, import_pdfs_with_progress

__all__ = [
    "AddByIdentifierDialog", "add_item_by_identifier",
    "DuplicatesDialog", "show_duplicates",
    "PdfDropTarget", "PdfImportDialog", "import_pdfs_with_progress",
    "open_item_pdf", "attach_pdf_with_dialog",
]
