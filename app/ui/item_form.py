"""Item detail view and editing form for the right pane."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
import webbrowser
from pathlib import Path

import wx

from app.ui import theme
from app.models import CREATOR_ROLES, ITEM_TYPES, Creator, Item


ITEM_TYPE_LABELS: dict[str, str] = {
    "journalArticle": "Journal Article",
    "book": "Book",
    "webpage": "Web Page",
    "thesis": "Thesis",
    "conferencePaper": "Conference Paper",
    "bookSection": "Book Section",
}

# Fields visible for each item type (title, creators, date, abstract, extra are always shown).
TYPE_FIELDS: dict[str, set[str]] = {
    "journalArticle": {"publication", "volume", "issue", "pages", "doi", "url"},
    "book": {"publisher", "place", "isbn", "pages", "url"},
    "webpage": {"publication", "url", "access_date"},
    "thesis": {"university", "thesis_type", "place", "pages", "url"},
    "conferencePaper": {
        "publication", "volume", "pages", "publisher", "place", "doi", "isbn", "url",
    },
    "bookSection": {
        "publication", "volume", "pages", "publisher", "place", "doi", "isbn", "url",
    },
}

# What the "publication" field holds for the types where it has its own name.
PUBLICATION_LABELS: dict[str, str] = {
    "conferencePaper": "Proceedings",
    "bookSection": "Book Title",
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


def _get_type_badge_colors(
    item_type: str, mode: str
) -> tuple[wx.Colour, wx.Colour, wx.Colour]:
    """Return (bg, fg, border) badge colors distinct for each item type."""
    if mode == "dark":
        styles: dict[str, tuple[wx.Colour, wx.Colour, wx.Colour]] = {
            "journalArticle": (
                wx.Colour(26, 62, 51),
                wx.Colour(92, 212, 172),
                wx.Colour(39, 93, 76),
            ),
            "book": (
                wx.Colour(29, 49, 74),
                wx.Colour(124, 178, 245),
                wx.Colour(44, 73, 110),
            ),
            "webpage": (
                wx.Colour(70, 52, 23),
                wx.Colour(240, 185, 91),
                wx.Colour(102, 76, 34),
            ),
            "thesis": (
                wx.Colour(54, 35, 71),
                wx.Colour(198, 155, 240),
                wx.Colour(81, 52, 107),
            ),
            "conferencePaper": (
                wx.Colour(74, 36, 48),
                wx.Colour(245, 150, 172),
                wx.Colour(110, 54, 72),
            ),
            "bookSection": (
                wx.Colour(20, 58, 66),
                wx.Colour(110, 205, 220),
                wx.Colour(32, 88, 99),
            ),
        }
    else:
        styles = {
            "journalArticle": (
                wx.Colour(226, 240, 234),
                wx.Colour(23, 97, 74),
                wx.Colour(191, 224, 210),
            ),
            "book": (
                wx.Colour(229, 238, 249),
                wx.Colour(37, 83, 138),
                wx.Colour(195, 215, 240),
            ),
            "webpage": (
                wx.Colour(250, 240, 218),
                wx.Colour(150, 90, 16),
                wx.Colour(234, 212, 166),
            ),
            "thesis": (
                wx.Colour(241, 232, 248),
                wx.Colour(107, 58, 145),
                wx.Colour(217, 195, 236),
            ),
            "conferencePaper": (
                wx.Colour(252, 232, 238),
                wx.Colour(160, 40, 78),
                wx.Colour(240, 199, 212),
            ),
            "bookSection": (
                wx.Colour(224, 243, 246),
                wx.Colour(14, 100, 112),
                wx.Colour(184, 222, 228),
            ),
        }
    return styles.get(item_type, styles["journalArticle"])


def _draw_mini_icon(
    gc: wx.GraphicsContext,
    kind: str,
    x: float,
    y: float,
    size: float,
    color: wx.Colour,
) -> None:
    """Draw a crisp vector icon inside a size x size box at (x, y)."""
    gc.SetPen(wx.Pen(color, 1))
    gc.SetBrush(wx.TRANSPARENT_BRUSH)
    s = size

    if kind == "pdf":
        gc.DrawRoundedRectangle(x + s * 0.16, y + s * 0.08, s * 0.68, s * 0.84, 1.8)
        gc.StrokeLine(x + s * 0.30, y + s * 0.36, x + s * 0.70, y + s * 0.36)
        gc.StrokeLine(x + s * 0.30, y + s * 0.56, x + s * 0.70, y + s * 0.56)
        gc.StrokeLine(x + s * 0.30, y + s * 0.74, x + s * 0.56, y + s * 0.74)

    elif kind == "edit":
        path = gc.CreatePath()
        path.MoveToPoint(x + s * 0.16, y + s * 0.84)
        path.AddLineToPoint(x + s * 0.24, y + s * 0.60)
        path.AddLineToPoint(x + s * 0.70, y + s * 0.14)
        path.AddLineToPoint(x + s * 0.86, y + s * 0.30)
        path.AddLineToPoint(x + s * 0.40, y + s * 0.76)
        path.CloseSubpath()
        gc.DrawPath(path)

    elif kind == "trash":
        gc.StrokeLine(x + s * 0.34, y + s * 0.14, x + s * 0.66, y + s * 0.14)
        gc.StrokeLine(x + s * 0.14, y + s * 0.28, x + s * 0.86, y + s * 0.28)
        gc.DrawRoundedRectangle(x + s * 0.24, y + s * 0.28, s * 0.52, s * 0.60, 1.4)
        gc.StrokeLine(x + s * 0.42, y + s * 0.44, x + s * 0.42, y + s * 0.74)
        gc.StrokeLine(x + s * 0.58, y + s * 0.44, x + s * 0.58, y + s * 0.74)

    elif kind == "restore":
        path = gc.CreatePath()
        path.AddArc(x + s * 0.52, y + s * 0.54, s * 0.32, 0.2, 4.7, True)
        gc.StrokePath(path)
        gc.StrokeLine(x + s * 0.20, y + s * 0.24, x + s * 0.20, y + s * 0.52)
        gc.StrokeLine(x + s * 0.20, y + s * 0.52, x + s * 0.48, y + s * 0.52)

    elif kind == "plus":
        gc.StrokeLine(x + s * 0.50, y + s * 0.18, x + s * 0.50, y + s * 0.82)
        gc.StrokeLine(x + s * 0.18, y + s * 0.50, x + s * 0.82, y + s * 0.50)

    elif kind == "external":
        gc.DrawRoundedRectangle(x + s * 0.14, y + s * 0.30, s * 0.56, s * 0.56, 1.4)
        gc.StrokeLine(x + s * 0.48, y + s * 0.52, x + s * 0.84, y + s * 0.16)
        gc.StrokeLine(x + s * 0.56, y + s * 0.16, x + s * 0.84, y + s * 0.16)
        gc.StrokeLine(x + s * 0.84, y + s * 0.16, x + s * 0.84, y + s * 0.44)

    elif kind == "journalArticle":
        gc.DrawRoundedRectangle(x + s * 0.16, y + s * 0.10, s * 0.68, s * 0.80, 1.5)
        gc.StrokeLine(x + s * 0.30, y + s * 0.34, x + s * 0.70, y + s * 0.34)
        gc.StrokeLine(x + s * 0.30, y + s * 0.54, x + s * 0.70, y + s * 0.54)
        gc.StrokeLine(x + s * 0.30, y + s * 0.72, x + s * 0.54, y + s * 0.72)

    elif kind == "book":
        gc.DrawRoundedRectangle(x + s * 0.16, y + s * 0.12, s * 0.68, s * 0.76, 1.5)
        gc.StrokeLine(x + s * 0.34, y + s * 0.14, x + s * 0.34, y + s * 0.86)
        gc.StrokeLine(x + s * 0.46, y + s * 0.36, x + s * 0.72, y + s * 0.36)

    elif kind == "conferencePaper":
        gc.DrawRoundedRectangle(x + s * 0.12, y + s * 0.14, s * 0.76, s * 0.48, 1.5)
        gc.StrokeLine(x + s * 0.50, y + s * 0.62, x + s * 0.50, y + s * 0.76)
        gc.StrokeLine(x + s * 0.28, y + s * 0.88, x + s * 0.50, y + s * 0.76)
        gc.StrokeLine(x + s * 0.72, y + s * 0.88, x + s * 0.50, y + s * 0.76)

    elif kind == "bookSection":
        gc.DrawRoundedRectangle(x + s * 0.16, y + s * 0.12, s * 0.68, s * 0.76, 1.5)
        gc.StrokeLine(x + s * 0.34, y + s * 0.14, x + s * 0.34, y + s * 0.86)
        gc.DrawRectangle(x + s * 0.48, y + s * 0.34, s * 0.22, s * 0.30)

    elif kind == "webpage":
        gc.DrawEllipse(x + s * 0.14, y + s * 0.14, s * 0.72, s * 0.72)
        gc.StrokeLine(x + s * 0.16, y + s * 0.50, x + s * 0.84, y + s * 0.50)
        gc.DrawEllipse(x + s * 0.34, y + s * 0.15, s * 0.32, s * 0.70)

    elif kind == "thesis":
        path = gc.CreatePath()
        path.MoveToPoint(x + s * 0.50, y + s * 0.18)
        path.AddLineToPoint(x + s * 0.88, y + s * 0.38)
        path.AddLineToPoint(x + s * 0.50, y + s * 0.58)
        path.AddLineToPoint(x + s * 0.12, y + s * 0.38)
        path.CloseSubpath()
        gc.DrawPath(path)
        gc.StrokeLine(x + s * 0.28, y + s * 0.48, x + s * 0.28, y + s * 0.74)
        gc.StrokeLine(x + s * 0.28, y + s * 0.74, x + s * 0.72, y + s * 0.74)
        gc.StrokeLine(x + s * 0.72, y + s * 0.48, x + s * 0.72, y + s * 0.74)


def _format_creators_full(creators: list[Creator]) -> str:
    parts: list[str] = []
    for c in creators:
        name = " ".join(p for p in (c.first_name.strip(), c.last_name.strip()) if p)
        if not name:
            continue
        if c.role and c.role != "author":
            parts.append(f"{name} ({c.role})")
        else:
            parts.append(name)
    return ", ".join(parts)


class _SurfaceCard(wx.Panel):
    """Clean rounded card matching the sidebar and notes panels."""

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


class _BadgePill(wx.Panel):
    """Colored rounded badge with optional icon (distinct colors per item type)."""

    def __init__(
        self,
        parent: wx.Window,
        label: str,
        palette: dict[str, wx.Colour],
        *,
        variant: str = "soft",
        icon: str | None = None,
        theme_mode: str = "light",
    ) -> None:
        super().__init__(parent, style=wx.FULL_REPAINT_ON_RESIZE)
        self._label = label
        self._palette = palette
        self._variant = variant
        self._icon = icon
        self._theme_mode = theme_mode

        font = self.GetFont().Bold()
        font.SetPointSize(max(8, font.GetPointSize() - 1))
        self.SetFont(font)
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.Bind(wx.EVT_PAINT, self._on_paint)

    def set_badge(
        self,
        label: str,
        *,
        variant: str | None = None,
        icon: str | None = None,
    ) -> None:
        self._label = label
        if variant is not None:
            self._variant = variant
        self._icon = icon
        self.InvalidateBestSize()
        self.SetMinSize(self.DoGetBestSize())
        if self.GetParent():
            self.GetParent().Layout()
        self.Refresh()

    def set_palette(self, palette: dict[str, wx.Colour], theme_mode: str = "light") -> None:
        self._palette = palette
        self._theme_mode = theme_mode
        self.Refresh()

    def DoGetBestSize(self) -> wx.Size:  # noqa: N802
        tw, th = self.GetTextExtent(self._label)
        icon_extra = self.FromDIP(17) if self._icon else 0
        return wx.Size(
            tw + icon_extra + self.FromDIP(18),
            max(self.FromDIP(24), th + self.FromDIP(9)),
        )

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

        if self._variant == "danger":
            bg, fg, border = p["danger_soft"], p["danger"], p["danger"]
        elif self._variant in ITEM_TYPES:
            bg, fg, border = _get_type_badge_colors(self._variant, self._theme_mode)
        else:
            bg, fg, border = p["primary_soft"], p["primary"], p["primary_soft"]

        gc = wx.GraphicsContext.Create(dc)
        if gc is not None:
            gc.SetPen(wx.Pen(border, 1))
            gc.SetBrush(wx.Brush(bg))
            gc.DrawRoundedRectangle(0.5, 0.5, max(1, w - 1), max(1, h - 1), 7)
            gc.SetFont(self.GetFont(), fg)
            tw, th = gc.GetTextExtent(self._label)
            if self._icon:
                icon_sz = float(self.FromDIP(12))
                gap = float(self.FromDIP(5))
                total_w = icon_sz + gap + tw
                start_x = (w - total_w) / 2.0
                _draw_mini_icon(gc, self._icon, start_x, (h - icon_sz) / 2.0, icon_sz, fg)
                gc.DrawText(self._label, start_x + icon_sz + gap, (h - th) / 2.0)
            else:
                gc.DrawText(self._label, (w - tw) / 2.0, (h - th) / 2.0)
            del gc
        else:
            dc.SetPen(wx.Pen(border, 1))
            dc.SetBrush(wx.Brush(bg))
            dc.DrawRoundedRectangle(0, 0, w, h, 7)
            dc.SetFont(self.GetFont())
            dc.SetTextForeground(fg)
            tw, th = dc.GetTextExtent(self._label)
            dc.DrawText(self._label, int((w - tw) / 2), int((h - th) / 2))


class _ActionChip(wx.Panel):
    """Modern rounded button with optional vector icon and comfortable sizing."""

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
        lines = self._label.splitlines() or [""]
        line_gap = self.FromDIP(1) if len(lines) > 1 else 0
        extents = [self.GetTextExtent(line) for line in lines]
        tw = max(lw for lw, _lh in extents)
        th = sum(lh for _lw, lh in extents) + line_gap * (len(lines) - 1)
        icon_extra = self.FromDIP(18) if self._icon else 0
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
        elif self._variant == "danger":
            bg = p["danger_soft"] if self._hovered else p["pill_bg"]
            fg = p["danger"]
            border = p["danger"] if self._hovered else p["pill_border"]
        else:
            bg = p["pill_hover"] if self._hovered else p["pill_bg"]
            fg = p["text"]
            border = p["pill_border"]

        lines = self._label.splitlines() or [""]
        line_gap = float(self.FromDIP(1)) if len(lines) > 1 else 0.0

        gc = wx.GraphicsContext.Create(dc)
        if gc is not None:
            gc.SetPen(wx.Pen(border, 1))
            gc.SetBrush(wx.Brush(bg))
            gc.DrawRoundedRectangle(
                0.5, 0.5, max(1, w - 1), max(1, h - 1), self._radius
            )
            gc.SetFont(self.GetFont(), fg)
            extents = [gc.GetTextExtent(line) for line in lines]
            block_w = max(lw for lw, _lh in extents)
            block_h = sum(lh for _lw, lh in extents) + line_gap * (len(lines) - 1)

            if self._icon:
                icon_sz = float(self.FromDIP(13))
                gap = float(self.FromDIP(6))
                total_w = icon_sz + gap + block_w
                start_x = (w - total_w) / 2.0
                _draw_mini_icon(gc, self._icon, start_x, (h - icon_sz) / 2.0, icon_sz, fg)
                text_x = start_x + icon_sz + gap
            else:
                text_x = (w - block_w) / 2.0

            cur_y = (h - block_h) / 2.0
            for line, (lw, lh) in zip(lines, extents):
                offset_x = 0.0 if self._icon else (block_w - lw) / 2.0
                gc.DrawText(line, text_x + offset_x, cur_y)
                cur_y += lh + line_gap
            del gc
        else:
            dc.SetPen(wx.Pen(border, 1))
            dc.SetBrush(wx.Brush(bg))
            dc.DrawRoundedRectangle(0, 0, w, h, self._radius)
            dc.SetFont(self.GetFont())
            dc.SetTextForeground(fg)
            extents = [dc.GetTextExtent(line) for line in lines]
            block_w = max(lw for lw, _lh in extents)
            block_h = sum(lh for _lw, lh in extents) + int(line_gap) * (len(lines) - 1)
            cur_y = int((h - block_h) / 2)
            for line, (lw, lh) in zip(lines, extents):
                dc.DrawText(line, int((w - lw) / 2), cur_y)
                cur_y += lh + int(line_gap)    


class _RoundedInputFrame(wx.Panel):
    """Soft rounded border container around a borderless wx.TextCtrl."""

    def __init__(
        self,
        parent: wx.Window,
        palette: dict[str, wx.Colour],
        *,
        value: str = "",
        multiline: bool = False,
        min_height: int = -1,
        padding: int = 5,
        radius: int = 7,
    ) -> None:
        super().__init__(parent, style=wx.TAB_TRAVERSAL | wx.FULL_REPAINT_ON_RESIZE)
        self._palette = palette
        self._radius = radius
        self._focused = False
        self._active = True

        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        ctrl_style = wx.BORDER_NONE | (wx.TE_MULTILINE if multiline else 0)
        self.ctrl = wx.TextCtrl(self, value=value, style=ctrl_style)
        self.ctrl.SetMinSize((self.FromDIP(30), -1))
        if min_height > 0:
            self.SetMinSize((self.FromDIP(44), min_height))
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
        if self.ctrl.IsMultiLine():
            # GTK and macOS keep the colours a text had when it was written, so
            # after a theme change the old text would keep the old background.
            self.ctrl.SetDefaultStyle(wx.TextAttr(fg, fill))
            text = self.ctrl.GetValue()
            if text:
                position = self.ctrl.GetInsertionPoint()
                self.ctrl.ChangeValue("")
                self.ctrl.ChangeValue(text)
                self.ctrl.SetInsertionPoint(position)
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

        parent_bg = (
            self.GetParent().GetBackgroundColour()
            if self.GetParent()
            else p["surface"]
        )
        dc.SetBackground(wx.Brush(parent_bg))
        dc.Clear()

        fill = p["surface"] if self._active else p["surface_alt"]
        border = p["primary"] if (self._focused and self._active) else p["border"]

        gc = wx.GraphicsContext.Create(dc)
        if gc is not None:
            gc.SetPen(wx.Pen(border, 1))
            gc.SetBrush(wx.Brush(fill))
            gc.DrawRoundedRectangle(0.5, 0.5, max(1, w - 1), max(1, h - 1), self._radius)
            del gc
        else:
            dc.SetPen(wx.Pen(border, 1))
            dc.SetBrush(wx.Brush(fill))
            dc.DrawRoundedRectangle(0, 0, w, h, self._radius)


class ItemFormPanel(wx.ScrolledWindow):
    """Scrollable right-pane panel with a read-only detail card and an Edit mode."""

    def __init__(
        self,
        parent: wx.Window,
        repo: Any,
        on_saved: Callable[[int], None] | None = None,
        on_open_pdf: Callable[[], None] | None = None,
        on_delete: Callable[[], None] | None = None,
        on_restore: Callable[[], None] | None = None,
        on_permanent_delete: Callable[[], None] | None = None,
        on_add_pdf: Callable[[], None] | None = None,
        on_replace_pdf: Callable[[], None] | None = None,
        on_remove_pdf: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(parent, style=wx.VSCROLL | wx.HSCROLL | wx.BORDER_NONE)
        self.repo = repo
        self.on_saved = on_saved
        self.on_open_pdf = on_open_pdf
        self.on_delete = on_delete
        self.on_restore = on_restore
        self.on_permanent_delete = on_permanent_delete
        self.on_add_pdf = on_add_pdf
        self.on_replace_pdf = on_replace_pdf
        self.on_remove_pdf = on_remove_pdf

        self._theme_mode: str = _default_theme_mode()
        self._palette = _get_palette(self._theme_mode)

        self._current_item: Item | None = None
        self._read_only: bool = False
        self._editing: bool = False
        self._loading: bool = False
        self._dirty: bool = False
        self._last_wrap_width: int = -1
        self._empty_message: str = "Select an item to view its details."

        self._creator_rows: list[
            tuple[wx.BoxSizer, wx.Choice, wx.TextCtrl, wx.TextCtrl, _ActionChip]
        ] = []
        self._creator_row_panels: list[tuple[wx.Panel, _RoundedInputFrame, _RoundedInputFrame]] = []
        self._field_widgets: dict[str, tuple[wx.StaticText, wx.TextCtrl]] = {}
        self._field_rows: dict[str, wx.Panel] = {}
        self._input_frames: list[_RoundedInputFrame] = []
        self._field_labels: list[wx.StaticText] = []
        self._section_labels: list[wx.StaticText] = []
        self._dividers: list[wx.Panel] = []
        self._open_buttons: dict[str, _ActionChip] = {}
        self._view_meta_wrappable: list[tuple[wx.StaticText, str]] = []

        self.SetBackgroundColour(self._palette["bg"])
        self.SetScrollRate(10, 12)
        self._build_ui()
        self.Bind(wx.EVT_SIZE, self._on_size)
        self.set_item(None)

    # --- UI construction ---------------------------------------------------

    def _build_ui(self) -> None:
        p = self._palette
        self._root = wx.BoxSizer(wx.VERTICAL)

        # 1) Empty / multi-selection card
        self._empty_card = _SurfaceCard(self, p)
        empty_sizer = wx.BoxSizer(wx.VERTICAL)
        self._empty_label = wx.StaticText(
            self._empty_card, label="Select an item to view its details."
        )
        self._empty_label.SetForegroundColour(p["muted"])
        empty_sizer.Add(self._empty_label, 0, wx.EXPAND | wx.ALL, 16)
        self._empty_card.SetSizer(empty_sizer)
        self._root.Add(self._empty_card, 0, wx.EXPAND | wx.ALL, 10)

        # 2) Read-only View Card (prevents accidental edits while browsing)
        self._view_card = self._build_view_card()
        self._root.Add(self._view_card, 0, wx.EXPAND | wx.ALL, 10)

        # 3) Edit Form Card (opened via Edit button or New Item)
        self._form_panel = self._build_edit_card()
        self._root.Add(self._form_panel, 0, wx.EXPAND | wx.ALL, 10)

        self.SetSizer(self._root)

    def _build_view_card(self) -> _SurfaceCard:
        p = self._palette
        card = _SurfaceCard(self, p)
        sizer = wx.BoxSizer(wx.VERTICAL)

        # Top row: Distinct colored Type badge + Trash badge
        top_row = wx.BoxSizer(wx.HORIZONTAL)
        self._view_type_badge = _BadgePill(
            card,
            "Journal Article",
            p,
            variant="journalArticle",
            icon="journalArticle",
            theme_mode=self._theme_mode,
        )
        self._view_trash_badge = _BadgePill(
            card, "In Trash", p, variant="danger", theme_mode=self._theme_mode
        )
        self._view_trash_badge.Hide()
        top_row.Add(self._view_type_badge, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        top_row.Add(self._view_trash_badge, 0, wx.ALIGN_CENTER_VERTICAL)
        top_row.AddStretchSpacer(1)
        sizer.Add(top_row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 14)

        # Title
        self._view_title = wx.StaticText(card, label="")
        title_font = self._view_title.GetFont().Bold()
        title_font.SetPointSize(title_font.GetPointSize() + 2)
        self._view_title.SetFont(title_font)
        self._view_title.SetForegroundColour(p["text"])
        sizer.Add(self._view_title, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 14)

        # Creators subtitle
        self._view_creators = wx.StaticText(card, label="")
        self._view_creators.SetForegroundColour(p["muted"])
        sizer.Add(self._view_creators, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 6)

        # Comfortable action buttons (Open PDF / Edit / Delete or Restore)
        action_row = wx.BoxSizer(wx.HORIZONTAL)
        self._btn_view_open_pdf = _ActionChip(
            card,
            "Open PDF",
            p,
            variant="primary",
            icon="pdf",
            pad_x=14,
            pad_y=7,
            min_height=34,
            font_delta=0,
        )
        self._btn_view_edit = _ActionChip(
            card,
            "Edit",
            p,
            variant="soft",
            icon="edit",
            pad_x=14,
            pad_y=7,
            min_height=34,
            font_delta=0,
            bold=True,
        )
        self._btn_view_delete = _ActionChip(
            card,
            "Delete",
            p,
            variant="danger",
            icon="trash",
            pad_x=14,
            pad_y=7,
            min_height=34,
            font_delta=0,
            bold=True,
        )
        self._btn_view_restore = _ActionChip(
            card,
            "Restore",
            p,
            variant="primary",
            icon="restore",
            pad_x=11,
            pad_y=5,
            min_height=32,
            font_delta=-1,
        )
        self._btn_view_perm_delete = _ActionChip(
         card,
         "Delete\nPermanently",
         p,
         variant="danger",
         icon="trash",
         pad_x=10,
         pad_y=4,
         min_height=32,
         font_delta=-1,
         bold=True,
        )

        self._btn_view_perm_delete.Bind(wx.EVT_BUTTON, self._on_view_perm_delete)
        self._btn_view_open_pdf.Bind(wx.EVT_BUTTON, self._on_view_open_pdf)
        self._btn_view_edit.Bind(wx.EVT_BUTTON, self._on_enter_edit_mode)
        self._btn_view_delete.Bind(wx.EVT_BUTTON, self._on_view_delete)
        self._btn_view_restore.Bind(wx.EVT_BUTTON, self._on_view_restore)

        action_row.Add(self._btn_view_open_pdf, 0, wx.RIGHT, 8)
        action_row.Add(self._btn_view_edit, 0, wx.RIGHT, 8)
        action_row.Add(self._btn_view_delete, 0, wx.RIGHT, 8)
        action_row.Add(self._btn_view_restore, 0, wx.EXPAND | wx.RIGHT, 8)
        action_row.Add(self._btn_view_perm_delete, 0, wx.EXPAND)
        sizer.Add(action_row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 14)

        # Divider
        self._view_div1 = wx.Panel(card, size=(-1, 1))
        self._view_div1.SetBackgroundColour(p["divider"])
        self._dividers.append(self._view_div1)
        sizer.Add(self._view_div1, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP | wx.BOTTOM, 14)

        # Dynamic metadata rows (only non-empty fields are shown)
        self._view_meta_sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self._view_meta_sizer, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 14)

        # Abstract block
        self._view_abstract_panel = wx.Panel(card)
        self._view_abstract_panel.SetBackgroundColour(p["surface"])
        abs_sizer = wx.BoxSizer(wx.VERTICAL)
        self._view_abs_div = wx.Panel(self._view_abstract_panel, size=(-1, 1))
        self._view_abs_div.SetBackgroundColour(p["divider"])
        self._dividers.append(self._view_abs_div)
        self._view_abs_heading = wx.StaticText(self._view_abstract_panel, label="Abstract")
        self._view_abs_heading.SetFont(self._view_abs_heading.GetFont().Bold())
        self._view_abs_heading.SetForegroundColour(p["text"])
        self._view_abs_text = wx.StaticText(self._view_abstract_panel, label="")
        self._view_abs_text.SetForegroundColour(p["text"])
        abs_sizer.Add(self._view_abs_div, 0, wx.EXPAND | wx.TOP | wx.BOTTOM, 10)
        abs_sizer.Add(self._view_abs_heading, 0, wx.BOTTOM, 4)
        abs_sizer.Add(self._view_abs_text, 0, wx.EXPAND)
        self._view_abstract_panel.SetSizer(abs_sizer)
        sizer.Add(self._view_abstract_panel, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 14)

        # Extra block
        self._view_extra_panel = wx.Panel(card)
        self._view_extra_panel.SetBackgroundColour(p["surface"])
        ext_sizer = wx.BoxSizer(wx.VERTICAL)
        self._view_ext_div = wx.Panel(self._view_extra_panel, size=(-1, 1))
        self._view_ext_div.SetBackgroundColour(p["divider"])
        self._dividers.append(self._view_ext_div)
        self._view_ext_heading = wx.StaticText(self._view_extra_panel, label="Extra")
        self._view_ext_heading.SetFont(self._view_ext_heading.GetFont().Bold())
        self._view_ext_heading.SetForegroundColour(p["text"])
        self._view_ext_text = wx.StaticText(self._view_extra_panel, label="")
        self._view_ext_text.SetForegroundColour(p["muted"])
        ext_sizer.Add(self._view_ext_div, 0, wx.EXPAND | wx.TOP | wx.BOTTOM, 10)
        ext_sizer.Add(self._view_ext_heading, 0, wx.BOTTOM, 4)
        ext_sizer.Add(self._view_ext_text, 0, wx.EXPAND)
        self._view_extra_panel.SetSizer(ext_sizer)
        sizer.Add(self._view_extra_panel, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 14)

        sizer.AddSpacer(14)
        card.SetSizer(sizer)
        return card

    def _build_edit_card(self) -> _SurfaceCard:
        p = self._palette
        card = _SurfaceCard(self, p)
        form_sizer = wx.BoxSizer(wx.VERTICAL)

        # Card header
        header_row = wx.BoxSizer(wx.HORIZONTAL)
        self._header_title = wx.StaticText(card, label="Edit Item")
        title_font = self._header_title.GetFont().Bold()
        title_font.SetPointSize(title_font.GetPointSize() + 1)
        self._header_title.SetFont(title_font)
        self._header_title.SetForegroundColour(p["text"])
        self._section_labels.append(self._header_title)
        header_row.Add(self._header_title, 1, wx.ALIGN_CENTER_VERTICAL)
        form_sizer.Add(header_row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 12)

        self._fields_sizer = wx.BoxSizer(wx.VERTICAL)
        label_w = self.FromDIP(112)

        def make_field_label(parent_win: wx.Window, text: str) -> wx.StaticText:
            lbl = wx.StaticText(parent_win, label=text, size=(label_w, -1))
            lbl.SetForegroundColour(p["muted"])
            font = lbl.GetFont()
            font.SetPointSize(max(8, font.GetPointSize() - 1))
            lbl.SetFont(font)
            self._field_labels.append(lbl)
            return lbl

        # Core field: Item Type
        type_row = wx.BoxSizer(wx.HORIZONTAL)
        type_row.Add(make_field_label(card, "Item Type"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        self._type_choice = wx.Choice(
            card, choices=[ITEM_TYPE_LABELS[t] for t in ITEM_TYPES]
        )
        self._type_choice.SetMinSize((self.FromDIP(80), -1))
        self._type_choice.SetBackgroundColour(p["surface"])
        self._type_choice.SetForegroundColour(p["text"])
        self._type_choice.Bind(wx.EVT_CHOICE, self._on_type_changed)
        type_row.Add(self._type_choice, 1, wx.EXPAND)
        self._fields_sizer.Add(type_row, 0, wx.EXPAND | wx.BOTTOM, 6)

        # Core field: Title
        title_row = wx.BoxSizer(wx.HORIZONTAL)
        title_row.Add(make_field_label(card, "Title"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        self._title_frame = _RoundedInputFrame(card, p)
        self._title_ctrl = self._title_frame.ctrl
        self._title_ctrl.SetHint("Required")
        self._title_ctrl.Bind(wx.EVT_TEXT, self._on_field_edited)
        self._input_frames.append(self._title_frame)
        title_row.Add(self._title_frame, 1, wx.EXPAND)
        self._fields_sizer.Add(title_row, 0, wx.EXPAND | wx.BOTTOM, 6)

        # Core field: Date
        date_row = wx.BoxSizer(wx.HORIZONTAL)
        date_row.Add(make_field_label(card, "Date"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        self._date_frame = _RoundedInputFrame(card, p)
        self._date_ctrl = self._date_frame.ctrl
        self._date_ctrl.SetHint("e.g., 2024 or 2024-05-12")
        self._date_ctrl.Bind(wx.EVT_TEXT, self._on_field_edited)
        self._input_frames.append(self._date_frame)
        date_row.Add(self._date_frame, 1, wx.EXPAND)
        self._fields_sizer.Add(date_row, 0, wx.EXPAND | wx.BOTTOM, 6)

        # Optional type-dependent fields (collapsible rows)
        for field_name, label_text in ALL_OPTIONAL_FIELDS:
            row_panel = wx.Panel(card)
            row_panel.SetBackgroundColour(p["surface"])
            row_sizer = wx.BoxSizer(wx.HORIZONTAL)

            lbl = make_field_label(row_panel, label_text)
            frame = _RoundedInputFrame(row_panel, p)
            ctrl = frame.ctrl
            hint = FIELD_HINTS.get(field_name)
            if hint:
                ctrl.SetHint(hint)
            ctrl.Bind(wx.EVT_TEXT, self._on_field_edited)

            self._field_widgets[field_name] = (lbl, ctrl)
            self._field_rows[field_name] = row_panel
            self._input_frames.append(frame)

            row_sizer.Add(lbl, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
            row_sizer.Add(frame, 1, wx.EXPAND)

            if field_name in ("url", "doi"):
                open_btn = _ActionChip(
                    row_panel,
                    "Open",
                    p,
                    variant="soft",
                    icon="external",
                    pad_x=9,
                    pad_y=4,
                    font_delta=-1,
                )
                open_btn.SetToolTip(f"Open {field_name.upper()} in browser")
                open_btn.Bind(
                    wx.EVT_BUTTON,
                    lambda _e, fn=field_name: self._on_open_external(fn),
                )
                self._open_buttons[field_name] = open_btn
                row_sizer.Add(open_btn, 0, wx.LEFT | wx.ALIGN_CENTER_VERTICAL, 6)

            row_panel.SetSizer(row_sizer)
            self._fields_sizer.Add(row_panel, 0, wx.EXPAND | wx.BOTTOM, 6)

        form_sizer.Add(self._fields_sizer, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 12)

        def add_divider() -> None:
            div = wx.Panel(card, size=(-1, 1))
            div.SetBackgroundColour(p["divider"])
            self._dividers.append(div)
            form_sizer.Add(div, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP | wx.BOTTOM, 10)

        def make_section_label(text: str) -> wx.StaticText:
            lbl = wx.StaticText(card, label=text)
            lbl.SetFont(lbl.GetFont().Bold())
            lbl.SetForegroundColour(p["text"])
            self._section_labels.append(lbl)
            return lbl

        # Creators section
        add_divider()
        creators_header = wx.BoxSizer(wx.HORIZONTAL)
        creators_header.Add(make_section_label("Creators"), 1, wx.ALIGN_CENTER_VERTICAL)
        self._add_creator_btn = _ActionChip(
            card,
            "Add",
            p,
            variant="soft",
            icon="plus",
            pad_x=10,
            pad_y=4,
            font_delta=-1,
            bold=True,
        )
        self._add_creator_btn.Bind(wx.EVT_BUTTON, lambda _e: self._add_creator_row())
        creators_header.Add(self._add_creator_btn, 0, wx.ALIGN_CENTER_VERTICAL)
        form_sizer.Add(creators_header, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 12)

        self._creators_sizer = wx.BoxSizer(wx.VERTICAL)
        form_sizer.Add(self._creators_sizer, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 12)

        # Abstract & Extra
        add_divider()
        form_sizer.Add(make_section_label("Abstract"), 0, wx.LEFT | wx.RIGHT, 12)
        form_sizer.AddSpacer(6)
        self._abstract_frame = _RoundedInputFrame(
            card, p, multiline=True, min_height=self.FromDIP(78), padding=6
        )
        self._abstract_ctrl = self._abstract_frame.ctrl
        self._abstract_ctrl.Bind(wx.EVT_TEXT, self._on_field_edited)
        self._input_frames.append(self._abstract_frame)
        form_sizer.Add(self._abstract_frame, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)

        form_sizer.Add(make_section_label("Extra"), 0, wx.LEFT | wx.RIGHT, 12)
        form_sizer.AddSpacer(6)
        self._extra_frame = _RoundedInputFrame(
            card, p, multiline=True, min_height=self.FromDIP(56), padding=6
        )
        self._extra_ctrl = self._extra_frame.ctrl
        self._extra_ctrl.Bind(wx.EVT_TEXT, self._on_field_edited)
        self._input_frames.append(self._extra_frame)
        form_sizer.Add(self._extra_frame, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 12)

        # Action footer
        add_divider()
        btn_row = wx.BoxSizer(wx.HORIZONTAL)
        self._status_label = wx.StaticText(
            card, label="", style=wx.ST_ELLIPSIZE_END | wx.ST_NO_AUTORESIZE
        )
        self._status_label.SetMinSize((0, -1))
        status_font = self._status_label.GetFont()
        status_font.SetPointSize(max(8, status_font.GetPointSize() - 1))
        self._status_label.SetFont(status_font)
        self._status_label.SetForegroundColour(p["muted"])

        self._reset_btn = _ActionChip(
            card, "Cancel", p, variant="neutral", pad_x=14, pad_y=7, min_height=34
        )
        self._reset_btn.Bind(wx.EVT_BUTTON, self._on_reset)
        self._save_btn = _ActionChip(
            card, "Save Changes", p, variant="primary", pad_x=15, pad_y=7, min_height=34
        )
        self._save_btn.Bind(wx.EVT_BUTTON, self._on_save)

        btn_row.Add(self._status_label, 1, wx.ALIGN_CENTER_VERTICAL)
        btn_row.Add(self._reset_btn, 0, wx.RIGHT | wx.ALIGN_CENTER_VERTICAL, 8)
        btn_row.Add(self._save_btn, 0, wx.ALIGN_CENTER_VERTICAL)
        form_sizer.Add(btn_row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)

        card.SetSizer(form_sizer)
        return card

    # --- Theme & wrapping --------------------------------------------------

    def apply_theme(self, mode: str = "light") -> None:
        """Switch between 'light' and 'dark' palettes matching Task 3 panels."""
        self._theme_mode = mode
        p = _get_palette(mode)
        self._palette = p

        self.SetBackgroundColour(p["bg"])
        self._empty_card.set_palette(p)
        self._empty_label.SetForegroundColour(p["muted"])

        # View card
        self._view_card.set_palette(p)
        self._view_type_badge.set_palette(p, theme_mode=mode)
        self._view_trash_badge.set_palette(p, theme_mode=mode)
        self._view_title.SetForegroundColour(p["text"])
        self._view_creators.SetForegroundColour(p["muted"])
        for btn in (
            self._btn_view_open_pdf,
            self._btn_view_edit,
            self._btn_view_delete,
            self._btn_view_restore,
            self._btn_view_perm_delete,
        ):
            btn.set_palette(p)
        self._view_abstract_panel.SetBackgroundColour(p["surface"])
        self._view_abs_heading.SetForegroundColour(p["text"])
        self._view_abs_text.SetForegroundColour(p["text"])
        self._view_extra_panel.SetBackgroundColour(p["surface"])
        self._view_ext_heading.SetForegroundColour(p["text"])
        self._view_ext_text.SetForegroundColour(p["muted"])

        # Edit card
        self._form_panel.set_palette(p)
        self._type_choice.SetBackgroundColour(p["surface"])
        self._type_choice.SetForegroundColour(p["text"])
        for lbl in self._section_labels:
            lbl.SetForegroundColour(p["text"])
        for lbl in self._field_labels:
            lbl.SetForegroundColour(p["muted"])
        self._status_label.SetForegroundColour(p["muted"])
        for div in self._dividers:
            div.SetBackgroundColour(p["divider"])
        for row_panel in self._field_rows.values():
            row_panel.SetBackgroundColour(p["surface"])
        for frame in self._input_frames:
            frame.set_palette(p)
        for btn in (self._add_creator_btn, self._save_btn, self._reset_btn):
            btn.set_palette(p)
        for open_btn in self._open_buttons.values():
            open_btn.set_palette(p)

        for row_panel, last_frame, first_frame in self._creator_row_panels:
            row_panel.SetBackgroundColour(p["surface"])
            last_frame.set_palette(p)
            first_frame.set_palette(p)
        for _sizer, role, _last, _first, rm_btn in self._creator_rows:
            role.SetBackgroundColour(p["surface"])
            role.SetForegroundColour(p["text"])
            rm_btn.set_palette(p)

        if self._current_item is not None:
            self._populate_view_card(self._current_item)
        self.Refresh()

    def _on_size(self, event: wx.SizeEvent) -> None:
        event.Skip()
        w = self.GetClientSize().width
        if w > 80 and abs(w - self._last_wrap_width) > 4:
            self._last_wrap_width = w
            wx.CallAfter(self._rewrap_empty_text)
            wx.CallAfter(self._rewrap_view_texts)
            wx.CallAfter(self._refresh_edit_scroll)

    def _refresh_edit_scroll(self) -> None:
        if self and self._form_panel.IsShown():
            self._form_panel.Layout()
            self.Layout()
            self.FitInside()

    def _rewrap_empty_text(self) -> None:
        if not self or not self._empty_card.IsShown():
            return
        avail = self.GetClientSize().width
        max_w = (
            max(self.FromDIP(160), avail - self.FromDIP(56))
            if avail > 80
            else self.FromDIP(240)
        )
        self._empty_label.SetLabel(self._empty_message)
        self._empty_label.Wrap(max_w)
        self._empty_card.Layout()
        self._empty_card.Refresh()
        self.Layout()
        self.FitInside()
    
    def _rewrap_view_texts(self) -> None:
        if not self or self._current_item is None or not self._view_card.IsShown():
            return
        max_w = max(140, self.GetClientSize().width - self.FromDIP(56))
        self._view_title.SetLabel(self._current_item.title or "(Untitled)")
        self._view_title.Wrap(max_w)

        creators_str = _format_creators_full(self._current_item.creators)
        self._view_creators.SetLabel(creators_str)
        if creators_str:
            self._view_creators.Wrap(max_w)

        meta_val_w = max(90, max_w - self.FromDIP(116))
        for lbl, raw_text in self._view_meta_wrappable:
            if lbl:
                lbl.SetLabel(raw_text)
                lbl.Wrap(meta_val_w)

        if self._current_item.abstract.strip():
            self._view_abs_text.SetLabel(self._current_item.abstract.strip())
            self._view_abs_text.Wrap(max_w)
        if self._current_item.extra.strip():
            self._view_ext_text.SetLabel(self._current_item.extra.strip())
            self._view_ext_text.Wrap(max_w)

        self._view_card.Layout()
        self.Layout()
        self.FitInside()

    # --- Public state API --------------------------------------------------

    def is_editing(self) -> bool:
        """True while the edit form (existing item or new draft) is open."""
        return self._editing

    def set_empty_message(self, message: str) -> None:
        """Customize placeholder text (e.g., when multiple items are selected)."""
        self._empty_message = message
        self._rewrap_empty_text()

    def set_item(self, item: Item | None, read_only: bool = False) -> None:
        """Load an Item into view mode (or edit mode for unsaved new drafts)."""
        self._current_item = item
        self._read_only = read_only
        self._loading = True
        self._dirty = False

        self.Freeze()
        try:
            if item is None:
                self._editing = False
                self._empty_message = "Select an item to view its details."
                self._empty_card.Show()
                self._view_card.Hide()
                self._form_panel.Hide()
                self._status_label.SetLabel("")
                self._rewrap_empty_text()
                return

            self._empty_card.Hide()

            # Populate edit controls (keeps tests & quick Edit switching seamless)
            type_idx = ITEM_TYPES.index(item.item_type) if item.item_type in ITEM_TYPES else 0
            self._type_choice.SetSelection(type_idx)
            self._title_ctrl.ChangeValue(item.title)
            self._date_ctrl.ChangeValue(item.date)

            for field_name, (_lbl, ctrl) in self._field_widgets.items():
                ctrl.ChangeValue(getattr(item, field_name, "") or "")

            self._abstract_ctrl.ChangeValue(item.abstract)
            self._extra_ctrl.ChangeValue(item.extra)

            self._clear_creator_rows()
            for creator in item.creators:
                self._add_creator_row(creator, relayout=False)

            self._update_visible_fields(ITEM_TYPES[type_idx])
            self._set_controls_enabled(not read_only)
            self._update_open_buttons()

            # New unsaved item opens straight in Edit mode; existing items open safely in View mode
            is_new_draft = item.id is None
            self._header_title.SetLabel("New Item" if is_new_draft else "Edit Item")
            self._status_label.SetLabel("Read-only (Trash)" if read_only else "")

            self._populate_view_card(item)
            self._set_mode(editing=is_new_draft and not read_only)
            self.Scroll(0, 0)
        finally:
            self._loading = False
            self.Thaw()

    def focus_title(self) -> None:
        """Switch to edit mode (if allowed) and focus the title field."""
        if self._current_item is not None and not self._read_only and not self._editing:
            self._set_mode(editing=True)
        self._title_ctrl.SetFocus()
        self._title_ctrl.SelectAll()

    def _set_mode(self, editing: bool) -> None:
        self._editing = editing
        self._view_card.Show(not editing)
        self._form_panel.Show(editing)
        if not editing:
            self._rewrap_view_texts()
        self.Layout()
        self.FitInside()

    # --- View card rendering & actions -------------------------------------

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

    def _list_pdf_names(self, item: Item) -> list[str]:
        if item.id is None or not hasattr(self.repo, "list_attachments"):
            return []
        try:
            attachments = self.repo.list_attachments(item.id)
            return [
                Path(str(getattr(att, "file_path", ""))).name
                for att in attachments
                if getattr(att, "mime_type", "") == "application/pdf"
                or str(getattr(att, "file_path", "")).lower().endswith(".pdf")
            ]
        except Exception:
            return []

    def _populate_view_card(self, item: Item) -> None:
        p = self._palette
        type_label = ITEM_TYPE_LABELS.get(item.item_type, item.item_type)
        badge_variant = item.item_type if item.item_type in ITEM_TYPES else "soft"
        badge_icon = item.item_type if item.item_type in ITEM_TYPES else None
        self._view_type_badge.set_badge(
            type_label, variant=badge_variant, icon=badge_icon
        )
        self._view_trash_badge.Show(self._read_only)

        self._view_title.SetLabel(item.title or "(Untitled)")
        creators_str = _format_creators_full(item.creators)
        self._view_creators.SetLabel(creators_str)
        self._view_creators.Show(bool(creators_str))

        # Action button visibility
        has_pdf = self._item_has_pdf(item)
        if self._read_only:
            self._btn_view_open_pdf.Hide()
            self._btn_view_edit.Hide()
            self._btn_view_delete.Hide()
            self._btn_view_restore.Show(self.on_restore is not None)
            self._btn_view_perm_delete.Show(self.on_permanent_delete is not None)
        else:
            self._view_has_pdf = has_pdf
            pdf_action = self.on_open_pdf if has_pdf else self.on_add_pdf
            self._btn_view_open_pdf.Show(pdf_action is not None)
            self._btn_view_open_pdf.SetLabel("Open PDF" if has_pdf else "Add PDF")
            self._btn_view_open_pdf.SetToolTip(
                "Open attached PDF" if has_pdf else "Add a PDF to this item"
            )
            self._btn_view_edit.Show(True)
            self._btn_view_delete.Show(self.on_delete is not None)
            self._btn_view_restore.Hide()
            self._btn_view_perm_delete.Hide()

        # Metadata key-value rows (only filled fields)
        self._view_meta_sizer.Clear(delete_windows=True)
        self._view_meta_wrappable = []
        visible_fields = TYPE_FIELDS.get(item.item_type, set())
        rows_data: list[tuple[str, str, str | None]] = []
        if item.date.strip():
            rows_data.append(("Date", item.date.strip(), None))
        for field_name, label_text in ALL_OPTIONAL_FIELDS:
            if field_name not in visible_fields:
                continue
            val = (getattr(item, field_name, "") or "").strip()
            if val:
                link_kind = field_name if field_name in ("url", "doi") else None
                rows_data.append((label_text, val, link_kind))

        pdf_names = self._list_pdf_names(item)
        label_w = self.FromDIP(108)
        if not rows_data and not pdf_names:
            empty_meta = wx.StaticText(
                self._view_card, label="No additional metadata. Click Edit to add details."
            )
            empty_meta.SetForegroundColour(p["muted"])
            font = empty_meta.GetFont()
            font.SetPointSize(max(8, font.GetPointSize() - 1))
            empty_meta.SetFont(font)
            self._view_meta_sizer.Add(empty_meta, 0, wx.BOTTOM, 4)
        else:
            for label_text, value_text, link_kind in rows_data:
                row_panel = wx.Panel(self._view_card)
                row_panel.SetBackgroundColour(p["surface"])
                row_sizer = wx.BoxSizer(wx.HORIZONTAL)

                k_lbl = wx.StaticText(row_panel, label=label_text, size=(label_w, -1))
                k_lbl.SetForegroundColour(p["muted"])
                k_font = k_lbl.GetFont()
                k_font.SetPointSize(max(8, k_font.GetPointSize() - 1))
                k_lbl.SetFont(k_font)

                if link_kind is not None:
                    v_lbl = wx.StaticText(
                        row_panel,
                        label=value_text,
                        style=wx.ST_ELLIPSIZE_END | wx.ST_NO_AUTORESIZE,
                    )
                    v_lbl.SetMinSize((self.FromDIP(40), -1))
                    v_lbl.SetToolTip(value_text)
                else:
                    v_lbl = wx.StaticText(row_panel, label=value_text)
                    self._view_meta_wrappable.append((v_lbl, value_text))
                v_lbl.SetForegroundColour(p["text"])

                row_sizer.Add(k_lbl, 0, wx.ALIGN_TOP | wx.RIGHT, 8)
                row_sizer.Add(v_lbl, 1, wx.ALIGN_TOP)

                if link_kind is not None:
                    open_chip = _ActionChip(
                        row_panel,
                        "Open",
                        p,
                        variant="soft",
                        icon="external",
                        pad_x=9,
                        pad_y=3,
                        font_delta=-1,
                    )
                    open_chip.Bind(
                        wx.EVT_BUTTON,
                        lambda _e, raw=value_text, kind=link_kind: self._open_link(kind, raw),
                    )
                    row_sizer.Add(open_chip, 0, wx.LEFT | wx.ALIGN_CENTER_VERTICAL, 6)

                row_panel.SetSizer(row_sizer)
                self._view_meta_sizer.Add(row_panel, 0, wx.EXPAND | wx.BOTTOM, 6)

            if pdf_names:
                pdf_row = wx.Panel(self._view_card)
                pdf_row.SetBackgroundColour(p["surface"])
                pdf_sizer = wx.BoxSizer(wx.HORIZONTAL)

                k_lbl = wx.StaticText(
                    pdf_row,
                    label="PDF" if len(pdf_names) == 1 else "PDFs",
                    size=(label_w, -1),
                )
                k_lbl.SetForegroundColour(p["muted"])
                k_font = k_lbl.GetFont()
                k_font.SetPointSize(max(8, k_font.GetPointSize() - 1))
                k_lbl.SetFont(k_font)

                summary = (
                    pdf_names[0]
                    if len(pdf_names) == 1
                    else f"{pdf_names[0]} (+{len(pdf_names) - 1} more)"
                )
                v_lbl = wx.StaticText(
                    pdf_row,
                    label=summary,
                    style=wx.ST_ELLIPSIZE_END | wx.ST_NO_AUTORESIZE,
                )
                v_lbl.SetMinSize((self.FromDIP(40), -1))
                v_lbl.SetForegroundColour(p["text"])
                v_lbl.SetToolTip("\n".join(pdf_names))

                pdf_sizer.Add(k_lbl, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
                pdf_sizer.Add(v_lbl, 1, wx.ALIGN_CENTER_VERTICAL)

                if not self._read_only and self.on_replace_pdf is not None:
                    replace_chip = _ActionChip(
                        pdf_row,
                        "Replace",
                        p,
                        variant="soft",
                        pad_x=8,
                        pad_y=3,
                        font_delta=-1,
                    )
                    replace_chip.SetToolTip("Replace attached PDF")
                    replace_chip.Bind(
                        wx.EVT_BUTTON, lambda _e: self.on_replace_pdf()
                    )
                    pdf_sizer.Add(
                        replace_chip, 0, wx.LEFT | wx.ALIGN_CENTER_VERTICAL, 6
                    )

                if not self._read_only and self.on_remove_pdf is not None:
                    remove_chip = _ActionChip(
                        pdf_row,
                        "×",
                        p,
                        variant="danger",
                        pad_x=7,
                        pad_y=3,
                        font_delta=-1,
                    )
                    remove_chip.SetToolTip("Remove attached PDF")
                    remove_chip.Bind(
                        wx.EVT_BUTTON, lambda _e: self.on_remove_pdf()
                    )
                    pdf_sizer.Add(
                        remove_chip, 0, wx.LEFT | wx.ALIGN_CENTER_VERTICAL, 4
                    )

                pdf_row.SetSizer(pdf_sizer)
                self._view_meta_sizer.Add(pdf_row, 0, wx.EXPAND | wx.BOTTOM, 6)

        # Abstract & Extra
        has_abstract = bool(item.abstract.strip())
        self._view_abstract_panel.Show(has_abstract)
        if has_abstract:
            self._view_abs_text.SetLabel(item.abstract.strip())

        has_extra = bool(item.extra.strip())
        self._view_extra_panel.Show(has_extra)
        if has_extra:
            self._view_ext_text.SetLabel(item.extra.strip())

        self._view_card.Layout()

    def _on_enter_edit_mode(self, _event: wx.Event) -> None:
        if self._read_only or self._current_item is None:
            return
        self._dirty = False
        self._status_label.SetLabel("")
        self._set_mode(editing=True)
        self._title_ctrl.SetFocus()
        self._title_ctrl.SetInsertionPointEnd()

    def _on_view_open_pdf(self, _event: wx.Event) -> None:
        action = self.on_open_pdf if self._view_has_pdf else self.on_add_pdf
        if action is not None:
            action()

    def _on_view_delete(self, _event: wx.Event) -> None:
        if self.on_delete is not None:
            self.on_delete()

    def _on_view_restore(self, _event: wx.Event) -> None:
        if self.on_restore is not None:
            self.on_restore()

    def _on_view_perm_delete(self, _event: wx.Event) -> None:
     if self.on_permanent_delete is not None:
         self.on_permanent_delete()

    # --- Edit form internals -----------------------------------------------

    def _set_controls_enabled(self, enabled: bool) -> None:
        self._type_choice.Enable(enabled)
        self._title_ctrl.Enable(enabled)
        self._date_ctrl.Enable(enabled)
        self._abstract_ctrl.Enable(enabled)
        self._extra_ctrl.Enable(enabled)
        self._add_creator_btn.Enable(enabled)
        self._save_btn.Enable(enabled)
        self._reset_btn.Enable(enabled)
        for frame in self._input_frames:
            frame.set_active_style(enabled)
        for _lbl, ctrl in self._field_widgets.values():
            ctrl.Enable(enabled)
        for _sizer, role, last, first, rm_btn in self._creator_rows:
            role.Enable(enabled)
            last.Enable(enabled)
            first.Enable(enabled)
            rm_btn.Enable(enabled)
        for _row_panel, last_frame, first_frame in self._creator_row_panels:
            last_frame.set_active_style(enabled)
            first_frame.set_active_style(enabled)

    def _update_open_buttons(self) -> None:
        for field_name, btn in self._open_buttons.items():
            _lbl, ctrl = self._field_widgets[field_name]
            btn.Enable(bool(ctrl.GetValue().strip()))

    def _on_field_edited(self, _event: wx.Event) -> None:
        if self._loading:
            return
        self._update_open_buttons()
        if not self._read_only and self._current_item is not None:
            self._dirty = True
            self._status_label.SetLabel("Unsaved changes...")

    def _open_link(self, field_name: str, raw: str) -> None:
        raw = raw.strip()
        if not raw:
            return
        if field_name == "doi":
            cleaned = raw
            for prefix in ("https://doi.org/", "http://doi.org/", "doi:", "DOI:"):
                if cleaned.startswith(prefix):
                    cleaned = cleaned[len(prefix) :].strip()
            target = f"https://doi.org/{cleaned}"
        else:
            target = raw if raw.startswith(("http://", "https://")) else f"https://{raw}"
        webbrowser.open(target)

    def _on_open_external(self, field_name: str) -> None:
        _lbl, ctrl = self._field_widgets[field_name]
        self._open_link(field_name, ctrl.GetValue())

    def _update_visible_fields(self, item_type: str) -> None:
        visible = TYPE_FIELDS.get(item_type, set())
        for field_name, (lbl, ctrl) in self._field_widgets.items():
            show = field_name in visible
            lbl.Show(show)
            ctrl.Show(show)
            self._field_rows[field_name].Show(show)
            if field_name == "publication":
                lbl.SetLabel(PUBLICATION_LABELS.get(item_type, "Publication / Website"))
        self._form_panel.Layout()
        self.Layout()
        self.FitInside()

    def _on_type_changed(self, _event: wx.CommandEvent) -> None:
        idx = self._type_choice.GetSelection()
        if idx != wx.NOT_FOUND:
            self._update_visible_fields(ITEM_TYPES[idx])
            if not self._loading and not self._read_only and self._current_item is not None:
                self._dirty = True
                self._status_label.SetLabel("Unsaved changes...")

    def _clear_creator_rows(self) -> None:
        self._creators_sizer.Clear(delete_windows=True)
        self._creator_rows.clear()
        self._creator_row_panels.clear()

    def _add_creator_row(
        self,
        creator: Creator | None = None,
        relayout: bool = True,
    ) -> None:
        p = self._palette
        row_panel = wx.Panel(self._form_panel)
        row_panel.SetBackgroundColour(p["surface"])
        row = wx.BoxSizer(wx.HORIZONTAL)

        role_choice = wx.Choice(row_panel, choices=list(CREATOR_ROLES))
        role_choice.SetMinSize((self.FromDIP(74), -1))
        role_choice.SetBackgroundColour(p["surface"])
        role_choice.SetForegroundColour(p["text"])
        role_val = creator.role if creator and creator.role in CREATOR_ROLES else "author"
        role_choice.SetSelection(CREATOR_ROLES.index(role_val))
        role_choice.Bind(wx.EVT_CHOICE, self._on_field_edited)

        last_frame = _RoundedInputFrame(
            row_panel, p, value=creator.last_name if creator else "", padding=4
        )
        last_ctrl = last_frame.ctrl
        last_ctrl.SetHint("Last name")
        last_ctrl.Bind(wx.EVT_TEXT, self._on_field_edited)

        first_frame = _RoundedInputFrame(
            row_panel, p, value=creator.first_name if creator else "", padding=4
        )
        first_ctrl = first_frame.ctrl
        first_ctrl.SetHint("First name")
        first_ctrl.Bind(wx.EVT_TEXT, self._on_field_edited)

        rm_btn = _ActionChip(
            row_panel, "×", p, variant="danger", pad_x=8, pad_y=4, font_delta=0
        )
        entry = (row, role_choice, last_ctrl, first_ctrl, rm_btn)
        panel_entry = (row_panel, last_frame, first_frame)
        rm_btn.Bind(
            wx.EVT_BUTTON,
            lambda _e, target=entry, p_target=panel_entry: self._remove_creator_row(
                target, p_target
            ),
        )

        row.Add(role_choice, 0, wx.RIGHT | wx.ALIGN_CENTER_VERTICAL, 5)
        row.Add(last_frame, 1, wx.RIGHT | wx.EXPAND, 5)
        row.Add(first_frame, 1, wx.RIGHT | wx.EXPAND, 5)
        row.Add(rm_btn, 0, wx.ALIGN_CENTER_VERTICAL)
        row_panel.SetSizer(row)

        self._creator_rows.append(entry)
        self._creator_row_panels.append(panel_entry)
        self._creators_sizer.Add(row_panel, 0, wx.EXPAND | wx.BOTTOM, 5)

        if relayout:
            if not self._loading and not self._read_only:
                self._dirty = True
                self._status_label.SetLabel("Unsaved changes...")
            self._form_panel.Layout()
            self.Layout()
            self.FitInside()

    def _remove_creator_row(
        self,
        target: tuple[wx.BoxSizer, wx.Choice, wx.TextCtrl, wx.TextCtrl, _ActionChip],
        panel_target: tuple[wx.Panel, _RoundedInputFrame, _RoundedInputFrame] | None = None,
    ) -> None:
        if target not in self._creator_rows:
            return
        idx = self._creator_rows.index(target)
        self._creator_rows.pop(idx)
        row_panel: wx.Panel | None = None
        if panel_target is not None and panel_target in self._creator_row_panels:
            self._creator_row_panels.remove(panel_target)
            row_panel = panel_target[0]
        elif idx < len(self._creator_row_panels):
            row_panel, _lf, _ff = self._creator_row_panels.pop(idx)
        if row_panel is not None:
            self._creators_sizer.Detach(row_panel)
            row_panel.Destroy()
        if not self._read_only and self._current_item is not None:
            self._dirty = True
            self._status_label.SetLabel("Unsaved changes...")
        self._form_panel.Layout()
        self.Layout()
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
        self._dirty = False
        self._populate_view_card(updated)
        self._set_mode(editing=False)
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