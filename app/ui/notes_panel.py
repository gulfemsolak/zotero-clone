"""Right-pane UI widget for Task 3: item notes, pill tags, and collections.

Contains no SQL or filtering algorithms; delegates tag and collection
synchronization to app.services.search and note CRUD to the repository.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import wx

from app.ui import theme
from app.models import Item, Note
from app.services.note_format import BULLET, NUMBER, plain_text
from app.services.search import (
    add_tag_to_item,
    build_collection_tree,
    get_item_collection_ids,
    remove_tag_from_item,
    set_item_collections,
)
from app.ui.rich_note_editor import RichNoteEditor
from app.ui.tag_colors import color_of


def _default_theme_mode() -> str:
    return theme.current_mode()


def _get_palette(mode: str | None = None) -> dict[str, wx.Colour]:
    resolved = mode or _default_theme_mode()
    if resolved == "dark":
        return {
            "bg": wx.Colour(24, 27, 29),
            "surface": wx.Colour(33, 37, 40),
            "surface_alt": wx.Colour(41, 46, 50),
            "border": wx.Colour(58, 64, 69),
            "divider": wx.Colour(52, 57, 62),
            "text": wx.Colour(238, 240, 239),
            "muted": wx.Colour(156, 163, 160),
            "primary": wx.Colour(56, 184, 142),  # 4.5:1 or more on every dark surface
            "primary_soft": wx.Colour(26, 62, 51),
            "primary_text": wx.Colour(12, 32, 26),  # white is only 3:1 on this green
            "danger": wx.Colour(239, 108, 101),
            "danger_soft": wx.Colour(74, 34, 34),
            "pill_bg": wx.Colour(42, 47, 51),
            "pill_hover": wx.Colour(53, 59, 64),
            "pill_border": wx.Colour(72, 79, 85),
        }
    return {
        "bg": wx.Colour(246, 245, 240),
        "surface": wx.Colour(255, 255, 255),
        "surface_alt": wx.Colour(248, 247, 243),
        "border": wx.Colour(226, 224, 216),
        "divider": wx.Colour(236, 234, 228),
        "text": wx.Colour(31, 36, 33),
        "muted": wx.Colour(104, 111, 107),
        "primary": wx.Colour(23, 97, 74),
        "primary_soft": wx.Colour(226, 240, 234),
        "primary_text": wx.Colour(255, 255, 255),
        "danger": wx.Colour(178, 56, 52),
        "danger_soft": wx.Colour(252, 235, 234),
        "pill_bg": wx.Colour(247, 246, 242),
        "pill_hover": wx.Colour(236, 234, 226),
        "pill_border": wx.Colour(218, 215, 206),
    }


def _flatten_collection_tree(
    nodes: list[Any], depth: int = 0
) -> list[tuple[int, str, int]]:
    """Flatten CollectionNodes into (collection_id, name, depth) tuples."""
    flat: list[tuple[int, str, int]] = []
    for node in nodes:
        col = node.collection
        if col.id is None:
            continue
        flat.append((col.id, col.name, depth))
        flat.extend(_flatten_collection_tree(node.children, depth + 1))
    return flat


def _truncate_text(
    gc: wx.GraphicsContext, text: str, max_width: float
) -> str:
    """Ellipsize text neatly so it never overflows custom-painted rows."""
    if max_width <= 12:
        return ""
    tw, _ = gc.GetTextExtent(text)
    if tw <= max_width:
        return text
    ellipsis = "..."
    ew, _ = gc.GetTextExtent(ellipsis)
    if ew >= max_width:
        return ""
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        w, _ = gc.GetTextExtent(text[:mid])
        if w + ew <= max_width:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + ellipsis


class _ActionChip(wx.Panel):
    """Modern rounded button with neutral, soft, primary, or danger variants."""

    def __init__(
        self,
        parent: wx.Window,
        label: str,
        palette: dict[str, wx.Colour],
        *,
        variant: str = "neutral",
        pad_x: int = 10,
        pad_y: int = 4,
        radius: int = 7,
    ) -> None:
        super().__init__(parent, style=wx.FULL_REPAINT_ON_RESIZE)
        self._label = label
        self._palette = palette
        self._variant = variant
        self._pad_x = pad_x
        self._pad_y = pad_y
        self._radius = radius
        self._hovered = False
        self._pressed = False
        self._enabled = True

        font = self.GetFont()
        font.SetPointSize(max(8, font.GetPointSize() - 1))
        if variant == "primary":
            font = font.Bold()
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
        return wx.Size(
            tw + self.FromDIP(self._pad_x * 2),
            th + self.FromDIP(self._pad_y * 2),
        )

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
            bg, fg, border = p["surface_alt"], p["muted"], p["divider"]
        elif self._variant == "primary":
            bg = p["primary"]
            fg = p["primary_text"]
            border = p["primary"]
        elif self._variant == "soft":
            bg = p["primary_soft"]
            fg = p["primary"]
            border = p["primary"] if self._hovered else p["primary_soft"]
        elif self._variant == "danger":
            bg = p["danger_soft"] if self._hovered else p["pill_bg"]
            fg = p["danger"]
            border = p["danger"] if self._hovered else p["pill_border"]
        else:
            bg = p["pill_hover"] if self._hovered else p["pill_bg"]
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


class _RoundedInputFrame(wx.Panel):
    """Soft rounded border container around a borderless text control.

    make_ctrl(parent) can create another control than the default wx.TextCtrl.
    """

    def __init__(
        self,
        parent: wx.Window,
        palette: dict[str, wx.Colour],
        *,
        make_ctrl: Callable[[wx.Window], wx.Window] | None = None,
        style: int = 0,
        padding: int = 7,
        radius: int = 8,
    ) -> None:
        super().__init__(parent, style=wx.TAB_TRAVERSAL | wx.FULL_REPAINT_ON_RESIZE)
        self._palette = palette
        self._radius = radius
        self._focused = False
        self._active = True

        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        if make_ctrl is not None:
            self.ctrl = make_ctrl(self)
        else:
            self.ctrl = wx.TextCtrl(self, style=wx.BORDER_NONE | style)
        self._apply_ctrl_colors()

        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.ctrl, 1, wx.EXPAND | wx.ALL, padding)
        self.SetSizer(sizer)

        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.ctrl.Bind(wx.EVT_SET_FOCUS, self._on_focus_in)
        self.ctrl.Bind(wx.EVT_KILL_FOCUS, self._on_focus_out)

    def set_palette(self, palette: dict[str, wx.Colour]) -> None:
        self._palette = palette
        self._apply_ctrl_colors()
        self.Refresh()

    def set_active_style(self, active: bool) -> None:
        self._active = active
        self._apply_ctrl_colors()
        self.Refresh()

    def _apply_ctrl_colors(self) -> None:
        p = self._palette
        fill = p["surface"] if self._active else p["surface_alt"]
        fg = p["text"] if self._active else p["muted"]
        self.ctrl.SetBackgroundColour(fill)
        self.ctrl.SetForegroundColour(fg)
        self.ctrl.Refresh()

    def _on_focus_in(self, event: wx.FocusEvent) -> None:
        self._focused = True
        self.Refresh()
        event.Skip()

    def _on_focus_out(self, event: wx.FocusEvent) -> None:
        self._focused = False
        self.Refresh()
        event.Skip()

    def _on_paint(self, _event: wx.PaintEvent) -> None:
        dc = wx.AutoBufferedPaintDC(self)
        p = self._palette
        w, h = self.GetClientSize()

        dc.SetBackground(wx.Brush(p["surface"]))
        dc.Clear()

        fill = p["surface"] if self._active else p["surface_alt"]
        border = p["primary"] if (self._focused and self._active) else p["border"]

        gc = wx.GraphicsContext.Create(dc)
        if gc is not None:
            gc.SetPen(wx.Pen(border, 1))
            gc.SetBrush(wx.Brush(fill))
            gc.DrawRoundedRectangle(
                0.5, 0.5, max(1, w - 1), max(1, h - 1), self._radius
            )
            del gc
        else:
            dc.SetPen(wx.Pen(border, 1))
            dc.SetBrush(wx.Brush(fill))
            dc.DrawRoundedRectangle(0, 0, w, h, self._radius)


class _SegmentedTabBar(wx.Panel):
    """Sleek pill-style tab bar (Notes | Tags | Collections) avoiding double native tabs."""

    def __init__(
        self,
        parent: wx.Window,
        labels: list[str],
        palette: dict[str, wx.Colour],
        on_change: Callable[[int], None],
    ) -> None:
        super().__init__(parent, style=wx.FULL_REPAINT_ON_RESIZE)
        self._labels = list(labels)
        self._palette = palette
        self._on_change = on_change
        self._active = 0
        self._hovered = -1

        self.SetMinSize((-1, self.FromDIP(34)))
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.SetCursor(wx.Cursor(wx.CURSOR_HAND))

        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_MOTION, self._on_motion)
        self.Bind(wx.EVT_LEAVE_WINDOW, self._on_leave)
        self.Bind(wx.EVT_LEFT_UP, self._on_click)

    def set_palette(self, palette: dict[str, wx.Colour]) -> None:
        self._palette = palette
        self.Refresh()

    def set_active(self, index: int) -> None:
        if 0 <= index < len(self._labels):
            self._active = index
            self.Refresh()

    def set_badge(self, index: int, text: str) -> None:
        if 0 <= index < len(self._labels):
            self._labels[index] = text
            self.Refresh()

    def _hit_index(self, x: int) -> int:
        w = max(1, self.GetClientSize().width)
        seg_w = w / max(1, len(self._labels))
        idx = int(x / seg_w)
        return max(0, min(len(self._labels) - 1, idx))

    def _on_motion(self, event: wx.MouseEvent) -> None:
        idx = self._hit_index(event.GetX())
        if idx != self._hovered:
            self._hovered = idx
            self.Refresh()

    def _on_leave(self, _event: wx.MouseEvent) -> None:
        self._hovered = -1
        self.Refresh()

    def _on_click(self, event: wx.MouseEvent) -> None:
        if not self.GetClientRect().Contains(event.GetPosition()):
            return
        idx = self._hit_index(event.GetX())
        if idx != self._active:
            self._active = idx
            self.Refresh()
            self._on_change(idx)

    def _on_paint(self, _event: wx.PaintEvent) -> None:
        dc = wx.AutoBufferedPaintDC(self)
        p = self._palette
        w, h = self.GetClientSize()

        dc.SetBackground(wx.Brush(p["bg"]))
        dc.Clear()

        gc = wx.GraphicsContext.Create(dc)
        if gc is None:
            return

        gc.SetPen(wx.Pen(p["border"], 1))
        gc.SetBrush(wx.Brush(p["surface_alt"]))
        gc.DrawRoundedRectangle(0.5, 0.5, max(1, w - 1), max(1, h - 1), 8)

        n = max(1, len(self._labels))
        pad = 3.0
        seg_w = (w - pad * 2) / n

        base_font = self.GetFont()
        bold_font = base_font.Bold()

        for idx, label in enumerate(self._labels):
            sx = pad + idx * seg_w
            sy = pad
            sh = max(1.0, h - pad * 2)

            if idx == self._active:
                gc.SetPen(wx.Pen(p["border"], 1))
                gc.SetBrush(wx.Brush(p["surface"]))
                gc.DrawRoundedRectangle(sx, sy, seg_w, sh, 6)
                gc.SetFont(bold_font, p["primary"])
            elif idx == self._hovered:
                gc.SetPen(wx.TRANSPARENT_PEN)
                gc.SetBrush(wx.Brush(p["pill_hover"]))
                gc.DrawRoundedRectangle(sx, sy, seg_w, sh, 6)
                gc.SetFont(base_font, p["text"])
            else:
                gc.SetFont(base_font, p["muted"])

            tw, th = gc.GetTextExtent(label)
            gc.DrawText(label, sx + (seg_w - tw) / 2.0, sy + (sh - th) / 2.0)

        del gc


class _NoteRow(wx.Panel):
    """Single rounded note row with emerald selection state."""

    def __init__(
        self,
        parent: wx.Window,
        index: int,
        preview: str,
        selected: bool,
        palette: dict[str, wx.Colour],
        on_select: Callable[[int], None],
    ) -> None:
        super().__init__(parent, style=wx.FULL_REPAINT_ON_RESIZE)
        self.index = index
        self._preview = preview
        self._selected = selected
        self._palette = palette
        self._on_select = on_select
        self._hovered = False

        self.SetMinSize((-1, self.FromDIP(34)))
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.SetCursor(wx.Cursor(wx.CURSOR_HAND))

        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_ENTER_WINDOW, self._on_enter)
        self.Bind(wx.EVT_LEAVE_WINDOW, self._on_leave)
        self.Bind(wx.EVT_LEFT_UP, self._on_click)

    def set_selected(self, selected: bool) -> None:
        if self._selected != selected:
            self._selected = selected
            self.Refresh()

    def set_preview(self, preview: str) -> None:
        self._preview = preview
        self.Refresh()

    def set_palette(self, palette: dict[str, wx.Colour]) -> None:
        self._palette = palette
        self.Refresh()

    def _on_enter(self, _event: wx.MouseEvent) -> None:
        self._hovered = True
        self.Refresh()

    def _on_leave(self, _event: wx.MouseEvent) -> None:
        self._hovered = False
        self.Refresh()

    def _on_click(self, event: wx.MouseEvent) -> None:
        if self.GetClientRect().Contains(event.GetPosition()):
            self._on_select(self.index)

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
            font = self.GetFont().Bold()
        elif self._hovered:
            bg = p["pill_hover"]
            border = p["border"]
            fg = p["text"]
            font = self.GetFont()
        else:
            bg = p["surface_alt"]
            border = p["divider"]
            fg = p["text"]
            font = self.GetFont()

        gc = wx.GraphicsContext.Create(dc)
        if gc is None:
            return

        gc.SetPen(wx.Pen(border, 1))
        gc.SetBrush(wx.Brush(bg))
        gc.DrawRoundedRectangle(0.5, 0.5, max(1, w - 1), max(1, h - 1), 7)

        # Left emerald accent bar for the selected note
        if self._selected:
            gc.SetPen(wx.TRANSPARENT_PEN)
            gc.SetBrush(wx.Brush(p["primary"]))
            gc.DrawRoundedRectangle(4.0, 7.0, 3.0, max(4.0, h - 14.0), 1.5)

        text_x = 14.0 if self._selected else 11.0
        gc.SetFont(font, fg)
        display = _truncate_text(gc, self._preview, max(12.0, w - text_x - 10.0))
        _, th = gc.GetTextExtent(display or "A")
        gc.DrawText(display, text_x, (h - th) / 2.0)
        del gc


class _NoteCardList(wx.ScrolledWindow):
    """Scrollable list of rounded note cards replacing native wx.ListBox."""

    def __init__(
        self,
        parent: wx.Window,
        palette: dict[str, wx.Colour],
        on_select: Callable[[int], None],
    ) -> None:
        super().__init__(parent, style=wx.VSCROLL | wx.BORDER_NONE)
        self._palette = palette
        self._on_select = on_select
        self._rows: list[_NoteRow] = []
        self._selected_index: int = -1

        self.SetBackgroundColour(palette["surface"])
        self.SetScrollRate(0, 12)

        self._sizer = wx.BoxSizer(wx.VERTICAL)
        self.SetSizer(self._sizer)

    def set_palette(self, palette: dict[str, wx.Colour]) -> None:
        self._palette = palette
        self.SetBackgroundColour(palette["surface"])
        for row in self._rows:
            row.set_palette(palette)
        self.Refresh()

    def set_notes(
        self,
        previews: list[str],
        selected_index: int,
        empty_message: str,
    ) -> None:
        self._selected_index = selected_index
        self.Freeze()
        try:
            self._sizer.Clear(delete_windows=True)
            self._rows = []
            if not previews:
                lbl = wx.StaticText(self, label=empty_message)
                lbl.SetForegroundColour(self._palette["muted"])
                font = lbl.GetFont()
                font.SetPointSize(max(8, font.GetPointSize() - 1))
                lbl.SetFont(font)
                self._sizer.Add(lbl, 0, wx.ALL, 6)
            else:
                for idx, preview in enumerate(previews):
                    row = _NoteRow(
                        self,
                        index=idx,
                        preview=preview,
                        selected=(idx == selected_index),
                        palette=self._palette,
                        on_select=self._handle_row_click,
                    )
                    self._rows.append(row)
                    self._sizer.Add(row, 0, wx.EXPAND | wx.BOTTOM, 5)
        finally:
            self.Thaw()
        self.FitInside()
        self.Layout()

    def _handle_row_click(self, index: int) -> None:
        self.set_selection(index)
        self._on_select(index)

    def set_selection(self, index: int) -> None:
        self._selected_index = index
        for idx, row in enumerate(self._rows):
            row.set_selected(idx == index)

    def get_selection(self) -> int:
        return self._selected_index

    def update_preview(self, index: int, preview: str) -> None:
        if 0 <= index < len(self._rows):
            self._rows[index].set_preview(preview)


class _CollectionRow(wx.Panel):
    """Single rounded collection toggle row with custom emerald checkbox."""

    def __init__(
        self,
        parent: wx.Window,
        col_id: int,
        name: str,
        depth: int,
        checked: bool,
        editable: bool,
        palette: dict[str, wx.Colour],
        on_toggle: Callable[[int, bool], None],
    ) -> None:
        super().__init__(parent, style=wx.FULL_REPAINT_ON_RESIZE)
        self.col_id = col_id
        self._name = name
        self._depth = depth
        self._checked = checked
        self._editable = editable
        self._palette = palette
        self._on_toggle = on_toggle
        self._hovered = False

        self.SetMinSize((-1, self.FromDIP(32)))
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.SetCursor(
            wx.Cursor(wx.CURSOR_HAND if editable else wx.CURSOR_ARROW)
        )

        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_ENTER_WINDOW, self._on_enter)
        self.Bind(wx.EVT_LEAVE_WINDOW, self._on_leave)
        self.Bind(wx.EVT_LEFT_UP, self._on_click)

    def is_checked(self) -> bool:
        return self._checked

    def set_palette(self, palette: dict[str, wx.Colour]) -> None:
        self._palette = palette
        self.Refresh()

    def _on_enter(self, _event: wx.MouseEvent) -> None:
        if self._editable:
            self._hovered = True
            self.Refresh()

    def _on_leave(self, _event: wx.MouseEvent) -> None:
        self._hovered = False
        self.Refresh()

    def _on_click(self, event: wx.MouseEvent) -> None:
        if not self._editable:
            return
        if self.GetClientRect().Contains(event.GetPosition()):
            self._checked = not self._checked
            self.Refresh()
            self._on_toggle(self.col_id, self._checked)

    def _on_paint(self, _event: wx.PaintEvent) -> None:
        dc = wx.AutoBufferedPaintDC(self)
        p = self._palette
        w, h = self.GetClientSize()

        dc.SetBackground(wx.Brush(p["surface"]))
        dc.Clear()

        gc = wx.GraphicsContext.Create(dc)
        if gc is None:
            return

        # Soft rounded row backdrop on checked or hover
        if self._checked:
            gc.SetPen(wx.Pen(p["primary_soft"], 1))
            gc.SetBrush(wx.Brush(p["primary_soft"]))
            gc.DrawRoundedRectangle(0.5, 1.0, max(1, w - 1), max(1, h - 2), 7)
        elif self._hovered and self._editable:
            gc.SetPen(wx.TRANSPARENT_PEN)
            gc.SetBrush(wx.Brush(p["surface_alt"]))
            gc.DrawRoundedRectangle(0.5, 1.0, max(1, w - 1), max(1, h - 2), 7)

        indent_x = 10.0 + self._depth * 18.0
        box_size = 15.0
        box_y = (h - box_size) / 2.0

        # Subtle hierarchy branch indicator for nested subcollections
        if self._depth > 0:
            branch_x = indent_x - 10.0
            gc.SetPen(wx.Pen(p["border"], 1))
            gc.StrokeLine(branch_x, 4.0, branch_x, h / 2.0)
            gc.StrokeLine(branch_x, h / 2.0, indent_x - 3.0, h / 2.0)

        # Custom rounded checkbox
        if self._checked:
            cb_fill = p["primary"] if self._editable else p["muted"]
            gc.SetPen(wx.Pen(cb_fill, 1))
            gc.SetBrush(wx.Brush(cb_fill))
            gc.DrawRoundedRectangle(indent_x, box_y, box_size, box_size, 4.0)

            # Crisp white checkmark
            gc.SetPen(wx.Pen(p["primary_text"], 2))
            gc.StrokeLine(
                indent_x + 3.5,
                box_y + 7.8,
                indent_x + 6.4,
                box_y + 10.7,
            )
            gc.StrokeLine(
                indent_x + 6.4,
                box_y + 10.7,
                indent_x + 11.6,
                box_y + 4.8,
            )
        else:
            cb_border = p["primary"] if (self._hovered and self._editable) else p["pill_border"]
            gc.SetPen(wx.Pen(cb_border, 1))
            gc.SetBrush(wx.Brush(p["surface"]))
            gc.DrawRoundedRectangle(indent_x, box_y, box_size, box_size, 4.0)

        # Label text
        text_x = indent_x + box_size + 9.0
        if not self._editable:
            fg = p["muted"]
            font = self.GetFont()
        elif self._checked:
            fg = p["primary"]
            font = self.GetFont().Bold()
        else:
            fg = p["text"]
            font = self.GetFont()

        gc.SetFont(font, fg)
        display = _truncate_text(gc, self._name, max(12.0, w - text_x - 10.0))
        _, th = gc.GetTextExtent(display or "A")
        gc.DrawText(display, text_x, (h - th) / 2.0)
        del gc


class _CollectionChecklist(wx.ScrolledWindow):
    """Scrollable list of modern rounded collection rows."""

    def __init__(
        self,
        parent: wx.Window,
        palette: dict[str, wx.Colour],
        on_changed: Callable[[list[int]], None],
    ) -> None:
        super().__init__(parent, style=wx.VSCROLL | wx.BORDER_NONE)
        self._palette = palette
        self._on_changed = on_changed
        self._rows: list[_CollectionRow] = []

        self.SetBackgroundColour(palette["surface"])
        self.SetScrollRate(0, 12)

        self._sizer = wx.BoxSizer(wx.VERTICAL)
        self.SetSizer(self._sizer)

    def set_palette(self, palette: dict[str, wx.Colour]) -> None:
        self._palette = palette
        self.SetBackgroundColour(palette["surface"])
        for row in self._rows:
            row.set_palette(palette)
        self.Refresh()

    def set_collections(
        self,
        entries: list[tuple[int, str, int]],
        member_ids: set[int],
        editable: bool,
        empty_message: str,
    ) -> None:
        self.Freeze()
        try:
            self._sizer.Clear(delete_windows=True)
            self._rows = []
            if not entries:
                lbl = wx.StaticText(self, label=empty_message)
                lbl.SetForegroundColour(self._palette["muted"])
                font = lbl.GetFont()
                font.SetPointSize(max(8, font.GetPointSize() - 1))
                lbl.SetFont(font)
                self._sizer.Add(lbl, 0, wx.ALL, 6)
            else:
                for col_id, name, depth in entries:
                    row = _CollectionRow(
                        self,
                        col_id=col_id,
                        name=name,
                        depth=depth,
                        checked=(col_id in member_ids),
                        editable=editable,
                        palette=self._palette,
                        on_toggle=self._handle_toggle,
                    )
                    self._rows.append(row)
                    self._sizer.Add(row, 0, wx.EXPAND | wx.BOTTOM, 3)
        finally:
            self.Thaw()
        self.FitInside()
        self.Layout()

    def get_checked_ids(self) -> list[int]:
        return [row.col_id for row in self._rows if row.is_checked()]

    def _handle_toggle(self, _col_id: int, _checked: bool) -> None:
        self._on_changed(self.get_checked_ids())


class _RemovableTagPill(wx.Panel):
    """Tag badge showing 'tag ×' that removes the tag when clicked."""

    def __init__(
        self,
        parent: wx.Window,
        tag: str,
        editable: bool,
        palette: dict[str, wx.Colour],
        on_remove: Callable[[str], None],
        colour: wx.Colour | None = None,
    ) -> None:
        super().__init__(parent, style=wx.FULL_REPAINT_ON_RESIZE)
        self.tag = tag
        self._colour = colour
        self._editable = editable
        self._palette = palette
        self._on_remove = on_remove
        self._hovered = False
        self._display = f"{tag}  ×" if editable else tag

        font = self.GetFont()
        font.SetPointSize(max(8, font.GetPointSize() - 1))
        self.SetFont(font)
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        if editable:
            self.SetCursor(wx.Cursor(wx.CURSOR_HAND))
            self.SetToolTip(f"Remove tag '{tag}'")

        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_ENTER_WINDOW, self._on_enter)
        self.Bind(wx.EVT_LEAVE_WINDOW, self._on_leave)
        self.Bind(wx.EVT_LEFT_UP, self._on_click)

    def DoGetBestSize(self) -> wx.Size:  # noqa: N802
        tw, th = self.GetTextExtent(self._display)
        return wx.Size(tw + self.FromDIP(18), th + self.FromDIP(10))

    def _on_enter(self, _event: wx.MouseEvent) -> None:
        if self._editable:
            self._hovered = True
            self.Refresh()

    def _on_leave(self, _event: wx.MouseEvent) -> None:
        self._hovered = False
        self.Refresh()

    def _on_click(self, event: wx.MouseEvent) -> None:
        if self._editable and self.GetClientRect().Contains(event.GetPosition()):
            self._on_remove(self.tag)

    def _on_paint(self, _event: wx.PaintEvent) -> None:
        dc = wx.AutoBufferedPaintDC(self)
        p = self._palette
        w, h = self.GetClientSize()

        dc.SetBackground(wx.Brush(p["surface"]))
        dc.Clear()

        if self._hovered and self._editable:
            bg = p["danger_soft"]
            border = p["danger"]
            fg = p["danger"]
        else:
            bg = p["pill_bg"]
            border = self._colour or p["pill_border"]
            fg = self._colour or p["text"]

        gc = wx.GraphicsContext.Create(dc)
        if gc is not None:
            gc.SetPen(wx.Pen(border, 1))
            gc.SetBrush(wx.Brush(bg))
            gc.DrawRoundedRectangle(0.5, 0.5, max(1, w - 1), max(1, h - 1), 7)
            gc.SetFont(self.GetFont(), fg)
            tw, th = gc.GetTextExtent(self._display)
            gc.DrawText(self._display, (w - tw) / 2.0, (h - th) / 2.0)
            del gc
        else:
            dc.SetPen(wx.Pen(border, 1))
            dc.SetBrush(wx.Brush(bg))
            dc.DrawRoundedRectangle(0, 0, w, h, 7)
            dc.SetFont(self.GetFont())
            dc.SetTextForeground(fg)
            tw, th = dc.GetTextExtent(self._display)
            dc.DrawText(self._display, int((w - tw) / 2), int((h - th) / 2))


class _ItemTagCloud(wx.ScrolledWindow):
    """Scrollable wrapping pill area for an item's tags."""

    def __init__(
        self,
        parent: wx.Window,
        palette: dict[str, wx.Colour],
        on_remove: Callable[[str], None],
    ) -> None:
        super().__init__(parent, style=wx.VSCROLL | wx.BORDER_NONE)
        self._palette = palette
        self._on_remove = on_remove
        self._last_width = -1

        self.SetBackgroundColour(palette["surface"])
        self.SetScrollRate(0, 12)

        self._outer = wx.BoxSizer(wx.VERTICAL)
        self._wrap = wx.WrapSizer(wx.HORIZONTAL, flags=wx.REMOVE_LEADING_SPACES)
        self._outer.Add(self._wrap, 0, wx.EXPAND | wx.ALL, 4)
        self.SetSizer(self._outer)

        self.Bind(wx.EVT_SIZE, self._on_size)

    def set_palette(self, palette: dict[str, wx.Colour]) -> None:
        self._palette = palette
        self.SetBackgroundColour(palette["surface"])
        self.Refresh()

    def set_tags(
        self,
        tags: list[str],
        editable: bool,
        empty_message: str,
        colors: dict[str, str] | None = None,
    ) -> None:
        self.Freeze()
        try:
            self._wrap.Clear(delete_windows=True)
            if not tags:
                lbl = wx.StaticText(self, label=empty_message)
                lbl.SetForegroundColour(self._palette["muted"])
                font = lbl.GetFont()
                font.SetPointSize(max(8, font.GetPointSize() - 1))
                lbl.SetFont(font)
                self._wrap.Add(lbl, 0, wx.ALL, 6)
            else:
                for tag in tags:
                    pill = _RemovableTagPill(
                        self,
                        tag=tag,
                        editable=editable,
                        palette=self._palette,
                        on_remove=self._on_remove,
                        colour=color_of(tag, colors or {}),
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
        self._wrap.InformFirstDirection(wx.HORIZONTAL, max(40, w - 18), -1)
        self.FitInside()
        self.Layout()


class _SurfaceCard(wx.Panel):
    """Clean white rounded card holding each tab's content."""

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


class NotesPanel(wx.Panel):
    """Modern right pane managing notes, pill tags, and collection memberships."""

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
        self._theme_mode: str = _default_theme_mode()
        self._palette = _get_palette(self._theme_mode)

        self._current_item: Item | None = None
        self._read_only: bool = False
        self._no_item_hint: str = ""
        self._notes: list[Note] = []
        self._active_note_index: int = -1
        self._note_dirty: bool = False
        self._collection_entries: list[tuple[int, str, int]] = []
        self._member_collection_ids: set[int] = set()
        self._loading_collections: bool = False

        self.SetBackgroundColour(self._palette["bg"])
        self._build_ui()
        self.set_item(None)

    def _build_ui(self) -> None:
        p = self._palette
        root_sizer = wx.BoxSizer(wx.VERTICAL)

        self._tab_bar = _SegmentedTabBar(
            self,
            ["Notes", "Tags", "Collections"],
            p,
            on_change=self._on_tab_changed,
        )
        root_sizer.Add(self._tab_bar, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 10)

        self.book = wx.Simplebook(self)
        self.book.SetBackgroundColour(p["bg"])

        self._notes_card = self._build_notes_tab()
        self._tags_card = self._build_tags_tab()
        self._collections_card = self._build_collections_tab()

        root_sizer.Add(self.book, 1, wx.EXPAND | wx.ALL, 10)
        self.SetSizer(root_sizer)

    def _build_notes_tab(self) -> _SurfaceCard:
        p = self._palette
        card = _SurfaceCard(self.book, p)
        sizer = wx.BoxSizer(wx.VERTICAL)

        header = wx.BoxSizer(wx.HORIZONTAL)
        self._notes_title = wx.StaticText(card, label="Notes")
        title_font = self._notes_title.GetFont().Bold()
        title_font.SetPointSize(title_font.GetPointSize() + 1)
        self._notes_title.SetFont(title_font)
        self._notes_title.SetForegroundColour(p["text"])

        self.btn_add_note = _ActionChip(card, "+ Note", p, variant="soft")
        self.btn_del_note = _ActionChip(card, "Delete", p, variant="danger")

        header.Add(self._notes_title, 1, wx.ALIGN_CENTER_VERTICAL)
        header.Add(self.btn_add_note, 0, wx.LEFT | wx.ALIGN_CENTER_VERTICAL, 6)
        header.Add(self.btn_del_note, 0, wx.LEFT | wx.ALIGN_CENTER_VERTICAL, 6)
        sizer.Add(header, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 12)

        self.note_list = _NoteCardList(card, p, on_select=self._on_note_selected)
        sizer.Add(self.note_list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 10)

        self._notes_divider = wx.Panel(card, size=(-1, 1))
        self._notes_divider.SetBackgroundColour(p["divider"])
        sizer.Add(
            self._notes_divider, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 8
        )

        self._note_editor_frame = _RoundedInputFrame(
            card, p, make_ctrl=RichNoteEditor, padding=8, radius=8
        )
        self.note_editor: RichNoteEditor = self._note_editor_frame.ctrl

        self._format_buttons: list[_ActionChip] = []
        format_row = wx.BoxSizer(wx.HORIZONTAL)
        for label, command, tip in (
            ("B", "bold", "Bold (Ctrl+B)"),
            ("I", "italic", "Italic (Ctrl+I)"),
            ("U", "underline", "Underline (Ctrl+U)"),
            ("• List", BULLET, "Bulleted list"),
            ("1. List", NUMBER, "Numbered list"),
            ("Link", "link", "Link (Ctrl+K)"),
        ):
            button = _ActionChip(card, label, p, variant="neutral", pad_x=9, pad_y=4)
            button.SetToolTip(tip)
            button.Bind(wx.EVT_BUTTON, lambda _e, c=command: self.note_editor.apply(c))
            self._format_buttons.append(button)
            format_row.Add(button, 0, wx.RIGHT, 4)
        sizer.Add(format_row, 0, wx.LEFT | wx.RIGHT | wx.TOP, 12)
        sizer.Add(self._note_editor_frame, 2, wx.EXPAND | wx.ALL, 12)

        footer = wx.BoxSizer(wx.HORIZONTAL)
        self.note_status = wx.StaticText(card, label="")
        status_font = self.note_status.GetFont()
        status_font.SetPointSize(max(8, status_font.GetPointSize() - 1))
        self.note_status.SetFont(status_font)
        self.note_status.SetForegroundColour(p["muted"])
        self.btn_save_note = _ActionChip(card, "Save Note", p, variant="primary")

        footer.Add(self.note_status, 1, wx.ALIGN_CENTER_VERTICAL)
        footer.Add(self.btn_save_note, 0, wx.ALIGN_CENTER_VERTICAL)
        sizer.Add(footer, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)

        card.SetSizer(sizer)
        self.book.AddPage(card, "Notes")

        self.note_editor.Bind(wx.EVT_TEXT, self._on_note_text_changed)
        self.btn_add_note.Bind(wx.EVT_BUTTON, self._on_add_note)
        self.btn_save_note.Bind(wx.EVT_BUTTON, self._on_save_note)
        self.btn_del_note.Bind(wx.EVT_BUTTON, self._on_delete_note)
        return card

    def _build_tags_tab(self) -> _SurfaceCard:
        p = self._palette
        card = _SurfaceCard(self.book, p)
        sizer = wx.BoxSizer(wx.VERTICAL)

        self._tags_title = wx.StaticText(card, label="Tags")
        title_font = self._tags_title.GetFont().Bold()
        title_font.SetPointSize(title_font.GetPointSize() + 1)
        self._tags_title.SetFont(title_font)
        self._tags_title.SetForegroundColour(p["text"])
        sizer.Add(self._tags_title, 0, wx.LEFT | wx.RIGHT | wx.TOP, 12)

        self._tags_hint = wx.StaticText(
            card, label="Click a tag pill to remove it, or add a new tag below."
        )
        hint_font = self._tags_hint.GetFont()
        hint_font.SetPointSize(max(8, hint_font.GetPointSize() - 1))
        self._tags_hint.SetFont(hint_font)
        self._tags_hint.SetForegroundColour(p["muted"])
        sizer.Add(self._tags_hint, 0, wx.LEFT | wx.RIGHT | wx.TOP, 4)

        self.item_tag_cloud = _ItemTagCloud(
            card, p, on_remove=self._on_remove_tag_by_name
        )
        sizer.Add(self.item_tag_cloud, 1, wx.EXPAND | wx.ALL, 10)

        self._tags_divider = wx.Panel(card, size=(-1, 1))
        self._tags_divider.SetBackgroundColour(p["divider"])
        sizer.Add(self._tags_divider, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 12)

        controls = wx.BoxSizer(wx.HORIZONTAL)
        self._tag_input_frame = _RoundedInputFrame(
            card, p, style=wx.TE_PROCESS_ENTER, padding=5, radius=7
        )
        self.tag_input = self._tag_input_frame.ctrl
        self.tag_input.SetHint("+ Add tag...")
        self.btn_add_tag = _ActionChip(card, "+ Add", p, variant="primary", pad_y=5)

        controls.Add(self._tag_input_frame, 1, wx.EXPAND)
        controls.Add(self.btn_add_tag, 0, wx.LEFT | wx.ALIGN_CENTER_VERTICAL, 6)
        sizer.Add(controls, 0, wx.EXPAND | wx.ALL, 12)

        card.SetSizer(sizer)
        self.book.AddPage(card, "Tags")

        self.tag_input.Bind(wx.EVT_TEXT_ENTER, self._on_add_tag)
        self.btn_add_tag.Bind(wx.EVT_BUTTON, self._on_add_tag)
        return card

    def _build_collections_tab(self) -> _SurfaceCard:
        p = self._palette
        card = _SurfaceCard(self.book, p)
        sizer = wx.BoxSizer(wx.VERTICAL)

        self._cols_title = wx.StaticText(card, label="Collections")
        title_font = self._cols_title.GetFont().Bold()
        title_font.SetPointSize(title_font.GetPointSize() + 1)
        self._cols_title.SetFont(title_font)
        self._cols_title.SetForegroundColour(p["text"])
        sizer.Add(self._cols_title, 0, wx.LEFT | wx.RIGHT | wx.TOP, 12)

        self._cols_hint = wx.StaticText(
            card, label="Select collections containing this item:"
        )
        hint_font = self._cols_hint.GetFont()
        hint_font.SetPointSize(max(8, hint_font.GetPointSize() - 1))
        self._cols_hint.SetFont(hint_font)
        self._cols_hint.SetForegroundColour(p["muted"])
        sizer.Add(self._cols_hint, 0, wx.LEFT | wx.RIGHT | wx.TOP, 4)

        self._cols_divider = wx.Panel(card, size=(-1, 1))
        self._cols_divider.SetBackgroundColour(p["divider"])
        sizer.Add(
            self._cols_divider, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 10
        )

        self.collections_list = _CollectionChecklist(
            card, p, on_changed=self._on_collections_changed
        )
        sizer.Add(self.collections_list, 1, wx.EXPAND | wx.ALL, 10)

        card.SetSizer(sizer)
        self.book.AddPage(card, "Collections")
        return card

    def select_tab(self, index: int) -> None:
        """Programmatically select tab: 0=Notes, 1=Tags, 2=Collections."""
        if 0 <= index < self.book.GetPageCount():
            self._tab_bar.set_active(index)
            self.book.SetSelection(index)

    def _on_tab_changed(self, index: int) -> None:
        self.book.SetSelection(index)

    def apply_theme(self, mode: str = "light") -> None:
        """Switch between 'light' and 'dark' palettes cleanly."""
        self._theme_mode = mode
        p = _get_palette(mode)
        self._palette = p

        self.SetBackgroundColour(p["bg"])
        self.book.SetBackgroundColour(p["bg"])
        self._tab_bar.set_palette(p)

        for card in (self._notes_card, self._tags_card, self._collections_card):
            card.set_palette(p)
        for lbl in (self._notes_title, self._tags_title, self._cols_title):
            lbl.SetForegroundColour(p["text"])
        for muted in (self.note_status, self._tags_hint, self._cols_hint):
            muted.SetForegroundColour(p["muted"])
        for div in (self._notes_divider, self._tags_divider, self._cols_divider):
            div.SetBackgroundColour(p["divider"])
        for btn in (
            self.btn_add_note,
            self.btn_del_note,
            self.btn_save_note,
            self.btn_add_tag,
            *self._format_buttons,
        ):
            btn.set_palette(p)

        self._note_editor_frame.set_palette(p)
        self._tag_input_frame.set_palette(p)
        self.note_list.set_palette(p)
        self.item_tag_cloud.set_palette(p)
        self.collections_list.set_palette(p)
        self._render_item_tags()
        self.Refresh()

    def is_editing_note(self) -> bool:
        """True if the open note has unsaved text or is being typed in."""
        return self._note_dirty or self.note_editor.HasFocus()

    def save_pending_note(self) -> None:
        """Persist any unsaved edits in the currently open note."""
        self._save_active_note(reload_list=True)

    def set_item(
        self, item: Item | None, read_only: bool = False, no_item_hint: str = ""
    ) -> None:
        """Load notes, tags, and collections for item (auto-saving pending note).

        Without an item the Notes tab holds the standalone notes, unless
        no_item_hint says what to do instead (e.g. several items are selected).
        """
        self._save_active_note(reload_list=False)
        self._no_item_hint = no_item_hint

        in_trash = False
        if item is not None and item.id is not None and hasattr(self.repo, "list_trash"):
            in_trash = any(t.id == item.id for t in self.repo.list_trash())

        fetched = (
            self.repo.get_item(item.id)
            if item is not None and item.id is not None
            else None
        )
        self._current_item = (
            fetched if fetched is not None else (item if in_trash else None)
        )
        has_item = self._current_item is not None
        self._read_only = has_item and (read_only or in_trash)
        editable = has_item and not self._read_only

        self.btn_add_note.Enable(editable or self._shows_standalone_notes())
        self._notes_title.SetLabel(
            "Standalone Notes" if self._shows_standalone_notes() else "Notes"
        )
        self.btn_add_tag.Enable(editable)
        self.tag_input.SetEditable(editable)
        self._tag_input_frame.set_active_style(editable)
        if not editable:
            self.tag_input.ChangeValue("")

        if not has_item or self._current_item is None or self._current_item.id is None:
            self._member_collection_ids = set()
            self._reload_notes(select_index=0)
            self._render_item_tags()
            self.refresh_collections()
            self._update_tab_badges()
            return

        self._reload_notes(select_index=0)
        self._render_item_tags()
        self.refresh_collections()
        self._update_tab_badges()

    def _shows_standalone_notes(self) -> bool:
        return self._current_item is None and not self._no_item_hint

    def _update_tab_badges(self) -> None:
        if self._current_item is None:
            self._tab_bar.set_badge(0, "Notes")
            self._tab_bar.set_badge(1, "Tags")
            self._tab_bar.set_badge(2, "Collections")
            return
        n_notes = len(self._notes)
        n_tags = len(self._current_item.tags)
        n_cols = len(self._member_collection_ids)
        self._tab_bar.set_badge(0, f"Notes ({n_notes})" if n_notes else "Notes")
        self._tab_bar.set_badge(1, f"Tags ({n_tags})" if n_tags else "Tags")
        self._tab_bar.set_badge(
            2, f"Collections ({n_cols})" if n_cols else "Collections"
        )

    def _render_item_tags(self) -> None:
        if self._current_item is None:
            self.item_tag_cloud.set_tags([], False, "Select an item to view tags.")
            return
        editable = not self._read_only
        empty_msg = (
            "No tags on this item."
            if self._read_only
            else "No tags yet. Type below and press Enter."
        )
        self.item_tag_cloud.set_tags(
            list(self._current_item.tags), editable, empty_msg, self.repo.get_tag_colors()
        )

    def refresh_tag_colors(self) -> None:
        """Repaint the tags after a tag got another colour."""
        self._render_item_tags()

    def refresh_collections(self) -> None:
        """Reload collection checklist to reflect newly added/renamed collections."""
        self._loading_collections = True
        try:
            tree = build_collection_tree(self.repo.list_collections())
            self._collection_entries = _flatten_collection_tree(tree)

            if self._current_item is None or self._current_item.id is None:
                self._member_collection_ids = set()
                self.collections_list.set_collections(
                    [], set(), False, "Select an item to assign collections."
                )
                return

            self._member_collection_ids = set(
                get_item_collection_ids(self.repo, self._current_item.id)
            )
            self.collections_list.set_collections(
                self._collection_entries,
                self._member_collection_ids,
                editable=not self._read_only,
                empty_message="No collections created yet.",
            )
        finally:
            self._loading_collections = False
        self._update_tab_badges()

    def _note_preview(self, content: str) -> str:
        text = plain_text(content).strip()
        first_line = text.splitlines()[0].strip() if text else ""
        if not first_line:
            return "(Empty note)"
        return first_line[:60] + ("..." if len(first_line) > 60 else "")

    def _reload_notes(self, select_index: int = 0) -> None:
        if self._current_item is not None and self._current_item.id is not None:
            self._notes = self.repo.list_notes(self._current_item.id)
        elif self._shows_standalone_notes():
            self._notes = self.repo.list_standalone_notes()
        else:
            self._notes = []
        previews = [self._note_preview(n.content) for n in self._notes]

        if self._notes:
            idx = max(0, min(select_index, len(self._notes) - 1))
            self._active_note_index = idx
            self.note_list.set_notes(previews, idx, "")
            self.note_editor.ChangeValue(self._notes[idx].content)
            self.note_editor.SetEditable(not self._read_only)
            self._note_editor_frame.set_active_style(not self._read_only)
            self._enable_note_buttons(not self._read_only)
        else:
            self._active_note_index = -1
            if self._current_item is None:
                empty_msg = self._no_item_hint or (
                    "Select an item to see its notes, or click '+ Note' "
                    "to write one that belongs to no item."
                )
            elif self._read_only:
                empty_msg = "No notes on this item."
            else:
                empty_msg = "No notes yet. Click '+ Note' to add one."
            self.note_list.set_notes([], -1, empty_msg)
            self.note_editor.ChangeValue("")
            self.note_editor.SetEditable(False)
            self._note_editor_frame.set_active_style(False)
            self._enable_note_buttons(False)

        self._note_dirty = False
        self.note_status.SetLabel("Read-only (Trash)" if self._read_only else "")
        self._update_tab_badges()

    def _enable_note_buttons(self, enable: bool) -> None:
        for button in (self.btn_save_note, self.btn_del_note, *self._format_buttons):
            button.Enable(enable)

    def _save_active_note(self, reload_list: bool = True) -> None:
        if self._read_only or not self._note_dirty:
            return
        idx = self._active_note_index
        if not (0 <= idx < len(self._notes)):
            return
        note = self._notes[idx]
        content = self.note_editor.GetValue()
        self._note_dirty = False
        if content != note.content:  # else typing was undone again
            note.content = content
            self.repo.update_note(note)
        self.note_status.SetLabel("Saved")
        if reload_list:
            self.note_list.update_preview(idx, self._note_preview(note.content))

    def _on_note_selected(self, new_idx: int) -> None:
        if new_idx == self._active_note_index:
            return
        self._save_active_note(reload_list=True)
        if 0 <= new_idx < len(self._notes):
            self._active_note_index = new_idx
            self.note_editor.ChangeValue(self._notes[new_idx].content)
            self.note_editor.SetEditable(not self._read_only)
            self._note_editor_frame.set_active_style(not self._read_only)
            self._enable_note_buttons(not self._read_only)
            self._note_dirty = False
            self.note_status.SetLabel("Read-only (Trash)" if self._read_only else "")

    def _on_note_text_changed(self, _event: wx.Event) -> None:
        if self._read_only or self.note_editor.is_loading():
            return
        if 0 <= self._active_note_index < len(self._notes):
            self._note_dirty = True
            self.note_status.SetLabel("Unsaved changes...")

    def _on_add_note(self, _event: wx.Event) -> None:
        self.add_note()

    def add_note(self) -> None:
        """Start a new note on the item, or a standalone one if none is selected."""
        if self._read_only or (self._current_item is None and self._no_item_hint):
            return
        self._save_active_note(reload_list=True)
        new_index = len(self._notes)
        item_id = self._current_item.id if self._current_item is not None else None
        self.repo.add_note(Note(item_id=item_id, content="New note"))
        self._reload_notes(select_index=new_index)
        self.note_editor.SetFocus()
        self.note_editor.SelectAll()

    def _on_save_note(self, _event: wx.Event) -> None:
        if self._read_only:
            return
        if not self._note_dirty:
            self.note_status.SetLabel("Saved")
            return
        self._save_active_note(reload_list=True)

    def _on_delete_note(self, _event: wx.Event) -> None:
        if self._read_only:
            return
        idx = self.note_list.get_selection()
        if not (0 <= idx < len(self._notes)):
            return
        note = self._notes[idx]
        if note.id is not None:
            self._note_dirty = False
            self._active_note_index = -1
            self.repo.delete_note(note.id)
            self._reload_notes(select_index=max(0, idx - 1))

    def _on_add_tag(self, _event: wx.Event) -> None:
        if self._read_only:
            return
        if self._current_item is None or self._current_item.id is None:
            return
        raw_tag = self.tag_input.GetValue().strip()
        if not raw_tag:
            return
        updated_tags = add_tag_to_item(self.repo, self._current_item.id, raw_tag)
        self._current_item.tags = updated_tags
        self._render_item_tags()
        self._update_tab_badges()
        self.tag_input.SetValue("")
        if self.on_tags_changed is not None:
            self.on_tags_changed()

    def _on_remove_tag_by_name(self, tag: str) -> None:
        if self._read_only:
            return
        if self._current_item is None or self._current_item.id is None:
            return
        updated_tags = remove_tag_from_item(self.repo, self._current_item.id, tag)
        self._current_item.tags = updated_tags
        self._render_item_tags()
        self._update_tab_badges()
        if self.on_tags_changed is not None:
            self.on_tags_changed()

    def _on_collections_changed(self, selected_ids: list[int]) -> None:
        if self._read_only:
            return
        if (
            self._loading_collections
            or self._current_item is None
            or self._current_item.id is None
        ):
            return
        updated = set_item_collections(self.repo, self._current_item.id, selected_ids)
        self._member_collection_ids = set(updated)
        self._update_tab_badges()
        if self.on_collections_changed is not None:
            self.on_collections_changed()


if __name__ == "__main__":
    from app.db import fake_repository as demo_repo

    demo_repo.seed_sample_data()
    demo_items = demo_repo.list_items()

    app = wx.App()
    frame = wx.Frame(
        None, title="Task 3 Preview - Notes, Tags & Collections", size=(400, 620)
    )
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

    def _on_pick(_event: wx.Event) -> None:
        idx = picker.GetSelection()
        if 0 <= idx < len(demo_items) and demo_items[idx].id is not None:
            panel.set_item(demo_repo.get_item(demo_items[idx].id))

    picker.Bind(wx.EVT_CHOICE, _on_pick)
    frame.Show()
    app.MainLoop()