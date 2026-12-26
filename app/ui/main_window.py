"""3-pane main window integrating collections, item list, detail form, and services."""

from __future__ import annotations

import copy
import threading
import webbrowser
from collections.abc import Callable
from typing import Any

import unicodedata
import wx

from app.models import ITEM_TYPES, Item
from app.services import bibtex, fulltext, ris
from app.services.attachments import (
    empty_trash_with_files,
    permanently_delete_item_with_files,
)
from app.services.bibliography import STYLES, format_bibliography
from app.services.duplicates import extract_year
from app.ui import theme
from app.ui.advanced_search import AdvancedSearchDialog
from app.ui.cite_panel import CitePanel
from app.ui.collection_tree import (
    TYPE_CHOICES,
    CollectionSidebarPanel,
    _RoundedSearchBox,
)
from app.ui.item_drag import ACTION_COLLECT, ACTION_RESTORE, ACTION_TRASH, drag_items
from app.ui.item_form import ITEM_TYPE_LABELS, ItemFormPanel
from app.ui.notes_panel import NotesPanel
from app.ui.related_panel import RelatedPanel
from app.ui.tag_colors import color_of_first
from app.ui.task5 import (
    PdfDropTarget,
    add_item_by_identifier,
    attach_pdf_with_dialog,
    attach_pdfs,
    import_pdfs_with_progress,
    open_item_pdf,
    open_phone_scanner,
    remove_pdf_with_dialog,
    replace_pdf_with_dialog,
    show_duplicates,
)
from app.ui.undo import UndoableRepository

DELETE_LABEL = "Move to &Trash"
DELETE_FOREVER_LABEL = "Delete &Permanently..."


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
    ("No PDF First", "PDF First"),        # File
    ("ASC (Old–New)", "DESC (New–Old)"),  # Date Added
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


def _get_ui_palette(mode: str = "light") -> dict[str, wx.Colour]:
    """Shared warm-academic light and dark palettes matching Task 3 & ItemForm."""
    if mode == "dark":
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
        "danger": wx.Colour(188, 52, 48),
        "danger_soft": wx.Colour(253, 236, 235),
        "pill_bg": wx.Colour(247, 246, 242),
        "pill_hover": wx.Colour(236, 234, 226),
        "pill_border": wx.Colour(218, 215, 206),
    }


def _get_type_colors(item_type: str, mode: str) -> tuple[wx.Colour, wx.Colour]:
    """Return (fill_soft, stroke_fg) colors for each bibliographic item type."""
    if mode == "dark":
        mapping = {
            "journalArticle": (wx.Colour(26, 62, 51), wx.Colour(92, 212, 172)),
            "book": (wx.Colour(29, 49, 74), wx.Colour(124, 178, 245)),
            "webpage": (wx.Colour(70, 52, 23), wx.Colour(240, 185, 91)),
            "thesis": (wx.Colour(54, 35, 71), wx.Colour(198, 155, 240)),
            "conferencePaper": (wx.Colour(74, 36, 48), wx.Colour(245, 150, 172)),
            "bookSection": (wx.Colour(20, 58, 66), wx.Colour(110, 205, 220)),
        }
    else:
        mapping = {
            "journalArticle": (wx.Colour(226, 240, 234), wx.Colour(23, 97, 74)),
            "book": (wx.Colour(229, 238, 249), wx.Colour(37, 83, 138)),
            "webpage": (wx.Colour(250, 240, 218), wx.Colour(150, 90, 16)),
            "thesis": (wx.Colour(241, 232, 248), wx.Colour(107, 58, 145)),
            "conferencePaper": (wx.Colour(252, 232, 238), wx.Colour(160, 40, 78)),
            "bookSection": (wx.Colour(224, 243, 246), wx.Colour(14, 100, 112)),
        }
    return mapping.get(item_type, mapping["journalArticle"])


def _draw_toolbar_icon(
    gc: wx.GraphicsContext,
    kind: str,
    x: float,
    y: float,
    size: float,
    color: wx.Colour,
) -> None:
    """Draw crisp mini vector icons for top-bar and sort buttons."""
    gc.SetPen(wx.Pen(color, 1))
    gc.SetBrush(wx.TRANSPARENT_BRUSH)
    s = size

    if kind == "plus":
        gc.StrokeLine(x + s * 0.50, y + s * 0.16, x + s * 0.50, y + s * 0.84)
        gc.StrokeLine(x + s * 0.16, y + s * 0.50, x + s * 0.84, y + s * 0.50)

    elif kind == "identifier":
        gc.StrokeLine(x + s * 0.18, y + s * 0.82, x + s * 0.62, y + s * 0.38)
        gc.StrokeLine(x + s * 0.72, y + s * 0.14, x + s * 0.72, y + s * 0.34)
        gc.StrokeLine(x + s * 0.62, y + s * 0.24, x + s * 0.82, y + s * 0.24)
        gc.StrokeLine(x + s * 0.36, y + s * 0.18, x + s * 0.36, y + s * 0.30)
        gc.StrokeLine(x + s * 0.30, y + s * 0.24, x + s * 0.42, y + s * 0.24)

    elif kind == "pdf":
        gc.DrawRoundedRectangle(x + s * 0.16, y + s * 0.08, s * 0.68, s * 0.84, 1.8)
        gc.StrokeLine(x + s * 0.30, y + s * 0.36, x + s * 0.70, y + s * 0.36)
        gc.StrokeLine(x + s * 0.30, y + s * 0.56, x + s * 0.70, y + s * 0.56)
        gc.StrokeLine(x + s * 0.30, y + s * 0.74, x + s * 0.56, y + s * 0.74)

    elif kind == "duplicates":
        gc.DrawRoundedRectangle(x + s * 0.12, y + s * 0.26, s * 0.56, s * 0.62, 1.6)
        gc.DrawRoundedRectangle(x + s * 0.32, y + s * 0.10, s * 0.56, s * 0.62, 1.6)

    elif kind == "cite":
        gc.DrawRoundedRectangle(x + s * 0.12, y + s * 0.14, s * 0.76, s * 0.72, 1.8)
        gc.StrokeLine(x + s * 0.26, y + s * 0.38, x + s * 0.74, y + s * 0.38)
        gc.StrokeLine(x + s * 0.26, y + s * 0.58, x + s * 0.62, y + s * 0.58)

    elif kind == "sort":
        gc.StrokeLine(x + s * 0.30, y + s * 0.18, x + s * 0.30, y + s * 0.82)
        gc.StrokeLine(x + s * 0.16, y + s * 0.34, x + s * 0.30, y + s * 0.18)
        gc.StrokeLine(x + s * 0.44, y + s * 0.34, x + s * 0.30, y + s * 0.18)
        gc.StrokeLine(x + s * 0.70, y + s * 0.18, x + s * 0.70, y + s * 0.82)
        gc.StrokeLine(x + s * 0.56, y + s * 0.66, x + s * 0.70, y + s * 0.82)
        gc.StrokeLine(x + s * 0.84, y + s * 0.66, x + s * 0.70, y + s * 0.82)

    elif kind == "phone":
        gc.DrawRoundedRectangle(x + s * 0.24, y + s * 0.08, s * 0.52, s * 0.84, 2.0)
        gc.StrokeLine(x + s * 0.42, y + s * 0.76, x + s * 0.58, y + s * 0.76)

    elif kind == "filter":
        gc.StrokeLine(x + s * 0.14, y + s * 0.24, x + s * 0.86, y + s * 0.24)
        gc.StrokeLine(x + s * 0.26, y + s * 0.50, x + s * 0.74, y + s * 0.50)
        gc.StrokeLine(x + s * 0.38, y + s * 0.76, x + s * 0.62, y + s * 0.76)


def _make_list_icon(
    kind: str, mode: str, palette: dict[str, wx.Colour], size: int = 16
) -> wx.Bitmap:
    """Create crisp 16x16 icons for item types, colored type tags, and File column."""
    bmp = wx.Bitmap.FromRGBA(size, size, 0, 0, 0, 0)
    dc = wx.MemoryDC(bmp)
    try:
        gc = wx.GraphicsContext.Create(dc)
        if gc is None:
            return bmp

        if kind == "pdf":
            bg = palette["danger_soft"]
            fg = palette["danger"]
            gc.SetPen(wx.Pen(fg, 1))
            gc.SetBrush(wx.Brush(bg))
            gc.DrawRoundedRectangle(1.5, 1.5, size - 3.0, size - 3.0, 3.0)
            gc.StrokeLine(4.5, 5.5, size - 4.5, 5.5)
            gc.StrokeLine(4.5, 8.2, size - 4.5, 8.2)
            gc.StrokeLine(4.5, 10.9, size - 6.5, 10.9)

        elif kind == "add_pdf":
            gc.SetPen(wx.Pen(palette["pill_border"], 1))
            gc.SetBrush(wx.Brush(palette["surface_alt"]))
            gc.DrawRoundedRectangle(1.5, 1.5, size - 3.0, size - 3.0, 4.0)
            gc.SetPen(wx.Pen(palette["muted"], 1))
            mid = size / 2.0
            gc.StrokeLine(mid, 4.8, mid, size - 4.8)
            gc.StrokeLine(4.8, mid, size - 4.8, mid)

        elif kind.startswith("tag_"):
            item_type = kind[4:]
            fill, fg = _get_type_colors(item_type, mode)
            gc.SetPen(wx.Pen(fg, 1))
            gc.SetBrush(wx.Brush(fill))
            gc.DrawRoundedRectangle(2.0, 3.0, size - 4.0, size - 6.0, 4.0)
            gc.SetPen(wx.TRANSPARENT_PEN)
            gc.SetBrush(wx.Brush(fg))
            gc.DrawEllipse(6.0, 6.0, 4.0, 4.0)

        else:
            fill, fg = _get_type_colors(kind, mode)
            gc.SetPen(wx.Pen(fg, 1))
            gc.SetBrush(wx.Brush(fill))

            if kind == "journalArticle":
                gc.DrawRoundedRectangle(2.5, 1.5, 11.0, 13.0, 2.0)
                gc.StrokeLine(4.8, 5.2, 11.2, 5.2)
                gc.StrokeLine(4.8, 8.0, 11.2, 8.0)
                gc.StrokeLine(4.8, 10.8, 9.0, 10.8)

            elif kind == "book":
                gc.DrawRoundedRectangle(2.2, 2.0, 11.6, 12.0, 2.0)
                gc.StrokeLine(5.2, 2.2, 5.2, 13.8)
                gc.StrokeLine(7.2, 5.6, 11.6, 5.6)

            elif kind == "webpage":
                gc.DrawEllipse(2.0, 2.0, 12.0, 12.0)
                gc.StrokeLine(2.2, 8.0, 13.8, 8.0)
                gc.SetBrush(wx.TRANSPARENT_BRUSH)
                gc.DrawEllipse(5.2, 2.2, 5.6, 11.6)

            elif kind == "thesis":
                path = gc.CreatePath()
                path.MoveToPoint(8.0, 2.4)
                path.AddLineToPoint(14.2, 5.8)
                path.AddLineToPoint(8.0, 9.2)
                path.AddLineToPoint(1.8, 5.8)
                path.CloseSubpath()
                gc.DrawPath(path)
                gc.StrokeLine(4.4, 7.6, 4.4, 12.2)
                gc.StrokeLine(4.4, 12.2, 11.6, 12.2)
                gc.StrokeLine(11.6, 7.6, 11.6, 12.2)

            elif kind == "conferencePaper":  # a projection screen
                gc.DrawRoundedRectangle(1.8, 2.2, 12.4, 7.6, 1.5)
                gc.StrokeLine(8.0, 9.8, 8.0, 11.8)
                gc.StrokeLine(4.6, 13.8, 8.0, 11.8)
                gc.StrokeLine(11.4, 13.8, 8.0, 11.8)

            elif kind == "bookSection":  # a book with one part marked
                gc.DrawRoundedRectangle(2.2, 2.0, 11.6, 12.0, 2.0)
                gc.StrokeLine(5.2, 2.2, 5.2, 13.8)
                gc.SetBrush(wx.Brush(fg))
                gc.DrawRectangle(7.4, 5.6, 4.0, 4.6)

        del gc
    finally:
        dc.SelectObject(wx.NullBitmap)
    return bmp


