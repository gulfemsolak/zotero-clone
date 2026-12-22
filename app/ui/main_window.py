"""3-pane main window integrating collections, item list, detail form, and services."""

from __future__ import annotations

from typing import Any

import wx

from app.services import bibliography, bibtex
from app.services.bibliography import format_bibliography
from app.services.duplicates import extract_year
from app.db.text_search import fold_for_search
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


class MainWindow(wx.Frame):
    """Main 3-pane Zotero clone window."""

    def __init__(self, repo: Any) -> None:
        super().__init__(None, title="Zotero Clone", size=(1280, 760))
        self.repo = repo
        self._items: list[Item] = []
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

        # Center pane (Item list)
        self.item_list = wx.ListCtrl(
            self._inner_splitter,
            style=wx.LC_REPORT | wx.BORDER_SUNKEN,
        )
        self.item_list.InsertColumn(0, "Title", width=260)
        self.item_list.InsertColumn(1, "Creator", width=140)
        self.item_list.InsertColumn(2, "Year", width=65)
        self.item_list.InsertColumn(3, "Type", width=105)
        self.item_list.InsertColumn(4, "Publication", width=160)

        self.item_list.Bind(wx.EVT_LIST_ITEM_SELECTED, self._on_item_selected)
        self.item_list.Bind(wx.EVT_LIST_ITEM_DESELECTED, self._on_item_deselected)
        self.item_list.Bind(wx.EVT_LIST_ITEM_ACTIVATED, self._on_open_pdf)
        self.item_list.Bind(wx.EVT_CONTEXT_MENU, self._on_list_context_menu)
        self.item_list.Bind(wx.EVT_LIST_COL_CLICK, self._on_column_click)

        # Task 5: Drag-and-drop PDFs onto item list
        self.item_list.SetDropTarget(PdfDropTarget(self, self.repo, on_added=self.refresh))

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

        self._inner_splitter.SplitVertically(self.item_list, self._right_notebook, 460)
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
        self._items = list(items)
        self._in_trash = in_trash
        if self._sort_col is not None:
            self._items = self._get_sorted_items(self._items, self._sort_col, self._sort_desc)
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

    def _on_column_click(self, event: wx.ListEvent) -> None:
        col = event.GetColumn()
        if col < 0 or col >= len(self._column_titles):
            return
        if self._sort_col == col:
            self._sort_desc = not self._sort_desc
        else:
            self._sort_col = col
            self._sort_desc = False

        self._update_column_headers()
        self._items = self._get_sorted_items(self._items, self._sort_col, self._sort_desc)
        self._populate_item_rows(reload_selected=False)

    def _update_column_headers(self) -> None:
        for idx, base_title in enumerate(self._column_titles):
            if idx == self._sort_col:
                arrow = " ▼" if self._sort_desc else " ▲"
                label = f"{base_title}{arrow}"
            else:
                label = base_title
            col_item = wx.ListItem()
            col_item.SetMask(wx.LIST_MASK_TEXT)
            col_item.SetText(label)
            self.item_list.SetColumn(idx, col_item)

    def _get_sorted_items(self, items: list[Item], col: int, desc: bool) -> list[Item]:
        if col == 2:  # Year (numeric; missing years stay at the bottom)
            with_year: list[tuple[int, Item]] = []
            without_year: list[Item] = []
            for item in items:
                year_str = extract_year(item.date) if item.date else ""
                if year_str.isdigit():
                    with_year.append((int(year_str), item))
                else:
                    without_year.append(item)
            with_year.sort(key=lambda pair: pair[0], reverse=desc)
            return [item for _year, item in with_year] + without_year

        def text_value(item: Item) -> str:
            if col == 0:
                return item.title or ""
            if col == 1:
                return format_creators_short(item)
            if col == 3:
                return ITEM_TYPE_LABELS.get(item.item_type, item.item_type)
            if col == 4:
                return item.publication or item.publisher or item.university or ""
            return ""

        non_empty: list[tuple[str, Item]] = []
        empty: list[Item] = []
        for item in items:
            folded = fold_for_search(text_value(item).strip())
            if folded:
                non_empty.append((folded, item))
            else:
                empty.append(item)
        non_empty.sort(key=lambda pair: pair[0], reverse=desc)
        return [item for _key, item in non_empty] + empty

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