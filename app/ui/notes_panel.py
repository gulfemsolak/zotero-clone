"""Right-pane UI widget for Task 3: item notes, tags, and collections.

Contains no SQL or filtering algorithms; delegates tag and collection
synchronization to app.services.search and note CRUD to the repository.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import wx

from app.models import Item, Note
from app.services.search import (
    add_tag_to_item,
    build_collection_tree,
    get_item_collection_ids,
    remove_tag_from_item,
    set_item_collections,
)


def _flatten_collection_tree(
    nodes: list[Any], depth: int = 0
) -> list[tuple[int, str]]:
    """Flatten CollectionNodes into (collection_id, indented_label) pairs."""
    flat: list[tuple[int, str]] = []
    for node in nodes:
        col = node.collection
        if col.id is None:
            continue
        indent = "    " * depth
        flat.append((col.id, f"{indent}{col.name}"))
        flat.extend(_flatten_collection_tree(node.children, depth + 1))
    return flat


class NotesPanel(wx.Panel):
    """Tabbed right pane managing notes, tags, and collection memberships."""

    def __init__(
        self,
        parent: wx.Window,
        repo: Any,
        on_tags_changed: Callable[[], None] | None = None,
        on_collections_changed: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.repo = repo
        self.on_tags_changed = on_tags_changed
        self.on_collections_changed = on_collections_changed

        self._current_item: Item | None = None
        self._read_only: bool = False
        self._notes: list[Note] = []
        self._active_note_index: int = -1
        self._note_dirty: bool = False
        self._collection_entries: list[tuple[int, str]] = []
        self._loading_collections: bool = False

        self._build_ui()
        self.set_item(None)

    def _build_ui(self) -> None:
        root_sizer = wx.BoxSizer(wx.VERTICAL)
        self.notebook = wx.Notebook(self)

        self._build_notes_tab()
        self._build_tags_tab()
        self._build_collections_tab()

        root_sizer.Add(self.notebook, 1, wx.EXPAND | wx.ALL, 2)
        self.SetSizer(root_sizer)

    def _build_notes_tab(self) -> None:
        tab = wx.Panel(self.notebook)
        sizer = wx.BoxSizer(wx.VERTICAL)

        header = wx.BoxSizer(wx.HORIZONTAL)
        label = wx.StaticText(tab, label="Item Notes")
        label.SetFont(label.GetFont().Bold())
        self.btn_add_note = wx.Button(tab, label="+ Add Note")
        self.btn_del_note = wx.Button(tab, label="Delete")

        header.Add(label, 1, wx.ALIGN_CENTER_VERTICAL)
        header.Add(self.btn_add_note, 0, wx.LEFT, 4)
        header.Add(self.btn_del_note, 0, wx.LEFT, 4)
        sizer.Add(header, 0, wx.EXPAND | wx.ALL, 6)

        self.note_list = wx.ListBox(tab, style=wx.LB_SINGLE)
        sizer.Add(self.note_list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 6)

        self.note_editor = wx.TextCtrl(tab, style=wx.TE_MULTILINE)
        sizer.Add(self.note_editor, 2, wx.EXPAND | wx.ALL, 6)

        footer = wx.BoxSizer(wx.HORIZONTAL)
        self.note_status = wx.StaticText(tab, label="")
        self.btn_save_note = wx.Button(tab, label="Save Note")
        footer.Add(self.note_status, 1, wx.ALIGN_CENTER_VERTICAL)
        footer.Add(self.btn_save_note, 0)
        sizer.Add(footer, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)

        tab.SetSizer(sizer)
        self.notebook.AddPage(tab, "Notes")

        self.note_list.Bind(wx.EVT_LISTBOX, self._on_note_selected)
        self.note_editor.Bind(wx.EVT_TEXT, self._on_note_text_changed)
        self.btn_add_note.Bind(wx.EVT_BUTTON, self._on_add_note)
        self.btn_save_note.Bind(wx.EVT_BUTTON, self._on_save_note)
        self.btn_del_note.Bind(wx.EVT_BUTTON, self._on_delete_note)

    def _build_tags_tab(self) -> None:
        tab = wx.Panel(self.notebook)
        sizer = wx.BoxSizer(wx.VERTICAL)

        label = wx.StaticText(tab, label="Item Tags")
        label.SetFont(label.GetFont().Bold())
        sizer.Add(label, 0, wx.LEFT | wx.RIGHT | wx.TOP, 6)

        self.item_tags_list = wx.ListBox(tab, style=wx.LB_SINGLE)
        sizer.Add(self.item_tags_list, 1, wx.EXPAND | wx.ALL, 6)

        controls = wx.BoxSizer(wx.HORIZONTAL)
        self.tag_input = wx.TextCtrl(tab, style=wx.TE_PROCESS_ENTER)
        self.tag_input.SetHint("New tag...")
        self.btn_add_tag = wx.Button(tab, label="Add")
        self.btn_remove_tag = wx.Button(tab, label="Remove")

        controls.Add(self.tag_input, 1, wx.EXPAND)
        controls.Add(self.btn_add_tag, 0, wx.LEFT, 4)
        controls.Add(self.btn_remove_tag, 0, wx.LEFT, 4)
        sizer.Add(controls, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)

        tab.SetSizer(sizer)
        self.notebook.AddPage(tab, "Tags")

        self.tag_input.Bind(wx.EVT_TEXT_ENTER, self._on_add_tag)
        self.btn_add_tag.Bind(wx.EVT_BUTTON, self._on_add_tag)
        self.btn_remove_tag.Bind(wx.EVT_BUTTON, self._on_remove_tag)

    def _build_collections_tab(self) -> None:
        tab = wx.Panel(self.notebook)
        sizer = wx.BoxSizer(wx.VERTICAL)

        label = wx.StaticText(tab, label="Assigned Collections")
        label.SetFont(label.GetFont().Bold())
        sizer.Add(label, 0, wx.LEFT | wx.RIGHT | wx.TOP, 6)

        hint = wx.StaticText(
            tab,
            label="Check collections containing this item:",
        )
        sizer.Add(hint, 0, wx.LEFT | wx.RIGHT | wx.TOP, 6)

        self.collections_checklist = wx.CheckListBox(tab, choices=[])
        sizer.Add(self.collections_checklist, 1, wx.EXPAND | wx.ALL, 6)

        tab.SetSizer(sizer)
        self.notebook.AddPage(tab, "Collections")

        self.collections_checklist.Bind(
            wx.EVT_CHECKLISTBOX, self._on_collection_toggled
        )

    def save_pending_note(self) -> None:
        """Persist any unsaved edits in the currently open note."""
        self._save_active_note(reload_list=True)

    def set_item(self, item: Item | None, read_only: bool = False) -> None:
        """Load notes, tags, and collections for item (auto-saving pending note)."""
        self._save_active_note(reload_list=False)

        in_trash = False
        if item is not None and item.id is not None and hasattr(self.repo, "list_trash"):
            in_trash = any(t.id == item.id for t in self.repo.list_trash())

        fetched = (
            self.repo.get_item(item.id)
            if item is not None and item.id is not None
            else None
        )
        self._current_item = fetched if fetched is not None else (item if in_trash else None)
        has_item = self._current_item is not None
        self._read_only = has_item and (read_only or in_trash)
        editable = has_item and not self._read_only

        self.note_list.Enable(has_item)
        self.item_tags_list.Enable(has_item)

        for widget in (
            self.btn_add_note,
            self.tag_input,
            self.btn_add_tag,
            self.btn_remove_tag,
            self.collections_checklist,
        ):
            widget.Enable(editable)

        if not has_item or self._current_item is None or self._current_item.id is None:
            self._notes = []
            self._active_note_index = -1
            self._note_dirty = False
            self.note_list.Set([])
            self.note_editor.ChangeValue("")
            self.note_editor.SetEditable(False)
            self.note_editor.Enable(False)
            self.note_status.SetLabel("")
            self.btn_save_note.Enable(False)
            self.btn_del_note.Enable(False)
            self.item_tags_list.Set([])
            self._loading_collections = True
            try:
                self._collection_entries = []
                self.collections_checklist.Set([])
            finally:
                self._loading_collections = False
            return

        self._reload_notes(select_index=0)
        self.item_tags_list.Set(list(self._current_item.tags))
        self.refresh_collections()

    def refresh_collections(self) -> None:
        """Reload collection checklist to reflect newly added/renamed collections."""
        self._loading_collections = True
        try:
            tree = build_collection_tree(self.repo.list_collections())
            self._collection_entries = _flatten_collection_tree(tree)
            labels = [label for _, label in self._collection_entries]
            self.collections_checklist.Set(labels)

            if self._current_item is None or self._current_item.id is None:
                return

            member_ids = set(get_item_collection_ids(self.repo, self._current_item.id))
            for idx, (col_id, _) in enumerate(self._collection_entries):
                self.collections_checklist.Check(idx, col_id in member_ids)
        finally:
            self._loading_collections = False

    def _note_preview(self, content: str) -> str:
        first_line = content.splitlines()[0].strip() if content.strip() else ""
        if not first_line:
            return "(Empty note)"
        return first_line[:45] + ("..." if len(first_line) > 45 else "")

    def _reload_notes(self, select_index: int = 0) -> None:
        if self._current_item is None or self._current_item.id is None:
            return
        self._notes = self.repo.list_notes(self._current_item.id)
        previews = [self._note_preview(n.content) for n in self._notes]
        self.note_list.Set(previews)

        if self._notes:
            idx = max(0, min(select_index, len(self._notes) - 1))
            self.note_list.SetSelection(idx)
            self._active_note_index = idx
            self.note_editor.ChangeValue(self._notes[idx].content)
            self.note_editor.Enable(True)
            self.note_editor.SetEditable(not self._read_only)
            self.btn_save_note.Enable(not self._read_only)
            self.btn_del_note.Enable(not self._read_only)
        else:
            self._active_note_index = -1
            self.note_editor.ChangeValue("")
            self.note_editor.SetEditable(False)
            self.note_editor.Enable(False)
            self.btn_save_note.Enable(False)
            self.btn_del_note.Enable(False)

        self._note_dirty = False
        self.note_status.SetLabel("Read-only (Trash)" if self._read_only else "")

    def _save_active_note(self, reload_list: bool = True) -> None:
        if self._read_only or not self._note_dirty:
            return
        idx = self._active_note_index
        if not (0 <= idx < len(self._notes)):
            return
        note = self._notes[idx]
        note.content = self.note_editor.GetValue()
        self.repo.update_note(note)
        self._note_dirty = False
        self.note_status.SetLabel("Saved")
        if reload_list and 0 <= idx < self.note_list.GetCount():
            self.note_list.SetString(idx, self._note_preview(note.content))

    def _on_note_selected(self, event: wx.Event) -> None:
        new_idx = self.note_list.GetSelection()
        if new_idx == self._active_note_index:
            return
        self._save_active_note(reload_list=True)
        if 0 <= new_idx < len(self._notes):
            self._active_note_index = new_idx
            self.note_editor.ChangeValue(self._notes[new_idx].content)
            self.note_editor.Enable(True)
            self.note_editor.SetEditable(not self._read_only)
            self.btn_save_note.Enable(not self._read_only)
            self.btn_del_note.Enable(not self._read_only)
            self._note_dirty = False
            self.note_status.SetLabel("Read-only (Trash)" if self._read_only else "")

    def _on_note_text_changed(self, event: wx.Event) -> None:
        if self._read_only:
            return
        if 0 <= self._active_note_index < len(self._notes):
            self._note_dirty = True
            self.note_status.SetLabel("Unsaved changes...")

    def _on_add_note(self, event: wx.Event) -> None:
        if self._read_only:
            return
        if self._current_item is None or self._current_item.id is None:
            return
        self._save_active_note(reload_list=True)
        new_index = len(self._notes)
        self.repo.add_note(Note(item_id=self._current_item.id, content="New note"))
        self._reload_notes(select_index=new_index)
        self.note_editor.SetFocus()
        self.note_editor.SelectAll()

    def _on_save_note(self, event: wx.Event) -> None:
        if self._read_only:
            return
        if not self._note_dirty:
            self.note_status.SetLabel("Saved")
            return
        self._save_active_note(reload_list=True)

    def _on_delete_note(self, event: wx.Event) -> None:
        if self._read_only:
            return
        idx = self.note_list.GetSelection()
        if not (0 <= idx < len(self._notes)):
            return
        note = self._notes[idx]
        if note.id is not None:
            self._note_dirty = False
            self._active_note_index = -1
            self.repo.delete_note(note.id)
            self._reload_notes(select_index=max(0, idx - 1))

    def _on_add_tag(self, event: wx.Event) -> None:
        if self._read_only:
            return
        if self._current_item is None or self._current_item.id is None:
            return
        raw_tag = self.tag_input.GetValue().strip()
        if not raw_tag:
            return
        updated_tags = add_tag_to_item(self.repo, self._current_item.id, raw_tag)
        self._current_item.tags = updated_tags
        self.item_tags_list.Set(updated_tags)
        self.tag_input.SetValue("")
        if self.on_tags_changed is not None:
            self.on_tags_changed()

    def _on_remove_tag(self, event: wx.Event) -> None:
        if self._read_only:
            return
        if self._current_item is None or self._current_item.id is None:
            return
        idx = self.item_tags_list.GetSelection()
        if not (0 <= idx < self.item_tags_list.GetCount()):
            return
        tag = self.item_tags_list.GetString(idx)
        updated_tags = remove_tag_from_item(self.repo, self._current_item.id, tag)
        self._current_item.tags = updated_tags
        self.item_tags_list.Set(updated_tags)
        if self.on_tags_changed is not None:
            self.on_tags_changed()

    def _on_collection_toggled(self, event: wx.CommandEvent) -> None:
        if self._read_only:
            return
        if (
            self._loading_collections
            or self._current_item is None
            or self._current_item.id is None
        ):
            return
        selected_ids = [
            self._collection_entries[idx][0]
            for idx in self.collections_checklist.GetCheckedItems()
            if 0 <= idx < len(self._collection_entries)
        ]
        updated = set_item_collections(self.repo, self._current_item.id, selected_ids)
        if self.on_collections_changed is not None:
            self.on_collections_changed()
        else:
            print(f"[Collections] item={self._current_item.id} -> {updated}")


if __name__ == "__main__":
    from app.db import fake_repository as demo_repo

    demo_repo.seed_sample_data()
    demo_items = demo_repo.list_items()

    app = wx.App()
    frame = wx.Frame(None, title="Task 3 Preview - Notes, Tags & Collections", size=(390, 580))
    outer = wx.Panel(frame)
    sizer = wx.BoxSizer(wx.VERTICAL)

    picker = wx.Choice(
        outer,
        choices=[f"{it.id}: {it.title}" for it in demo_items],
    )
    picker.SetSelection(0)
    sizer.Add(picker, 0, wx.EXPAND | wx.ALL, 6)

    panel = NotesPanel(
        outer,
        demo_repo,
        on_tags_changed=lambda: print(f"[Tags changed] all={demo_repo.list_tags()}"),
        on_collections_changed=lambda: print(
            f"[Collections changed] item={picker.GetSelection() + 1}"
        ),
    )
    panel.set_item(demo_items[0])
    sizer.Add(panel, 1, wx.EXPAND)
    outer.SetSizer(sizer)

    def _on_pick(event: wx.Event) -> None:
        idx = picker.GetSelection()
        if 0 <= idx < len(demo_items) and demo_items[idx].id is not None:
            panel.set_item(demo_repo.get_item(demo_items[idx].id))

    picker.Bind(wx.EVT_CHOICE, _on_pick)
    frame.Show()
    app.MainLoop()