class _SurfaceCard(wx.Panel):
    """Rounded card container matching sidebar and right-pane cards."""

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


class _ActionChip(wx.Panel):
    """Themed rounded button with optional mini vector icon."""

    def __init__(
        self,
        parent: wx.Window,
        label: str,
        palette: dict[str, wx.Colour],
        *,
        variant: str = "neutral",
        icon: str | None = None,
        pad_x: int = 12,
        pad_y: int = 6,
        radius: int = 8,
        font_delta: int = 0,
        min_height: int = 0,
        bold: bool | None = None,
    ) -> None:
        super().__init__(parent, style=wx.FULL_REPAINT_ON_RESIZE)
        self._label = label
        self._palette = palette
        self._variant = variant
        self._icon = icon
        self._pad_x = pad_x
        self._pad_y = pad_y
        self._radius = radius
        self._min_height = min_height
        self._hovered = False
        self._pressed = False
        self._enabled = True

        font = self.GetFont()
        if font_delta != 0:
            font.SetPointSize(max(8, font.GetPointSize() + font_delta))
        if bold is True or (bold is None and variant == "primary"):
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

    def SetLabel(self, label: str) -> None:  # noqa: N802
        self._label = label
        self.InvalidateBestSize()
        self.SetMinSize(self.DoGetBestSize())
        if self.GetParent():
            self.GetParent().Layout()
        self.Refresh()

    def Enable(self, enable: bool = True) -> bool:  # noqa: N802
        self._enabled = enable
        self.SetCursor(wx.Cursor(wx.CURSOR_HAND if enable else wx.CURSOR_ARROW))
        if not enable:
            self._hovered = False
            self._pressed = False
        self.Refresh()
        return super().Enable(enable)

    def DoGetBestSize(self) -> wx.Size:  # noqa: N802
        tw, th = self.GetTextExtent(self._label)
        icon_extra = self.FromDIP(19) if self._icon else 0
        h = th + self.FromDIP(self._pad_y * 2)
        if self._min_height > 0:
            h = max(h, self.FromDIP(self._min_height))
        return wx.Size(tw + icon_extra + self.FromDIP(self._pad_x * 2), h)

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
            bg, fg, border = p["primary"], p["primary_text"], p["primary"]
        elif self._variant == "soft":
            bg = p["primary_soft"]
            fg = p["primary"]
            border = p["primary"] if self._hovered else p["primary_soft"]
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
            if self._icon:
                icon_sz = float(self.FromDIP(13))
                gap = float(self.FromDIP(6))
                total_w = icon_sz + gap + tw
                start_x = (w - total_w) / 2.0
                _draw_toolbar_icon(
                    gc, self._icon, start_x, (h - icon_sz) / 2.0, icon_sz, fg
                )
                gc.DrawText(self._label, start_x + icon_sz + gap, (h - th) / 2.0)
            else:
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


class _RightTabBar(wx.Panel):
    """Single-row tab pill bar (Info | Notes | Tags | Collections | Related | Cite)."""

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
        self._rects: list[tuple[float, float]] = []

        font = self.GetFont()
        font.SetPointSize(max(8, font.GetPointSize() - 1))
        self.SetFont(font)
        self.SetMinSize((-1, self.FromDIP(34)))
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.SetCursor(wx.Cursor(wx.CURSOR_HAND))

        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_SIZE, self._on_size)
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

    def _on_size(self, event: wx.SizeEvent) -> None:
        self._rects = []
        self.Refresh()
        event.Skip()

    def _compute_segments(self, width: int) -> list[tuple[float, float]]:
        pad = 3.0
        usable = max(1.0, width - pad * 2)
        bold_font = self.GetFont().Bold()
        dc = wx.ClientDC(self)
        dc.SetFont(bold_font)
        weights = [max(24, dc.GetTextExtent(lbl)[0] + 14) for lbl in self._labels]
        total = float(sum(weights)) or 1.0

        rects: list[tuple[float, float]] = []
        cursor = pad
        for w in weights:
            seg_w = usable * (w / total)
            rects.append((cursor, seg_w))
            cursor += seg_w
        self._rects = rects
        return rects

    def _hit_index(self, x: int) -> int:
        rects = self._rects or self._compute_segments(self.GetClientSize().width)
        for idx, (sx, seg_w) in enumerate(rects):
            if sx <= x <= sx + seg_w:
                return idx
        return 0 if x < rects[0][0] else len(self._labels) - 1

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

        pad = 3.0
        sh = max(1.0, h - pad * 2)
        base_font = self.GetFont()
        bold_font = base_font.Bold()

        gc.SetFont(bold_font, p["text"])
        weights = [max(24.0, gc.GetTextExtent(lbl)[0] + 14.0) for lbl in self._labels]
        total = sum(weights) or 1.0
        usable = max(1.0, w - pad * 2)

        rects: list[tuple[float, float]] = []
        cursor = pad
        for idx, (label, weight) in enumerate(zip(self._labels, weights)):
            seg_w = usable * (weight / total)
            rects.append((cursor, seg_w))

            if idx == self._active:
                gc.SetPen(wx.Pen(p["border"], 1))
                gc.SetBrush(wx.Brush(p["surface"]))
                gc.DrawRoundedRectangle(cursor, pad, seg_w, sh, 6)
                gc.SetFont(bold_font, p["primary"])
            elif idx == self._hovered:
                gc.SetPen(wx.TRANSPARENT_PEN)
                gc.SetBrush(wx.Brush(p["pill_hover"]))
                gc.DrawRoundedRectangle(cursor, pad, seg_w, sh, 6)
                gc.SetFont(base_font, p["text"])
            else:
                gc.SetFont(base_font, p["muted"])

            tw, th = gc.GetTextExtent(label)
            gc.DrawText(label, cursor + (seg_w - tw) / 2.0, pad + (sh - th) / 2.0)
            cursor += seg_w

        self._rects = rects
        del gc


