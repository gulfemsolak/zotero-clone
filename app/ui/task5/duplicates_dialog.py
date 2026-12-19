"""'Duplicate Items' dialog: review duplicate groups and merge them.

Task 2 usage (one line):  merged = show_duplicates(self, repo)
"""

from __future__ import annotations

import wx

from app.models import Creator, Item
from app.services.duplicates import find_all_duplicates, merge_items
from app.ui.task5.formatting import BORDER, DIFFERENT_BACKGROUND, TYPE_LABELS, WARNING_TEXT

FIELD_COLUMN_WIDTH = 100

# (label, how to show that field) for the comparison table.
FIELDS = [
    ("Type", lambda i: TYPE_LABELS.get(i.item_type, i.item_type)),
    ("Title", lambda i: i.title),
    ("Authors", lambda i: "; ".join(_full_name(c) for c in i.creators)),
    ("Date", lambda i: i.date),
    ("Publication", lambda i: i.publication),
    ("Volume", lambda i: i.volume),
    ("Issue", lambda i: i.issue),
    ("Pages", lambda i: i.pages),
    ("Publisher", lambda i: i.publisher),
    ("Place", lambda i: i.place),
    ("DOI", lambda i: i.doi),
    ("ISBN", lambda i: i.isbn),
    ("URL", lambda i: i.url),
    ("Tags", lambda i: ", ".join(i.tags)),
    ("Abstract", lambda i: i.abstract[:80] + ("…" if len(i.abstract) > 80 else "")),
    ("Extra", lambda i: i.extra),
]


def show_duplicates(parent: wx.Window, repo) -> int:
    """Show the dialog; return how many merges the user made."""
    dialog = DuplicatesDialog(parent, repo)
    dialog.ShowModal()
    merged = dialog.merged_count
    dialog.Destroy()
    return merged


def _full_name(creator: Creator) -> str:
    # "LeCun, Yann", or just "LeCun" when the first name is unknown.
    return ", ".join(part for part in (creator.last_name, creator.first_name) if part)


def comparison_rows(a: Item, b: Item) -> list[tuple[str, str, str]]:
    """Rows (field, value in A, value in B), skipping fields empty in both."""
    rows = [(label, show(a), show(b)) for label, show in FIELDS]
    return [row for row in rows if row[1] or row[2]]


