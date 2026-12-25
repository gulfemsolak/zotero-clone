"""Task 5 UI: add by DOI/ISBN, phone barcode scan, drop PDFs, open/attach PDFs, duplicates.

Each entry point needs one line in the main window (Task 2):
    new_id = add_item_by_identifier(self, repo)
    open_phone_scanner(self, repo, on_added=lambda item_id: self.refresh(select_item_id=item_id))
    self.item_list.SetDropTarget(PdfDropTarget(self, repo, on_added=self.refresh))
    import_pdfs_with_progress(self, repo, paths, on_added=self.refresh)
    merged = show_duplicates(self, repo)
    open_item_pdf(self, repo, item_id)  # on item double-click or "Open PDF"
    added = attach_pdf_with_dialog(self, repo, item_id)  # "Add PDF" on an existing item
    count = attach_pdfs(self, repo, item_id, paths)  # PDFs dropped on an item's row
"""

from app.ui.task5.add_by_identifier import AddByIdentifierDialog, add_item_by_identifier
from app.ui.task5.attach_pdf import attach_pdf_with_dialog, attach_pdfs
from app.ui.task5.manage_pdf import remove_pdf_with_dialog, replace_pdf_with_dialog
from app.ui.task5.duplicates_dialog import DuplicatesDialog, show_duplicates
from app.ui.task5.open_pdf import open_item_pdf
from app.ui.task5.pdf_drop import PdfDropTarget, PdfImportDialog, import_pdfs_with_progress
from app.ui.task5.phone_scanner import PhoneScannerDialog, open_phone_scanner

__all__ = [
    "AddByIdentifierDialog", "add_item_by_identifier",
    "DuplicatesDialog", "show_duplicates",
    "PdfDropTarget", "PdfImportDialog", "import_pdfs_with_progress",
    "PhoneScannerDialog", "open_phone_scanner",
    "open_item_pdf", "attach_pdf_with_dialog", "attach_pdfs",
    "remove_pdf_with_dialog", "replace_pdf_with_dialog",
]
