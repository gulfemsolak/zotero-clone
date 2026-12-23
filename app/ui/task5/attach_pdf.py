"""Attach a PDF chosen by the user to an item that is already in the library."""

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
    try:
        attach_pdf_to_item(path, item_id, repo)
    except PdfImportError as problem:
        message = str(problem)
    except KeyError:  # e.g. deleted since the list was loaded
        message = "This item is no longer in the library."
    except OSError as problem:  # e.g. the disk is full or not writable
        message = f"The PDF could not be copied into the library.\n\n{problem}"
    else:
        return True
    wx.MessageBox(message, "Add PDF", wx.OK | wx.ICON_ERROR, parent)
    return False
