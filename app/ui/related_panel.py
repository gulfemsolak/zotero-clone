"""Right-pane "Related" tab: items the user linked to the selected one."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import wx

from app.db.text_search import fold_for_search, text_matches
from app.models import Item
from app.services.duplicates import extract_year
from app.ui.notes_panel import _get_palette, _SurfaceCard


def describe(item: Item) -> str:
    """One line that is enough to recognise an item: 'LeCun 2015 – Deep learning'."""
    names = [c.last_name or c.first_name for c in item.creators]
    who = names[0] + (" et al." if len(names) > 1 else "") if names else ""
    start = " ".join(x for x in (who, extract_year(item.date)) if x)
    title = item.title or "(Untitled)"
    return f"{start} – {title}" if start else title


class RelatedPanel(wx.Panel):
    """List of related items with Add and Remove; a double click opens one."""

    def __init__(
        self, parent: wx.Window, repo: Any, on_open_item: Callable[[int], None]
    ) -> None:
        super().__init__(parent)
        self.repo = repo
        self.on_open_item = on_open_item
        self._item: Item | None = None
        self._read_only = False
        self._related: list[Item] = []

        self._card = card = _SurfaceCard(self, _get_palette("light"))
        self._title = wx.StaticText(card, label="Related Items")
        title_font = self._title.GetFont().Bold()
        title_font.SetPointSize(title_font.GetPointSize() + 1)
        self._title.SetFont(title_font)
        self._hint = wx.StaticText(card, label="")
        self.list = wx.ListBox(card, style=wx.LB_EXTENDED | wx.LB_HSCROLL | wx.BORDER_NONE)
        self.btn_add = wx.Button(card, label="Add...")
        self.btn_remove = wx.Button(card, label="Remove")
        self.btn_open = wx.Button(card, label="Show in Library")

        buttons = wx.BoxSizer(wx.HORIZONTAL)
        for button in (self.btn_add, self.btn_remove, self.btn_open):
            buttons.Add(button, 0, wx.RIGHT, 6)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self._title, 0, wx.LEFT | wx.RIGHT | wx.TOP, 14)
        sizer.Add(self._hint, 0, wx.LEFT | wx.RIGHT | wx.TOP, 14)
        sizer.Add(self.list, 1, wx.EXPAND | wx.ALL, 12)
        sizer.Add(buttons, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)
        card.SetSizer(sizer)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(card, 1, wx.EXPAND | wx.ALL, 10)
        self.SetSizer(outer)

        self.btn_add.Bind(wx.EVT_BUTTON, self._on_add)
        self.btn_remove.Bind(wx.EVT_BUTTON, lambda _e: self.remove_selected())
        self.btn_open.Bind(wx.EVT_BUTTON, lambda _e: self._open_selected())
        self.list.Bind(wx.EVT_LISTBOX, lambda _e: self._update_buttons())
        self.list.Bind(wx.EVT_LISTBOX_DCLICK, lambda _e: self._open_selected())
        self.set_item(None)

    def apply_palette(self, palette: dict[str, wx.Colour]) -> None:
        """Use the colours of the main window."""
        self.SetBackgroundColour(palette["bg"])
        self._card.set_palette(palette)
        self.list.SetBackgroundColour(palette["surface"])
        self.list.SetForegroundColour(palette["text"])
        self._title.SetForegroundColour(palette["text"])
        self._hint.SetForegroundColour(palette["muted"])
        self.Refresh()

    def set_item(self, item: Item | None, read_only: bool = False) -> None:
        """Show the items related to this one."""
        self._item = item if item is not None and item.id is not None else None
        self._read_only = read_only
        self._related = self.repo.list_related(self._item.id) if self._item else []
        self.list.Set([describe(related) for related in self._related])
        if self._item is None:
            hint = "Select an item to see its related items."
        elif not self._related:
            hint = "No related items yet."
        else:
            hint = "Double-click an item to show it in the library."
        self._hint.SetLabel(hint)
        self._update_buttons()
        self._card.Layout()

    def _update_buttons(self) -> None:
        editable = self._item is not None and not self._read_only
        selected = len(self.list.GetSelections())
        self.btn_add.Enable(editable)
        self.btn_remove.Enable(editable and selected > 0)
        self.btn_open.Enable(selected == 1)

    def _on_add(self, _event: wx.CommandEvent) -> None:
        if self._item is None:
            return
        taken = {self._item.id} | {related.id for related in self._related}
        choices = [item for item in self.repo.list_items() if item.id not in taken]
        with ChooseItemsDialog(self, choices) as dialog:
            if dialog.ShowModal() == wx.ID_OK:
                self.add_related(dialog.chosen_ids())

    def add_related(self, item_ids: list[int]) -> None:
        if self._item is None:
            return
        for item_id in item_ids:
            self.repo.add_relation(self._item.id, item_id)
        self.set_item(self._item, self._read_only)

    def remove_selected(self) -> None:
        if self._item is None:
            return
        for row in self.list.GetSelections():
            self.repo.remove_relation(self._item.id, self._related[row].id)
        self.set_item(self._item, self._read_only)

    def _open_selected(self) -> None:
        rows = self.list.GetSelections()
        if len(rows) == 1:
            # This rebuilds the list, so let the mouse event finish first.
            wx.CallAfter(self.on_open_item, self._related[rows[0]].id)


class ChooseItemsDialog(wx.Dialog):
    """Choose one or more items from a list that can be narrowed by typing."""

    def __init__(self, parent: wx.Window, items: list[Item]) -> None:
        super().__init__(parent, title="Add Related Items",
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self._items = sorted(items, key=lambda item: fold_for_search(describe(item)))
        self._shown: list[Item] = []
        self._chosen: set[int] = set()

        self.filter = wx.TextCtrl(self)
        self.filter.SetHint("Type to filter by author, year or title")
        self.list = wx.CheckListBox(self, size=self.FromDIP(wx.Size(460, 320)))
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.filter, 0, wx.EXPAND | wx.ALL, 10)
        sizer.Add(self.list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
        sizer.Add(self.CreateButtonSizer(wx.OK | wx.CANCEL), 0, wx.EXPAND | wx.ALL, 10)
        self.SetSizerAndFit(sizer)
        self.filter.Bind(wx.EVT_TEXT, lambda _e: self._fill())
        self.list.Bind(wx.EVT_CHECKLISTBOX, self._on_check)
        self._fill()
        self.filter.SetFocus()

    def _fill(self) -> None:
        self._shown = [i for i in self._items if text_matches(self.filter.GetValue(), describe(i))]
        self.list.Set([describe(item) for item in self._shown])
        for row, item in enumerate(self._shown):
            self.list.Check(row, item.id in self._chosen)

    def _on_check(self, event: wx.CommandEvent) -> None:
        item_id = self._shown[event.GetInt()].id
        if self.list.IsChecked(event.GetInt()):
            self._chosen.add(item_id)
        else:
            self._chosen.discard(item_id)

    def chosen_ids(self) -> list[int]:
        """Ids of all ticked items, also those hidden by the filter now."""
        return sorted(self._chosen)