class DuplicatesDialog(wx.Dialog):
    """Groups on the left; side-by-side comparison and merge on the right."""

    def __init__(self, parent: wx.Window | None, repo):
        super().__init__(parent, title="Duplicate Items",
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.repo = repo
        self.merged_count = 0
        self.groups: list[list[Item]] = []
        self._build()
        self.SetMinSize((820, 460))
        self.SetSize((900, 520))
        self.reload()

    def _build(self) -> None:
        self.group_list = wx.ListBox(self, size=(240, -1))
        self.group_list.Bind(wx.EVT_LISTBOX, lambda event: self.show_group())
        self.empty_label = wx.StaticText(self, label="No duplicates found. Your library is clean.")

        self.table = wx.ListCtrl(self, style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.BORDER_THEME)
        for column, title in enumerate(("Field", "Item A", "Item B")):
            self.table.InsertColumn(column, title, width=FIELD_COLUMN_WIDTH)
        self.table.Bind(wx.EVT_SIZE, self.on_table_resized)
        self.keep_choice = wx.RadioBox(self, label="Keep", choices=["Item A", "Item B"])
        self.merge_button = wx.Button(self, label="Merge")
        self.merge_button.SetBitmap(wx.ArtProvider.GetBitmap(wx.ART_TICK_MARK, wx.ART_BUTTON))
        self.merge_button.Bind(wx.EVT_BUTTON, self.on_merge)
        hint = wx.StaticText(self, label="Highlighted rows differ. Empty fields of the kept "
                                         "item are filled from the other, and its notes and PDFs "
                                         "move to the kept item; the other goes to the trash.")
        hint.SetForegroundColour(wx.SystemSettings.GetColour(wx.SYS_COLOUR_GRAYTEXT))
        hint.Wrap(480)

        right = wx.BoxSizer(wx.VERTICAL)
        right.Add(self.table, 1, wx.EXPAND)
        right.Add(hint, 0, wx.TOP, BORDER // 2)
        actions = wx.BoxSizer()
        actions.Add(self.keep_choice, 1, wx.RIGHT, BORDER)
        actions.Add(self.merge_button, 0, wx.ALIGN_BOTTOM)
        right.Add(actions, 0, wx.EXPAND | wx.TOP, BORDER)

        left = wx.BoxSizer(wx.VERTICAL)
        left.Add(wx.StaticText(self, label="Duplicate groups"), 0, wx.BOTTOM, BORDER // 2)
        left.Add(self.group_list, 1, wx.EXPAND)

        # Everything except the message and Close, so reload() can hide it.
        self.body = wx.BoxSizer()
        self.body.Add(left, 0, wx.EXPAND | wx.RIGHT, BORDER)
        self.body.Add(right, 1, wx.EXPAND)
        main = wx.BoxSizer(wx.VERTICAL)
        main.Add(self.empty_label, 0, wx.ALL, BORDER)
        main.Add(self.body, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, BORDER)
        main.Add(self.CreateButtonSizer(wx.CLOSE), 0, wx.EXPAND | wx.ALL, BORDER)
        self.SetSizer(main)
        self.Bind(wx.EVT_BUTTON, lambda event: self.EndModal(wx.ID_CLOSE), id=wx.ID_CLOSE)

    def on_table_resized(self, event: wx.SizeEvent) -> None:
        # Items A and B share the space next to the "Field" column equally,
        # so the comparison always uses the full width of the dialog.
        free = self.table.GetClientSize().width - FIELD_COLUMN_WIDTH
        for column in (1, 2):
            self.table.SetColumnWidth(column, max(120, free // 2))
        event.Skip()

    def reload(self, select: int = 0) -> None:
        """Search the library again and show the groups."""
        self.groups = find_all_duplicates(self.repo)
        self.group_list.Set([f"{group[0].title}  ({len(group)} items)" for group in self.groups])
        if not self.groups:
            # Nothing to compare: show only the message and Close, in a
            # small dialog, instead of empty list and table panes.
            self.body.ShowItems(False)
            self.empty_label.Show()
            self.SetMinSize(wx.DefaultSize)
            self.Fit()
            return
        self.body.ShowItems(True)
        self.empty_label.Hide()
        self.group_list.SetSelection(min(select, len(self.groups) - 1))
        self.show_group()
        self.Layout()

    def show_group(self) -> None:
        """Compare the first two items of the selected group.

        A group of three is handled in two merges: after the first merge the
        group is found again with one item fewer.
        """
        self.table.DeleteAllItems()
        index = self.group_list.GetSelection()
        if index == wx.NOT_FOUND:
            return
        a, b = self.groups[index][:2]
        for row, (label, value_a, value_b) in enumerate(comparison_rows(a, b)):
            self.table.InsertItem(row, label)
            self.table.SetItem(row, 1, value_a)
            self.table.SetItem(row, 2, value_b)
            if value_a != value_b:
                self.table.SetItemBackgroundColour(row, DIFFERENT_BACKGROUND)
                self.table.SetItemTextColour(row, WARNING_TEXT)
        self.keep_choice.SetItemLabel(0, f"Item A (#{a.id})")
        self.keep_choice.SetItemLabel(1, f"Item B (#{b.id})")
        # Default to the older item: it is usually the one the user knows.
        self.keep_choice.SetSelection(0)

    def on_merge(self, event: wx.CommandEvent) -> None:
        index = self.group_list.GetSelection()
        if index == wx.NOT_FOUND:
            return
        a, b = self.groups[index][:2]
        keep, remove = (a, b) if self.keep_choice.GetSelection() == 0 else (b, a)
        merge_items(keep.id, remove.id, self.repo)
        self.merged_count += 1
        self.reload(select=index)
