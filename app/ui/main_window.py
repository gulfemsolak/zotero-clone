"""3-pane main window integrating collections, item list, detail form, and services."""

from __future__ import annotations

from typing import Any

import unicodedata
import wx

from app.services import bibliography, bibtex
from app.services.bibliography import format_bibliography
from app.services.duplicates import extract_year
from app.models import ITEM_TYPES, Item
from app.ui.collection_tree import CollectionSidebarPanel
from app.ui.item_form import ITEM_TYPE_LABELS, ItemFormPanel
from app.ui.notes_panel import NotesPanel
from app.ui.task5 import (
    PdfDropTarget,
    add_item_by_identifier,
    import_pdfs_with_progress,
    open_item_pdf,
    show_duplicates,
)


def format_creators_short(item: Item) -> str:
    """Format creators compactly for the center item list."""
    if not item.creators:
        return ""
    first = item.creators[0].last_name or item.creators[0].first_name
    if len(item.creators) == 1:
        return first
    if len(item.creators) == 2:
        second = item.creators[1].last_name or item.creators[1].first_name
        return f"{first} & {second}"
    return f"{first} et al."


# 29 Turkish letters + q, w, x in standard international positions
_TR_ALPHABET = "abcçdefgğhıijklmnoöpqrsştuüvwxyz"
_TR_RANK: dict[str, int] = {ch: idx for idx, ch in enumerate(_TR_ALPHABET)}

_SORT_SUBMENU_LABELS: tuple[tuple[str, str], ...] = (
    ("ASC (A–Z)", "DESC (Z–A)"),          # Title
    ("ASC (A–Z)", "DESC (Z–A)"),          # Creator
    ("ASC (Old–New)", "DESC (New–Old)"),  # Year
    ("ASC (A–Z)", "DESC (Z–A)"),          # Type
    ("ASC (A–Z)", "DESC (Z–A)"),          # Publication
)


def _tr_sort_key(text: str) -> tuple[tuple[int, int], ...]:
    """Cross-platform, case-insensitive Turkish alphabetical sort key."""
    if not text:
        return ()
    normalized = unicodedata.normalize("NFC", text).strip()
    lowered = normalized.replace("İ", "i").replace("I", "ı").lower().replace("i\u0307", "i")

    result: list[tuple[int, int]] = []
    for ch in lowered:
        rank = _TR_RANK.get(ch)
        if rank is not None:
            result.append((1, rank))
        elif ch.isspace():
            result.append((0, 0))
        elif ch.isdigit():
            result.append((0, 1 + ord(ch)))
        else:
            base = unicodedata.normalize("NFD", ch)[0]
            base_rank = _TR_RANK.get(base)
            if base_rank is not None:
                result.append((1, base_rank))
            else:
                result.append((2, ord(ch)))
    return tuple(result)


