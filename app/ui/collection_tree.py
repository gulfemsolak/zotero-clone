"""Left sidebar UI widget for Task 3: search, nested collections, and pill tags.

Contains no business logic or SQL; delegates tree building, counts, and
filtering to app.services.search and repository calls.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import wx

from app.ui import theme
from app.services.attachments import empty_trash_with_files
from app.db.text_search import fold_for_search
from app.models import Collection, Item, SavedSearch
from app.services.search import (
    build_collection_tree,
    filter_items,
    get_collection_item_counts,
    get_tag_counts,
    get_descendant_collection_ids,
    get_unfiled_items,
    query_with_tags,
)
from app.ui.item_drag import ItemTreeDropTarget, drop_action
from app.ui.tag_colors import color_of, popup_color_menu

TYPE_CHOICES: list[tuple[str, str | None]] = [
    ("All Types", None),
    ("Journal Article", "journalArticle"),
    ("Book", "book"),
    ("Web Page", "webpage"),
    ("Thesis", "thesis"),
    ("Conference Paper", "conferencePaper"),
    ("Book Section", "bookSection"),
]


def _default_theme_mode() -> str:
    return theme.current_mode()


def _get_palette(mode: str | None = None) -> dict[str, wx.Colour]:
    resolved = mode or _default_theme_mode()
    if resolved == "dark":
        return {
            "bg": wx.Colour(24, 27, 29),
            "surface": wx.Colour(33, 37, 40),
            "surface_alt": wx.Colour(43, 48, 52),
            "border": wx.Colour(58, 64, 69),
            "divider": wx.Colour(52, 57, 62),
            "text": wx.Colour(238, 240, 239),
            "muted": wx.Colour(156, 163, 160),
            "primary": wx.Colour(56, 184, 142),  # 4.5:1 or more on every dark surface
            "primary_soft": wx.Colour(26, 62, 51),
            "pill_bg": wx.Colour(42, 47, 51),
            "pill_hover": wx.Colour(53, 59, 64),
            "pill_border": wx.Colour(72, 79, 85),
            "icon_stroke": wx.Colour(176, 184, 180),
            "icon_trash": wx.Colour(239, 108, 101),
        }
    return {
        "bg": wx.Colour(246, 245, 240),
        "surface": wx.Colour(255, 255, 255),
        "surface_alt": wx.Colour(243, 242, 237),
        "border": wx.Colour(226, 224, 216),
        "divider": wx.Colour(236, 234, 228),
        "text": wx.Colour(31, 36, 33),
        "muted": wx.Colour(104, 111, 107),
        "primary": wx.Colour(23, 97, 74),
        "primary_soft": wx.Colour(226, 240, 234),
        "pill_bg": wx.Colour(247, 246, 242),
        "pill_hover": wx.Colour(236, 234, 226),
        "pill_border": wx.Colour(218, 215, 206),
        "icon_stroke": wx.Colour(92, 100, 96),
        "icon_trash": wx.Colour(168, 66, 62),
    }


def _make_tree_icon(
    kind: str, palette: dict[str, wx.Colour], size: int = 16
) -> wx.Bitmap:
    """Draw crisp 16x16 academic line-art icons matching the active palette."""
    bmp = wx.Bitmap.FromRGBA(size, size, 0, 0, 0, 0)
    dc = wx.MemoryDC(bmp)
    try:
        gc = wx.GraphicsContext.Create(dc)
        if gc is None:
            return bmp

        stroke = palette["icon_stroke"]
        primary = palette["primary"]
        soft = palette["primary_soft"]

        if kind == "library":
            gc.SetPen(wx.Pen(primary, 1))
            gc.SetBrush(wx.Brush(soft))
            gc.DrawRoundedRectangle(2.0, 2.5, 12.0, 11.0, 2.0)
            gc.StrokeLine(2.5, 6.0, 13.5, 6.0)
            gc.StrokeLine(6.2, 6.0, 6.2, 13.0)
            gc.StrokeLine(9.8, 6.0, 9.8, 13.0)

        elif kind == "folder":
            gc.SetPen(wx.Pen(stroke, 1))
            gc.SetBrush(wx.Brush(palette["surface_alt"]))
            path = gc.CreatePath()
            path.MoveToPoint(2.0, 4.0)
            path.AddLineToPoint(6.4, 4.0)
            path.AddLineToPoint(7.8, 5.6)
            path.AddLineToPoint(14.0, 5.6)
            path.AddLineToPoint(14.0, 12.8)
            path.AddLineToPoint(2.0, 12.8)
            path.CloseSubpath()
            gc.DrawPath(path)

        elif kind == "folder_open":
            gc.SetPen(wx.Pen(primary, 1))
            gc.SetBrush(wx.Brush(soft))
            path = gc.CreatePath()
            path.MoveToPoint(2.0, 3.8)
            path.AddLineToPoint(6.3, 3.8)
            path.AddLineToPoint(7.6, 5.3)
            path.AddLineToPoint(13.8, 5.3)
            path.AddLineToPoint(13.8, 12.8)
            path.AddLineToPoint(2.0, 12.8)
            path.CloseSubpath()
            gc.DrawPath(path)
            gc.StrokeLine(2.2, 7.6, 13.6, 7.6)

        elif kind == "unfiled":
            gc.SetPen(wx.Pen(stroke, 1))
            gc.SetBrush(wx.Brush(palette["surface"]))
            gc.DrawRoundedRectangle(3.2, 2.0, 9.6, 12.0, 1.5)
            gc.StrokeLine(5.4, 5.6, 10.6, 5.6)
            gc.StrokeLine(5.4, 8.2, 10.6, 8.2)
            gc.StrokeLine(5.4, 10.8, 8.8, 10.8)

        elif kind == "saved_search":
            gc.SetPen(wx.Pen(stroke, 1))
            gc.SetBrush(wx.Brush(palette["surface"]))
            gc.DrawEllipse(2.6, 2.6, 7.6, 7.6)
            gc.StrokeLine(9.4, 9.4, 13.4, 13.4)

        elif kind == "trash":
            gc.SetPen(wx.Pen(palette["icon_trash"], 1))
            gc.StrokeLine(6.0, 2.6, 10.0, 2.6)
            gc.StrokeLine(3.2, 4.4, 12.8, 4.4)
            gc.SetBrush(wx.TRANSPARENT_BRUSH)
            gc.DrawRoundedRectangle(4.4, 4.4, 7.2, 9.2, 1.4)
            gc.StrokeLine(6.8, 6.8, 6.8, 11.4)
            gc.StrokeLine(9.2, 6.8, 9.2, 11.4)

        del gc
    finally:
        dc.SelectObject(wx.NullBitmap)
    return bmp


class _CardPanel(wx.Panel):
    """White rounded surface card painted over the warm-ivory sidebar canvas."""

    def __init__(self, parent: wx.Window, palette: dict[str, wx.Colour]) -> None:
        super().__init__(parent, style=wx.TAB_TRAVERSAL | wx.FULL_REPAINT_ON_RESIZE)
        self._palette = palette
        self.SetBackgroundColour(palette["surface"])
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.Bind(wx.EVT_PAINT, self._on_paint)

    def set_palette(self, palette: dict[str, wx.Colour]) -> None:
        self._palette = palette
        self.SetBackgroundColour(palette["surface"])
        self.Refresh()

    def _on_paint(self, _event: wx.PaintEvent) -> None:
        dc = wx.AutoBufferedPaintDC(self)
        w, h = self.GetClientSize()
        dc.SetBackground(wx.Brush(self._palette["bg"]))
        dc.Clear()

        gc = wx.GraphicsContext.Create(dc)
        if gc is not None:
            gc.SetPen(wx.Pen(self._palette["border"], 1))
            gc.SetBrush(wx.Brush(self._palette["surface"]))
            gc.DrawRoundedRectangle(0.5, 0.5, max(1, w - 1), max(1, h - 1), 10)
            del gc
        else:
            dc.SetPen(wx.Pen(self._palette["border"], 1))
            dc.SetBrush(wx.Brush(self._palette["surface"]))
            dc.DrawRoundedRectangle(0, 0, w, h, 10)


class _RoundedSearchBox(wx.Panel):
    """Modern rounded search input with magnifier icon, focus accent, and clear button."""

    def __init__(
        self,
        parent: wx.Window,
        palette: dict[str, wx.Colour],
        *,
        placeholder: str = "Search...",
        on_change: Callable[[str], None] | None = None,
        min_height: int = 30,
        radius: int = 8,
    ) -> None:
        super().__init__(parent, style=wx.TAB_TRAVERSAL | wx.FULL_REPAINT_ON_RESIZE)
        self._palette = palette
        self._on_change = on_change
        self._radius = radius
        self._focused = False
        self._clear_hovered = False
        self._clear_rect = wx.Rect()

        self.SetMinSize((-1, self.FromDIP(min_height)))
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)

        self.ctrl = wx.TextCtrl(
            self, style=wx.BORDER_NONE | wx.TE_PROCESS_ENTER
        )
        self.ctrl.SetHint(placeholder)
        self._apply_ctrl_colors()

        row = wx.BoxSizer(wx.HORIZONTAL)
        row.AddSpacer(self.FromDIP(28))
        row.Add(self.ctrl, 1, wx.ALIGN_CENTER_VERTICAL)
        row.AddSpacer(self.FromDIP(24))
        self.SetSizer(row)

        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_MOTION, self._on_motion)
        self.Bind(wx.EVT_LEAVE_WINDOW, self._on_leave)
        self.Bind(wx.EVT_LEFT_UP, self._on_left_up)
        self.ctrl.Bind(wx.EVT_TEXT, self._on_text)
        self.ctrl.Bind(wx.EVT_SET_FOCUS, self._on_focus_in)
        self.ctrl.Bind(wx.EVT_KILL_FOCUS, self._on_focus_out)

    def set_palette(self, palette: dict[str, wx.Colour]) -> None:
        self._palette = palette
        self._apply_ctrl_colors()
        self.Refresh()

    def _apply_ctrl_colors(self) -> None:
        self.ctrl.SetBackgroundColour(self._palette["surface"])
        self.ctrl.SetForegroundColour(self._palette["text"])
        self.ctrl.Refresh()

    def GetValue(self) -> str:  # noqa: N802
        return self.ctrl.GetValue()

    def SetValue(self, value: str) -> None:  # noqa: N802
        self.ctrl.SetValue(value)
        self.Refresh()

    def ChangeValue(self, value: str) -> None:  # noqa: N802
        self.ctrl.ChangeValue(value)
        self.Refresh()

    def SetFocus(self) -> None:  # noqa: N802
        self.ctrl.SetFocus()

    def SelectAll(self) -> None:  # noqa: N802
        self.ctrl.SelectAll()

    def SetToolTip(self, tip: str) -> None:  # noqa: N802
        super().SetToolTip(tip)
        self.ctrl.SetToolTip(tip)

    def _on_text(self, _event: wx.CommandEvent) -> None:
        self.Refresh()
        if self._on_change is not None:
            self._on_change(self.ctrl.GetValue())

    def _on_focus_in(self, event: wx.FocusEvent) -> None:
        self._focused = True
        self.Refresh()
        event.Skip()

    def _on_focus_out(self, event: wx.FocusEvent) -> None:
        self._focused = False
        self.Refresh()
        event.Skip()

    def _on_motion(self, event: wx.MouseEvent) -> None:
        hovered = (
            self._clear_rect.Width > 0
            and self._clear_rect.Contains(event.GetPosition())
        )
        if hovered != self._clear_hovered:
            self._clear_hovered = hovered
            self.SetCursor(
                wx.Cursor(wx.CURSOR_HAND if hovered else wx.CURSOR_IBEAM)
            )
            self.Refresh()

    def _on_leave(self, _event: wx.MouseEvent) -> None:
        if self._clear_hovered:
            self._clear_hovered = False
            self.SetCursor(wx.Cursor(wx.CURSOR_ARROW))
            self.Refresh()

    def _on_left_up(self, event: wx.MouseEvent) -> None:
        pos = event.GetPosition()
        if self._clear_rect.Width > 0 and self._clear_rect.Contains(pos):
            self.ctrl.SetValue("")
            self.ctrl.SetFocus()
            return
        self.ctrl.SetFocus()

    def _on_paint(self, _event: wx.PaintEvent) -> None:
        dc = wx.AutoBufferedPaintDC(self)
        p = self._palette
        w, h = self.GetClientSize()

        parent_bg = (
            self.GetParent().GetBackgroundColour()
            if self.GetParent()
            else p["surface"]
        )
        dc.SetBackground(wx.Brush(parent_bg))
        dc.Clear()

        border = p["primary"] if self._focused else p["pill_border"]
        gc = wx.GraphicsContext.Create(dc)
        if gc is None:
            dc.SetPen(wx.Pen(border, 1))
            dc.SetBrush(wx.Brush(p["surface"]))
            dc.DrawRoundedRectangle(0, 0, w, h, self._radius)
            return

        gc.SetPen(wx.Pen(border, 1))
        gc.SetBrush(wx.Brush(p["surface"]))
        gc.DrawRoundedRectangle(
            0.5, 0.5, max(1, w - 1), max(1, h - 1), self._radius
        )

        # Magnifier icon on the left
        icon_col = p["primary"] if self._focused else p["muted"]
        cx = float(self.FromDIP(13))
        cy = h / 2.0 - float(self.FromDIP(1))
        r = float(self.FromDIP(4))
        gc.SetPen(wx.Pen(icon_col, 1))
        gc.SetBrush(wx.TRANSPARENT_BRUSH)
        gc.DrawEllipse(cx - r, cy - r, r * 2.0, r * 2.0)
        gc.StrokeLine(
            cx + r * 0.72,
            cy + r * 0.72,
            cx + r * 1.55,
            cy + r * 1.55,
        )

        # Clear '×' button on the right when text is non-empty
        if self.ctrl.GetValue():
            btn_r = float(self.FromDIP(6))
            bx = w - float(self.FromDIP(12))
            by = h / 2.0
            self._clear_rect = wx.Rect(
                int(bx - btn_r - 3),
                int(by - btn_r - 3),
                int((btn_r + 3) * 2),
                int((btn_r + 3) * 2),
            )
            circle_bg = p["pill_hover"] if self._clear_hovered else p["surface_alt"]
            x_col = p["text"] if self._clear_hovered else p["muted"]
            gc.SetPen(wx.Pen(p["border"], 1))
            gc.SetBrush(wx.Brush(circle_bg))
            gc.DrawEllipse(bx - btn_r, by - btn_r, btn_r * 2.0, btn_r * 2.0)
            d = float(self.FromDIP(3))
            gc.SetPen(wx.Pen(x_col, 1))
            gc.StrokeLine(bx - d, by - d, bx + d, by + d)
            gc.StrokeLine(bx + d, by - d, bx - d, by + d)
        else:
            self._clear_rect = wx.Rect()

        del gc


class _FlatButton(wx.Panel):
    """Compact rounded flat button emitting standard wx.EVT_BUTTON events."""

    def __init__(
        self,
        parent: wx.Window,
        label: str,
        palette: dict[str, wx.Colour],
        *,
        pad_x: int = 9,
        pad_y: int = 4,
        radius: int = 7,
        font_size_delta: int = -1,
        min_height: int = 0,
    ) -> None:
        super().__init__(parent, style=wx.FULL_REPAINT_ON_RESIZE)
        self._label = label
        self._palette = palette
        self._pad_x = pad_x
        self._pad_y = pad_y
        self._radius = radius
        self._min_height = min_height
        self._hovered = False
        self._pressed = False
        self._enabled = True

        font = self.GetFont()
        if font_size_delta != 0:
            font.SetPointSize(max(8, font.GetPointSize() + font_size_delta))
        self.SetFont(font)
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.SetCursor(wx.Cursor(wx.CURSOR_HAND))

        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_ENTER_WINDOW, self._on_enter)
        self.Bind(wx.EVT_LEAVE_WINDOW, self._on_leave)
        self.Bind(wx.EVT_LEFT_DOWN, self._on_left_down)
        self.Bind(wx.EVT_LEFT_UP, self._on_left_up)

    def set_palette(self, palette: dict[str, wx.Colour]) -> None:
        self._palette = palette
        self.Refresh()

    def SetLabel(self, label: str) -> None:  # noqa: N802
        self._label = label
        self.InvalidateBestSize()
        self.SetMinSize(self.DoGetBestSize())
        if self.GetParent():
            self.GetParent().Layout()
        self.Refresh()

    def Enable(self, enable: bool = True) -> bool:  # noqa: N802
        self._enabled = enable
        self.SetCursor(
            wx.Cursor(wx.CURSOR_HAND if enable else wx.CURSOR_ARROW)
        )
        if not enable:
            self._hovered = False
            self._pressed = False
        self.Refresh()
        return super().Enable(enable)

    def DoGetBestSize(self) -> wx.Size:  # noqa: N802
        tw, th = self.GetTextExtent(self._label)
        h = th + self.FromDIP(self._pad_y * 2)
        if self._min_height > 0:
            h = max(h, self.FromDIP(self._min_height))
        return wx.Size(tw + self.FromDIP(self._pad_x * 2), h)

    def _on_enter(self, _event: wx.MouseEvent) -> None:
        if self._enabled:
            self._hovered = True
            self.Refresh()

    def _on_leave(self, _event: wx.MouseEvent) -> None:
        self._hovered = False
        self._pressed = False
        self.Refresh()

    def _on_left_down(self, _event: wx.MouseEvent) -> None:
        if self._enabled:
            self._pressed = True
            self.Refresh()

    def _on_left_up(self, event: wx.MouseEvent) -> None:
        if not self._enabled or not self._pressed:
            return
        self._pressed = False
        self.Refresh()
        if self.GetClientRect().Contains(event.GetPosition()):
            evt = wx.CommandEvent(wx.wxEVT_BUTTON, self.GetId())
            evt.SetEventObject(self)
            self.ProcessEvent(evt)

    def _on_paint(self, _event: wx.PaintEvent) -> None:
        dc = wx.AutoBufferedPaintDC(self)
        p = self._palette
        w, h = self.GetClientSize()

        parent_bg = (
            self.GetParent().GetBackgroundColour()
            if self.GetParent()
            else p["surface"]
        )
        dc.SetBackground(wx.Brush(parent_bg))
        dc.Clear()

        if not self._enabled:
            bg = p["surface_alt"]
            fg = p["muted"]
            border = p["divider"]
        elif self._pressed:
            bg = p["primary_soft"]
            fg = p["primary"]
            border = p["primary"]
        elif self._hovered:
            bg = p["pill_hover"]
            fg = p["text"]
            border = p["pill_border"]
        else:
            bg = p["pill_bg"]
            fg = p["text"]
            border = p["pill_border"]

        gc = wx.GraphicsContext.Create(dc)
        if gc is not None:
            gc.SetPen(wx.Pen(border, 1))
            gc.SetBrush(wx.Brush(bg))
            gc.DrawRoundedRectangle(
                0.5, 0.5, max(1, w - 1), max(1, h - 1), self._radius
            )
            gc.SetFont(self.GetFont(), fg)
            tw, th = gc.GetTextExtent(self._label)
            gc.DrawText(self._label, (w - tw) / 2.0, (h - th) / 2.0)
            del gc
        else:
            dc.SetPen(wx.Pen(border, 1))
            dc.SetBrush(wx.Brush(bg))
            dc.DrawRoundedRectangle(0, 0, w, h, self._radius)
            dc.SetFont(self.GetFont())
            dc.SetTextForeground(fg)
            tw, th = dc.GetTextExtent(self._label)
            dc.DrawText(self._label, int((w - tw) / 2), int((h - th) / 2))


class _TagPill(wx.Panel):
    """Clickable tag chip showing 'tag (count)' with emerald active state."""

    def __init__(
        self,
        parent: wx.Window,
        tag: str,
        count: int,
        selected: bool,
        palette: dict[str, wx.Colour],
        on_toggle: Callable[[str], None],
        colour: wx.Colour | None = None,
        on_choose_colour: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(parent, style=wx.FULL_REPAINT_ON_RESIZE)
        self.tag = tag
        self._colour = colour
        if on_choose_colour is not None:
            self.SetToolTip("Right-click to choose a colour")
            self.Bind(wx.EVT_CONTEXT_MENU, lambda _e: on_choose_colour(tag))
        self._label = f"{tag} ({count})"
        self._selected = selected
        self._palette = palette
        self._on_toggle = on_toggle
        self._hovered = False

        font = self.GetFont()
        font.SetPointSize(max(8, font.GetPointSize() - 1))
        if selected:
            font = font.Bold()
        self.SetFont(font)
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.SetCursor(wx.Cursor(wx.CURSOR_HAND))

        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_ENTER_WINDOW, self._on_enter)
        self.Bind(wx.EVT_LEAVE_WINDOW, self._on_leave)
        self.Bind(wx.EVT_LEFT_UP, self._on_click)

    def DoGetBestSize(self) -> wx.Size:  # noqa: N802
        tw, th = self.GetTextExtent(self._label)
        return wx.Size(tw + self.FromDIP(16), th + self.FromDIP(8))

    def _on_enter(self, _event: wx.MouseEvent) -> None:
        self._hovered = True
        self.Refresh()

    def _on_leave(self, _event: wx.MouseEvent) -> None:
        self._hovered = False
        self.Refresh()

    def _on_click(self, event: wx.MouseEvent) -> None:
        if self.GetClientRect().Contains(event.GetPosition()):
            self._on_toggle(self.tag)

    def _on_paint(self, _event: wx.PaintEvent) -> None:
        dc = wx.AutoBufferedPaintDC(self)
        p = self._palette
        w, h = self.GetClientSize()

        dc.SetBackground(wx.Brush(p["surface"]))
        dc.Clear()

        if self._selected:
            bg = p["primary_soft"]
            border = p["primary"]
            fg = p["primary"]
        elif self._hovered:
            bg = p["pill_hover"]
            border = p["pill_border"]
            fg = p["text"]
        else:
            bg = p["pill_bg"]
            border = p["pill_border"]
            fg = p["text"]
        if self._colour is not None:
            border = fg = self._colour

        gc = wx.GraphicsContext.Create(dc)
        if gc is not None:
            gc.SetPen(wx.Pen(border, 2 if self._selected and self._colour else 1))
            gc.SetBrush(wx.Brush(bg))
            gc.DrawRoundedRectangle(0.5, 0.5, max(1, w - 1), max(1, h - 1), 6)
            gc.SetFont(self.GetFont(), fg)
            tw, th = gc.GetTextExtent(self._label)
            gc.DrawText(self._label, (w - tw) / 2.0, (h - th) / 2.0)
            del gc
        else:
            dc.SetPen(wx.Pen(border, 1))
            dc.SetBrush(wx.Brush(bg))
            dc.DrawRoundedRectangle(0, 0, w, h, 6)
            dc.SetFont(self.GetFont())
            dc.SetTextForeground(fg)
            tw, th = dc.GetTextExtent(self._label)
            dc.DrawText(self._label, int((w - tw) / 2), int((h - th) / 2))


class _TagCloud(wx.ScrolledWindow):
    """Scrollable wrapping container for clickable tag pills."""

    def __init__(
        self,
        parent: wx.Window,
        palette: dict[str, wx.Colour],
        on_toggle: Callable[[str], None],
        on_choose_colour: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(parent, style=wx.VSCROLL | wx.BORDER_NONE)
        self._palette = palette
        self._on_toggle = on_toggle
        self._on_choose_colour = on_choose_colour
        self._last_width = -1

        self.SetBackgroundColour(palette["surface"])
        self.SetScrollRate(0, 12)

        self._outer = wx.BoxSizer(wx.VERTICAL)
        self._wrap = wx.WrapSizer(wx.HORIZONTAL, flags=wx.REMOVE_LEADING_SPACES)
        self._outer.Add(self._wrap, 0, wx.EXPAND | wx.ALL, 2)
        self.SetSizer(self._outer)

        self.Bind(wx.EVT_SIZE, self._on_size)

    def set_palette(self, palette: dict[str, wx.Colour]) -> None:
        self._palette = palette
        self.SetBackgroundColour(palette["surface"])
        self.Refresh()

    def set_tags(
        self,
        tag_counts: dict[str, int],
        selected_folded: set[str],
        empty_message: str = "No tags in this view.",
        colors: dict[str, str] | None = None,
    ) -> None:
        self.Freeze()
        try:
            self._wrap.Clear(delete_windows=True)
            if not tag_counts:
                lbl = wx.StaticText(self, label=empty_message)
                lbl.SetForegroundColour(self._palette["muted"])
                font = lbl.GetFont()
                font.SetPointSize(max(8, font.GetPointSize() - 1))
                lbl.SetFont(font)
                self._wrap.Add(lbl, 0, wx.ALL, 4)
            else:
                for tag, count in tag_counts.items():
                    is_sel = fold_for_search(tag) in selected_folded
                    pill = _TagPill(
                        self,
                        tag=tag,
                        count=count,
                        selected=is_sel,
                        palette=self._palette,
                        on_toggle=self._on_toggle,
                        colour=color_of(tag, colors or {}),
                        on_choose_colour=self._on_choose_colour,
                    )
                    self._wrap.Add(pill, 0, wx.RIGHT | wx.BOTTOM, 6)
        finally:
            self.Thaw()
        self._last_width = -1
        self._reflow()

    def _on_size(self, event: wx.SizeEvent) -> None:
        event.Skip()
        w = self.GetClientSize().width
        if w > 20 and w != self._last_width:
            self._last_width = w
            wx.CallAfter(self._reflow)

    def _reflow(self) -> None:
        if not self:
            return
        w = self.GetClientSize().width
        if w <= 20:
            return
        self._wrap.InformFirstDirection(wx.HORIZONTAL, max(40, w - 22), -1)
        self.FitInside()
        self.Layout()


class CollectionSidebarPanel(wx.Panel):
    """Left pane with search/type filters, nested collection tree, and pill tags."""

    def __init__(
        self,
        parent: wx.Window,
        repo: Any,
        on_items_changed: Callable[[list[Item], bool], None] | None = None,
        on_collections_changed: Callable[[], None] | None = None,
        show_search_controls: bool = True,
        on_items_dropped: Callable[[str, list[int], int | None], None] | None = None,
        on_tag_colors_changed: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.repo = repo
        self.on_items_changed = on_items_changed
        self.on_collections_changed = on_collections_changed
        self.on_items_dropped = on_items_dropped
        self.on_tag_colors_changed = on_tag_colors_changed
        self._show_search_controls = show_search_controls
        self._theme_mode: str = _default_theme_mode()
        self._palette = _get_palette(self._theme_mode)

        self._selected_kind: str = "library"  # also "collection", "saved_search", "unfiled", "trash"
        # Id of the selected collection or saved search, depending on the kind.
        self._selected_collection_id: int | None = None
        self._dragged_collection_id: int | None = None
        self._selected_tags: dict[str, str] = {}  # folded_key -> display_name
        self._scope_tag_counts: dict[str, int] = {}
        self._rebuilding: bool = False
        self._external_query: str = ""
        self._external_type: str | None = None

        self.SetBackgroundColour(self._palette["bg"])
        self._build_ui()
        self._bind_shortcuts()
        self.refresh()

    def _build_ui(self) -> None:
        p = self._palette
        outer = wx.BoxSizer(wx.VERTICAL)

        # --- Optional Search & Type Filter (hidden when MainWindow hosts them in top bar) ---
        self.search_ctrl = _RoundedSearchBox(
            self,
            p,
            placeholder="Search title, author, year, tag...",
            on_change=lambda _val: self.apply_filters(),
            min_height=30,
            radius=8,
        )
        self.search_ctrl.SetToolTip(
            "Smart filters: author:shannon  year:>2010  year:1990-2020  "
            "tag:python  has:note  has:pdf  has:doi"
        )

        self.type_choice = wx.Choice(
            self, choices=[label for label, _ in TYPE_CHOICES]
        )
        self.type_choice.SetSelection(0)

        if self._show_search_controls:
            outer.Add(self.search_ctrl, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 8)
            outer.Add(
                self.type_choice,
                0,
                wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP,
                6,
            )
        else:
            self.search_ctrl.Hide()
            self.type_choice.Hide()

        # --- Unified Academic Sidebar Card (Collections + Tags) ---
        self._card = _CardPanel(self, p)
        card_sizer = wx.BoxSizer(wx.VERTICAL)

        # Collections Header
        col_header = wx.BoxSizer(wx.HORIZONTAL)
        self._col_label = wx.StaticText(self._card, label="Collections")
        col_font = self._col_label.GetFont().Bold()
        col_font.SetPointSize(col_font.GetPointSize() + 1)
        self._col_label.SetFont(col_font)
        self._col_label.SetForegroundColour(p["text"])
        col_header.Add(self._col_label, 1, wx.ALIGN_CENTER_VERTICAL)

        self.btn_add_col = _FlatButton(self._card, "+", p, pad_x=8, pad_y=2)
        self.btn_add_col.SetToolTip(
            "New collection (or subcollection when a collection is selected)"
        )
        self.btn_manage_col = _FlatButton(self._card, "Edit ▾", p, pad_x=8, pad_y=2)
        self.btn_manage_col.SetToolTip("Rename, delete, or add subcollection")

        col_header.Add(self.btn_add_col, 0, wx.LEFT | wx.ALIGN_CENTER_VERTICAL, 4)
        col_header.Add(self.btn_manage_col, 0, wx.LEFT | wx.ALIGN_CENTER_VERTICAL, 4)
        card_sizer.Add(col_header, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 12)

        # Nested Collection Tree
        self.tree = wx.TreeCtrl(
            self._card,
            style=(
                wx.TR_HAS_BUTTONS
                | wx.TR_HIDE_ROOT
                | wx.TR_NO_LINES
                | wx.TR_FULL_ROW_HIGHLIGHT
                | wx.BORDER_NONE
            ),
        )
        self.tree.SetBackgroundColour(p["surface"])
        self.tree.SetForegroundColour(p["text"])
        self._setup_tree_icons()
        card_sizer.Add(self.tree, 3, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 10)

        # Thin Divider
        self._divider = wx.Panel(self._card, size=(-1, 1))
        self._divider.SetBackgroundColour(p["divider"])
        card_sizer.Add(
            self._divider, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP | wx.BOTTOM, 10
        )

        # Tags Title
        self._tag_label = wx.StaticText(self._card, label="Tags")
        tag_font = self._tag_label.GetFont().Bold()
        tag_font.SetPointSize(tag_font.GetPointSize() + 1)
        self._tag_label.SetFont(tag_font)
        self._tag_label.SetForegroundColour(p["text"])
        card_sizer.Add(self._tag_label, 0, wx.LEFT | wx.RIGHT, 12)

        # Filter Tags Row: [Rounded Search Box] [Clear]
        tag_controls = wx.BoxSizer(wx.HORIZONTAL)
        self.tag_filter_ctrl = _RoundedSearchBox(
            self._card,
            p,
            placeholder="Filter tags...",
            on_change=self._on_tag_filter_changed,
            min_height=30,
            radius=7,
        )
        self.btn_clear_tags = _FlatButton(
            self._card, "Clear", p, pad_x=10, pad_y=4, radius=7, min_height=30
        )
        self.btn_clear_tags.Enable(False)

        tag_controls.Add(self.tag_filter_ctrl, 1, wx.ALIGN_CENTER_VERTICAL)
        tag_controls.Add(
            self.btn_clear_tags, 0, wx.LEFT | wx.ALIGN_CENTER_VERTICAL, 6
        )
        card_sizer.Add(
            tag_controls, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 10
        )

        # Pill Tag Cloud
        self.tag_cloud = _TagCloud(
            self._card, p, on_toggle=self._on_tag_toggled, on_choose_colour=self._on_choose_tag_colour
        )
        card_sizer.Add(self.tag_cloud, 2, wx.EXPAND | wx.ALL, 10)

        self._card.SetSizer(card_sizer)
        outer.Add(self._card, 1, wx.EXPAND | wx.ALL, 8)
        self.SetSizer(outer)

        # --- Event Bindings ---
        self.type_choice.Bind(wx.EVT_CHOICE, self._on_filter_changed)

        self.tree.Bind(wx.EVT_TREE_SEL_CHANGED, self._on_tree_sel_changed)
        self.tree.Bind(wx.EVT_TREE_ITEM_RIGHT_CLICK, self._on_tree_right_click)
        self.tree.Bind(wx.EVT_TREE_BEGIN_DRAG, self._on_tree_begin_drag)
        self.tree.Bind(wx.EVT_TREE_END_DRAG, self._on_tree_end_drag)
        if self.on_items_dropped is not None:
            self.tree.SetDropTarget(
                ItemTreeDropTarget(self.tree, self._drop_action_for, self.on_items_dropped)
            )

        self.btn_clear_tags.Bind(wx.EVT_BUTTON, self._on_clear_tags)

        self.btn_add_col.Bind(wx.EVT_BUTTON, self._on_add_collection)
        self.btn_manage_col.Bind(wx.EVT_BUTTON, self._on_manage_collection_menu)

    def apply_theme(self, mode: str = "light") -> None:
        """Switch between 'light' and 'dark' palettes cleanly."""
        self._theme_mode = mode
        p = _get_palette(mode)
        self._palette = p

        self.SetBackgroundColour(p["bg"])
        self.search_ctrl.set_palette(p)
        self._card.set_palette(p)
        self._col_label.SetForegroundColour(p["text"])
        self._tag_label.SetForegroundColour(p["text"])
        self._divider.SetBackgroundColour(p["divider"])
        self.btn_add_col.set_palette(p)
        self.btn_manage_col.set_palette(p)
        self.tag_filter_ctrl.set_palette(p)
        self.btn_clear_tags.set_palette(p)
        self.tree.SetBackgroundColour(p["surface"])
        self.tree.SetForegroundColour(p["text"])
        self._setup_tree_icons()
        self._rebuild_tree()
        self.tag_cloud.set_palette(p)
        self._render_tag_cloud()
        self.Refresh()

    def _setup_tree_icons(self) -> None:
        img_list = wx.ImageList(16, 16)
        self._icon_library = img_list.Add(_make_tree_icon("library", self._palette))
        self._icon_folder = img_list.Add(_make_tree_icon("folder", self._palette))
        self._icon_folder_open = img_list.Add(
            _make_tree_icon("folder_open", self._palette)
        )
        self._icon_unfiled = img_list.Add(_make_tree_icon("unfiled", self._palette))
        self._icon_saved_search = img_list.Add(
            _make_tree_icon("saved_search", self._palette)
        )
        self._icon_trash = img_list.Add(_make_tree_icon("trash", self._palette))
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
        if self._show_search_controls:
            self.search_ctrl.SetFocus()
            self.search_ctrl.SelectAll()

    def set_external_search(self, query: str) -> None:
        """Allow MainWindow top toolbar to drive search when show_search_controls=False."""
        self._external_query = query
        if self._show_search_controls:
            self.search_ctrl.ChangeValue(query)
        self.apply_filters()

    def set_external_type(self, item_type: str | None) -> None:
        """Allow MainWindow top toolbar to drive type filter when show_search_controls=False."""
        self._external_type = item_type
        if self._show_search_controls:
            for idx, (_lbl, val) in enumerate(TYPE_CHOICES):
                if val == item_type:
                    self.type_choice.SetSelection(idx)
                    break
        self.apply_filters()

    def show_whole_library(self) -> None:
        """Select My Library and drop the tag filter, without refreshing."""
        self._selected_kind, self._selected_collection_id = "library", None
        self._selected_tags.clear()

    def refresh(self) -> None:
        """Reload collection tree, tag counts, and emit filtered items."""
        self._rebuild_tree()
        self.refresh_tags()
        self.apply_filters()

    def _get_scope_items(self) -> list[Item]:
        """Return items in the currently selected tree node before tag/text filters."""
        return filter_items(self.repo, **self._scope())

    def _scope(self) -> dict[str, Any]:
        """The selected tree node as arguments for filter_items."""
        kind = self._selected_kind
        return {
            "collection_id": self._selected_collection_id if kind == "collection" else None,
            "include_subcollections": True,
            "unfiled_only": kind == "unfiled",
            "in_trash": kind == "trash",
            "saved_search": self._selected_saved_search(),
        }

    def _selected_saved_search(self) -> SavedSearch | None:
        if self._selected_kind != "saved_search":
            return None
        return next(
            (s for s in self.repo.list_saved_searches() if s.id == self._selected_collection_id),
            None,
        )

    def refresh_tags(self) -> None:
        """Reload tag pill counts while keeping active tag selections."""
        scope_items = self._get_scope_items()
        tag_counts = get_tag_counts(scope_items)

        for folded, display in sorted(self._selected_tags.items()):
            if all(fold_for_search(k) != folded for k in tag_counts):
                tag_counts[display] = 0

        self._scope_tag_counts = tag_counts
        self._render_tag_cloud()

    def _render_tag_cloud(self) -> None:
        needle = fold_for_search(self.tag_filter_ctrl.GetValue().strip())
        if needle:
            visible = {
                tag: cnt
                for tag, cnt in self._scope_tag_counts.items()
                if needle in fold_for_search(tag)
            }
            empty_msg = "No matching tags."
        else:
            visible = self._scope_tag_counts
            empty_msg = "No tags in this view."

        sel_count = len(self._selected_tags)
        self.btn_clear_tags.Enable(sel_count > 0)
        self.btn_clear_tags.SetToolTip(
            f"Clear {sel_count} selected tag(s)" if sel_count else "Clear selected tags"
        )
        self.tag_cloud.set_tags(
            visible, set(self._selected_tags.keys()), empty_msg, self.repo.get_tag_colors()
        )

    def _get_checked_tags(self) -> list[str]:
        return list(self._selected_tags.values())

    def apply_filters(self) -> list[Item]:
        """Run filter_items with current UI state and notify on_items_changed."""
        in_trash = self._selected_kind == "trash"
        if self._show_search_controls:
            type_idx = self.type_choice.GetSelection()
            selected_type = (
                TYPE_CHOICES[type_idx][1]
                if 0 <= type_idx < len(TYPE_CHOICES)
                else None
            )
            query = self.search_ctrl.GetValue()
        else:
            selected_type = self._external_type
            query = self._external_query

        selected_tags = self._get_checked_tags()

        items = filter_items(
            self.repo,
            tags=selected_tags,
            item_type=selected_type,
            search=query,
            include_notes=True,
            **self._scope(),
        )
        if self.on_items_changed is not None:
            self.on_items_changed(items, in_trash)
        return items

    def _rebuild_tree(self) -> None:
        self._rebuilding = True
        try:
            self._leave_deleted_node()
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
            self.tree.SetItemBold(library_item, True)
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

            for search in self.repo.list_saved_searches():
                found = len(filter_items(self.repo, saved_search=search))
                search_item = self.tree.AppendItem(
                    hidden_root, f"{search.name} ({found})", image=self._icon_saved_search
                )
                self.tree.SetItemData(search_item, ("saved_search", search.id))
                if prev_kind == "saved_search" and prev_col_id == search.id:
                    item_to_select = search_item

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

    def _leave_deleted_node(self) -> None:
        """Go back to My Library if the selected node no longer exists
        (its collection was deleted, or undo removed it)."""
        existing = {
            "collection": self.repo.list_collections,
            "saved_search": self.repo.list_saved_searches,
        }.get(self._selected_kind)
        if existing and all(x.id != self._selected_collection_id for x in existing()):
            self._selected_kind, self._selected_collection_id = "library", None

    def _update_collection_buttons(self) -> None:
        is_col = self._selected_kind == "collection"
        can_add = self._selected_kind in ("library", "collection")
        self.btn_add_col.Enable(can_add)
        self.btn_manage_col.Enable(is_col)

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

    def _drop_action_for(self, row_data: tuple[str, int | None]) -> str | None:
        """What dropping the listed items on this tree row does (None: nothing)."""
        return drop_action(row_data[0], in_trash=self._selected_kind == "trash")

    # --- Moving collections --------------------------------------------------

    def _on_tree_begin_drag(self, event: wx.TreeEvent) -> None:
        data = self.tree.GetItemData(event.GetItem()) if event.GetItem().IsOk() else None
        if data and data[0] == "collection":
            self._dragged_collection_id = data[1]
            event.Allow()

    def _on_tree_end_drag(self, event: wx.TreeEvent) -> None:
        collection_id, self._dragged_collection_id = self._dragged_collection_id, None
        data = self.tree.GetItemData(event.GetItem()) if event.GetItem().IsOk() else None
        if collection_id is None or not data or data[0] not in ("library", "collection"):
            return
        # Moving rebuilds the tree, so let it finish the drag first.
        wx.CallAfter(self.move_collection, collection_id, data[1])

    def move_collection(self, collection_id: int, parent_id: int | None) -> bool:
        """Move a collection into another one (None: to the top level)."""
        collections = {c.id: c for c in self.repo.list_collections()}
        if collection_id not in collections or parent_id == collections[collection_id].parent_id:
            return False
        if parent_id in get_descendant_collection_ids(list(collections.values()), collection_id):
            return False  # into itself or its own subcollection
        self.repo.move_collection(collection_id, parent_id)
        self.refresh()
        self._notify_collections_changed()
        return True

    def _append_move_menu(self, menu: wx.Menu, collection_id: int) -> None:
        """Add "Move to" with every place this collection can go."""
        collections = self.repo.list_collections()
        own = get_descendant_collection_ids(collections, collection_id)
        parent_id = next((c.parent_id for c in collections if c.id == collection_id), None)
        targets: list[tuple[str, int | None]] = []
        if parent_id is not None:
            targets.append(("My Library (top level)", None))

        def add_targets(branch: list[Any], depth: int) -> None:
            for node in branch:
                if node.collection.id in own:
                    continue
                if node.collection.id != parent_id:
                    targets.append(("    " * depth + node.collection.name, node.collection.id))
                add_targets(node.children, depth + 1)

        add_targets(build_collection_tree(collections), 0)
        submenu = wx.Menu()
        for name, target in targets:
            entry = submenu.Append(wx.ID_ANY, name.replace("&", "&&"))
            self.Bind(
                wx.EVT_MENU, lambda _e, t=target: self.move_collection(collection_id, t), entry
            )
        menu.AppendSubMenu(submenu, "Move to").Enable(bool(targets))

    # --- Saved searches ------------------------------------------------------

    def save_current_search(self, query: str, item_type: str | None) -> None:
        """Ask for a name and keep this search in the sidebar."""
        query = query_with_tags(query, self._get_checked_tags())
        if not query and not item_type:
            wx.MessageBox(
                "Type a search, choose tags or an item type first.",
                "Save Search", wx.OK | wx.ICON_INFORMATION, self)
            return
        name = self._ask_name("Save Search", "Name of the search:", query)
        if name:
            self.repo.add_saved_search(SavedSearch(name, query, item_type or ""))
            self.refresh()

    def _on_edit_saved_search(self, _event: wx.Event) -> None:
        search = self._selected_saved_search()
        if search is None:
            return
        query = self._ask_name("Edit Saved Search", "Search for:", search.query, allow_empty=True)
        if query is not None and (query or search.item_type):
            search.query = query
            self.repo.update_saved_search(search)
            self.refresh()

    def _on_rename_saved_search(self, _event: wx.Event) -> None:
        search = self._selected_saved_search()
        name = search and self._ask_name("Rename Saved Search", "New name:", search.name)
        if name:
            search.name = name
            self.repo.update_saved_search(search)
            self.refresh()

    def _on_delete_saved_search(self, _event: wx.Event) -> None:
        # No question: no item is touched, and Undo brings the search back.
        if self._selected_kind == "saved_search" and self._selected_collection_id is not None:
            self.repo.delete_saved_search(self._selected_collection_id)
            self.refresh()

    def _ask_name(
        self, title: str, prompt: str, value: str, allow_empty: bool = False
    ) -> str | None:
        with wx.TextEntryDialog(self, prompt, title, value=value) as dialog:
            if dialog.ShowModal() != wx.ID_OK:
                return None
            text = dialog.GetValue().strip()
        return text if text or allow_empty else None

    # --- Tag colours ---------------------------------------------------------

    def _on_choose_tag_colour(self, tag: str) -> None:
        current = self.repo.get_tag_colors().get(fold_for_search(tag.strip()))
        popup_color_menu(self, tag, current, lambda value: self.set_tag_colour(tag, value))

    def set_tag_colour(self, tag: str, value: str | None) -> None:
        """Give a tag a colour (None: none) and repaint everything that shows it."""
        self.repo.set_tag_color(tag, value)
        # The pill that was clicked is replaced, so finish its event first.
        wx.CallAfter(self._render_tag_cloud)
        if self.on_tag_colors_changed is not None:
            wx.CallAfter(self.on_tag_colors_changed)

    def _on_manage_collection_menu(self, _event: wx.Event) -> None:
        if self._selected_kind != "collection" or self._selected_collection_id is None:
            return
        menu = wx.Menu()
        item_sub = menu.Append(wx.ID_ANY, "New Subcollection...")
        item_ren = menu.Append(wx.ID_ANY, "Rename Collection...")
        self._append_move_menu(menu, self._selected_collection_id)
        menu.AppendSeparator()
        item_del = menu.Append(wx.ID_ANY, "Delete Collection")
        self.Bind(wx.EVT_MENU, self._on_add_collection, item_sub)
        self.Bind(wx.EVT_MENU, self._on_rename_collection, item_ren)
        self.Bind(wx.EVT_MENU, self._on_delete_collection, item_del)
        pos = wx.Point(0, self.btn_manage_col.GetSize().height)
        self.btn_manage_col.PopupMenu(menu, pos)
        menu.Destroy()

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
            self._append_move_menu(menu, data[1])
            menu.AppendSeparator()
            item_del = menu.Append(wx.ID_ANY, "Delete Collection")
            self.Bind(wx.EVT_MENU, self._on_add_collection, item_sub)
            self.Bind(wx.EVT_MENU, self._on_rename_collection, item_ren)
            self.Bind(wx.EVT_MENU, self._on_delete_collection, item_del)
        elif kind == "saved_search":
            item_edit = menu.Append(wx.ID_ANY, "Edit Search...")
            item_name = menu.Append(wx.ID_ANY, "Rename...")
            menu.AppendSeparator()
            item_del = menu.Append(wx.ID_ANY, "Delete Saved Search")
            self.Bind(wx.EVT_MENU, self._on_edit_saved_search, item_edit)
            self.Bind(wx.EVT_MENU, self._on_rename_saved_search, item_name)
            self.Bind(wx.EVT_MENU, self._on_delete_saved_search, item_del)
        elif kind == "trash":
            item_empty = menu.Append(wx.ID_ANY, "Empty Trash...")
            item_empty.Enable(len(self.repo.list_trash()) > 0)
            self.Bind(wx.EVT_MENU, self._on_empty_trash, item_empty)
        else:
            menu.Destroy()
            return

        self.PopupMenu(menu)
        menu.Destroy()

    def _on_filter_changed(self, _event: wx.Event) -> None:
        self.apply_filters()

    def _on_tag_filter_changed(self, _value: str) -> None:
        self._render_tag_cloud()

    def _on_tag_toggled(self, tag: str) -> None:
        key = fold_for_search(tag)
        if key in self._selected_tags:
            del self._selected_tags[key]
        else:
            self._selected_tags[key] = tag
        self._render_tag_cloud()
        self.apply_filters()

    def _on_clear_tags(self, _event: wx.Event) -> None:
        self._selected_tags.clear()
        self._render_tag_cloud()
        self.apply_filters()

    def _notify_collections_changed(self) -> None:
        if self.on_collections_changed is not None:
            self.on_collections_changed()

    def _on_add_collection(self, _event: wx.Event) -> None:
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

    def _on_rename_collection(self, _event: wx.Event) -> None:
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

    def _on_delete_collection(self, _event: wx.Event) -> None:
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

    def _on_empty_trash(self, _event: wx.Event) -> None:
        confirm = wx.MessageDialog(
            self,
            "Permanently delete all items in Trash? This cannot be undone.",
            "Empty Trash",
            wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING,
        )
        if confirm.ShowModal() == wx.ID_YES:
            empty_trash_with_files(self.repo)
            self.refresh()
        confirm.Destroy()


if __name__ == "__main__":
    from app.db import fake_repository as demo_repo

    demo_repo.seed_sample_data()
    app = wx.App()
    frame = wx.Frame(None, title="Task 3 Preview - Collection Sidebar", size=(340, 680))
    CollectionSidebarPanel(
        frame,
        demo_repo,
        on_items_changed=lambda items, trash: print(
            f"[Filter] trash={trash}, count={len(items)} -> {[i.title for i in items]}"
        ),
    )
    frame.Show()
    app.MainLoop()