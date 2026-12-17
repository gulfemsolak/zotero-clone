"""Standalone demo of Task 5. Run from the project root:

    python -m scripts.demo_task5

Uses the in-memory fake repository (like app/main.py), so nothing is saved
except copied PDFs in data/attachments/.
"""

from __future__ import annotations

import re

import wx

from app.db import fake_repository as repo
from app.models import Creator, Item
from app.ui.task5 import (
    PdfDropTarget, add_item_by_identifier, import_pdfs_with_progress, open_item_pdf,
    show_duplicates)
from app.ui.task5.formatting import BORDER, TYPE_LABELS, format_authors

TEST_IDENTIFIERS = """\
Identifiers to try (select and copy):

10.1038/nature14539
  already in library: duplicate warning

10.1109/CVPR.2016.90
  conference paper: type mapping

9780262035613
  MIT Press book: cover image

0-262-03561-8
  same book as ISBN-10

Double-click a row to open its PDF.
"""

def seed_demo_library() -> None:
    """Sample data plus one intentional duplicate for the duplicates dialog."""
    repo.seed_sample_data()
    repo.add_item(Item(
        "journalArticle", "Deep learning.", creators=[Creator("LeCun", "Y.")],
        date="2015-05-27", url="https://doi.org/10.1038/nature14539",
        abstract="Deep learning allows computational models that are composed of "
                 "multiple processing layers to learn representations of data.",
        tags=["ai"]))


class DemoFrame(wx.Frame):
    """Buttons on the left, the library on the right, a drop area below."""

    def __init__(self):
        super().__init__(None, title="Task 5 Demo: Identifiers, PDFs, Duplicates",
                         size=(980, 620))
        panel = wx.Panel(self)
        self.item_list = wx.ListCtrl(panel, style=wx.LC_REPORT | wx.BORDER_THEME)
        for column, (title, width) in enumerate(
                (("ID", 40), ("Type", 105), ("Title", 290), ("Authors", 170), ("Year", 50))):
            self.item_list.InsertColumn(column, title, width=width)
        # Double-click (or Return) on a row opens that item's PDF.
        self.item_list.Bind(wx.EVT_LIST_ITEM_ACTIVATED, self.on_open_pdf)

        buttons = wx.BoxSizer(wx.VERTICAL)
        for label, art, handler in (
            ("Add by Identifier…", wx.ART_NEW, self.on_add_by_identifier),
            ("Import PDF…", wx.ART_FILE_OPEN, self.on_import_pdf),
            ("Find Duplicates…", wx.ART_FIND, self.on_find_duplicates),
        ):
            button = wx.Button(panel, label=label)
            button.SetBitmap(wx.ArtProvider.GetBitmap(art, wx.ART_BUTTON))
            button.Bind(wx.EVT_BUTTON, handler)
            buttons.Add(button, 0, wx.EXPAND | wx.BOTTOM, BORDER // 2)
        help_text = wx.TextCtrl(panel, value=TEST_IDENTIFIERS, size=(260, -1),
                                style=wx.TE_MULTILINE | wx.TE_READONLY | wx.BORDER_THEME)
        buttons.Add(help_text, 1, wx.EXPAND | wx.TOP, BORDER)

        drop_area = self._make_drop_area(panel)
        # The same drop target works on any window, e.g. Task 2's item list.
        drop_area.SetDropTarget(PdfDropTarget(self, repo, on_added=self.refresh))
        self.item_list.SetDropTarget(PdfDropTarget(self, repo, on_added=self.refresh))

        right = wx.BoxSizer(wx.VERTICAL)
        right.Add(self.item_list, 1, wx.EXPAND)
        right.Add(drop_area, 0, wx.EXPAND | wx.TOP, BORDER)
        body = wx.BoxSizer()
        body.Add(buttons, 0, wx.EXPAND | wx.RIGHT, BORDER)
        body.Add(right, 1, wx.EXPAND)
        outer = wx.BoxSizer()
        outer.Add(body, 1, wx.EXPAND | wx.ALL, BORDER)
        panel.SetSizer(outer)

        self.CreateStatusBar()
        self.SetMinSize((800, 480))
        self.refresh()

    def _make_drop_area(self, parent: wx.Window) -> wx.Panel:
        area = wx.Panel(parent, size=(-1, 70), style=wx.BORDER_THEME)
        label = wx.StaticText(area, label="Drop PDFs here (or onto the list above)")
        label.SetForegroundColour(wx.SystemSettings.GetColour(wx.SYS_COLOUR_GRAYTEXT))
        sizer = wx.BoxSizer()
        sizer.AddStretchSpacer()
        sizer.Add(label, 0, wx.ALIGN_CENTER)
        sizer.AddStretchSpacer()
        area.SetSizer(sizer)
        return area

    def refresh(self) -> None:
        """Show the current library, newest item selected."""
        self.item_list.DeleteAllItems()
        items = repo.list_items()
        for row, item in enumerate(items):
            year = re.search(r"\d{4}", item.date)
            self.item_list.InsertItem(row, str(item.id))
            self.item_list.SetItem(row, 1, TYPE_LABELS.get(item.item_type, item.item_type))
            self.item_list.SetItem(row, 2, item.title)
            self.item_list.SetItem(row, 3, format_authors(item))
            self.item_list.SetItem(row, 4, year.group(0) if year else "")
        if items:
            self.item_list.Select(len(items) - 1)
            self.item_list.EnsureVisible(len(items) - 1)
        self.SetStatusText(f"{len(items)} items in library, {len(repo.list_trash())} in trash")

    def on_add_by_identifier(self, event: wx.CommandEvent) -> None:
        if add_item_by_identifier(self, repo) is not None:
            self.refresh()

    def on_import_pdf(self, event: wx.CommandEvent) -> None:
        with wx.FileDialog(self, "Import PDFs", wildcard="PDF files (*.pdf)|*.pdf",
                           style=wx.FD_OPEN | wx.FD_MULTIPLE | wx.FD_FILE_MUST_EXIST) as dialog:
            if dialog.ShowModal() == wx.ID_OK:
                # Same code path as drag and drop.
                import_pdfs_with_progress(self, repo, dialog.GetPaths(), on_added=self.refresh)

    def on_open_pdf(self, event: wx.ListEvent) -> None:
        item_id = int(self.item_list.GetItemText(event.GetIndex(), 0))
        open_item_pdf(self, repo, item_id)

    def on_find_duplicates(self, event: wx.CommandEvent) -> None:
        if show_duplicates(self, repo):
            self.refresh()


def main() -> None:
    """Seed the demo library and open the window."""
    app = wx.App()
    seed_demo_library()
    DemoFrame().Show()
    app.MainLoop()


if __name__ == "__main__":
    main()
