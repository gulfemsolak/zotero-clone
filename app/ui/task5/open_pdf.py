"""Open an item's attached PDF in the system's PDF viewer."""

from __future__ import annotations

from pathlib import Path

import wx

from app.services.attachments import AttachmentMissing, check_pdf_exists, list_pdf_paths


def open_item_pdf(parent: wx.Window, repo, item_id: int) -> None:
    """Open the item's PDF; if it has several, ask which one first."""
    paths = list_pdf_paths(item_id, repo)
    if not paths:
        wx.MessageBox("This item has no PDF attached.", "Open PDF",
                      wx.OK | wx.ICON_INFORMATION, parent)
        return
    path = paths[0] if len(paths) == 1 else _choose_pdf(parent, paths)
    if path is None:  # the user cancelled the choice
        return
    try:
        check_pdf_exists(path)
    except AttachmentMissing as problem:
        wx.MessageBox(f"{problem}\n\nIt may have been moved or deleted.", "Open PDF",
                      wx.OK | wx.ICON_ERROR, parent)
        return
    wx.LaunchDefaultApplication(path)


def _choose_pdf(parent: wx.Window, paths: list[str]) -> str | None:
    """Let the user pick one PDF by file name; None if cancelled."""
    names = [Path(path).name for path in paths]
    with wx.SingleChoiceDialog(parent, "This item has several PDFs. Which one?",
                               "Open PDF", names) as dialog:
        if dialog.ShowModal() != wx.ID_OK:
            return None
        return paths[dialog.GetSelection()]
