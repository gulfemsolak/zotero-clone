"""Drag items from the item list onto the collection tree.

The item list starts a drag with drag_items(); the sidebar's tree accepts it
with ItemTreeDropTarget. Only item ids travel between the two, and the main
window makes the actual change through the repository.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import wx

ITEM_IDS_FORMAT = "zotero-clone/item-ids"

# What dropping items on a tree row does.
ACTION_COLLECT = "collect"
ACTION_TRASH = "trash"
ACTION_RESTORE = "restore"

SCROLL_EDGE = 18  # pixels from the top/bottom of the tree that scroll it


def drop_action(target_kind: str, in_trash: bool) -> str | None:
    """What dropping items on a tree row of this kind does, or None if nothing.

    target_kind is "library", "collection", "unfiled" or "trash"; in_trash
    tells whether the dragged items come from the trash. Trashed items are
    read-only, so they must be restored before they can join a collection.
    """
    if in_trash:
        return ACTION_RESTORE if target_kind == "library" else None
    return {"collection": ACTION_COLLECT, "trash": ACTION_TRASH}.get(target_kind)


def encode_item_ids(item_ids: list[int]) -> bytes:
    """Pack item ids for the drag-and-drop data object."""
    return json.dumps(item_ids).encode("ascii")


def decode_item_ids(data: bytes) -> list[int]:
    """Unpack the ids written by encode_item_ids; [] if the data is not valid."""
    try:
        ids = json.loads(bytes(data).decode("ascii"))
    except ValueError:
        return []
    if not isinstance(ids, list) or not all(type(i) is int for i in ids):
        return []
    return ids


def drag_items(source: wx.Window, item_ids: list[int]) -> None:
    """Start dragging these items; returns when the mouse button is released."""
    if not item_ids:
        return
    data = wx.CustomDataObject(wx.DataFormat(ITEM_IDS_FORMAT))
    data.SetData(encode_item_ids(item_ids))
    drop_source = wx.DropSource(source)
    drop_source.SetData(data)
    drop_source.DoDragDrop(wx.Drag_AllowMove)


class ItemTreeDropTarget(wx.DropTarget):
    """Accepts dragged items on tree rows and highlights the row under the mouse.

    get_action(data) receives the row's item data, (kind, collection_id), and
    returns the action or None. on_drop(action, item_ids, collection_id) is
    called after the drag has ended.
    """

    def __init__(
        self,
        tree: wx.TreeCtrl,
        get_action: Callable[[Any], str | None],
        on_drop: Callable[[str, list[int], int | None], None],
    ) -> None:
        super().__init__()
        self._tree = tree
        self._get_action = get_action
        self._on_drop = on_drop
        self._highlighted: wx.TreeItemId | None = None
        self._ids_data = wx.CustomDataObject(wx.DataFormat(ITEM_IDS_FORMAT))
        self.SetDataObject(self._ids_data)

    def OnEnter(self, x: int, y: int, default: int) -> int:  # noqa: N802
        return self.OnDragOver(x, y, default)

    def OnDragOver(self, x: int, y: int, _default: int) -> int:  # noqa: N802
        self._scroll_at_edge(y)
        row, action, _collection_id = self._target_at(x, y)
        self._highlight(row if action else None)
        return self._drag_result(action)

    def OnLeave(self) -> None:  # noqa: N802
        self._highlight(None)

    def OnDrop(self, _x: int, _y: int) -> bool:  # noqa: N802
        self._highlight(None)
        return True

    def OnData(self, x: int, y: int, _default: int) -> int:  # noqa: N802
        self._highlight(None)
        _row, action, collection_id = self._target_at(x, y)
        if action is None or not self.GetData():
            return wx.DragNone
        item_ids = decode_item_ids(self._ids_data.GetData())
        if not item_ids:
            return wx.DragNone
        # The change rebuilds the tree and the list, which must not happen
        # while the system's drag-and-drop call is still using them.
        wx.CallAfter(self._on_drop, action, item_ids, collection_id)
        return self._drag_result(action)

    @staticmethod
    def _drag_result(action: str | None) -> int:
        if action is None:
            return wx.DragNone
        return wx.DragCopy if action == ACTION_COLLECT else wx.DragMove

    def _target_at(
        self, x: int, y: int
    ) -> tuple[wx.TreeItemId | None, str | None, int | None]:
        """(row, action, collection_id) at this point of the tree."""
        row, _flags = self._tree.HitTest(wx.Point(x, y))
        data = self._tree.GetItemData(row) if row.IsOk() else None
        if not data:
            return None, None, None
        return row, self._get_action(data), data[1]

    def _highlight(self, row: wx.TreeItemId | None) -> None:
        if row == self._highlighted:
            return
        if self._highlighted is not None:
            self._tree.SetItemDropHighlight(self._highlighted, False)
        if row is not None:
            self._tree.SetItemDropHighlight(row, True)
        self._highlighted = row

    def _scroll_at_edge(self, y: int) -> None:
        """Scroll a long tree so rows outside the view can be reached."""
        if y < SCROLL_EDGE:
            self._tree.ScrollLines(-1)
        elif y > self._tree.GetClientSize().height - SCROLL_EDGE:
            self._tree.ScrollLines(1)
