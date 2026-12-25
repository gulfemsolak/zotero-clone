"""Attach PDFs chosen or dropped by the user to an item that is already in the library."""

from __future__ import annotations

import wx

from app.services.pdf import PdfImportError, attach_pdf_to_item


def attach_pdf_with_dialog(parent: wx.Window, repo, item_id: int) -> bool:
    """Let the user choose one PDF and attach it; True if it was attached."""
    with wx.FileDialog(parent, "Select a PDF to add to this item",
                       wildcard="PDF files (*.pdf)|*.pdf",
                       style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as dialog:
        if dialog.ShowModal() != wx.ID_OK:
            return False
        path = dialog.GetPath()
    return attach_pdfs(parent, repo, item_id, [path]) == 1


def attach_pdfs(parent: wx.Window, repo, item_id: int, paths: list[str]) -> int:
    """Attach these PDFs to one item and return how many were attached.

    The ones that could not be attached are reported together in one message.
    """
    attached = 0
    problems = []
    for path in paths:
        try:
            attach_pdf_to_item(path, item_id, repo)
            attached += 1
        except PdfImportError as problem:
            problems.append(str(problem))
        except KeyError:  # e.g. deleted since the list was loaded
            problems.append("This item is no longer in the library.")
            break
        except OSError as problem:  # e.g. the disk is full or not writable
            problems.append(f"The PDF could not be copied into the library.\n\n{problem}")
    if problems:
        wx.MessageBox("\n".join(problems), "Add PDF", wx.OK | wx.ICON_ERROR, parent)
    return attached
