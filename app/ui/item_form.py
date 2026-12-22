"""Item detail and editing form for the right pane."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import wx

from app.models import CREATOR_ROLES, ITEM_TYPES, Creator, Item


ITEM_TYPE_LABELS: dict[str, str] = {
    "journalArticle": "Journal Article",
    "book": "Book",
    "webpage": "Web Page",
    "thesis": "Thesis",
}

# Fields visible for each item type (title, creators, date, abstract, extra are always shown).
TYPE_FIELDS: dict[str, set[str]] = {
    "journalArticle": {"publication", "volume", "issue", "pages", "doi", "url"},
    "book": {"publisher", "place", "isbn", "pages", "url"},
    "webpage": {"publication", "url", "access_date"},
    "thesis": {"university", "thesis_type", "place", "pages", "url"},
}

ALL_OPTIONAL_FIELDS: tuple[tuple[str, str], ...] = (
    ("publication", "Publication / Website"),
    ("volume", "Volume"),
    ("issue", "Issue"),
    ("pages", "Pages"),
    ("publisher", "Publisher"),
    ("place", "Place"),
    ("university", "University"),
    ("thesis_type", "Thesis Type"),
    ("doi", "DOI"),
    ("isbn", "ISBN"),
    ("url", "URL"),
    ("access_date", "Access Date"),
)
FIELD_HINTS: dict[str, str] = {
    "publication": "e.g., Nature or website name",
    "volume": "e.g., 12",
    "issue": "e.g., 3",
    "pages": "e.g., 45-60",
    "publisher": "e.g., Springer",
    "place": "e.g., New York",
    "university": "e.g., MIT",
    "thesis_type": "e.g., Master's thesis",
    "doi": "e.g., 10.1000/xyz123",
    "isbn": "e.g., 978-0-13-110362-7",
    "url": "https://...",
    "access_date": "e.g., YYYY-MM-DD",
}

class ItemFormPanel(wx.ScrolledWindow):
    """Scrollable form for viewing and editing a bibliographic Item."""

    def __init__(
        self,
        parent: wx.Window,
        repo: Any,
        on_saved: Callable[[int], None] | None = None,
    ) -> None:
        super().__init__(parent, style=wx.VSCROLL)
        self.repo = repo
        self.on_saved = on_saved
        self._current_item: Item | None = None
        self._read_only: bool = False
        self._creator_rows: list[tuple[wx.BoxSizer, wx.Choice, wx.TextCtrl, wx.TextCtrl, wx.Button]] = []
        self._field_widgets: dict[str, tuple[wx.StaticText, wx.TextCtrl]] = {}

        self.SetScrollRate(0, 12)
        self._build_ui()
        self.set_item(None)

    def _build_ui(self) -> None:
        self._root = wx.BoxSizer(wx.VERTICAL)

        # Empty-state placeholder
        self._empty_label = wx.StaticText(self, label="Select an item to view or edit its details.")
        self._root.Add(self._empty_label, 0, wx.ALL, 12)

        # Main form container
        self._form_panel = wx.Panel(self)
        form_sizer = wx.BoxSizer(wx.VERTICAL)

        # Item type & core fields
        grid = wx.FlexGridSizer(cols=2, vgap=6, hgap=8)
        grid.AddGrowableCol(1, 1)

        grid.Add(wx.StaticText(self._form_panel, label="Item Type"), 0, wx.ALIGN_CENTER_VERTICAL)
        self._type_choice = wx.Choice(
            self._form_panel, choices=[ITEM_TYPE_LABELS[t] for t in ITEM_TYPES]
        )
        self._type_choice.Bind(wx.EVT_CHOICE, self._on_type_changed)
        grid.Add(self._type_choice, 1, wx.EXPAND)

        grid.Add(wx.StaticText(self._form_panel, label="Title"), 0, wx.ALIGN_CENTER_VERTICAL)
        self._title_ctrl = wx.TextCtrl(self._form_panel)
        self._title_ctrl.SetHint("Required")
        grid.Add(self._title_ctrl, 1, wx.EXPAND)

        grid.Add(wx.StaticText(self._form_panel, label="Date"), 0, wx.ALIGN_CENTER_VERTICAL)
        self._date_ctrl = wx.TextCtrl(self._form_panel)
        self._date_ctrl.SetHint("e.g., 2024 or 2024-05-12")
        grid.Add(self._date_ctrl, 1, wx.EXPAND)

        for field_name, label_text in ALL_OPTIONAL_FIELDS:
            lbl = wx.StaticText(self._form_panel, label=label_text)
            ctrl = wx.TextCtrl(self._form_panel)
            hint = FIELD_HINTS.get(field_name)
            if hint:
                ctrl.SetHint(hint)
            self._field_widgets[field_name] = (lbl, ctrl)
            grid.Add(lbl, 0, wx.ALIGN_CENTER_VERTICAL)
            grid.Add(ctrl, 1, wx.EXPAND)

        form_sizer.Add(grid, 0, wx.EXPAND | wx.ALL, 8)

        def section_label(text: str) -> wx.StaticText:
            lbl = wx.StaticText(self._form_panel, label=text)
            lbl.SetFont(lbl.GetFont().Bold())
            return lbl

        # Creators section
        form_sizer.Add(wx.StaticLine(self._form_panel), 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        creators_header = wx.BoxSizer(wx.HORIZONTAL)
        creators_header.Add(section_label("Creators"), 1, wx.ALIGN_CENTER_VERTICAL)
        self._add_creator_btn = wx.Button(self._form_panel, label="+ Add", style=wx.BU_EXACTFIT)
        self._add_creator_btn.Bind(wx.EVT_BUTTON, lambda _e: self._add_creator_row())
        creators_header.Add(self._add_creator_btn, 0)
        form_sizer.Add(creators_header, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)

        self._creators_sizer = wx.BoxSizer(wx.VERTICAL)
        form_sizer.Add(self._creators_sizer, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        # Abstract & Extra
        form_sizer.Add(wx.StaticLine(self._form_panel), 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        form_sizer.Add(section_label("Abstract"), 0, wx.LEFT | wx.RIGHT, 8)
        form_sizer.AddSpacer(4)
        self._abstract_ctrl = wx.TextCtrl(
            self._form_panel, style=wx.TE_MULTILINE, size=(-1, 70)
        )
        form_sizer.Add(self._abstract_ctrl, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        form_sizer.Add(section_label("Extra"), 0, wx.LEFT | wx.RIGHT, 8)
        form_sizer.AddSpacer(4)
        self._extra_ctrl = wx.TextCtrl(self._form_panel, style=wx.TE_MULTILINE, size=(-1, 48))
        form_sizer.Add(self._extra_ctrl, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        # Action buttons
        form_sizer.Add(wx.StaticLine(self._form_panel), 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        btn_row = wx.BoxSizer(wx.HORIZONTAL)
        self._save_btn = wx.Button(self._form_panel, label="Save Changes")
        self._save_btn.Bind(wx.EVT_BUTTON, self._on_save)
        self._reset_btn = wx.Button(self._form_panel, label="Revert")
        self._reset_btn.Bind(wx.EVT_BUTTON, self._on_reset)
        btn_row.Add(self._save_btn, 0, wx.RIGHT, 6)
        btn_row.Add(self._reset_btn, 0)
        form_sizer.Add(btn_row, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)




        self._form_panel.SetSizer(form_sizer)
        self._root.Add(self._form_panel, 1, wx.EXPAND)
        self.SetSizer(self._root)

    def set_item(self, item: Item | None, read_only: bool = False) -> None:
        """Load an Item into the form, or clear it when item is None."""
        self._current_item = item
        self._read_only = read_only

        self.Freeze()
        try:
            if item is None:
                self._empty_label.Show()
                self._form_panel.Hide()
                self.Layout()
                self.FitInside()
                return

            self._empty_label.Hide()
            self._form_panel.Show()

            type_idx = ITEM_TYPES.index(item.item_type) if item.item_type in ITEM_TYPES else 0
            self._type_choice.SetSelection(type_idx)
            self._title_ctrl.SetValue(item.title)
            self._date_ctrl.SetValue(item.date)

            for field_name, (_lbl, ctrl) in self._field_widgets.items():
                ctrl.SetValue(getattr(item, field_name, "") or "")

            self._abstract_ctrl.SetValue(item.abstract)
            self._extra_ctrl.SetValue(item.extra)

            self._clear_creator_rows()
            for creator in item.creators:
                self._add_creator_row(creator, relayout=False)

            self._update_visible_fields(ITEM_TYPES[type_idx])
            self._set_controls_enabled(not read_only)
            self.Layout()
            self.FitInside()
        finally:
            self.Thaw()

    def focus_title(self) -> None:
        """Focus and select the title field (useful right after creating a new item)."""
        self._title_ctrl.SetFocus()
        self._title_ctrl.SelectAll()

    def _set_controls_enabled(self, enabled: bool) -> None:
        self._type_choice.Enable(enabled)
        self._title_ctrl.Enable(enabled)
        self._date_ctrl.Enable(enabled)
        self._abstract_ctrl.Enable(enabled)
        self._extra_ctrl.Enable(enabled)
        self._add_creator_btn.Enable(enabled)
        self._save_btn.Enable(enabled)
        self._reset_btn.Enable(enabled)
        for _lbl, ctrl in self._field_widgets.values():
            ctrl.Enable(enabled)
        for _sizer, role, last, first, rm_btn in self._creator_rows:
            role.Enable(enabled)
            last.Enable(enabled)
            first.Enable(enabled)
            rm_btn.Enable(enabled)

    def _update_visible_fields(self, item_type: str) -> None:
        visible = TYPE_FIELDS.get(item_type, set())
        for field_name, (lbl, ctrl) in self._field_widgets.items():
            show = field_name in visible
            lbl.Show(show)
            ctrl.Show(show)
        self._form_panel.Layout()
        self.FitInside()

    def _on_type_changed(self, _event: wx.CommandEvent) -> None:
        idx = self._type_choice.GetSelection()
        if idx != wx.NOT_FOUND:
            self._update_visible_fields(ITEM_TYPES[idx])

    def _clear_creator_rows(self) -> None:
        for row_sizer, role, last, first, rm_btn in self._creator_rows:
            for widget in (role, last, first, rm_btn):
                widget.Destroy()
            self._creators_sizer.Remove(row_sizer)
        self._creator_rows.clear()

    def _add_creator_row(
        self,
        creator: Creator | None = None,
        relayout: bool = True,
    ) -> None:
        row = wx.BoxSizer(wx.HORIZONTAL)
        role_choice = wx.Choice(self._form_panel, choices=list(CREATOR_ROLES))
        role_val = creator.role if creator and creator.role in CREATOR_ROLES else "author"
        role_choice.SetSelection(CREATOR_ROLES.index(role_val))

        last_ctrl = wx.TextCtrl(self._form_panel, value=creator.last_name if creator else "")
        last_ctrl.SetHint("Last name")
        first_ctrl = wx.TextCtrl(self._form_panel, value=creator.first_name if creator else "")
        first_ctrl.SetHint("First name")

        rm_btn = wx.Button(self._form_panel, label="×", style=wx.BU_EXACTFIT)
        entry = (row, role_choice, last_ctrl, first_ctrl, rm_btn)
        rm_btn.Bind(wx.EVT_BUTTON, lambda _e, target=entry: self._remove_creator_row(target))

        row.Add(role_choice, 0, wx.RIGHT, 4)
        row.Add(last_ctrl, 1, wx.RIGHT, 4)
        row.Add(first_ctrl, 1, wx.RIGHT, 4)
        row.Add(rm_btn, 0)

        self._creator_rows.append(entry)
        self._creators_sizer.Add(row, 0, wx.EXPAND | wx.TOP, 4)
        if relayout:
            self._form_panel.Layout()
            self.FitInside()

    
    def _remove_creator_row(
        self,
        target: tuple[wx.BoxSizer, wx.Choice, wx.TextCtrl, wx.TextCtrl, wx.Button],
    ) -> None:
        if target not in self._creator_rows:
            return
        row_sizer, role, last, first, rm_btn = target
        self._creator_rows.remove(target)
        for widget in (role, last, first, rm_btn):
            widget.Destroy()
        self._creators_sizer.Remove(row_sizer)
        self._form_panel.Layout()
        self.FitInside()

    def _collect_item(self) -> Item | None:
        if self._current_item is None:
            return None
        title = self._title_ctrl.GetValue().strip()
        if not title:
            wx.MessageBox("Title cannot be empty.", "Validation Error", wx.OK | wx.ICON_WARNING)
            self._title_ctrl.SetFocus()
            return None

        type_idx = self._type_choice.GetSelection()
        item_type = ITEM_TYPES[type_idx] if type_idx != wx.NOT_FOUND else self._current_item.item_type

        creators: list[Creator] = []
        for _row, role_c, last_c, first_c, _rm in self._creator_rows:
            last = last_c.GetValue().strip()
            first = first_c.GetValue().strip()
            if last or first:
                role = CREATOR_ROLES[role_c.GetSelection()]
                creators.append(Creator(last_name=last, first_name=first, role=role))

        # Preserve tags from latest stored version so NotesPanel tag edits aren't overwritten
        latest = self.repo.get_item(self._current_item.id) if self._current_item.id else None
        tags = list(latest.tags) if latest else list(self._current_item.tags)

        values = {name: ctrl.GetValue().strip() for name, (_lbl, ctrl) in self._field_widgets.items()}
        return Item(
            id=self._current_item.id,
            item_type=item_type,
            title=title,
            creators=creators,
            date=self._date_ctrl.GetValue().strip(),
            publication=values["publication"],
            volume=values["volume"],
            issue=values["issue"],
            pages=values["pages"],
            publisher=values["publisher"],
            place=values["place"],
            university=values["university"],
            thesis_type=values["thesis_type"],
            doi=values["doi"],
            isbn=values["isbn"],
            url=values["url"],
            access_date=values["access_date"],
            abstract=self._abstract_ctrl.GetValue().strip(),
            extra=self._extra_ctrl.GetValue().strip(),
            tags=tags,
        )

    def _on_save(self, _event: wx.CommandEvent) -> None:
        if self._read_only or self._current_item is None:
            return
        updated = self._collect_item()
        if updated is None:
            return
        if updated.id is None:
            updated.id = self.repo.add_item(updated)
        else:
            self.repo.update_item(updated)
        self._current_item = updated
        if self.on_saved and updated.id is not None:
            self.on_saved(updated.id)

    def _on_reset(self, _event: wx.CommandEvent) -> None:
        if self._current_item is None:
            return
        if self._current_item.id is not None:
            fresh = self.repo.get_item(self._current_item.id)
            self.set_item(fresh, read_only=self._read_only)
        else:
            self.set_item(None)