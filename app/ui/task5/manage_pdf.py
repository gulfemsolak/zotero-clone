"""Replace or remove PDF attachments on an existing item."""

from __future__ import annotations

from pathlib import Path

import wx

from app.models import Attachment
from app.services.attachments import list_pdf_attachments, remove_attachment
from app.services.pdf import PdfImportError, replace_pdf_attachment


def _choose_attachment(
    parent: wx.Window, attachments: list[Attachment], title: str, message: str
) -> Attachment | None:
    """Let the user choose one PDF by file name when an item has several."""
    names = [Path(att.file_path).name for att in attachments]
    with wx.SingleChoiceDialog(parent, message, title, names) as dialog:
        if dialog.ShowModal() != wx.ID_OK:
            return None
        return attachments[dialog.GetSelection()]


def replace_pdf_with_dialog(parent: wx.Window, repo, item_id: int) -> bool:
    """Let the user choose a replacement PDF for an existing attachment; True if replaced."""
    attachments = list_pdf_attachments(item_id, repo)
    if not attachments:
        wx.MessageBox(
            "This item has no PDF attached.",
            "Replace PDF",
            wx.OK | wx.ICON_INFORMATION,
            parent,
        )
        return False

    target = (
        attachments[0]
        if len(attachments) == 1
        else _choose_attachment(
            parent,
            attachments,
            "Replace PDF",
            "This item has several PDFs. Which one do you want to replace?",
        )
    )
    if target is None:
        return False

    with wx.FileDialog(
        parent,
        f'Select a PDF to replace "{Path(target.file_path).name}"',
        wildcard="PDF files (*.pdf)|*.pdf",
        style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
    ) as dialog:
        if dialog.ShowModal() != wx.ID_OK:
            return False
        new_path = dialog.GetPath()

    try:
        replace_pdf_attachment(target, new_path, repo)
    except PdfImportError as problem:
        message = str(problem)
    except KeyError:
        message = "This item or PDF attachment is no longer in the library."
    except OSError as problem:
        message = f"The replacement PDF could not be copied into the library.\n\n{problem}"
    else:
        return True

    wx.MessageBox(message, "Replace PDF", wx.OK | wx.ICON_ERROR, parent)
    return False


def remove_pdf_with_dialog(parent: wx.Window, repo, item_id: int) -> bool:
    """Confirm and remove a PDF attachment from an item; True if removed."""
    attachments = list_pdf_attachments(item_id, repo)
    if not attachments:
        wx.MessageBox(
            "This item has no PDF attached.",
            "Remove PDF",
            wx.OK | wx.ICON_INFORMATION,
            parent,
        )
        return False

    target = (
        attachments[0]
        if len(attachments) == 1
        else _choose_attachment(
            parent,
            attachments,
            "Remove PDF",
            "This item has several PDFs. Which one do you want to remove?",
        )
    )
    if target is None:
        return False

    file_name = Path(target.file_path).name
    answer = wx.MessageBox(
        f'Remove "{file_name}" from this item?',
        "Remove PDF",
        wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING,
        parent,
    )
    if answer != wx.YES:
        return False

    try:
        remove_attachment(target, repo)
    except KeyError:
        wx.MessageBox(
            "This PDF attachment is no longer in the library.",
            "Remove PDF",
            wx.OK | wx.ICON_ERROR,
            parent,
        )
        return False
    return True