class MainWindow(wx.Frame):
    """Main 3-pane Zotero clone window."""

    def __init__(self, repo: Any) -> None:
        super().__init__(None, title="Zotero Clone", size=(1280, 760))
        self.repo = repo
        self._items: list[Item] = []
        self._raw_items: list[Item] = []
        self._in_trash: bool = False
        self._selected_item_id: int | None = None
        self._sort_col: int | None = None
        self._sort_desc: bool = False
        self._column_titles = ("Title", "Creator", "Year", "Type", "Publication")
        self._suppress_selection_events: bool = False

        self._build_menu_bar()
        self._build_toolbar()
        self._build_panes()
        self._update_action_states()
        self.CreateStatusBar()

        self.Bind(wx.EVT_CLOSE, self._on_close)

        # Initial load
        self.sidebar.refresh()
        self.notes_panel.refresh_collections()
        self.Centre()

    # --- UI construction ---------------------------------------------------

    def _build_menu_bar(self) -> None:
        menubar = wx.MenuBar()

        # File menu
        file_menu = wx.Menu()
        new_sub = wx.Menu()
        for item_type in ITEM_TYPES:
            mi = new_sub.Append(wx.ID_ANY, ITEM_TYPE_LABELS[item_type])
            self.Bind(wx.EVT_MENU, lambda _e, t=item_type: self._create_new_item(t), mi)
        file_menu.AppendSubMenu(new_sub, "&New Item")

        add_id_mi = file_menu.Append(wx.ID_ANY, "Add Item by &DOI / ISBN...\tCtrl+Shift+I")
        self.Bind(wx.EVT_MENU, self._on_add_by_identifier, add_id_mi)

        import_pdf_mi = file_menu.Append(wx.ID_ANY, "Import &PDF...\tCtrl+Shift+P")
        self.Bind(wx.EVT_MENU, self._on_import_pdfs, import_pdf_mi)

        file_menu.AppendSeparator()
        import_bib_mi = file_menu.Append(wx.ID_ANY, "Import &BibTeX...")
        self.Bind(wx.EVT_MENU, self._on_import_bibtex, import_bib_mi)

        export_bib_mi = file_menu.Append(wx.ID_ANY, "&Export BibTeX...")
        self.Bind(wx.EVT_MENU, self._on_export_bibtex, export_bib_mi)

        file_menu.AppendSeparator()
        exit_mi = file_menu.Append(wx.ID_EXIT, "E&xit\tCtrl+Q")
        self.Bind(wx.EVT_MENU, lambda _e: self.Close(), exit_mi)
        menubar.Append(file_menu, "&File")

        # Edit menu
        edit_menu = wx.Menu()
        self._delete_mi = edit_menu.Append(wx.ID_ANY, "Move to &Trash\tDel")
        self.Bind(wx.EVT_MENU, self._on_delete_selected, self._delete_mi)

        self._restore_mi = edit_menu.Append(wx.ID_ANY, "&Restore from Trash")
        self.Bind(wx.EVT_MENU, self._on_restore_selected, self._restore_mi)

        empty_trash_mi = edit_menu.Append(wx.ID_ANY, "&Empty Trash...")
        self.Bind(wx.EVT_MENU, self._on_empty_trash, empty_trash_mi)

        edit_menu.AppendSeparator()
        dups_mi = edit_menu.Append(wx.ID_ANY, "Find &Duplicates...")
        self.Bind(wx.EVT_MENU, self._on_show_duplicates, dups_mi)
        menubar.Append(edit_menu, "&Edit")

        # Tools menu
        tools_menu = wx.Menu()
        self._open_pdf_mi = tools_menu.Append(wx.ID_ANY, "&Open PDF\tCtrl+O")
        self.Bind(wx.EVT_MENU, self._on_open_pdf, self._open_pdf_mi)

        tools_menu.AppendSeparator()
        self._apa_mi = tools_menu.Append(wx.ID_ANY, "Copy Citation (&APA)")
        self.Bind(wx.EVT_MENU, lambda _e: self._on_copy_citation("apa"), self._apa_mi)

        self._ieee_mi = tools_menu.Append(wx.ID_ANY, "Copy Citation (&IEEE)")
        self.Bind(wx.EVT_MENU, lambda _e: self._on_copy_citation("ieee"), self._ieee_mi)
        tools_menu.AppendSeparator()
        bib_menu = wx.Menu()
        bib_apa_mi = bib_menu.Append(wx.ID_ANY, "&APA")
        bib_ieee_mi = bib_menu.Append(wx.ID_ANY, "&IEEE")
        self.Bind(wx.EVT_MENU, lambda _e: self._on_create_bibliography("apa"), bib_apa_mi)
        self.Bind(wx.EVT_MENU, lambda _e: self._on_create_bibliography("ieee"), bib_ieee_mi)
        self._bib_sub_mi = tools_menu.AppendSubMenu(
            bib_menu, "Create &Bibliography from Selection"
        )
        menubar.Append(tools_menu, "&Tools")

        self.SetMenuBar(menubar)

    def _build_toolbar(self) -> None:
        tb = self.CreateToolBar(style=wx.TB_HORIZONTAL | wx.TB_TEXT)
        self._toolbar = tb
        icon_size = (16, 16)

        def art(art_id: str) -> wx.Bitmap:
            return wx.ArtProvider.GetBitmap(art_id, wx.ART_TOOLBAR, icon_size)

        new_tool = tb.AddTool(wx.ID_ANY, "New Item", art(wx.ART_NEW), "Create a new item")
        doi_tool = tb.AddTool(wx.ID_ANY, "DOI / ISBN", art(wx.ART_PLUS), "Add by DOI or ISBN")
        pdf_tool = tb.AddTool(wx.ID_ANY, "Import PDF", art(wx.ART_FILE_OPEN), "Import PDF files")
        open_tool = tb.AddTool(wx.ID_ANY, "Open PDF", art(wx.ART_NORMAL_FILE), "Open attached PDF")
        dup_tool = tb.AddTool(wx.ID_ANY, "Duplicates", art(wx.ART_FIND), "Find duplicate items")
        bib_tool = tb.AddTool(wx.ID_ANY, "Bibliography", art(wx.ART_COPY), "Create bibliography from selection")
        tb.AddSeparator()
        del_tool = tb.AddTool(wx.ID_ANY, "Delete", art(wx.ART_DELETE), "Move selected item to Trash")
        restore_tool = tb.AddTool(wx.ID_ANY, "Restore", art(wx.ART_UNDO), "Restore item from Trash")

        self._open_tool_id = open_tool.GetId()
        self._bib_tool_id = bib_tool.GetId()
        self._del_tool_id = del_tool.GetId()
        self._restore_tool_id = restore_tool.GetId()
        tb.Realize()

        self.Bind(wx.EVT_TOOL, self._on_new_item_menu, new_tool)
        self.Bind(wx.EVT_TOOL, self._on_add_by_identifier, doi_tool)
        self.Bind(wx.EVT_TOOL, self._on_import_pdfs, pdf_tool)
        self.Bind(wx.EVT_TOOL, self._on_open_pdf, open_tool)
        self.Bind(wx.EVT_TOOL, self._on_show_duplicates, dup_tool)
        self.Bind(wx.EVT_TOOL, self._on_bibliography_menu, bib_tool)
        self.Bind(wx.EVT_TOOL, self._on_delete_selected, del_tool)
        self.Bind(wx.EVT_TOOL, self._on_restore_selected, restore_tool)

    def _build_panes(self) -> None:
        # Outer splitter: [Left Sidebar] | [Center + Right]
        self._outer_splitter = wx.SplitterWindow(self, style=wx.SP_LIVE_UPDATE)
        self._outer_splitter.SetMinimumPaneSize(200)

        # Inner splitter: [Center Item List] | [Right Detail Notebook]
        self._inner_splitter = wx.SplitterWindow(self._outer_splitter, style=wx.SP_LIVE_UPDATE)
        self._inner_splitter.SetMinimumPaneSize(340)

        # Left pane (Task 3)
        self.sidebar = CollectionSidebarPanel(
            self._outer_splitter,
            self.repo,
            on_items_changed=self.update_item_list,
        )

        # Center pane (Header bar + Item list)
        self._center_panel = wx.Panel(self._inner_splitter)
        center_sizer = wx.BoxSizer(wx.VERTICAL)

        header_sizer = wx.BoxSizer(wx.HORIZONTAL)
        self._count_label = wx.StaticText(self._center_panel, label="0 Items")
        count_font = self._count_label.GetFont()
        count_font.MakeBold()
        self._count_label.SetFont(count_font)

        self._sort_btn = wx.Button(self._center_panel, label="Sort ▾")
        self._sort_btn.Bind(wx.EVT_BUTTON, self._on_sort_button)

        header_sizer.Add(self._count_label, 0, wx.ALIGN_CENTER_VERTICAL)
        header_sizer.AddStretchSpacer(1)
        header_sizer.Add(self._sort_btn, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 8)

        self.item_list = wx.ListCtrl(
            self._center_panel,
            style=wx.LC_REPORT | wx.BORDER_SUNKEN,
        )
        self.item_list.InsertColumn(0, "Title", width=260)
        self.item_list.InsertColumn(1, "Creator", width=140)
        self.item_list.InsertColumn(2, "Year", width=95)
        self.item_list.InsertColumn(3, "Type", width=110)
        self.item_list.InsertColumn(4, "Publication", width=160)

        self.item_list.Bind(wx.EVT_LIST_ITEM_SELECTED, self._on_item_selected)
        self.item_list.Bind(wx.EVT_LIST_ITEM_DESELECTED, self._on_item_deselected)
        self.item_list.Bind(wx.EVT_LIST_ITEM_ACTIVATED, self._on_open_pdf)
        self.item_list.Bind(wx.EVT_CONTEXT_MENU, self._on_list_context_menu)
        self.item_list.Bind(wx.EVT_LIST_COL_CLICK, self._on_column_click)

        # Task 5: Drag-and-drop PDFs onto item list
        self.item_list.SetDropTarget(PdfDropTarget(self, self.repo, on_added=self.refresh))

        center_sizer.Add(header_sizer, 0, wx.EXPAND | wx.ALL, 6)
        center_sizer.Add(self.item_list, 1, wx.EXPAND)
        self._center_panel.SetSizer(center_sizer)
        self._set_sort_button_label("Sort ▾")

        # Right pane (Notebook: Info + NotesPanel)
        self._right_notebook = wx.Notebook(self._inner_splitter)
        self.item_form = ItemFormPanel(
            self._right_notebook,
            self.repo,
            on_saved=self._on_item_saved,
        )
        self.notes_panel = NotesPanel(
            self._right_notebook,
            self.repo,
            on_tags_changed=self.sidebar.refresh_tags,
            on_collections_changed=self.sidebar.refresh,
        )
        self.sidebar.on_collections_changed = self.notes_panel.refresh_collections

        self._right_notebook.AddPage(self.item_form, "Info")
        self._right_notebook.AddPage(self.notes_panel, "Notes && Tags")

        self._inner_splitter.SplitVertically(self._center_panel, self._right_notebook, 460)
        self._inner_splitter.SetSashGravity(0.6)
        self._outer_splitter.SplitVertically(self.sidebar, self._inner_splitter, 250)
        self._outer_splitter.SetSashGravity(0.0)

    # --- List & selection syncing ------------------------------------------

    def refresh(self, select_item_id: int | None = None) -> None:
        """Reload sidebar, item list, and collections."""
        if select_item_id is not None:
            self._selected_item_id = select_item_id
        self.sidebar.refresh()
        self.notes_panel.refresh_collections()

    def update_item_list(self, items: list[Item], in_trash: bool = False) -> None:
        """Populate the center list from sidebar filter results."""
        if not hasattr(self, "item_list") or not hasattr(self, "notes_panel"):
            return
        self._raw_items = list(items)
        self._items = list(items)
        self._in_trash = in_trash
        self._apply_sort()
        self._populate_item_rows()

    def _populate_item_rows(self, reload_selected: bool = True) -> None:
        prev_id = self._selected_item_id
        selected_row = -1
        selected_item: Item | None = None

        self._suppress_selection_events = True
        self.item_list.Freeze()
        try:
            self.item_list.DeleteAllItems()

            for idx, item in enumerate(self._items):
                row = self.item_list.InsertItem(idx, item.title)
                self.item_list.SetItem(row, 1, format_creators_short(item))
                self.item_list.SetItem(row, 2, extract_year(item.date) if item.date else "")
                self.item_list.SetItem(row, 3, ITEM_TYPE_LABELS.get(item.item_type, item.item_type))
                self.item_list.SetItem(row, 4, item.publication or item.publisher or item.university)
                if item.id is not None:
                    self.item_list.SetItemData(row, item.id)
                    if item.id == prev_id:
                        selected_row = row
                        selected_item = item

            if selected_row != -1:
                self.item_list.Select(selected_row)
        finally:
            self.item_list.Thaw()
            self._suppress_selection_events = False

        if selected_row != -1 and selected_item is not None:
            self.item_list.EnsureVisible(selected_row)
            if reload_selected:
                self.item_form.set_item(selected_item, read_only=self._in_trash)
                self.notes_panel.set_item(selected_item, read_only=self._in_trash)
        else:
            self._selected_item_id = None
            self.item_form.set_item(None)
            self.notes_panel.set_item(None)

        self._update_action_states()

        mode = "Trash" if self._in_trash else "Library"
        status = f"{mode}: {len(self._items)} item(s)"
        count = self.item_list.GetSelectedItemCount()
        if count > 0:
            status += f" — {count} selected"
        self.SetStatusText(status)
        self._update_sort_ui()

    # --- Sorting -----------------------------------------------------------

    @staticmethod
    def _extract_year_int(item: Item) -> int | None:
        if not item.date:
            return None
        raw = str(extract_year(item.date)).strip()
        return int(raw) if raw.isdigit() else None

    def _sort_key_for_item(self, item: Item, col: int) -> Any:
        if col == 0:  # Title
            return _tr_sort_key(item.title or "")
        if col == 1:  # Creator
            return _tr_sort_key(format_creators_short(item) or "")
        if col == 2:  # Year
            return self._extract_year_int(item)
        if col == 3:  # Type
            return _tr_sort_key(ITEM_TYPE_LABELS.get(item.item_type, item.item_type) or "")
        # col == 4: Publication
        pub = item.publication or item.publisher or item.university or ""
        return _tr_sort_key(pub)

    def _apply_sort(self) -> None:
        if self._sort_col is None:
            self._items = list(self._raw_items)
            return
        col = self._sort_col
        desc = self._sort_desc

        non_empty: list[tuple[Any, Item]] = []
        empty: list[Item] = []

        for item in self._items:
            key = self._sort_key_for_item(item, col)
            if key is None or key == ():
                empty.append(item)
            else:
                non_empty.append((key, item))

        # Secondary tie-breaker (Python Timsort is stable)
        if col == 1:
            non_empty.sort(key=lambda pair: _tr_sort_key(pair[1].title or ""))
            dated = [p for p in non_empty if self._extract_year_int(p[1]) is not None]
            undated = [p for p in non_empty if self._extract_year_int(p[1]) is None]
            dated.sort(key=lambda pair: self._extract_year_int(pair[1]) or 0, reverse=True)
            non_empty = dated + undated
        elif col != 0:
            non_empty.sort(key=lambda pair: _tr_sort_key(pair[1].title or ""))

        # Primary sort
        non_empty.sort(key=lambda pair: pair[0], reverse=desc)

        # Keep empty-field rows (e.g., missing Year) at the bottom in both ASC and DESC
        empty.sort(key=lambda item: _tr_sort_key(item.title or ""))

        self._items = [item for _, item in non_empty] + empty

    def _set_sort(self, col: int | None, desc: bool = False) -> None:
        self._sort_col = col
        self._sort_desc = False if col is None else desc
        self._apply_sort()
        self._populate_item_rows(reload_selected=False)

    def _on_sort_button(self, _event: wx.CommandEvent) -> None:
        menu = wx.Menu()
        for col_idx, title in enumerate(self._column_titles):
            sub = wx.Menu()
            asc_label, desc_label = _SORT_SUBMENU_LABELS[col_idx]
            is_active = self._sort_col == col_idx

            # Use CheckItem instead of RadioItem so inactive submenus stay unchecked
            asc_item = sub.AppendCheckItem(wx.ID_ANY, asc_label)
            desc_item = sub.AppendCheckItem(wx.ID_ANY, desc_label)
            asc_item.Check(is_active and not self._sort_desc)
            desc_item.Check(is_active and self._sort_desc)

            menu.Bind(
                wx.EVT_MENU,
                lambda _e, c=col_idx: self._set_sort(c, False),
                id=asc_item.GetId(),
            )
            menu.Bind(
                wx.EVT_MENU,
                lambda _e, c=col_idx: self._set_sort(c, True),
                id=desc_item.GetId(),
            )

            field_label = f"• {title}" if is_active else title
            menu.AppendSubMenu(sub, field_label)

        menu.AppendSeparator()
        reset_item = menu.Append(wx.ID_ANY, "Reset Sort (Default)")
        reset_item.Enable(self._sort_col is not None)
        menu.Bind(
            wx.EVT_MENU,
            lambda _e: self._set_sort(None, False),
            id=reset_item.GetId(),
        )
        pos = wx.Point(0, self._sort_btn.GetSize().height)
        self._sort_btn.PopupMenu(menu, pos)
        menu.Destroy()

    def _on_column_click(self, event: wx.ListEvent) -> None:
        col = event.GetColumn()
        if col < 0 or col >= len(self._column_titles):
            return
        default_desc = col == 2
        if self._sort_col != col:
            self._set_sort(col, default_desc)
        elif self._sort_desc == default_desc:
            self._set_sort(col, not default_desc)
        else:
            self._set_sort(None, False)

    def _set_sort_button_label(self, label: str) -> None:
        self._sort_btn.SetLabel(label)
        text_w, text_h = self._sort_btn.GetTextExtent(label)
        default_size = wx.Button.GetDefaultSize(self._center_panel)
        min_w = max(default_size.width, text_w + self._sort_btn.FromDIP(44))
        min_h = max(default_size.height, text_h + self._sort_btn.FromDIP(14))
        self._sort_btn.SetMinSize((min_w, min_h))
        self._sort_btn.InvalidateBestSize()
        self._center_panel.Layout()
        self._center_panel.Refresh()

    def _update_sort_ui(self) -> None:
        count = len(self._items)
        self._count_label.SetLabel(f"{count} Item" if count == 1 else f"{count} Items")

        if self._sort_col is None:
            self._set_sort_button_label("Sort ▾")
        else:
            title = self._column_titles[self._sort_col]
            direction = "DESC" if self._sort_desc else "ASC"
            self._set_sort_button_label(f"Sort: {title} ({direction}) ▾")

        for col_idx, base_title in enumerate(self._column_titles):
            if col_idx == self._sort_col:
                direction = "DESC" if self._sort_desc else "ASC"
                label = f"{base_title} ({direction})"
            else:
                label = base_title
            col_item = wx.ListItem()
            col_item.SetMask(wx.LIST_MASK_TEXT)
            col_item.SetText(label)
            self.item_list.SetColumn(col_idx, col_item)

    # --- Selection & actions -----------------------------------------------

    def _get_selected_item(self) -> Item | None:
        row = self.item_list.GetFirstSelected()
        if row == -1 or row >= len(self._items):
            return None
        return self._items[row]

    def _on_item_selected(self, _event: wx.ListEvent) -> None:
        self._sync_selection_state()

    def _on_item_deselected(self, _event: wx.ListEvent) -> None:
        self._sync_selection_state()

    def _sync_selection_state(self) -> None:
        if self._suppress_selection_events:
            return
        count = self.item_list.GetSelectedItemCount()
        mode = "Trash" if self._in_trash else "Library"

        if count == 1:
            item = self._get_selected_item()
            self._selected_item_id = item.id if item else None
            self.item_form.set_item(item, read_only=self._in_trash)
            self.notes_panel.set_item(item, read_only=self._in_trash)
        else:
            self._selected_item_id = None
            self.item_form.set_item(None)
            self.notes_panel.set_item(None)

        status = f"{mode}: {len(self._items)} item(s)"
        if count > 0:
            status += f" — {count} selected"
        self.SetStatusText(status)
        self._update_action_states()

    def _update_action_states(self) -> None:
        count = self.item_list.GetSelectedItemCount()
        has_selection = count > 0
        single_selection = count == 1
        in_trash = self._in_trash

        can_delete = has_selection and not in_trash
        can_restore = has_selection and in_trash
        can_open = single_selection and not in_trash
        can_single_cite = single_selection and not in_trash
        can_bib = has_selection and not in_trash

        self._delete_mi.Enable(can_delete)
        self._restore_mi.Enable(can_restore)
        self._open_pdf_mi.Enable(can_open)
        self._apa_mi.Enable(can_single_cite)
        self._ieee_mi.Enable(can_single_cite)
        self._bib_sub_mi.Enable(can_bib)

        self._toolbar.EnableTool(self._del_tool_id, can_delete)
        self._toolbar.EnableTool(self._restore_tool_id, can_restore)
        self._toolbar.EnableTool(self._open_tool_id, can_open)
        self._toolbar.EnableTool(self._bib_tool_id, can_bib)

    def _on_item_saved(self, item_id: int) -> None:
        self.refresh(select_item_id=item_id)

    # --- Item CRUD actions -------------------------------------------------

    def _on_new_item_menu(self, _event: wx.CommandEvent) -> None:
        menu = wx.Menu()
        for item_type in ITEM_TYPES:
            mi = menu.Append(wx.ID_ANY, ITEM_TYPE_LABELS[item_type])
            self.Bind(wx.EVT_MENU, lambda _e, t=item_type: self._create_new_item(t), mi)
        self.PopupMenu(menu)
        menu.Destroy()

    def _create_new_item(self, item_type: str) -> None:
        draft = Item(item_type=item_type, title="")
        self._selected_item_id = None
        self.item_form.set_item(draft, read_only=False)
        self.notes_panel.set_item(None)
        self._right_notebook.SetSelection(0)
        self.item_form.focus_title()

    def _on_delete_selected(self, _event: wx.CommandEvent) -> None:
        if self._in_trash:
            return
        items = self._get_selected_items()
        if not items:
            return
        self.notes_panel.save_pending_note()
        for item in items:
            if item.id is not None:
                self.repo.delete_item(item.id)
        self._selected_item_id = None
        self.refresh()

    def _on_restore_selected(self, _event: wx.CommandEvent) -> None:
        if not self._in_trash:
            return
        items = self._get_selected_items()
        if not items:
            return
        for item in items:
            if item.id is not None:
                self.repo.restore_item(item.id)
        self._selected_item_id = None
        self.refresh()

    def _on_empty_trash(self, _event: wx.CommandEvent) -> None:
        if not self.repo.list_trash():
            return
        answer = wx.MessageBox(
            "Permanently delete all items in Trash? This cannot be undone.",
            "Empty Trash",
            wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING,
            self,
        )
        if answer == wx.YES:
            self.repo.empty_trash()
            self._selected_item_id = None
            self.refresh()

    def _on_list_context_menu(self, _event: wx.ContextMenuEvent) -> None:
        item = self._get_selected_item()
        menu = wx.Menu()
        if self._in_trash:
            if item:
                mi_restore = menu.Append(wx.ID_ANY, "Restore from Trash")
                self.Bind(wx.EVT_MENU, self._on_restore_selected, mi_restore)
            mi_empty = menu.Append(wx.ID_ANY, "Empty Trash...")
            self.Bind(wx.EVT_MENU, self._on_empty_trash, mi_empty)
        elif item:
            mi_pdf = menu.Append(wx.ID_ANY, "Open PDF")
            self.Bind(wx.EVT_MENU, self._on_open_pdf, mi_pdf)
            menu.AppendSeparator()
            mi_apa = menu.Append(wx.ID_ANY, "Copy Citation (APA)")
            self.Bind(wx.EVT_MENU, lambda _e: self._on_copy_citation("apa"), mi_apa)
            mi_ieee = menu.Append(wx.ID_ANY, "Copy Citation (IEEE)")
            self.Bind(wx.EVT_MENU, lambda _e: self._on_copy_citation("ieee"), mi_ieee)
            menu.AppendSeparator()
            bib_sub = wx.Menu()
            mi_bib_apa = bib_sub.Append(wx.ID_ANY, "APA")
            mi_bib_ieee = bib_sub.Append(wx.ID_ANY, "IEEE")
            self.Bind(wx.EVT_MENU, lambda _e: self._on_create_bibliography("apa"), mi_bib_apa)
            self.Bind(wx.EVT_MENU, lambda _e: self._on_create_bibliography("ieee"), mi_bib_ieee)
            menu.AppendSubMenu(bib_sub, "Create Bibliography from Selection")
            mi_del = menu.Append(wx.ID_ANY, "Move to Trash")
            self.Bind(wx.EVT_MENU, self._on_delete_selected, mi_del)
        else:
            menu.Destroy()
            return
        self.PopupMenu(menu)
        menu.Destroy()

    # --- Task 5 integrations -----------------------------------------------

    def _on_add_by_identifier(self, _event: wx.CommandEvent) -> None:
        new_id = add_item_by_identifier(self, self.repo)
        if new_id is not None:
            self.refresh(select_item_id=new_id)

    def _on_import_pdfs(self, _event: wx.CommandEvent) -> None:
        with wx.FileDialog(
            self,
            "Select PDF files to import",
            wildcard="PDF files (*.pdf)|*.pdf",
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST | wx.FD_MULTIPLE,
        ) as dlg:
            if dlg.ShowModal() == wx.ID_OK:
                import_pdfs_with_progress(self, self.repo, dlg.GetPaths(), on_added=self.refresh)

    def _on_show_duplicates(self, _event: wx.CommandEvent) -> None:
        merged = show_duplicates(self, self.repo)
        if merged > 0:
            self.refresh()

    def _on_open_pdf(self, _event: wx.Event) -> None:
        item = self._get_selected_item()
        if item is not None and item.id is not None:
            open_item_pdf(self, self.repo, item.id)

    # --- Task 4 hooks (Bibliography & BibTeX) ------------------------------

    def _on_copy_citation(self, style: str) -> None:
        item = self._get_selected_item()
        if item is None:
            return
        formatter = bibliography.format_apa if style == "apa" else bibliography.format_ieee
        text = formatter(item)
        if wx.TheClipboard.Open():
            wx.TheClipboard.SetData(wx.TextDataObject(text))
            wx.TheClipboard.Close()
            self.SetStatusText(f"Copied {style.upper()} citation to clipboard.")

    def _on_import_bibtex(self, _event: wx.CommandEvent) -> None:
        with wx.FileDialog(
            self,
            "Import BibTeX",
            wildcard="BibTeX files (*.bib)|*.bib",
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
        ) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            path = dlg.GetPath()

        try:
            try:
                with open(path, encoding="utf-8-sig") as fh:
                    raw = fh.read()
            except UnicodeDecodeError:
                with open(path, encoding="latin-1") as fh:
                    raw = fh.read()

            items = bibtex.import_bibtex(raw)
            if not items:
                wx.MessageBox(
                    "No entries found in the selected BibTeX file.",
                    "Import BibTeX",
                    wx.OK | wx.ICON_INFORMATION,
                    self,
                )
                return

            for item in items:
                self.repo.add_item(item)
            self.refresh()
            self.SetStatusText(f"Imported {len(items)} item(s) from BibTeX.")
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            wx.MessageBox(
                f"Failed to import BibTeX file:\n{exc}",
                "Import Error",
                wx.OK | wx.ICON_ERROR,
                self,
            )

    def _on_export_bibtex(self, _event: wx.CommandEvent) -> None:
        if self._in_trash:
            wx.MessageBox(
                "Cannot export items from Trash. Switch to Library or a collection first.",
                "Export BibTeX",
                wx.OK | wx.ICON_INFORMATION,
                self,
            )
            return
        with wx.FileDialog(
            self,
            "Export BibTeX",
            defaultFile="library.bib",
            wildcard="BibTeX files (*.bib)|*.bib",
            style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT,
        ) as dlg:
            if dlg.ShowModal() == wx.ID_OK:
                content = bibtex.export_bibtex(self._items)
                with open(dlg.GetPath(), "w", encoding="utf-8") as fh:
                    fh.write(content)
                self.SetStatusText(f"Exported {len(self._items)} item(s) to BibTeX.")

    # --- Lifecycle ---------------------------------------------------------

    def _on_close(self, event: wx.CloseEvent) -> None:
        self.notes_panel.save_pending_note()
        event.Skip()

    def _get_selected_items(self) -> list[Item]:
        items: list[Item] = []
        idx = self.item_list.GetFirstSelected()
        while idx != -1:
            item_id = self.item_list.GetItemData(idx)
            item = self.repo.get_item(item_id)
            if item is not None:
                items.append(item)
            idx = self.item_list.GetNextSelected(idx)
        return items

    def _on_create_bibliography(self, style: str) -> None:
        items = self._get_selected_items()
        if not items:
            self.SetStatusText("No items selected.")
            return
        text = format_bibliography(items, style)
        if wx.TheClipboard.Open():
            wx.TheClipboard.SetData(wx.TextDataObject(text))
            wx.TheClipboard.Close()
            self.SetStatusText(
                f"Copied {style.upper()} bibliography for {len(items)} item(s) to clipboard."
            )

    def _on_bibliography_menu(self, _event: wx.CommandEvent) -> None:
        menu = wx.Menu()
        mi_apa = menu.Append(wx.ID_ANY, "APA")
        mi_ieee = menu.Append(wx.ID_ANY, "IEEE")
        self.Bind(wx.EVT_MENU, lambda _e: self._on_create_bibliography("apa"), mi_apa)
        self.Bind(wx.EVT_MENU, lambda _e: self._on_create_bibliography("ieee"), mi_ieee)
        self.PopupMenu(menu)
        menu.Destroy()