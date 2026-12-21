"""Left sidebar UI widget for Task 3: search, nested collections, and tags.

Contains no business logic or SQL; delegates tree building, counts, and
filtering to app.services.search and repository calls.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import wx

from app.models import Collection, Item
from app.db.text_search import fold_for_search
from app.services.search import (
    build_collection_tree,
    filter_items,
    get_collection_item_counts,
    get_tag_counts,
    get_unfiled_items,
)

TYPE_CHOICES: list[tuple[str, str | None]] = [
    ("All Types", None),
    ("Journal Article", "journalArticle"),
    ("Book", "book"),
    ("Web Page", "webpage"),
    ("Thesis", "thesis"),
]

def _make_tree_icon(kind: str, size: int = 16) -> wx.Bitmap:
    """Draw a 16x16 high-contrast icon visible in both Light and Dark mode."""
    bmp = wx.Bitmap.FromRGBA(size, size, 0, 0, 0, 0)
    dc = wx.MemoryDC(bmp)
    try:
        gc = wx.GraphicsContext.Create(dc)
        if gc is None:
            return bmp

        if kind == "library":
            roof = gc.CreatePath()
            roof.MoveToPoint(8, 2)
            roof.AddLineToPoint(14, 7.5)
            roof.AddLineToPoint(2, 7.5)
            roof.CloseSubpath()
            gc.SetPen(wx.Pen(wx.Colour(37, 99, 235), 1))
            gc.SetBrush(wx.Brush(wx.Colour(59, 130, 246)))
            gc.DrawPath(roof)

            gc.SetBrush(wx.Brush(wx.Colour(96, 165, 250)))
            gc.DrawRectangle(3.5, 7.5, 9, 6.5)

            gc.SetPen(wx.TRANSPARENT_PEN)
            gc.SetBrush(wx.Brush(wx.Colour(239, 246, 255)))
            gc.DrawRectangle(6.8, 10, 2.4, 4)

        elif kind == "folder":
            gc.SetPen(wx.Pen(wx.Colour(180, 83, 9), 1))
            gc.SetBrush(wx.Brush(wx.Colour(217, 119, 6)))
            gc.DrawRoundedRectangle(1.5, 3, 6, 3, 1)

            gc.SetBrush(wx.Brush(wx.Colour(245, 158, 11)))
            gc.DrawRoundedRectangle(1.5, 4.8, 13, 8.7, 1.5)

        elif kind == "folder_open":
            gc.SetPen(wx.Pen(wx.Colour(180, 83, 9), 1))
            gc.SetBrush(wx.Brush(wx.Colour(217, 119, 6)))
            gc.DrawRoundedRectangle(1.5, 3, 5.5, 3, 1)
            gc.DrawRoundedRectangle(1.5, 4.5, 12, 8.5, 1.2)

            flap = gc.CreatePath()
            flap.MoveToPoint(1.5, 13.2)
            flap.AddLineToPoint(3.2, 7.2)
            flap.AddLineToPoint(14.5, 7.2)
            flap.AddLineToPoint(12.8, 13.2)
            flap.CloseSubpath()
            gc.SetBrush(wx.Brush(wx.Colour(251, 191, 36)))
            gc.DrawPath(flap)

        elif kind == "unfiled":
            gc.SetPen(wx.Pen(wx.Colour(100, 116, 139), 1))
            gc.SetBrush(wx.Brush(wx.Colour(226, 232, 240)))
            gc.DrawRoundedRectangle(3, 1.5, 10, 13, 1.2)

            gc.SetPen(wx.Pen(wx.Colour(71, 85, 105), 1))
            gc.StrokeLine(5.2, 5.5, 10.8, 5.5)
            gc.StrokeLine(5.2, 8.2, 10.8, 8.2)
            gc.StrokeLine(5.2, 10.9, 8.8, 10.9)

        elif kind == "trash":
            gc.SetPen(wx.Pen(wx.Colour(220, 38, 38), 1))
            gc.StrokeLine(6, 2.5, 10, 2.5)
            gc.SetPen(wx.Pen(wx.Colour(220, 38, 38), 2))
            gc.StrokeLine(3, 4.2, 13, 4.2)

            bin_path = gc.CreatePath()
            bin_path.MoveToPoint(4, 4.8)
            bin_path.AddLineToPoint(12, 4.8)
            bin_path.AddLineToPoint(11, 13.8)
            bin_path.AddLineToPoint(5, 13.8)
            bin_path.CloseSubpath()
            gc.SetPen(wx.Pen(wx.Colour(220, 38, 38), 1))
            gc.SetBrush(wx.Brush(wx.Colour(252, 165, 165)))
            gc.DrawPath(bin_path)

            gc.StrokeLine(6.8, 6.8, 7.1, 12)
            gc.StrokeLine(9.2, 6.8, 8.9, 12)

        del gc
    finally:
        dc.SelectObject(wx.NullBitmap)
    return bmp

class CollectionSidebarPanel(wx.Panel):
    """Left pane with search/type filters, nested collection tree, and tag selector."""

    def __init__(
        self,
        parent: wx.Window,
        repo: Any,
        on_items_changed: Callable[[list[Item], bool], None] | None = None,
        on_collections_changed: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.repo = repo
        self.on_items_changed = on_items_changed
        self.on_collections_changed = on_collections_changed

        self._selected_kind: str = "library"  # "library" | "collection" | "unfiled" | "trash"
        self._selected_collection_id: int | None = None
        self._displayed_tags: list[str] = []
        self._rebuilding: bool = False

        self._build_ui()
        self._bind_shortcuts()
        self.refresh()

    def _build_ui(self) -> None:
        sizer = wx.BoxSizer(wx.VERTICAL)

        # --- Search & Type Filter ---
        self.search_ctrl = wx.SearchCtrl(self, style=wx.TE_PROCESS_ENTER)
        self.search_ctrl.SetDescriptiveText("Search title, author, tag, note...")
        self.search_ctrl.ShowCancelButton(True)
        sizer.Add(self.search_ctrl, 0, wx.EXPAND | wx.ALL, 6)

        self.type_choice = wx.Choice(
            self, choices=[label for label, _ in TYPE_CHOICES]
        )
        self.type_choice.SetSelection(0)
        sizer.Add(self.type_choice, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)

        # --- Collections Header & Action Buttons ---
        col_header = wx.BoxSizer(wx.HORIZONTAL)
        col_label = wx.StaticText(self, label="Collections")
        col_label.SetFont(col_label.GetFont().Bold())
        col_header.Add(col_label, 1, wx.ALIGN_CENTER_VERTICAL)

        self.btn_add_col = wx.Button(self, label="+", style=wx.BU_EXACTFIT)
        self.btn_add_col.SetToolTip(
            "New collection (or subcollection if a collection is selected)"
        )
        self.btn_rename_col = wx.Button(self, label="Rename", style=wx.BU_EXACTFIT)
        self.btn_del_col = wx.Button(self, label="Del", style=wx.BU_EXACTFIT)

        col_header.Add(self.btn_add_col, 0, wx.LEFT | wx.ALIGN_CENTER_VERTICAL, 2)
        col_header.Add(self.btn_rename_col, 0, wx.LEFT | wx.ALIGN_CENTER_VERTICAL, 2)
        col_header.Add(self.btn_del_col, 0, wx.LEFT | wx.ALIGN_CENTER_VERTICAL, 2)
        sizer.Add(col_header, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 6)

        # --- Nested Collection Tree with Icons ---
        self.tree = wx.TreeCtrl(
            self, style=wx.TR_DEFAULT_STYLE | wx.TR_HIDE_ROOT
        )
        self._setup_tree_icons()
        sizer.Add(self.tree, 3, wx.EXPAND | wx.ALL, 6)

        # --- Tags Filter ---
        tag_header = wx.BoxSizer(wx.HORIZONTAL)
        tag_label = wx.StaticText(self, label="Tags")
        tag_label.SetFont(tag_label.GetFont().Bold())
        self.btn_clear_tags = wx.Button(self, label="Clear", style=wx.BU_EXACTFIT)
        tag_header.Add(tag_label, 1, wx.ALIGN_CENTER_VERTICAL)
        tag_header.Add(self.btn_clear_tags, 0, wx.ALIGN_CENTER_VERTICAL)
        sizer.Add(tag_header, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 6)

        self.tag_list = wx.CheckListBox(self, choices=[])
        sizer.Add(self.tag_list, 2, wx.EXPAND | wx.ALL, 6)

        self.SetSizer(sizer)

        # --- Event Bindings ---
        self.search_ctrl.Bind(wx.EVT_TEXT, self._on_filter_changed)
        self.search_ctrl.Bind(wx.EVT_SEARCHCTRL_CANCEL_BTN, self._on_search_cancel)
        self.type_choice.Bind(wx.EVT_CHOICE, self._on_filter_changed)

        self.tree.Bind(wx.EVT_TREE_SEL_CHANGED, self._on_tree_sel_changed)
        self.tree.Bind(wx.EVT_TREE_ITEM_RIGHT_CLICK, self._on_tree_right_click)

        self.tag_list.Bind(wx.EVT_CHECKLISTBOX, self._on_filter_changed)
        self.btn_clear_tags.Bind(wx.EVT_BUTTON, self._on_clear_tags)

        self.btn_add_col.Bind(wx.EVT_BUTTON, self._on_add_collection)
        self.btn_rename_col.Bind(wx.EVT_BUTTON, self._on_rename_collection)
        self.btn_del_col.Bind(wx.EVT_BUTTON, self._on_delete_collection)

    def _setup_tree_icons(self) -> None:
        size = (16, 16)
        img_list = wx.ImageList(size[0], size[1])
        self._icon_library = img_list.Add(
            wx.ArtProvider.GetBitmap(wx.ART_GO_HOME, wx.ART_OTHER, size)
        )
        self._icon_folder = img_list.Add(
            wx.ArtProvider.GetBitmap(wx.ART_FOLDER, wx.ART_OTHER, size)
        )
        self._icon_folder_open = img_list.Add(
            wx.ArtProvider.GetBitmap(wx.ART_FOLDER_OPEN, wx.ART_OTHER, size)
        )
        self._icon_unfiled = img_list.Add(
            wx.ArtProvider.GetBitmap(wx.ART_NORMAL_FILE, wx.ART_OTHER, size)
        )
        self._icon_trash = img_list.Add(
            wx.ArtProvider.GetBitmap(wx.ART_DELETE, wx.ART_OTHER, size)
        )
        self.tree.AssignImageList(img_list)

    def _bind_shortcuts(self) -> None:
        focus_search_id = wx.NewIdRef()
        self.Bind(wx.EVT_MENU, lambda _: self.focus_search(), id=focus_search_id)
        accel = wx.AcceleratorTable(
            [(wx.ACCEL_CTRL, ord("F"), focus_search_id)]
        )
        self.SetAcceleratorTable(accel)

    def focus_search(self) -> None:
        """Focus the search input box (Ctrl+F)."""
        self.search_ctrl.SetFocus()
        self.search_ctrl.SelectAll()

    def refresh(self) -> None:
        """Reload collection tree, tag counts, and emit filtered items."""
        self._rebuild_tree()
        self.refresh_tags()
        self.apply_filters()

    def _get_scope_items(self) -> list[Item]:
        """Return items in the currently selected tree node before tag/text filters."""
        in_trash = self._selected_kind == "trash"
        unfiled_only = self._selected_kind == "unfiled"
        collection_id = (
            self._selected_collection_id
            if self._selected_kind == "collection"
            else None
        )
        return filter_items(
            self.repo,
            collection_id=collection_id,
            include_subcollections=True,
            unfiled_only=unfiled_only,
            in_trash=in_trash,
        )

    def refresh_tags(self) -> None:
        """Reload tag selector with counts while keeping checked tags selected."""
        previously_checked = set(self._get_checked_tags())
        scope_items = self._get_scope_items()
        tag_counts = get_tag_counts(scope_items)

        # Keep checked tags visible even if count becomes 0 in the current view
        for checked in sorted(previously_checked):
            if all(
                fold_for_search(k) != fold_for_search(checked)
                for k in tag_counts
            ):
                tag_counts[checked] = 0

        self._displayed_tags = list(tag_counts.keys())
        labels = [f"{tag} ({tag_counts[tag]})" for tag in self._displayed_tags]
        self.tag_list.Set(labels)

        checked_lower = {fold_for_search(t) for t in previously_checked}
        for idx, tag in enumerate(self._displayed_tags):
            if fold_for_search(tag) in checked_lower:
                self.tag_list.Check(idx, True)

    def _get_checked_tags(self) -> list[str]:
        return [
            self._displayed_tags[idx]
            for idx in self.tag_list.GetCheckedItems()
            if 0 <= idx < len(self._displayed_tags)
        ]

    def apply_filters(self) -> list[Item]:
        """Run filter_items with current UI state and notify on_items_changed."""
        in_trash = self._selected_kind == "trash"
        unfiled_only = self._selected_kind == "unfiled"
        collection_id = (
            self._selected_collection_id
            if self._selected_kind == "collection"
            else None
        )
        type_idx = self.type_choice.GetSelection()
        selected_type = (
            TYPE_CHOICES[type_idx][1] if 0 <= type_idx < len(TYPE_CHOICES) else None
        )
        selected_tags = self._get_checked_tags()
        query = self.search_ctrl.GetValue()

        items = filter_items(
            self.repo,
            collection_id=collection_id,
            include_subcollections=True,
            unfiled_only=unfiled_only,
            tags=selected_tags,
            item_type=selected_type,
            search=query,
            include_notes=True,
            in_trash=in_trash,
        )
        if self.on_items_changed is not None:
            self.on_items_changed(items, in_trash)
        return items

    def _rebuild_tree(self) -> None:
        self._rebuilding = True
        try:
            prev_kind = self._selected_kind
            prev_col_id = self._selected_collection_id

            self.tree.DeleteAllItems()
            hidden_root = self.tree.AddRoot("Root")

            total_items = len(self.repo.list_items())
            library_item = self.tree.AppendItem(
                hidden_root,
                f"My Library ({total_items})",
                image=self._icon_library,
            )
            self.tree.SetItemData(library_item, ("library", None))

            item_to_select = library_item
            collections = self.repo.list_collections()
            col_counts = get_collection_item_counts(
                self.repo, include_subcollections=True
            )
            nodes = build_collection_tree(collections)

            def add_nodes(parent_tree_id: wx.TreeItemId, branch: list[Any]) -> None:
                nonlocal item_to_select
                for node in branch:
                    col = node.collection
                    count = col_counts.get(col.id, 0) if col.id is not None else 0
                    tree_id = self.tree.AppendItem(
                        parent_tree_id,
                        f"{col.name} ({count})",
                        image=self._icon_folder,
                    )
                    self.tree.SetItemImage(
                        tree_id, self._icon_folder_open, wx.TreeItemIcon_Expanded
                    )
                    self.tree.SetItemData(tree_id, ("collection", col.id))
                    if prev_kind == "collection" and prev_col_id == col.id:
                        item_to_select = tree_id
                    add_nodes(tree_id, node.children)

            add_nodes(library_item, nodes)

            unfiled_count = len(get_unfiled_items(self.repo))
            unfiled_item = self.tree.AppendItem(
                hidden_root,
                f"Unfiled Items ({unfiled_count})",
                image=self._icon_unfiled,
            )
            self.tree.SetItemData(unfiled_item, ("unfiled", None))
            if prev_kind == "unfiled":
                item_to_select = unfiled_item

            trash_count = len(self.repo.list_trash())
            trash_item = self.tree.AppendItem(
                hidden_root,
                f"Trash ({trash_count})",
                image=self._icon_trash,
            )
            self.tree.SetItemData(trash_item, ("trash", None))
            if prev_kind == "trash":
                item_to_select = trash_item

            self.tree.ExpandAll()
            self.tree.SelectItem(item_to_select)
            self._update_collection_buttons()
        finally:
            self._rebuilding = False

    def _update_collection_buttons(self) -> None:
        is_col = self._selected_kind == "collection"
        can_add = self._selected_kind in ("library", "collection")
        self.btn_add_col.Enable(can_add)
        self.btn_rename_col.Enable(is_col)
        self.btn_del_col.Enable(is_col)

    def _on_tree_sel_changed(self, event: wx.TreeEvent) -> None:
        if self._rebuilding or not self or not self.tree:
            return
        tree_item = event.GetItem()
        if not tree_item.IsOk():
            return
        data = self.tree.GetItemData(tree_item)
        if not data:
            return
        self._selected_kind, self._selected_collection_id = data
        self._update_collection_buttons()
        self.refresh_tags()
        self.apply_filters()

    def _on_tree_right_click(self, event: wx.TreeEvent) -> None:
        tree_item = event.GetItem()
        if not tree_item.IsOk():
            return
        self.tree.SelectItem(tree_item)
        data = self.tree.GetItemData(tree_item)
        if not data:
            return

        kind, _ = data
        menu = wx.Menu()

        if kind == "library":
            item_new = menu.Append(wx.ID_ANY, "New Collection...")
            self.Bind(wx.EVT_MENU, self._on_add_collection, item_new)
        elif kind == "collection":
            item_sub = menu.Append(wx.ID_ANY, "New Subcollection...")
            item_ren = menu.Append(wx.ID_ANY, "Rename Collection...")
            menu.AppendSeparator()
            item_del = menu.Append(wx.ID_ANY, "Delete Collection")
            self.Bind(wx.EVT_MENU, self._on_add_collection, item_sub)
            self.Bind(wx.EVT_MENU, self._on_rename_collection, item_ren)
            self.Bind(wx.EVT_MENU, self._on_delete_collection, item_del)
        elif kind == "trash":
            item_empty = menu.Append(wx.ID_ANY, "Empty Trash...")
            item_empty.Enable(len(self.repo.list_trash()) > 0)
            self.Bind(wx.EVT_MENU, self._on_empty_trash, item_empty)
        else:
            menu.Destroy()
            return

        self.PopupMenu(menu)
        menu.Destroy()

    def _on_filter_changed(self, event: wx.Event) -> None:
        self.apply_filters()

    def _on_search_cancel(self, event: wx.Event) -> None:
        self.search_ctrl.SetValue("")
        self.apply_filters()

    def _on_clear_tags(self, event: wx.Event) -> None:
        for idx in range(self.tag_list.GetCount()):
            self.tag_list.Check(idx, False)
        self.apply_filters()

    def _notify_collections_changed(self) -> None:
        if self.on_collections_changed is not None:
            self.on_collections_changed()

    def _on_add_collection(self, event: wx.Event) -> None:
        parent_id = (
            self._selected_collection_id
            if self._selected_kind == "collection"
            else None
        )
        prompt = (
            "Subcollection name:"
            if parent_id is not None
            else "New collection name:"
        )
        dlg = wx.TextEntryDialog(self, prompt, "Create Collection")
        if dlg.ShowModal() == wx.ID_OK:
            name = dlg.GetValue().strip()
            if name:
                new_id = self.repo.add_collection(
                    Collection(name=name, parent_id=parent_id)
                )
                self._selected_kind = "collection"
                self._selected_collection_id = new_id
                self.refresh()
                self._notify_collections_changed()
        dlg.Destroy()

    def _on_rename_collection(self, event: wx.Event) -> None:
        if self._selected_kind != "collection" or self._selected_collection_id is None:
            return
        collections = {c.id: c.name for c in self.repo.list_collections()}
        current_name = collections.get(self._selected_collection_id, "")
        dlg = wx.TextEntryDialog(
            self, "New name:", "Rename Collection", value=current_name
        )
        if dlg.ShowModal() == wx.ID_OK:
            new_name = dlg.GetValue().strip()
            if new_name:
                self.repo.rename_collection(self._selected_collection_id, new_name)
                self.refresh()
                self._notify_collections_changed()
        dlg.Destroy()

    def _on_delete_collection(self, event: wx.Event) -> None:
        if self._selected_kind != "collection" or self._selected_collection_id is None:
            return
        confirm = wx.MessageDialog(
            self,
            "Delete this collection and all subcollections?\nItems will remain in My Library.",
            "Delete Collection",
            wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING,
        )
        if confirm.ShowModal() == wx.ID_YES:
            self.repo.delete_collection(self._selected_collection_id)
            self._selected_kind = "library"
            self._selected_collection_id = None
            self.refresh()
            self._notify_collections_changed()
        confirm.Destroy()

    def _on_empty_trash(self, event: wx.Event) -> None:
        confirm = wx.MessageDialog(
            self,
            "Permanently delete all items in Trash? This cannot be undone.",
            "Empty Trash",
            wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING,
        )
        if confirm.ShowModal() == wx.ID_YES:
            self.repo.empty_trash()
            self.refresh()
        confirm.Destroy()


if __name__ == "__main__":
    from app.db import fake_repository as demo_repo

    demo_repo.seed_sample_data()
    app = wx.App()
    frame = wx.Frame(None, title="Task 3 Preview - Collection Sidebar", size=(340, 640))
    CollectionSidebarPanel(
        frame,
        demo_repo,
        on_items_changed=lambda items, trash: print(
            f"[Filter] trash={trash}, count={len(items)} -> {[i.title for i in items]}"
        ),
    )
    frame.Show()
    app.MainLoop()