class MainWindow(wx.Frame):
    """Main 3-pane Zotero clone window."""

    def __init__(self, repo: Any) -> None:
        super().__init__(None, title="Zotero Clone", size=(1280, 760))
        self.repo = UndoableRepository(repo)
        self._raw_items: list[Item] = []
        self._items: list[Item] = []
        self._pdf_item_ids: set[int] = set()
        self._list_hover_tip: str = ""
        self._keep_form: bool = False
        self._in_trash: bool = False
        self._selected_item_id: int | None = None
        self._sort_col: int | None = None
        self._sort_desc: bool = False
        self._column_titles = ("Title", "Creator", "Year", "Type", "Publication", "File", "Date Added")
        self._default_col_widths: tuple[int, ...] = (200, 115, 68, 120, 105, 64, 100)
        self._saved_col_widths: dict[int, int] = {
            i: w for i, w in enumerate(self._default_col_widths)
        }
        self._hidden_cols: set[int] = set()
        self._suppress_selection_events: bool = False
        self._theme_mode: str = theme.current_mode()
        self._font_scale: int = 0
        self._palette = _get_ui_palette(self._theme_mode)
        self._type_icons: dict[str, int] = {}
        self._type_tag_icons: dict[str, int] = {}
        self._icon_pdf: int = -1
        self._indexing = False  # a thread is reading PDFs for the search
        self._closing = False
        self._skipped_attachment_ids: set[int] = set()  # their file is missing
        self._icon_add_pdf: int = -1

        self.SetBackgroundColour(self._palette["bg"])
        self._build_menu_bar()
        self._build_layout()
        self._update_action_states()
        self.CreateStatusBar()

        self.apply_theme(self._theme_mode)
        self.Bind(wx.EVT_CLOSE, self._on_close)
        # The system switched between light and dark (only matters with "system").
        self.Bind(wx.EVT_SYS_COLOUR_CHANGED, self._on_system_colours_changed)
        self.Bind(wx.EVT_CHAR_HOOK, self._on_char_hook)
        note_editor = self.notes_panel.note_editor
        note_editor.Bind(wx.EVT_SET_FOCUS, self._on_note_editor_focus)
        note_editor.Bind(wx.EVT_KILL_FOCUS, self._on_note_editor_focus)

        # Initial load
        self.sidebar.refresh()
        self.notes_panel.refresh_collections()
        self.Centre()
        wx.CallAfter(self._index_pdfs)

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

        new_note_mi = file_menu.Append(wx.ID_ANY, "New &Standalone Note\tCtrl+Shift+O")
        self.Bind(wx.EVT_MENU, self._on_new_standalone_note, new_note_mi)

        add_id_mi = file_menu.Append(wx.ID_ANY, "Add Item by &Identifier (DOI, ISBN, arXiv, PMID)...\tCtrl+Shift+I")
        self.Bind(wx.EVT_MENU, self._on_add_by_identifier, add_id_mi)

        phone_scan_mi = file_menu.Append(wx.ID_ANY, "Scan Book &Barcode with Phone...")
        self.Bind(wx.EVT_MENU, self._on_phone_scan, phone_scan_mi)

        import_pdf_mi = file_menu.Append(wx.ID_ANY, "Import &PDF...\tCtrl+Shift+P")
        self.Bind(wx.EVT_MENU, self._on_import_pdfs, import_pdf_mi)

        file_menu.AppendSeparator()
        import_bib_mi = file_menu.Append(wx.ID_ANY, "Import &BibTeX...")
        self.Bind(wx.EVT_MENU, self._on_import_bibtex, import_bib_mi)

        export_bib_mi = file_menu.Append(wx.ID_ANY, "&Export BibTeX...")
        self.Bind(wx.EVT_MENU, self._on_export_bibtex, export_bib_mi)

        import_ris_mi = file_menu.Append(wx.ID_ANY, "Import &RIS...")
        self.Bind(wx.EVT_MENU, self._on_import_ris, import_ris_mi)

        export_ris_mi = file_menu.Append(wx.ID_ANY, "Export RI&S...")
        self.Bind(wx.EVT_MENU, self._on_export_ris, export_ris_mi)

        file_menu.AppendSeparator()
        exit_mi = file_menu.Append(wx.ID_EXIT, "E&xit\tCtrl+Q")
        self.Bind(wx.EVT_MENU, lambda _e: self.Close(), exit_mi)
        menubar.Append(file_menu, "&File")

        # Edit menu
        edit_menu = wx.Menu()
        self._undo_mi = edit_menu.Append(wx.ID_ANY, "&Undo\tCtrl+Z")
        self.Bind(wx.EVT_MENU, lambda _e: self._on_undo(), self._undo_mi)
        self._redo_mi = edit_menu.Append(wx.ID_ANY, "&Redo\tCtrl+Y")
        self.Bind(wx.EVT_MENU, lambda _e: self._on_undo(redo=True), self._redo_mi)
        self._edit_menu = edit_menu
        self.Bind(wx.EVT_MENU_OPEN, self._on_edit_menu_open)

        edit_menu.AppendSeparator()
        self._quick_copy_mi = edit_menu.Append(wx.ID_ANY, "&Quick Copy Citation\tCtrl+Shift+C")
        self.Bind(wx.EVT_MENU, self._on_quick_copy, self._quick_copy_mi)

        self._duplicate_mi = edit_menu.Append(wx.ID_ANY, "D&uplicate Item")
        self.Bind(wx.EVT_MENU, self._on_duplicate_selected, self._duplicate_mi)

        edit_menu.AppendSeparator()
        find_mi = edit_menu.Append(wx.ID_FIND, "&Search Library...\tCtrl+F")
        self.Bind(wx.EVT_MENU, lambda _e: self._focus_top_search(), find_mi)

        adv_find_mi = edit_menu.Append(wx.ID_ANY, "&Advanced Search...\tCtrl+Shift+F")
        self.Bind(wx.EVT_MENU, self._on_advanced_search, adv_find_mi)

        save_search_mi = edit_menu.Append(wx.ID_ANY, "Sa&ve Search...\tCtrl+Shift+S")
        self.Bind(wx.EVT_MENU, lambda _e: self._save_search(), save_search_mi)

        edit_menu.AppendSeparator()
        self._delete_mi = edit_menu.Append(wx.ID_ANY, DELETE_LABEL + "\tDel")
        self.Bind(wx.EVT_MENU, self._on_delete_selected, self._delete_mi)

        self._restore_mi = edit_menu.Append(wx.ID_ANY, "&Restore from Trash")
        self.Bind(wx.EVT_MENU, self._on_restore_selected, self._restore_mi)

        self._perm_delete_mi = edit_menu.Append(wx.ID_ANY, DELETE_FOREVER_LABEL + "\tShift+Del")
        self.Bind(wx.EVT_MENU, self._on_permanent_delete_selected, self._perm_delete_mi)

        empty_trash_mi = edit_menu.Append(wx.ID_ANY, "&Empty Trash...")
        self.Bind(wx.EVT_MENU, self._on_empty_trash, empty_trash_mi)

        edit_menu.AppendSeparator()
        dups_mi = edit_menu.Append(wx.ID_ANY, "Find &Duplicates...")
        self.Bind(wx.EVT_MENU, self._on_show_duplicates, dups_mi)
        menubar.Append(edit_menu, "&Edit")

        # View menu
        view_menu = wx.Menu()
        font_inc_mi = view_menu.Append(wx.ID_ANY, "&Increase Font Size\tCtrl++")
        font_dec_mi = view_menu.Append(wx.ID_ANY, "&Decrease Font Size\tCtrl+-")
        font_reset_mi = view_menu.Append(wx.ID_ANY, "&Reset Font Size\tCtrl+0")
        self.Bind(wx.EVT_MENU, lambda _e: self._adjust_font_scale(1), font_inc_mi)
        self.Bind(wx.EVT_MENU, lambda _e: self._adjust_font_scale(-1), font_dec_mi)
        self.Bind(wx.EVT_MENU, lambda _e: self._set_font_scale(0), font_reset_mi)

        view_menu.AppendSeparator()
        self._cols_menu = wx.Menu()
        self._col_menu_items: dict[int, wx.MenuItem] = {}
        for col_idx, title in enumerate(self._column_titles):
            if col_idx == 0:
                continue
            mi = self._cols_menu.AppendCheckItem(wx.ID_ANY, title)
            self.Bind(
                wx.EVT_MENU,
                lambda _e, c=col_idx: self._toggle_column(c),
                mi,
            )
            self._col_menu_items[col_idx] = mi
        self._cols_menu.AppendSeparator()
        reset_cols_mi = self._cols_menu.Append(wx.ID_ANY, "Reset Columns")
        self.Bind(wx.EVT_MENU, lambda _e: self._reset_columns(), reset_cols_mi)
        view_menu.AppendSubMenu(self._cols_menu, "&Columns")

        view_menu.AppendSeparator()
        appearance_menu = wx.Menu()
        self._appearance_items: dict[str, wx.MenuItem] = {}
        for choice, label in (
            ("system", "Use &System Setting"),
            ("light", "&Light"),
            ("dark", "&Dark"),
        ):
            entry = appearance_menu.AppendRadioItem(wx.ID_ANY, label)
            self._appearance_items[choice] = entry
            self.Bind(wx.EVT_MENU, lambda _e, c=choice: self._on_choose_appearance(c), entry)
        self._appearance_items[theme.current_choice()].Check(True)
        view_menu.AppendSubMenu(appearance_menu, "&Appearance")
        menubar.Append(view_menu, "&View")

        # Tools menu
        tools_menu = wx.Menu()
        self._open_pdf_mi = tools_menu.Append(wx.ID_ANY, "&Open PDF\tCtrl+O")
        self.Bind(wx.EVT_MENU, self._on_open_pdf, self._open_pdf_mi)

        self._add_pdf_mi = tools_menu.Append(wx.ID_ANY, "A&dd PDF...")
        self.Bind(wx.EVT_MENU, self._on_add_pdf, self._add_pdf_mi)

        self._replace_pdf_mi = tools_menu.Append(wx.ID_ANY, "Re&place PDF...")
        self.Bind(wx.EVT_MENU, self._on_replace_pdf, self._replace_pdf_mi)

        self._remove_pdf_mi = tools_menu.Append(wx.ID_ANY, "&Remove PDF...")
        self.Bind(wx.EVT_MENU, self._on_remove_pdf, self._remove_pdf_mi)

        self._view_online_mi = tools_menu.Append(wx.ID_ANY, "&View Online (DOI / URL)")
        self.Bind(wx.EVT_MENU, self._on_view_online, self._view_online_mi)

        tools_menu.AppendSeparator()
        bib_menu = wx.Menu()
        for style, style_name in STYLES.items():
            style_mi = bib_menu.Append(wx.ID_ANY, style_name)
            self.Bind(
                wx.EVT_MENU, lambda _e, s=style: self._on_create_bibliography(s), style_mi
            )
        self._bib_sub_mi = tools_menu.AppendSubMenu(
            bib_menu, "Create &Bibliography from Selection"
        )
        menubar.Append(tools_menu, "&Tools")
        self.SetMenuBar(menubar)
        for mi in self._col_menu_items.values():
            mi.Check(True)

    def _build_layout(self) -> None:
        root_sizer = wx.BoxSizer(wx.VERTICAL)

        self._build_top_bar()
        self._top_divider = wx.Panel(self, size=(-1, 1))
        self._top_divider.SetBackgroundColour(self._palette["border"])

        self._build_panes()

        root_sizer.Add(self._top_bar, 0, wx.EXPAND)
        root_sizer.Add(self._top_divider, 0, wx.EXPAND)
        root_sizer.Add(self._outer_splitter, 1, wx.EXPAND)
        self.SetSizer(root_sizer)

    def _build_top_bar(self) -> None:
        """Modern themed top bar combining icon action buttons, search, and type filter."""
        p = self._palette
        self._top_bar = wx.Panel(self, style=wx.TAB_TRAVERSAL | wx.FULL_REPAINT_ON_RESIZE)
        self._top_bar.SetBackgroundColour(p["surface"])

        bar_sizer = wx.BoxSizer(wx.HORIZONTAL)

        # Left: Primary library actions with mini vector icons
        self._new_item_btn = _ActionChip(
            self._top_bar,
            "New Item ▾",
            p,
            variant="primary",
            icon="plus",
            pad_x=13,
            pad_y=6,
            min_height=32,
        )
        self._new_item_btn.SetToolTip("Create a new item")

        self._doi_btn = _ActionChip(
            self._top_bar,
            "DOI / ISBN",
            p,
            variant="soft",
            icon="identifier",
            pad_x=12,
            pad_y=6,
            min_height=32,
            bold=True,
        )
        self._doi_btn.SetToolTip("Add item automatically by DOI, ISBN, arXiv id or PubMed id")

        self._phone_scan_btn = _ActionChip(
            self._top_bar,
            "Phone Scan",
            p,
            variant="soft",
            icon="phone",
            pad_x=12,
            pad_y=6,
            min_height=32,
            bold=True,
        )
        self._phone_scan_btn.SetToolTip("Scan a book's ISBN barcode with your phone camera")

        self._import_pdf_btn = _ActionChip(
            self._top_bar,
            "Import PDF",
            p,
            variant="neutral",
            icon="pdf",
            pad_x=12,
            pad_y=6,
            min_height=32,
        )
        self._import_pdf_btn.SetToolTip("Import one or more PDF files")

        self._bar_sep = wx.Panel(self._top_bar, size=(1, self.FromDIP(22)))
        self._bar_sep.SetBackgroundColour(p["divider"])

        self._dup_btn = _ActionChip(
            self._top_bar,
            "Duplicates",
            p,
            variant="neutral",
            icon="duplicates",
            pad_x=12,
            pad_y=6,
            min_height=32,
        )
        self._dup_btn.SetToolTip("Find and merge duplicate items")

        self._top_bar_buttons = [
            self._new_item_btn,
            self._doi_btn,
            self._phone_scan_btn,
            self._import_pdf_btn,
            self._dup_btn,
        ]

        bar_sizer.Add(self._new_item_btn, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 7)
        bar_sizer.Add(self._doi_btn, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 7)
        bar_sizer.Add(self._phone_scan_btn, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 7)
        bar_sizer.Add(self._import_pdf_btn, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 10)
        bar_sizer.Add(self._bar_sep, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 10)
        bar_sizer.Add(self._dup_btn, 0, wx.ALIGN_CENTER_VERTICAL)

        bar_sizer.AddStretchSpacer(1)

        # Right: Rounded search box, Advanced Search button & themed Type dropdown button
        self._selected_type: str | None = None
        self._top_search = _RoundedSearchBox(
            self._top_bar,
            p,
            placeholder="Search title, author, year, tag...",
            on_change=self._on_top_search_changed,
            min_height=32,
            radius=8,
        )
        self._top_search.SetMinSize((self.FromDIP(245), self.FromDIP(32)))
        self._top_search.SetToolTip(
            "Smart filters (Ctrl+F): author:shannon  year:>2010  year:1990-2020  "
            "tag:python  has:note  has:pdf  has:doi"
        )

        self._adv_search_btn = _ActionChip(
            self._top_bar,
            "Filter",
            p,
            variant="neutral",
            icon="filter",
            pad_x=10,
            pad_y=6,
            min_height=32,
        )
        self._adv_search_btn.SetToolTip("Advanced Search (Ctrl+Shift+F)")
        self._top_bar_buttons.append(self._adv_search_btn)

        self._top_type_btn = _ActionChip(
            self._top_bar,
            "All Types ▾",
            p,
            variant="neutral",
            pad_x=12,
            pad_y=6,
            min_height=32,
        )
        self._top_type_btn.SetToolTip("Filter library by item type")
        self._top_bar_buttons.append(self._top_type_btn)

        bar_sizer.Add(
            self._top_search, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT | wx.RIGHT, 6
        )
        bar_sizer.Add(
            self._adv_search_btn, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6
        )
        bar_sizer.Add(self._top_type_btn, 0, wx.ALIGN_CENTER_VERTICAL)

        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(bar_sizer, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP | wx.BOTTOM, 10)
        self._top_bar.SetSizer(outer)

        # Bindings
        self._new_item_btn.Bind(wx.EVT_BUTTON, self._on_new_item_menu)
        self._doi_btn.Bind(wx.EVT_BUTTON, self._on_add_by_identifier)
        self._import_pdf_btn.Bind(wx.EVT_BUTTON, self._on_import_pdfs)
        self._dup_btn.Bind(wx.EVT_BUTTON, self._on_show_duplicates)
        self._adv_search_btn.Bind(wx.EVT_BUTTON, self._on_advanced_search)
        self._top_type_btn.Bind(wx.EVT_BUTTON, self._on_top_type_menu)
        self._phone_scan_btn.Bind(wx.EVT_BUTTON, self._on_phone_scan)

    def _focus_top_search(self) -> None:
        self._top_search.SetFocus()
        self._top_search.SelectAll()

    def _on_top_search_changed(self, query: str) -> None:
        self.sidebar.set_external_search(query)

    def _on_top_type_menu(self, _event: wx.CommandEvent) -> None:
        menu = wx.Menu()
        for label, value in TYPE_CHOICES:
            mi = menu.AppendCheckItem(wx.ID_ANY, label)
            mi.Check(self._selected_type == value)
            menu.Bind(
                wx.EVT_MENU,
                lambda _e, lbl=label, val=value: self._set_top_type(lbl, val),
                id=mi.GetId(),
            )
        pos = wx.Point(0, self._top_type_btn.GetSize().height)
        self._top_type_btn.PopupMenu(menu, pos)
        menu.Destroy()

    def _set_top_type(self, label: str, value: str | None) -> None:
        self._selected_type = value
        self._top_type_btn.SetLabel(f"{label} ▾")
        self._top_bar.Layout()
        self.sidebar.set_external_type(value)

    def _setup_list_icons(self) -> None:
        img_list = wx.ImageList(16, 16)
        self._type_icons = {}
        self._type_tag_icons = {}
        for item_type in ITEM_TYPES:
            self._type_icons[item_type] = img_list.Add(
                _make_list_icon(item_type, self._theme_mode, self._palette)
            )
            self._type_tag_icons[item_type] = img_list.Add(
                _make_list_icon(f"tag_{item_type}", self._theme_mode, self._palette)
            )
        self._icon_pdf = img_list.Add(
            _make_list_icon("pdf", self._theme_mode, self._palette)
        )
        self._icon_add_pdf = img_list.Add(
            _make_list_icon("add_pdf", self._theme_mode, self._palette)
        )
        self.item_list.AssignImageList(img_list, wx.IMAGE_LIST_SMALL)

    def _build_panes(self) -> None:
        p = self._palette

        # Outer splitter: [Left Sidebar] | [Center + Right]
        self._outer_splitter = wx.SplitterWindow(self, style=wx.SP_LIVE_UPDATE)
        self._outer_splitter.SetBackgroundColour(p["bg"])
        self._outer_splitter.SetMinimumPaneSize(200)

        # Inner splitter: [Center Item List] | [Right Detail Panel]
        self._inner_splitter = wx.SplitterWindow(
            self._outer_splitter, style=wx.SP_LIVE_UPDATE
        )
        self._inner_splitter.SetBackgroundColour(p["bg"])
        self._inner_splitter.SetMinimumPaneSize(340)

        # Left pane (Task 3 — search & type moved to top bar)
        self.sidebar = CollectionSidebarPanel(
            self._outer_splitter,
            self.repo,
            on_items_changed=self.update_item_list,
            show_search_controls=False,
            on_items_dropped=self._on_items_dropped,
            on_tag_colors_changed=self._on_tag_colors_changed,
        )

        # Center pane (Warm background + Rounded card holding header & item list)
        self._center_panel = wx.Panel(self._inner_splitter)
        self._center_panel.SetBackgroundColour(p["bg"])
        center_outer = wx.BoxSizer(wx.VERTICAL)

        self._center_card = _SurfaceCard(self._center_panel, p)
        center_sizer = wx.BoxSizer(wx.VERTICAL)

        header_sizer = wx.BoxSizer(wx.HORIZONTAL)
        self._count_label = wx.StaticText(self._center_card, label="0 Items")
        count_font = self._count_label.GetFont().Bold()
        count_font.SetPointSize(count_font.GetPointSize() + 1)
        self._count_label.SetFont(count_font)
        self._count_label.SetForegroundColour(p["text"])

        self._empty_trash_btn = _ActionChip(
            self._center_card,
            "Empty Trash",
            p,
            variant="neutral",
            pad_x=11,
            pad_y=5,
            min_height=30,
            font_delta=-1,
        )
        self._empty_trash_btn.SetToolTip("Permanently delete all items in Trash")
        self._empty_trash_btn.Bind(wx.EVT_BUTTON, self._on_empty_trash)
        self._empty_trash_btn.Hide()

        self._sort_btn = _ActionChip(
            self._center_card,
            "Sort ▾",
            p,
            variant="neutral",
            icon="sort",
            pad_x=11,
            pad_y=5,
            min_height=30,
            font_delta=-1,
        )
        self._sort_btn.Bind(wx.EVT_BUTTON, self._on_sort_button)

        header_sizer.Add(self._count_label, 0, wx.ALIGN_CENTER_VERTICAL)
        header_sizer.AddStretchSpacer(1)
        header_sizer.Add(self._empty_trash_btn, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 8)
        header_sizer.Add(self._sort_btn, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 8)

        self._center_divider = wx.Panel(self._center_card, size=(-1, 1))
        self._center_divider.SetBackgroundColour(p["divider"])

        self.item_list = wx.ListCtrl(
            self._center_card,
            style=wx.LC_REPORT | wx.BORDER_NONE,
        )
        self.item_list.SetBackgroundColour(p["surface"])
        self.item_list.SetForegroundColour(p["text"])
        self._setup_list_icons()
        for col_idx, (title, width) in enumerate(
            zip(self._column_titles, self._default_col_widths)
        ):
            self.item_list.InsertColumn(col_idx, title, width=width)

        self.item_list.Bind(wx.EVT_LIST_ITEM_SELECTED, self._on_item_selected)
        self.item_list.Bind(wx.EVT_LIST_ITEM_DESELECTED, self._on_item_deselected)
        self.item_list.Bind(wx.EVT_LIST_ITEM_ACTIVATED, self._on_open_pdf)
        self.item_list.Bind(wx.EVT_CONTEXT_MENU, self._on_list_context_menu)
        self.item_list.Bind(wx.EVT_LIST_COL_CLICK, self._on_column_click)
        self.item_list.Bind(wx.EVT_LIST_COL_RIGHT_CLICK, self._on_column_right_click)
        self.item_list.Bind(wx.EVT_LEFT_DOWN, self._on_list_left_down)
        self.item_list.Bind(wx.EVT_MOTION, self._on_list_motion)
        self.item_list.Bind(wx.EVT_LEAVE_WINDOW, self._on_list_leave)

        self.item_list.Bind(wx.EVT_LIST_BEGIN_DRAG, self._on_list_begin_drag)

        # Task 5: Drag-and-drop PDFs onto item list (on a row: attach to that item)
        self.item_list.SetDropTarget(
            PdfDropTarget(
                self,
                self.repo,
                on_added=self.refresh,
                find_item=self._item_id_at,
                on_attach=self._attach_dropped_pdfs,
                on_hover=self._highlight_drop_item,
            )
        )

        center_sizer.Add(header_sizer, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 12)
        center_sizer.Add(self._center_divider, 0, wx.EXPAND | wx.TOP, 10)
        center_sizer.Add(self.item_list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
        self._center_card.SetSizer(center_sizer)

        center_outer.Add(self._center_card, 1, wx.EXPAND | wx.TOP | wx.BOTTOM, 8)
        self._center_panel.SetSizer(center_outer)

        # Right pane (Single-row tab bar: Info | Notes | Tags | Collections | Related | Cite)
        self._right_panel = wx.Panel(self._inner_splitter)
        self._right_panel.SetBackgroundColour(p["bg"])
        right_sizer = wx.BoxSizer(wx.VERTICAL)

        self._right_tab_bar = _RightTabBar(
            self._right_panel,
            ["Info", "Notes", "Tags", "Collections", "Related", "Cite"],
            p,
            on_change=self._on_right_tab_changed,
        )
        right_sizer.Add(
            self._right_tab_bar, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 10
        )

        self._right_notebook = wx.Simplebook(self._right_panel)
        self._right_notebook.SetBackgroundColour(p["bg"])

        self.item_form = ItemFormPanel(
            self._right_notebook,
            self.repo,
            on_saved=self._on_item_saved,
            on_open_pdf=lambda: self._on_open_pdf(None),
            on_delete=lambda: self._on_delete_selected(None),
            on_restore=lambda: self._on_restore_selected(None),
            on_permanent_delete=lambda: self._on_permanent_delete_selected(None),
            on_add_pdf=lambda: self._on_add_pdf(None),
            on_replace_pdf=lambda: self._on_replace_pdf(None),
            on_remove_pdf=lambda: self._on_remove_pdf(None),
        )
        self.notes_panel = NotesPanel(
            self._right_notebook,
            self.repo,
            on_tags_changed=self.sidebar.refresh_tags,
            on_collections_changed=self.sidebar.refresh,
        )
        if hasattr(self.notes_panel, "_tab_bar"):
            self.notes_panel._tab_bar.Hide()
            self.notes_panel.Layout()

        self.sidebar.on_collections_changed = self.notes_panel.refresh_collections

        self._right_notebook.AddPage(self.item_form, "Info")
        self._right_notebook.AddPage(self.notes_panel, "Notes")
        self.cite_panel = CitePanel(
            self._right_notebook,
            on_copied=self.SetStatusText,
        )
        self._right_notebook.AddPage(self.cite_panel, "Cite")
        self.related_panel = RelatedPanel(
            self._right_notebook, self.repo, on_open_item=self._show_item
        )
        self._right_notebook.AddPage(self.related_panel, "Related")

        right_sizer.Add(self._right_notebook, 1, wx.EXPAND)
        self._right_panel.SetSizer(right_sizer)

        self._inner_splitter.SplitVertically(self._center_panel, self._right_panel, 610)
        self._inner_splitter.SetSashGravity(0.6)
        self._outer_splitter.SplitVertically(self.sidebar, self._inner_splitter, 250)
        self._outer_splitter.SetSashGravity(0.0)

    def apply_theme(self, mode: str = "light") -> None:
        """Apply unified light or dark theme across all panes and top bar."""
        self._theme_mode = mode
        p = _get_ui_palette(mode)
        self._palette = p

        self.SetBackgroundColour(p["bg"])
        self._top_bar.SetBackgroundColour(p["surface"])
        self._top_divider.SetBackgroundColour(p["border"])
        self._bar_sep.SetBackgroundColour(p["divider"])
        for btn in self._top_bar_buttons:
            btn.set_palette(p)
        self._top_search.set_palette(p)

        self._outer_splitter.SetBackgroundColour(p["bg"])
        self._inner_splitter.SetBackgroundColour(p["bg"])
        self._center_panel.SetBackgroundColour(p["bg"])
        self._center_card.set_palette(p)
        self._count_label.SetForegroundColour(p["text"])
        self._empty_trash_btn.set_palette(p)
        self._sort_btn.set_palette(p)
        self._center_divider.SetBackgroundColour(p["divider"])
        self.item_list.SetBackgroundColour(p["surface"])
        self.item_list.SetForegroundColour(p["text"])
        self._setup_list_icons()
        if self._items:
            self._populate_item_rows(reload_selected=False)

        self._right_panel.SetBackgroundColour(p["bg"])
        self._right_tab_bar.set_palette(p)
        self._right_notebook.SetBackgroundColour(p["bg"])

        self.sidebar.apply_theme(mode)
        self.item_form.apply_theme(mode)
        self.notes_panel.apply_theme(mode)
        self.cite_panel.apply_theme(mode)
        self.related_panel.apply_palette(p)
        self.Refresh()

    def _on_choose_appearance(self, choice: str) -> None:
        """View → Appearance: system, light or dark, remembered for the next run."""
        mode = theme.apply_choice(choice)
        if mode != self._theme_mode:
            self.apply_theme(mode)

    def _on_system_colours_changed(self, event: wx.SysColourChangedEvent) -> None:
        event.Skip()
        # After the event the system colours are up to date; recolour then.
        wx.CallAfter(self._follow_system_theme)

    def _follow_system_theme(self) -> None:
        if self._closing or not self:
            return
        if theme.follow_system() and theme.current_mode() != self._theme_mode:
            self.apply_theme(theme.current_mode())

    def _select_right_tab(self, index: int) -> None:
        self._right_tab_bar.set_active(index)
        self._on_right_tab_changed(index)

    def _on_right_tab_changed(self, index: int) -> None:
        if index == 0:
            self.notes_panel.save_pending_note()
            self._right_notebook.SetSelection(0)
        elif index in (4, 5):
            self.notes_panel.save_pending_note()
            self._right_notebook.SetSelection(3 if index == 4 else 2)
        else:
            self._right_notebook.SetSelection(1)
            self.notes_panel.select_tab(index - 1)

    # --- List & selection syncing ------------------------------------------

    def _item_has_pdf(self, item: Item) -> bool:
        if item.id is None or not hasattr(self.repo, "list_attachments"):
            return False
        try:
            attachments = self.repo.list_attachments(item.id)
            return any(
                getattr(att, "mime_type", "") == "application/pdf"
                or str(getattr(att, "file_path", "")).lower().endswith(".pdf")
                for att in attachments
            )
        except Exception:
            return False

    def _open_pdf_by_item_id(self, item_id: int) -> None:
        if self._in_trash:
            return
        open_item_pdf(self, self.repo, item_id)

    def _add_pdf_by_item_id(self, item_id: int) -> None:
        if self._in_trash or not attach_pdf_with_dialog(self, self.repo, item_id):
            return
        self._refresh_keeping_edits(item_id)

    def _refresh_keeping_edits(self, item_id: int) -> None:
        """Refresh and select this item, unless that would close an open edit form."""
        if self.item_form.is_editing():
            self._refresh_around_form()
        else:
            self.refresh(select_item_id=item_id)

    def _refresh_around_form(self) -> None:
        """Refresh around the open edit form: its unsaved text and the
        selected row must survive. A new draft has no id of its own."""
        form_item_id = self._selected_item_id
        selected = self._get_selected_item()
        self._keep_form = True
        try:
            self.refresh(select_item_id=selected.id if selected else None)
        finally:
            self._keep_form = False
            self._selected_item_id = form_item_id

    # --- Drag and drop -----------------------------------------------------

    def _on_list_begin_drag(self, event: wx.ListEvent) -> None:
        row = event.GetIndex()
        if 0 <= row < len(self._items) and not self.item_list.IsSelected(row):
            self._select_items([self._items[row].id])
        drag_items(
            self.item_list,
            [item.id for item in self._get_selected_row_items() if item.id is not None],
        )

    def _on_items_dropped(
        self, action: str, item_ids: list[int], collection_id: int | None
    ) -> None:
        """Apply a drop of listed items on a row of the collection tree."""
        if action == ACTION_COLLECT and collection_id is not None:
            self._add_items_to_collection(item_ids, collection_id)
        elif action == ACTION_TRASH:
            self._trash_items(item_ids)
            self.SetStatusText(f"Moved {len(item_ids)} item(s) to Trash.")
        elif action == ACTION_RESTORE:
            self._restore_items(item_ids)
            self.SetStatusText(f"Restored {len(item_ids)} item(s) from Trash.")

    def _add_items_to_collection(self, item_ids: list[int], collection_id: int) -> None:
        already_in = {item.id for item in self.repo.list_items(collection_id=collection_id)}
        new_ids = [item_id for item_id in item_ids if item_id not in already_in]
        self.notes_panel.save_pending_note()
        for item_id in new_ids:
            self.repo.add_item_to_collection(item_id, collection_id)

        if self.item_form.is_editing():
            self._refresh_around_form()
        else:
            self.refresh()
            if len(item_ids) > 1:
                self._select_items(item_ids)

        names = {c.id: c.name for c in self.repo.list_collections()}
        status = f'Added {len(new_ids)} item(s) to "{names.get(collection_id, "")}".'
        if len(new_ids) < len(item_ids):
            status += f" {len(item_ids) - len(new_ids)} already there."
        self.SetStatusText(status)

    def _select_items(self, item_ids: list[int]) -> None:
        """Select these items' rows again after the list was rebuilt."""
        self._suppress_selection_events = True
        try:
            for row, item in enumerate(self._items):
                self.item_list.Select(row, item.id in item_ids)
        finally:
            self._suppress_selection_events = False
        self._sync_selection_state()

    def _item_id_at(self, x: int, y: int) -> int | None:
        """Id of the listed item at this point; None on empty space or in the trash."""
        if self._in_trash:
            return None
        row, _flags = self.item_list.HitTest(wx.Point(x, y))
        return self._items[row].id if 0 <= row < len(self._items) else None

    def _highlight_drop_item(self, item_id: int | None) -> None:
        """Mark the row that a dragged PDF would be attached to (None: no row)."""
        for row, item in enumerate(self._items):
            state = wx.LIST_STATE_DROPHILITED if item.id == item_id else 0
            self.item_list.SetItemState(row, state, wx.LIST_STATE_DROPHILITED)

    def _attach_dropped_pdfs(self, item_id: int, paths: list[str]) -> None:
        attached = attach_pdfs(self, self.repo, item_id, paths)
        if attached:
            self._refresh_keeping_edits(item_id)
            self.SetStatusText(f"Attached {attached} PDF(s) to the item.")

    def _hit_file_row(self, pos: wx.Point) -> int:
        """Row whose File cell is at pos, or -1 (always -1 in the trash)."""
        if (
            self._in_trash
            or 5 in self._hidden_cols
            or not hasattr(self.item_list, "HitTestSubItem")
        ):
            return -1
        row, flags, col = self.item_list.HitTestSubItem(pos)
        if (
            row != -1
            and col == 5
            and bool(flags & wx.LIST_HITTEST_ONITEM)
            and 0 <= row < len(self._items)
        ):
            return row
        return -1

    def _on_list_left_down(self, event: wx.MouseEvent) -> None:
        row = self._hit_file_row(event.GetPosition())
        item_id = self._items[row].id if row != -1 else None
        if item_id is not None and item_id not in self._pdf_item_ids:
            # Selecting another row would reload the form, so while editing
            # the click only adds the PDF and leaves the selection alone.
            if not self.item_form.is_editing():
                event.Skip()
            wx.CallAfter(self._add_pdf_by_item_id, item_id)
            return
        event.Skip()
        if item_id is not None:
            wx.CallAfter(self._open_pdf_by_item_id, item_id)

    def _on_list_motion(self, event: wx.MouseEvent) -> None:
        event.Skip()
        row = self._hit_file_row(event.GetPosition())
        if row == -1:
            tip = ""
        elif self._items[row].id in self._pdf_item_ids:
            tip = "Click to open PDF"
        else:
            tip = "Click to add a PDF"
        if tip != self._list_hover_tip:
            self._list_hover_tip = tip
            self.item_list.SetCursor(
                wx.Cursor(wx.CURSOR_HAND if tip else wx.CURSOR_ARROW)
            )
            self.item_list.SetToolTip(tip)

    def _on_list_leave(self, event: wx.MouseEvent) -> None:
        event.Skip()
        if self._list_hover_tip:
            self._list_hover_tip = ""
            self.item_list.SetCursor(wx.Cursor(wx.CURSOR_ARROW))
            self.item_list.SetToolTip("")

    def refresh(self, select_item_id: int | None = None) -> None:
        """Reload sidebar, item list, and collections."""
        if select_item_id is not None:
            self._selected_item_id = select_item_id
        self.sidebar.refresh()
        self.notes_panel.refresh_collections()
        self._index_pdfs()

    def update_item_list(self, items: list[Item], in_trash: bool = False) -> None:
        """Populate the center list from sidebar filter results."""
        if (
            not hasattr(self, "item_list")
            or not hasattr(self, "notes_panel")
            or not hasattr(self, "related_panel")
        ):
            return
        self._raw_items = list(items)
        self._items = list(items)
        self._in_trash = in_trash
        self._pdf_item_ids = {
            item.id
            for item in self._raw_items
            if item.id is not None and self._item_has_pdf(item)
        }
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
            tag_colors = self.repo.get_tag_colors()

            for idx, item in enumerate(self._items):
                type_icon = self._type_icons.get(item.item_type, -1)
                row = self.item_list.InsertItem(idx, item.title, type_icon)
                self.item_list.SetItem(row, 1, format_creators_short(item))
                self.item_list.SetItem(row, 2, extract_year(item.date) if item.date else "")
                self.item_list.SetItem(
                    row, 3, ITEM_TYPE_LABELS.get(item.item_type, item.item_type)
                )
                tag_icon = self._type_tag_icons.get(item.item_type, -1)
                if tag_icon != -1:
                    self.item_list.SetItemColumnImage(row, 3, tag_icon)

                self.item_list.SetItem(
                    row, 4, item.publication or item.publisher or item.university
                )

                has_pdf = item.id is not None and item.id in self._pdf_item_ids
                if has_pdf:
                    self.item_list.SetItem(row, 5, "PDF")
                    if self._icon_pdf != -1:
                        self.item_list.SetItemColumnImage(row, 5, self._icon_pdf)
                elif not self._in_trash:
                    self.item_list.SetItem(row, 5, "")
                    if self._icon_add_pdf != -1:
                        self.item_list.SetItemColumnImage(row, 5, self._icon_add_pdf)
                else:
                    self.item_list.SetItem(row, 5, "—")

                self.item_list.SetItem(row, 6, item.date_added[:10])
                colour = color_of_first(item.tags, tag_colors)
                if colour is not None:
                    self.item_list.SetItemTextColour(row, colour)

                if item.id is not None:
                    self.item_list.SetItemData(row, item.id)
                    if item.id == prev_id:
                        selected_row = row
                        selected_item = item

            if selected_row != -1:
                self.item_list.Select(selected_row)
                self.item_list.Focus(selected_row)
        finally:
            self.item_list.Thaw()
            self._suppress_selection_events = False

        if selected_row != -1 and selected_item is not None:
            self.item_list.EnsureVisible(selected_row)
            if reload_selected and not self._keep_form:
                self.item_form.set_item(selected_item, read_only=self._in_trash)
                self.notes_panel.set_item(selected_item, read_only=self._in_trash)
                self.cite_panel.set_items([selected_item], in_trash=self._in_trash)
                self.related_panel.set_item(selected_item, read_only=self._in_trash)
        elif not self._keep_form:
            self._selected_item_id = None
            self.item_form.set_item(None)
            self.notes_panel.set_item(None)
            self.cite_panel.set_items([], in_trash=self._in_trash)
            self.related_panel.set_item(None)

        self._update_action_states()

        mode = "Trash" if self._in_trash else "Library"
        status = f"{mode}: {len(self._items)} item(s)"
        count = self.item_list.GetSelectedItemCount()
        if count > 0:
            status += f" — {count} selected"
        self.SetStatusText(status)
        self._update_sort_ui()

    # --- Sorting & Columns -------------------------------------------------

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
        if col == 4:  # Publication
            pub = item.publication or item.publisher or item.university or ""
            return _tr_sort_key(pub)
        if col == 6:  # Date Added
            return item.date_added or None
        # col == 5: File (PDF attached vs none)
        return 1 if (item.id is not None and item.id in self._pdf_item_ids) else 0

    def _apply_sort(self) -> None:
        if self._sort_col is None:
            self._items = list(self._raw_items)
            return
        col = self._sort_col
        desc = self._sort_desc

        non_empty: list[tuple[Any, Item]] = []
        empty: list[Item] = []

        for item in self._raw_items:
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
        default_desc = col in (2, 5, 6)
        if self._sort_col != col:
            self._set_sort(col, default_desc)
        elif self._sort_desc == default_desc:
            self._set_sort(col, not default_desc)
        else:
            self._set_sort(None, False)

    def _on_column_right_click(self, _event: wx.ListEvent) -> None:
        menu = wx.Menu()
        for col_idx, title in enumerate(self._column_titles):
            if col_idx == 0:
                continue
            mi = menu.AppendCheckItem(wx.ID_ANY, title)
            mi.Check(col_idx not in self._hidden_cols)
            menu.Bind(
                wx.EVT_MENU,
                lambda _e, c=col_idx: self._toggle_column(c),
                id=mi.GetId(),
            )
        menu.AppendSeparator()
        mi_reset = menu.Append(wx.ID_ANY, "Reset Columns")
        mi_reset.Enable(bool(self._hidden_cols))
        menu.Bind(wx.EVT_MENU, lambda _e: self._reset_columns(), id=mi_reset.GetId())
        self.item_list.PopupMenu(menu)
        menu.Destroy()

    def _toggle_column(self, col: int) -> None:
        if col <= 0 or col >= len(self._column_titles):
            return
        if col in self._hidden_cols:
            self._hidden_cols.remove(col)
            width = self._saved_col_widths.get(col, self._default_col_widths[col])
            self.item_list.SetColumnWidth(col, max(40, width))
        else:
            cur_w = self.item_list.GetColumnWidth(col)
            if cur_w > 0:
                self._saved_col_widths[col] = cur_w
            self._hidden_cols.add(col)
            self.item_list.SetColumnWidth(col, 0)

        if col in self._col_menu_items:
            self._col_menu_items[col].Check(col not in self._hidden_cols)

    def _reset_columns(self) -> None:
        self._hidden_cols.clear()
        for col_idx, width in enumerate(self._default_col_widths):
            self._saved_col_widths[col_idx] = width
            self.item_list.SetColumnWidth(col_idx, width)
            if col_idx in self._col_menu_items:
                self._col_menu_items[col_idx].Check(True)

    def _update_sort_ui(self) -> None:
        count = len(self._items)
        self._count_label.SetLabel(f"{count} Item" if count == 1 else f"{count} Items")

        if self._sort_col is None:
            self._sort_btn.SetLabel("Sort ▾")
        else:
            title = self._column_titles[self._sort_col]
            direction = "DESC" if self._sort_desc else "ASC"
            self._sort_btn.SetLabel(f"Sort: {title} ({direction}) ▾")

        if hasattr(self, "_empty_trash_btn"):
            self._empty_trash_btn.Show(self._in_trash)
            self._empty_trash_btn.Enable(bool(self._items))

        self._center_card.Layout()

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

    def _get_selected_row_items(self) -> list[Item]:
        items: list[Item] = []
        idx = self.item_list.GetFirstSelected()
        while idx != -1:
            if 0 <= idx < len(self._items):
                items.append(self._items[idx])
            idx = self.item_list.GetNextSelected(idx)
        return items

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
            self.cite_panel.set_items(
                [item] if item is not None else [], in_trash=self._in_trash
            )
            self.related_panel.set_item(item, read_only=self._in_trash)
        else:
            self._selected_item_id = None
            self.item_form.set_item(None)
            if count > 1:
                self.item_form.set_empty_message(
                    f"{count} items selected. Use Cite tab, Tools menu, or right-click."
                )
            self.notes_panel.set_item(
                None, no_item_hint="Select a single item to see its notes." if count else ""
            )
            self.related_panel.set_item(None)
            self.cite_panel.set_items(
                self._get_selected_row_items() if count > 1 else [],
                in_trash=self._in_trash,
            )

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
        selected = self._get_selected_item() if can_open else None
        has_pdf = selected is not None and selected.id in self._pdf_item_ids
        can_add_pdf = selected is not None and not has_pdf
        can_bib = has_selection and not in_trash
        can_view_online = selected is not None and bool(self._item_online_url(selected))

        self._delete_mi.Enable(can_delete)
        self._restore_mi.Enable(can_restore)
        self._perm_delete_mi.Enable(can_restore)
        self._open_pdf_mi.Enable(can_open)
        self._add_pdf_mi.Enable(can_add_pdf)
        self._replace_pdf_mi.Enable(has_pdf)
        self._remove_pdf_mi.Enable(has_pdf)
        self._view_online_mi.Enable(can_view_online)
        self._quick_copy_mi.Enable(can_bib)
        self._duplicate_mi.Enable(can_delete)
        self._bib_sub_mi.Enable(can_bib)

    def _on_item_saved(self, item_id: int) -> None:
        self.refresh(select_item_id=item_id)

    # --- Item CRUD actions -------------------------------------------------

    def _on_new_item_menu(self, _event: wx.CommandEvent) -> None:
        menu = wx.Menu()
        for item_type in ITEM_TYPES:
            mi = menu.Append(wx.ID_ANY, ITEM_TYPE_LABELS[item_type])
            menu.Bind(
                wx.EVT_MENU,
                lambda _e, t=item_type: self._create_new_item(t),
                id=mi.GetId(),
            )
        pos = wx.Point(0, self._new_item_btn.GetSize().height)
        self._new_item_btn.PopupMenu(menu, pos)
        menu.Destroy()

    def _create_new_item(self, item_type: str) -> None:
        draft = Item(item_type=item_type, title="")
        self._selected_item_id = None
        self.item_form.set_item(draft, read_only=False)
        self.notes_panel.set_item(None, no_item_hint="Save the new item first.")
        self.cite_panel.set_items([], in_trash=False)
        self.related_panel.set_item(None)
        self._select_right_tab(0)
        self.item_form.focus_title()

    def _on_delete_selected(self, _event: wx.CommandEvent | None) -> None:
        if self._in_trash:
            return
        items = self._get_selected_items()
        if not items:
            return
        self._trash_items([item.id for item in items if item.id is not None])

    def _trash_items(self, item_ids: list[int]) -> None:
        self.notes_panel.save_pending_note()
        for item_id in item_ids:
            self.repo.delete_item(item_id)
        if self.item_form.is_editing() and self._selected_item_id not in item_ids:
            # The form holds another item or a new draft; do not lose it.
            self._refresh_around_form()
            return
        self._selected_item_id = None
        self.refresh()

    def _on_restore_selected(self, _event: wx.CommandEvent | None) -> None:
        if not self._in_trash:
            return
        items = self._get_selected_items()
        if not items:
            return
        self._restore_items([item.id for item in items if item.id is not None])

    def _restore_items(self, item_ids: list[int]) -> None:
        for item_id in item_ids:
            self.repo.restore_item(item_id)
        self._selected_item_id = None
        self.refresh()

    def _on_permanent_delete_selected(self, _event: wx.CommandEvent | None) -> None:
        if not self._in_trash:
            return
        items = self._get_selected_items()
        if not items:
            return
        count = len(items)
        msg = (
            f'Permanently delete "{items[0].title or "(Untitled)"}"? This cannot be undone.'
            if count == 1
            else f"Permanently delete {count} selected items? This cannot be undone."
        )
        answer = wx.MessageBox(
            msg,
            "Delete Permanently",
            wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING,
            self,
        )
        if answer != wx.YES:
            return
        for item in items:
            if item.id is not None:
                permanently_delete_item_with_files(item.id, self.repo)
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
            empty_trash_with_files(self.repo)
            self._selected_item_id = None
            self.refresh()

    def _on_list_context_menu(self, _event: wx.ContextMenuEvent) -> None:
        count = self.item_list.GetSelectedItemCount()
        menu = wx.Menu()
        if self._in_trash:
            if count > 0:
                restore_label = (
                    "Restore from Trash"
                    if count == 1
                    else f"Restore {count} Items from Trash"
                )
                mi_restore = menu.Append(wx.ID_ANY, restore_label)
                menu.Bind(wx.EVT_MENU, self._on_restore_selected, id=mi_restore.GetId())

                perm_label = (
                    "Delete Permanently..."
                    if count == 1
                    else f"Delete {count} Items Permanently..."
                )
                mi_perm = menu.Append(wx.ID_ANY, perm_label)
                menu.Bind(
                    wx.EVT_MENU,
                    self._on_permanent_delete_selected,
                    id=mi_perm.GetId(),
                )
                menu.AppendSeparator()
            mi_empty = menu.Append(wx.ID_ANY, "Empty Trash...")
            menu.Bind(wx.EVT_MENU, self._on_empty_trash, id=mi_empty.GetId())
        elif count > 0:
            if count == 1:
                item = self._get_selected_item()
                if item is not None and item.id in self._pdf_item_ids:
                    mi_pdf = menu.Append(wx.ID_ANY, "Open PDF")
                    menu.Bind(wx.EVT_MENU, self._on_open_pdf, id=mi_pdf.GetId())
                    mi_replace = menu.Append(wx.ID_ANY, "Replace PDF...")
                    menu.Bind(wx.EVT_MENU, self._on_replace_pdf, id=mi_replace.GetId())
                    mi_remove = menu.Append(wx.ID_ANY, "Remove PDF...")
                    menu.Bind(wx.EVT_MENU, self._on_remove_pdf, id=mi_remove.GetId())
                else:
                    mi_pdf = menu.Append(wx.ID_ANY, "Add PDF...")
                    menu.Bind(wx.EVT_MENU, self._on_add_pdf, id=mi_pdf.GetId())
                if item is not None and self._item_online_url(item):
                    mi_online = menu.Append(wx.ID_ANY, "View Online")
                    menu.Bind(wx.EVT_MENU, self._on_view_online, id=mi_online.GetId())
                menu.AppendSeparator()
            else:
                bib_sub = wx.Menu()
                for style, style_name in STYLES.items():
                    mi_style = bib_sub.Append(wx.ID_ANY, style_name)
                    menu.Bind(
                        wx.EVT_MENU,
                        lambda _e, s=style: self._on_create_bibliography(s),
                        id=mi_style.GetId(),
                    )
                menu.AppendSubMenu(bib_sub, "Create Bibliography from Selection")
                menu.AppendSeparator()

            mi_qcopy = menu.Append(wx.ID_ANY, "Quick Copy Citation\tCtrl+Shift+C")
            menu.Bind(wx.EVT_MENU, self._on_quick_copy, id=mi_qcopy.GetId())

            dup_label = "Duplicate Item" if count == 1 else f"Duplicate {count} Items"
            mi_dup = menu.Append(wx.ID_ANY, dup_label)
            menu.Bind(wx.EVT_MENU, self._on_duplicate_selected, id=mi_dup.GetId())
            menu.AppendSeparator()

            # Add to Collection submenu
            collections = self.repo.list_collections()
            if collections:
                add_col_sub = wx.Menu()
                selected_ids = [
                    it.id for it in self._get_selected_row_items() if it.id is not None
                ]
                for col in collections:
                    if col.id is None:
                        continue
                    mi_col = add_col_sub.Append(wx.ID_ANY, col.name)
                    menu.Bind(
                        wx.EVT_MENU,
                        lambda _e, cid=col.id, ids=selected_ids: self._add_items_to_collection(
                            ids, cid
                        ),
                        id=mi_col.GetId(),
                    )
                menu.AppendSubMenu(add_col_sub, "Add to Collection")

            # Remove from active Collection (without trashing)
            active_col_id = (
                self.sidebar._selected_collection_id
                if getattr(self.sidebar, "_selected_kind", None) == "collection"
                else None
            )
            if active_col_id is not None and hasattr(
                self.repo, "remove_item_from_collection"
            ):
                rem_label = (
                    "Remove from Collection"
                    if count == 1
                    else f"Remove {count} Items from Collection"
                )
                mi_rem = menu.Append(wx.ID_ANY, rem_label)
                menu.Bind(
                    wx.EVT_MENU,
                    lambda _e, cid=active_col_id: self._on_remove_from_collection(cid),
                    id=mi_rem.GetId(),
                )

            # Export selected items to BibTeX / RIS
            exp_label = (
                "Export Item to BibTeX..."
                if count == 1
                else f"Export {count} Items to BibTeX..."
            )
            mi_exp = menu.Append(wx.ID_ANY, exp_label)
            menu.Bind(wx.EVT_MENU, self._on_export_selected_bibtex, id=mi_exp.GetId())
            mi_ris = menu.Append(wx.ID_ANY, exp_label.replace("BibTeX", "RIS"))
            menu.Bind(
                wx.EVT_MENU,
                lambda _e: self._export_ris(self._get_selected_items(), "selected_items.ris"),
                id=mi_ris.GetId(),
            )
            menu.AppendSeparator()

            del_label = (
                "Move to Trash" if count == 1 else f"Move {count} Items to Trash"
            )
            mi_del = menu.Append(wx.ID_ANY, del_label)
            menu.Bind(wx.EVT_MENU, self._on_delete_selected, id=mi_del.GetId())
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

    def _on_phone_scan(self, _event: wx.CommandEvent) -> None:
        open_phone_scanner(
            self,
            self.repo,
            on_added=self._refresh_keeping_edits,
            theme_mode=self._theme_mode,
        )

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

    def _on_open_pdf(self, _event: wx.Event | None) -> None:
        if self._in_trash or self.item_list.GetSelectedItemCount() != 1:
            return
        item = self._get_selected_item()
        if item is not None and item.id is not None:
            open_item_pdf(self, self.repo, item.id)

    def _on_add_pdf(self, _event: wx.Event | None) -> None:
        if self._in_trash or self.item_list.GetSelectedItemCount() != 1:
            return
        item = self._get_selected_item()
        if item is not None and item.id is not None:
            self._add_pdf_by_item_id(item.id)

    def _on_replace_pdf(self, _event: wx.Event | None) -> None:
        if self._in_trash or self.item_list.GetSelectedItemCount() != 1:
            return
        item = self._get_selected_item()
        if item is not None and item.id is not None:
            if replace_pdf_with_dialog(self, self.repo, item.id):
                self._refresh_keeping_edits(item.id)
                self.SetStatusText("Replaced attached PDF.")

    def _on_remove_pdf(self, _event: wx.Event | None) -> None:
        if self._in_trash or self.item_list.GetSelectedItemCount() != 1:
            return
        item = self._get_selected_item()
        if item is not None and item.id is not None:
            if remove_pdf_with_dialog(self, self.repo, item.id):
                self._refresh_keeping_edits(item.id)
                self.SetStatusText("Removed attached PDF.")

    # --- Task 4 hooks (Bibliography & BibTeX) ------------------------------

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
                try:
                    content = bibtex.export_bibtex(self._items)
                    with open(dlg.GetPath(), "w", encoding="utf-8") as fh:
                        fh.write(content)
                    self.SetStatusText(f"Exported {len(self._items)} item(s) to BibTeX.")
                except OSError as exc:
                    wx.MessageBox(
                        f"Failed to export BibTeX file:\n{exc}",
                        "Export Error",
                        wx.OK | wx.ICON_ERROR,
                        self,
                    )

    def _on_import_ris(self, _event: wx.CommandEvent) -> None:
        with wx.FileDialog(
            self,
            "Import RIS",
            wildcard="RIS files (*.ris;*.txt)|*.ris;*.txt",
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
        ) as dlg:
            if dlg.ShowModal() == wx.ID_OK:
                self._import_ris_file(dlg.GetPath())

    def _import_ris_file(self, path: str) -> None:
        try:
            with open(path, "rb") as fh:
                data = fh.read()
        except OSError as exc:
            wx.MessageBox(
                f"Failed to import RIS file:\n{exc}", "Import Error", wx.OK | wx.ICON_ERROR, self
            )
            return
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("latin-1")
        items = ris.import_ris(text)
        if not items:
            wx.MessageBox(
                "No entries found in the selected RIS file.",
                "Import RIS",
                wx.OK | wx.ICON_INFORMATION,
                self,
            )
            return
        for item in items:
            self.repo.add_item(item)
        self._refresh_keeping_edits(self._selected_item_id)
        self.SetStatusText(f"Imported {len(items)} item(s) from RIS.")

    def _on_export_ris(self, _event: wx.CommandEvent) -> None:
        if self._in_trash:
            wx.MessageBox(
                "Cannot export items from Trash. Switch to Library or a collection first.",
                "Export RIS",
                wx.OK | wx.ICON_INFORMATION,
                self,
            )
            return
        self._export_ris(self._items, "library.ris")

    def _export_ris(self, items: list[Item], file_name: str) -> None:
        with wx.FileDialog(
            self,
            "Export RIS",
            defaultFile=file_name,
            wildcard="RIS files (*.ris)|*.ris",
            style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT,
        ) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            path = dlg.GetPath()
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(ris.export_ris(items))
        except OSError as exc:
            wx.MessageBox(
                f"Failed to export RIS file:\n{exc}", "Export Error", wx.OK | wx.ICON_ERROR, self
            )
            return
        self.SetStatusText(f"Exported {len(items)} item(s) to RIS.")

    def _on_note_editor_focus(self, event: wx.FocusEvent) -> None:
        """Del must delete text, not the item, while a note is being written.

        Native text fields get the key before the menu does; this one does not.
        """
        typing = event.GetEventType() == wx.wxEVT_SET_FOCUS
        self._delete_mi.SetItemLabel(DELETE_LABEL + ("" if typing else "\tDel"))
        self._perm_delete_mi.SetItemLabel(
            DELETE_FOREVER_LABEL + ("" if typing else "\tShift+Del")
        )
        event.Skip()

    # --- Undo --------------------------------------------------------------

    def _on_edit_menu_open(self, event: wx.MenuEvent) -> None:
        if event.GetMenu() is self._edit_menu:
            undo_label, redo_label = self.repo.undo_labels()
            self._undo_mi.SetItemLabel(f"&Undo {undo_label or ''}".rstrip() + "\tCtrl+Z")
            self._redo_mi.SetItemLabel(f"&Redo {redo_label or ''}".rstrip() + "\tCtrl+Y")
        event.Skip()

    def _on_undo(self, redo: bool = False) -> None:
        """Undo typing in the focused field, or else the last change to the library."""
        field = wx.Window.FindFocus()
        if hasattr(field, "CanUndo") and field.IsEditable():
            if field.CanRedo() if redo else field.CanUndo():
                field.Redo() if redo else field.Undo()
                return
        word = "redo" if redo else "undo"
        if self.item_form.is_editing():
            self.SetStatusText(f"Save or cancel the open form before you {word}.")
            return
        self.notes_panel.save_pending_note()
        label = self.repo.redo() if redo else self.repo.undo()
        if label is None:
            self.SetStatusText(f"Nothing to {word}.")
            return
        self.refresh()
        self.SetStatusText(f"{'Redone' if redo else 'Undone'}: {label}")

    # --- Searching inside PDFs -----------------------------------------------

    def _index_pdfs(self) -> None:
        """Read the text of new PDFs in the background, for the search."""
        if not self or self._indexing or self._closing:
            return
        waiting = [
            (a.id, a.file_path)
            for a in fulltext.pending_attachments(self.repo)
            if a.id not in self._skipped_attachment_ids
        ]
        if not waiting:
            return
        self._indexing = True

        def in_main_thread(function: Callable[..., None], *args: Any) -> None:
            if not self._closing and wx.GetApp() is not None:
                wx.CallAfter(function, *args)

        def read_all() -> None:
            for attachment_id, path in waiting:
                if self._closing:
                    return
                # The database belongs to the main thread.
                in_main_thread(self._store_pdf_text, attachment_id, fulltext.extract_text(path))
            in_main_thread(self._on_pdfs_indexed)

        threading.Thread(target=read_all, daemon=True).start()

    def _store_pdf_text(self, attachment_id: int, text: str | None) -> None:
        if not self:
            return
        if text is None:
            self._skipped_attachment_ids.add(attachment_id)
            return
        try:
            self.repo.set_attachment_text(attachment_id, text)
        except KeyError:  # removed while its PDF was read
            pass

    def _on_pdfs_indexed(self) -> None:
        if not self:
            return
        self._indexing = False
        self._index_pdfs()  # PDFs that were added in the meantime
        searching = self._top_search.GetValue().strip() or self.repo.list_saved_searches()
        if searching and not self._indexing and not self.notes_panel.is_editing_note():
            if self.item_form.is_editing():
                self._refresh_around_form()
            elif self.item_list.GetSelectedItemCount() <= 1:
                self.refresh()

    # --- Related items, tag colours, saved searches, standalone notes --------

    def _show_item(self, item_id: int) -> None:
        """Select an item, leaving the current collection and search if needed."""
        if self.item_form.is_editing():
            self.SetStatusText("Save or cancel the open form first.")
            return
        if self._in_trash or all(item.id != item_id for item in self._items):
            self._top_search.SetValue("")
            self.sidebar.show_whole_library()
            self.sidebar.set_external_search("")
            self._set_top_type(*TYPE_CHOICES[0])
        self.refresh(select_item_id=item_id)

    def _on_tag_colors_changed(self) -> None:
        self._populate_item_rows(reload_selected=False)
        self.notes_panel.refresh_tag_colors()

    def _save_search(self) -> None:
        self.sidebar.save_current_search(self._top_search.GetValue(), self._selected_type)

    def _on_new_standalone_note(self, _event: wx.CommandEvent) -> None:
        if self.item_form.is_editing():
            self.SetStatusText("Save or cancel the open form first.")
            return
        self._select_items([])
        self.notes_panel.set_item(None)
        self._select_right_tab(1)
        self.notes_panel.add_note()

    # --- Quick Copy, View Online & Duplicate Item --------------------------

    @staticmethod
    def _item_online_url(item: Item | None) -> str:
        if item is None:
            return ""
        url = (item.url or "").strip()
        if url:
            return url if "://" in url else f"https://{url}"
        doi = (item.doi or "").strip()
        if doi:
            if doi.lower().startswith(("http://", "https://")):
                return doi
            return f"https://doi.org/{doi.removeprefix('doi:').strip()}"
        return ""

    def _on_view_online(self, _event: wx.CommandEvent | None) -> None:
        if self._in_trash or self.item_list.GetSelectedItemCount() != 1:
            return
        url = self._item_online_url(self._get_selected_item())
        if not url:
            self.SetStatusText("Selected item has no URL or DOI.")
            return
        webbrowser.open(url)
        self.SetStatusText(f"Opened {url}")

    def _on_quick_copy(self, _event: wx.CommandEvent | None) -> None:
        if self._in_trash:
            return
        default_style = "apa" if "apa" in STYLES else next(iter(STYLES))
        self._on_create_bibliography(default_style)

    def _on_duplicate_selected(self, _event: wx.CommandEvent | None) -> None:
        if self._in_trash:
            return
        items = self._get_selected_items()
        if not items:
            return
        self.notes_panel.save_pending_note()
        new_ids: list[int] = []
        for item in items:
            cloned = copy.deepcopy(item)
            cloned.id = None
            cloned.date_added = ""
            cloned.date_modified = ""
            if cloned.title:
                cloned.title = f"{cloned.title} (Copy)"
            new_id = self.repo.add_item(cloned)
            if new_id is not None:
                new_ids.append(new_id)

        if not new_ids:
            return
        if self.item_form.is_editing():
            self._refresh_around_form()
        else:
            self.refresh(select_item_id=new_ids[0] if len(new_ids) == 1 else None)
            if len(new_ids) > 1:
                self._select_items(new_ids)
        self.SetStatusText(f"Duplicated {len(new_ids)} item(s).")

    # --- Lifecycle ---------------------------------------------------------

    def _on_close(self, event: wx.CloseEvent) -> None:
        dlg = getattr(self, "_phone_scanner_dlg", None)
        if dlg:
            dlg.Close()
        self.notes_panel.save_pending_note()
        self._closing = True
        self.repo.close_step()
        self.repo.delete_unused_files()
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
            try:
                wx.TheClipboard.SetData(wx.TextDataObject(text))
            finally:
                wx.TheClipboard.Close()
            self.SetStatusText(
                f"Copied {STYLES[style]} bibliography for {len(items)} item(s) to clipboard."
            )
        else:
            self.SetStatusText("Could not open clipboard. Please try again.")

    # --- Advanced Search, Font Size, Collection Removal & Selection Export ---

    def _on_advanced_search(self, _event: wx.CommandEvent) -> None:
        current = self._top_search.GetValue()
        with AdvancedSearchDialog(self, initial_query=current) as dlg:
            answer = dlg.ShowModal()
            if answer not in (wx.ID_OK, wx.ID_SAVE):
                return
            query = dlg.get_query()
        self._top_search.SetValue(query)
        self._on_top_search_changed(query)
        if answer == wx.ID_SAVE:
            self._save_search()

    def _on_char_hook(self, event: wx.KeyEvent) -> None:
        if event.ControlDown() and not event.AltDown():
            key = event.GetKeyCode()
            ukey = event.GetUnicodeKey()
            if key in (wx.WXK_NUMPAD_ADD, wx.WXK_ADD, ord("+"), ord("=")) or ukey in (
                ord("+"),
                ord("="),
            ):
                self._adjust_font_scale(1)
                return
            if (
                key in (wx.WXK_NUMPAD_SUBTRACT, wx.WXK_SUBTRACT, ord("-"))
                or ukey == ord("-")
            ):
                self._adjust_font_scale(-1)
                return
            if (
                key in (wx.WXK_NUMPAD0, ord("0")) or ukey == ord("0")
            ) and not event.ShiftDown():
                self._set_font_scale(0)
                return
        event.Skip()

    def _adjust_font_scale(self, delta: int) -> None:
        self._set_font_scale(self._font_scale + delta)

    def _set_font_scale(self, scale: int) -> None:
        clamped = max(-2, min(4, scale))
        if clamped == self._font_scale:
            return
        self._font_scale = clamped
        base_size = wx.SystemSettings.GetFont(wx.SYS_DEFAULT_GUI_FONT).GetPointSize()
        target_size = max(8, base_size + clamped)

        for widget in (
            self.item_list,
            self.sidebar.tree,
            self.item_form,
            self.notes_panel,
            self.cite_panel,
            self.related_panel.list,
        ):
            font = widget.GetFont()
            font.SetPointSize(target_size)
            widget.SetFont(font)

        # --- BURAYA EKLE ---
        note_editor = getattr(self.notes_panel, "note_editor", None)
        if note_editor is not None:
            note_font = note_editor.GetFont()
            note_font.SetPointSize(target_size)
            note_editor.SetFont(note_font)
            if hasattr(note_editor, "SetBasicStyle"):
                attr = note_editor.GetBasicStyle()
                attr.SetFontSize(target_size)
                note_editor.SetBasicStyle(attr)
                note_editor.Refresh()
        # -------------------

        count_font = self._count_label.GetFont()
        count_font.SetPointSize(target_size + 1)
        self._count_label.SetFont(count_font)

        self.Layout()
        self.Refresh()
        pct = int(round((target_size / max(1, base_size)) * 100))
        self.SetStatusText(f"Font size: {pct}%")
    def _on_remove_from_collection(self, collection_id: int) -> None:
        items = self._get_selected_row_items()
        ids = [it.id for it in items if it.id is not None]
        if not ids:
            return
        self.notes_panel.save_pending_note()
        for item_id in ids:
            self.repo.remove_item_from_collection(item_id, collection_id)
        self._selected_item_id = None
        self.refresh()
        self.SetStatusText(f"Removed {len(ids)} item(s) from collection.")

    def _on_export_selected_bibtex(self, _event: wx.CommandEvent) -> None:
        if self._in_trash:
            return
        items = self._get_selected_items()
        if not items:
            self.SetStatusText("No items selected.")
            return
        with wx.FileDialog(
            self,
            "Export Selected Items to BibTeX",
            defaultFile="selected_items.bib",
            wildcard="BibTeX files (*.bib)|*.bib",
            style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT,
        ) as dlg:
            if dlg.ShowModal() == wx.ID_OK:
                try:
                    content = bibtex.export_bibtex(items)
                    with open(dlg.GetPath(), "w", encoding="utf-8") as fh:
                        fh.write(content)
                    self.SetStatusText(
                        f"Exported {len(items)} selected item(s) to BibTeX."
                    )
                except OSError as exc:
                    wx.MessageBox(
                        f"Failed to export BibTeX file:\n{exc}",
                        "Export Error",
                        wx.OK | wx.ICON_ERROR,
                        self,
                    )