"""The colours a tag can have, and the menu to choose one."""

from __future__ import annotations

from collections.abc import Callable

import wx

from app.db.text_search import fold_for_search

# Dark enough to be readable as text on the light list background.
TAG_COLORS: tuple[tuple[str, str], ...] = (
    ("Red", "#C0392B"),
    ("Orange", "#BF5F00"),
    ("Brown", "#8A5A2B"),
    ("Green", "#1E8449"),
    ("Teal", "#0E7C86"),
    ("Blue", "#2471A3"),
    ("Purple", "#7D3C98"),
    ("Pink", "#C2185B"),
)


def color_of(tag: str, colors: dict[str, str]) -> wx.Colour | None:
    """The colour of a tag in the dict from repo.get_tag_colors(), or None."""
    value = colors.get(fold_for_search(tag.strip()))
    colour = wx.Colour(value) if value else None
    return colour if colour is not None and colour.IsOk() else None


def color_of_first(tags: list[str], colors: dict[str, str]) -> wx.Colour | None:
    """The colour of the first tag that has one, or None."""
    return next((c for c in (color_of(tag, colors) for tag in tags) if c is not None), None)


def popup_color_menu(
    window: wx.Window, tag: str, current: str | None, on_choose: Callable[[str | None], None]
) -> None:
    """Show the colours at the mouse; on_choose gets the new one (None: no colour)."""
    menu = wx.Menu()
    menu.Append(wx.ID_ANY, f'Colour of "{tag}"').Enable(False)
    menu.AppendSeparator()
    for name, value in TAG_COLORS:
        entry = wx.MenuItem(menu, wx.ID_ANY, f"{name}  ✓" if value == current else name)
        entry.SetBitmap(_swatch(value))
        menu.Append(entry)
        menu.Bind(wx.EVT_MENU, lambda _e, v=value: on_choose(v), id=entry.GetId())
    menu.AppendSeparator()
    none_entry = menu.Append(wx.ID_ANY, "No Colour")
    none_entry.Enable(current is not None)
    menu.Bind(wx.EVT_MENU, lambda _e: on_choose(None), id=none_entry.GetId())
    window.PopupMenu(menu)
    menu.Destroy()


def _swatch(value: str) -> wx.Bitmap:
    bitmap = wx.Bitmap(14, 14)
    dc = wx.MemoryDC(bitmap)
    dc.SetBackground(wx.Brush(wx.Colour(value)))
    dc.Clear()
    dc.SelectObject(wx.NullBitmap)
    return bitmap
