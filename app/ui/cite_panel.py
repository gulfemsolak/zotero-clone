"""Right-pane Cite tab: live citation styles (see bibliography.STYLES) and BibTeX citation & bibliography preview.

Pure UI wrapper over app.services.bibliography and app.services.bibtex;
does not modify database state or existing service contracts.
"""

from __future__ import annotations

from collections.abc import Callable
import re

import wx

from app.ui import theme
from app.models import Creator, Item
from app.services import bibliography, bibtex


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
            "warning": wx.Colour(240, 185, 91),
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
        "warning": wx.Colour(158, 96, 18),
        "pill_bg": wx.Colour(247, 246, 242),
        "pill_hover": wx.Colour(236, 234, 226),
        "pill_border": wx.Colour(218, 215, 206),
    }


def _primary_creators(item: Item) -> list[Creator]:
    authors = bibliography.creators_by_role(item, "author")
    if authors:
        return authors
    editors = bibliography.creators_by_role(item, "editor")
    if editors:
        return editors
    return [
        c
        for c in (getattr(item, "creators", None) or [])
        if (c.last_name or "").strip() or (c.first_name or "").strip()
    ]


def _creator_surname(creator: Creator) -> str:
    return (creator.last_name or "").strip() or (creator.first_name or "").strip()


def _short_title(item: Item) -> str:
    raw = bibliography.field_text(item, "title") or bibliography.UNTITLED
    if len(raw) <= 36:
        return raw
    trimmed = raw[:33].rsplit(" ", 1)[0].rstrip(".,:; ")
    return f"{trimmed or raw[:33]}..."


def format_apa_intext(item: Item) -> tuple[str, str]:
    """Return (parenthetical, narrative) APA 7 in-text citations for an item."""
    year, _, _ = bibliography.parse_date(bibliography.field_text(item, "date"))
    year_str = str(year) if year is not None else "n.d."

    creators = _primary_creators(item)
    if not creators:
        title = _short_title(item)
        kind = bibliography.normalize_item_type(item.item_type)
        quoted = f'"{title}"' if kind in (bibliography.JOURNAL_ARTICLE, bibliography.WEB_PAGE) else title
        return f"({quoted}, {year_str})", f"{quoted} ({year_str})"

    names = [_creator_surname(c) for c in creators]
    if len(names) == 1:
        paren_who = names[0]
        narr_who = names[0]
    elif len(names) == 2:
        paren_who = f"{names[0]} & {names[1]}"
        narr_who = f"{names[0]} and {names[1]}"
    else:
        paren_who = f"{names[0]} et al."
        narr_who = f"{names[0]} et al."

    return f"({paren_who}, {year_str})", f"{narr_who} ({year_str})"


def _extract_bibtex_keys(bib_text: str) -> list[str]:
    return re.findall(r"^@[A-Za-z]+\{([^,\s]+),", bib_text, flags=re.MULTILINE)


def _missing_citation_fields(item: Item) -> list[str]:
    missing: list[str] = []
    if not _primary_creators(item):
        missing.append("author")
    year, _, _ = bibliography.parse_date(bibliography.field_text(item, "date"))
    if year is None:
        missing.append("year")

    kind = bibliography.normalize_item_type(item.item_type)
    if kind == bibliography.JOURNAL_ARTICLE and not bibliography.field_text(item, "publication"):
        missing.append("publication")
    elif kind == bibliography.CONFERENCE_PAPER and not bibliography.field_text(item, "publication"):
        missing.append("proceedings title")
    elif kind == bibliography.BOOK_SECTION and not bibliography.field_text(item, "publication"):
        missing.append("book title")
    elif kind == bibliography.BOOK and not bibliography.field_text(item, "publisher"):
        missing.append("publisher")
    elif kind == bibliography.THESIS and not bibliography.field_text(item, "university"):
        missing.append("university")
    elif kind == bibliography.WEB_PAGE and not bibliography.field_text(item, "url"):
        missing.append("URL")
    return missing


class _SurfaceCard(wx.Panel):
    """Clean white rounded card matching the rest of the right pane."""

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
    """Modern rounded action button with primary, soft, or neutral style."""

    def __init__(
        self,
        parent: wx.Window,
        label: str,
        palette: dict[str, wx.Colour],
        *,
        variant: str = "neutral",
        pad_x: int = 11,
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
        if variant in ("primary", "soft"):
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


class _StyleSegmentedControl(wx.Panel):
    """Compact segmented switcher for the citation styles and BibTeX."""

    def __init__(
        self,
        parent: wx.Window,
        options: list[tuple[str, str]],
        palette: dict[str, wx.Colour],
        on_change: Callable[[str], None],
    ) -> None:
        super().__init__(parent, style=wx.FULL_REPAINT_ON_RESIZE)
        self._options = list(options)
        self._palette = palette
        self._on_change = on_change
        self._active = 0
        self._hovered = -1

        font = self.GetFont()
        font.SetPointSize(max(8, font.GetPointSize() - 1))
        self.SetFont(font)
        self.SetMinSize((self.FromDIP(280), self.FromDIP(30)))
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.SetCursor(wx.Cursor(wx.CURSOR_HAND))

        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_MOTION, self._on_motion)
        self.Bind(wx.EVT_LEAVE_WINDOW, self._on_leave)
        self.Bind(wx.EVT_LEFT_UP, self._on_click)

    def set_palette(self, palette: dict[str, wx.Colour]) -> None:
        self._palette = palette
        self.Refresh()

    def get_value(self) -> str:
        return self._options[self._active][0]

    def _hit_index(self, x: int) -> int:
        w = max(1, self.GetClientSize().width)
        seg_w = w / max(1, len(self._options))
        idx = int(x / seg_w)
        return max(0, min(len(self._options) - 1, idx))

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
            self._on_change(self._options[idx][0])

    def _on_paint(self, _event: wx.PaintEvent) -> None:
        dc = wx.AutoBufferedPaintDC(self)
        p = self._palette
        w, h = self.GetClientSize()

        dc.SetBackground(wx.Brush(p["surface"]))
        dc.Clear()

        gc = wx.GraphicsContext.Create(dc)
        if gc is None:
            return

        gc.SetPen(wx.Pen(p["border"], 1))
        gc.SetBrush(wx.Brush(p["surface_alt"]))
        gc.DrawRoundedRectangle(0.5, 0.5, max(1, w - 1), max(1, h - 1), 7)

        n = max(1, len(self._options))
        pad = 2.5
        seg_w = (w - pad * 2) / n
        sh = max(1.0, h - pad * 2)

        base_font = self.GetFont()
        bold_font = base_font.Bold()

        for idx, (_key, label) in enumerate(self._options):
            sx = pad + idx * seg_w
            if idx == self._active:
                gc.SetPen(wx.Pen(p["primary"], 1))
                gc.SetBrush(wx.Brush(p["primary"]))
                gc.DrawRoundedRectangle(sx, pad, seg_w, sh, 5)
                gc.SetFont(bold_font, p["primary_text"])
            elif idx == self._hovered:
                gc.SetPen(wx.TRANSPARENT_PEN)
                gc.SetBrush(wx.Brush(p["pill_hover"]))
                gc.DrawRoundedRectangle(sx, pad, seg_w, sh, 5)
                gc.SetFont(base_font, p["text"])
            else:
                gc.SetFont(base_font, p["muted"])

            tw, th = gc.GetTextExtent(label)
            gc.DrawText(label, sx + (seg_w - tw) / 2.0, pad + (sh - th) / 2.0)

        del gc


class _RoundedReadOnlyBox(wx.Panel):
    """Rounded container holding a selectable read-only wx.TextCtrl."""

    def __init__(
        self,
        parent: wx.Window,
        palette: dict[str, wx.Colour],
        *,
        multiline: bool = False,
        min_height: int = -1,
        padding: int = 8,
        radius: int = 8,
    ) -> None:
        super().__init__(parent, style=wx.TAB_TRAVERSAL | wx.FULL_REPAINT_ON_RESIZE)
        self._palette = palette
        self._radius = radius
        self._base_font = self.GetFont()
        self._mono_font = wx.Font(
            max(8, self._base_font.GetPointSize() - 1),
            wx.FONTFAMILY_TELETYPE,
            wx.FONTSTYLE_NORMAL,
            wx.FONTWEIGHT_NORMAL,
        )

        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        style = wx.BORDER_NONE | wx.TE_READONLY
        if multiline:
            style |= wx.TE_MULTILINE
        self.ctrl = wx.TextCtrl(self, style=style)
        if min_height > 0:
            self.SetMinSize((-1, min_height))
        self._apply_colors()

        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.ctrl, 1, wx.EXPAND | wx.ALL, padding)
        self.SetSizer(sizer)
        self.Bind(wx.EVT_PAINT, self._on_paint)

    def set_palette(self, palette: dict[str, wx.Colour]) -> None:
        self._palette = palette
        self._apply_colors()
        self.Refresh()

    def set_monospace(self, enabled: bool) -> None:
        self.ctrl.SetFont(self._mono_font if enabled else self._base_font)

    def set_value(self, text: str) -> None:
        self.ctrl.ChangeValue(text)

    def get_value(self) -> str:
        return self.ctrl.GetValue()

    def _apply_colors(self) -> None:
        p = self._palette
        self.ctrl.SetBackgroundColour(p["surface_alt"])
        self.ctrl.SetForegroundColour(p["text"])
        # GTK and macOS keep the colours a text had when it was written, so
        # after a theme change the old text would keep the old background.
        self.ctrl.SetDefaultStyle(wx.TextAttr(p["text"], p["surface_alt"]))
        text = self.ctrl.GetValue()
        if text:
            self.ctrl.ChangeValue("")
            self.ctrl.ChangeValue(text)
        self.ctrl.Refresh()

    def _on_paint(self, _event: wx.PaintEvent) -> None:
        dc = wx.AutoBufferedPaintDC(self)
        p = self._palette
        w, h = self.GetClientSize()

        dc.SetBackground(wx.Brush(p["surface"]))
        dc.Clear()

        gc = wx.GraphicsContext.Create(dc)
        if gc is not None:
            gc.SetPen(wx.Pen(p["border"], 1))
            gc.SetBrush(wx.Brush(p["surface_alt"]))
            gc.DrawRoundedRectangle(
                0.5, 0.5, max(1, w - 1), max(1, h - 1), self._radius
            )
            del gc
        else:
            dc.SetPen(wx.Pen(p["border"], 1))
            dc.SetBrush(wx.Brush(p["surface_alt"]))
            dc.DrawRoundedRectangle(0, 0, w, h, self._radius)


class CitePanel(wx.ScrolledWindow):
    """Scrollable right-pane panel for live APA 7, IEEE, and BibTeX citation copying."""

    def __init__(
        self,
        parent: wx.Window,
        on_copied: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(parent, style=wx.VSCROLL | wx.BORDER_NONE)
        self.on_copied = on_copied
        self._theme_mode: str = _default_theme_mode()
        self._palette = _get_palette(self._theme_mode)

        self._items: list[Item] = []
        self._in_trash: bool = False
        self._style: str = "apa"
        self._reset_timers: dict[int, wx.CallLater] = {}

        self.SetBackgroundColour(self._palette["bg"])
        self.SetScrollRate(0, 12)
        self._build_ui()
        self.Bind(wx.EVT_WINDOW_DESTROY, self._on_destroy)
        self.set_items([])

    def _build_ui(self) -> None:
        p = self._palette
        self._root = wx.BoxSizer(wx.VERTICAL)

        # 1) Empty placeholder card
        self._empty_card = _SurfaceCard(self, p)
        empty_sizer = wx.BoxSizer(wx.VERTICAL)
        self._empty_label = wx.StaticText(
            self._empty_card,
            label="Select one or more items to preview and copy citations or BibTeX.",
        )
        self._empty_label.SetForegroundColour(p["muted"])
        self._empty_label.Wrap(self.FromDIP(260))
        empty_sizer.Add(self._empty_label, 0, wx.ALL, 16)
        self._empty_card.SetSizer(empty_sizer)
        self._root.Add(self._empty_card, 0, wx.EXPAND | wx.ALL, 10)

        # 2) Main citation preview card
        self._card = _SurfaceCard(self, p)
        card_sizer = wx.BoxSizer(wx.VERTICAL)

        # Header + style toggle
        header_row = wx.BoxSizer(wx.HORIZONTAL)
        self._title_lbl = wx.StaticText(self._card, label="Citation")
        title_font = self._title_lbl.GetFont().Bold()
        title_font.SetPointSize(title_font.GetPointSize() + 1)
        self._title_lbl.SetFont(title_font)
        self._title_lbl.SetForegroundColour(p["text"])

        self._style_toggle = _StyleSegmentedControl(
            self._card,
            [(key, name.split()[0]) for key, name in bibliography.STYLES.items()]
            + [("bibtex", "BibTeX")],
            p,
            on_change=self._on_style_changed,
        )
        header_row.Add(self._title_lbl, 1, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        card_sizer.Add(header_row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 14)
        card_sizer.Add(self._style_toggle, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 14)

        self._div1 = wx.Panel(self._card, size=(-1, 1))
        self._div1.SetBackgroundColour(p["divider"])
        card_sizer.Add(self._div1, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP | wx.BOTTOM, 12)

        # Reference / Bibliography block
        ref_header = wx.BoxSizer(wx.HORIZONTAL)
        self._ref_label = wx.StaticText(self._card, label="Reference")
        self._ref_label.SetFont(self._ref_label.GetFont().Bold())
        self._ref_label.SetForegroundColour(p["text"])
        self._btn_copy_ref = _ActionChip(
            self._card, "Copy Reference", p, variant="primary", pad_x=11, pad_y=4
        )
        self._btn_copy_ref.Bind(wx.EVT_BUTTON, self._on_copy_reference)
        ref_header.Add(self._ref_label, 1, wx.ALIGN_CENTER_VERTICAL)
        ref_header.Add(self._btn_copy_ref, 0, wx.ALIGN_CENTER_VERTICAL)
        card_sizer.Add(ref_header, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 14)

        self._ref_box = _RoundedReadOnlyBox(
            self._card, p, multiline=True, min_height=self.FromDIP(120), padding=9
        )
        card_sizer.Add(
            self._ref_box, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 10
        )

        # In-text / LaTeX block (collapsible)
        self._intext_panel = wx.Panel(self._card)
        self._intext_panel.SetBackgroundColour(p["surface"])
        intext_sizer = wx.BoxSizer(wx.VERTICAL)

        self._div2 = wx.Panel(self._intext_panel, size=(-1, 1))
        self._div2.SetBackgroundColour(p["divider"])
        intext_sizer.Add(self._div2, 0, wx.EXPAND | wx.TOP | wx.BOTTOM, 12)

        self._intext_heading = wx.StaticText(self._intext_panel, label="In-Text Citation")
        self._intext_heading.SetFont(self._intext_heading.GetFont().Bold())
        self._intext_heading.SetForegroundColour(p["text"])
        intext_sizer.Add(self._intext_heading, 0, wx.BOTTOM, 8)

        # Primary in-text row
        self._inline1_caption = wx.StaticText(self._intext_panel, label="Parenthetical")
        cap_font = self._inline1_caption.GetFont()
        cap_font.SetPointSize(max(8, cap_font.GetPointSize() - 1))
        self._inline1_caption.SetFont(cap_font)
        self._inline1_caption.SetForegroundColour(p["muted"])
        intext_sizer.Add(self._inline1_caption, 0, wx.BOTTOM, 4)

        row1 = wx.BoxSizer(wx.HORIZONTAL)
        self._inline1_box = _RoundedReadOnlyBox(
            self._intext_panel, p, multiline=False, min_height=self.FromDIP(30), padding=6
        )
        self._btn_copy_inline1 = _ActionChip(
            self._intext_panel, "Copy", p, variant="soft", pad_x=11, pad_y=5
        )
        self._btn_copy_inline1.Bind(wx.EVT_BUTTON, self._on_copy_inline1)
        row1.Add(self._inline1_box, 1, wx.EXPAND)
        row1.Add(self._btn_copy_inline1, 0, wx.LEFT | wx.ALIGN_CENTER_VERTICAL, 6)
        intext_sizer.Add(row1, 0, wx.EXPAND | wx.BOTTOM, 8)

        # Secondary in-text row (Narrative for APA 7)
        self._inline2_container = wx.Panel(self._intext_panel)
        self._inline2_container.SetBackgroundColour(p["surface"])
        inline2_sizer = wx.BoxSizer(wx.VERTICAL)

        self._inline2_caption = wx.StaticText(
            self._inline2_container, label="Narrative (in sentence)"
        )
        self._inline2_caption.SetFont(cap_font)
        self._inline2_caption.SetForegroundColour(p["muted"])
        inline2_sizer.Add(self._inline2_caption, 0, wx.BOTTOM, 4)

        row2 = wx.BoxSizer(wx.HORIZONTAL)
        self._inline2_box = _RoundedReadOnlyBox(
            self._inline2_container,
            p,
            multiline=False,
            min_height=self.FromDIP(30),
            padding=6,
        )
        self._btn_copy_inline2 = _ActionChip(
            self._inline2_container, "Copy", p, variant="soft", pad_x=11, pad_y=5
        )
        self._btn_copy_inline2.Bind(wx.EVT_BUTTON, self._on_copy_inline2)
        row2.Add(self._inline2_box, 1, wx.EXPAND)
        row2.Add(self._btn_copy_inline2, 0, wx.LEFT | wx.ALIGN_CENTER_VERTICAL, 6)
        inline2_sizer.Add(row2, 0, wx.EXPAND)
        self._inline2_container.SetSizer(inline2_sizer)
        intext_sizer.Add(self._inline2_container, 0, wx.EXPAND | wx.BOTTOM, 4)

        self._intext_hint = wx.StaticText(self._intext_panel, label="")
        self._intext_hint.SetFont(cap_font)
        self._intext_hint.SetForegroundColour(p["muted"])
        intext_sizer.Add(self._intext_hint, 0, wx.TOP, 2)

        self._intext_panel.SetSizer(intext_sizer)
        card_sizer.Add(self._intext_panel, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 14)

        # Metadata completeness footer
        self._health_panel = wx.Panel(self._card)
        self._health_panel.SetBackgroundColour(p["surface"])
        health_sizer = wx.BoxSizer(wx.VERTICAL)

        self._div3 = wx.Panel(self._health_panel, size=(-1, 1))
        self._div3.SetBackgroundColour(p["divider"])
        health_sizer.Add(self._div3, 0, wx.EXPAND | wx.TOP | wx.BOTTOM, 10)

        self._health_label = wx.StaticText(self._health_panel, label="")
        self._health_label.SetFont(cap_font)
        health_sizer.Add(self._health_label, 0, wx.EXPAND)
        self._health_panel.SetSizer(health_sizer)
        card_sizer.Add(self._health_panel, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 14)

        card_sizer.AddSpacer(14)
        self._card.SetSizer(card_sizer)
        self._root.Add(self._card, 0, wx.EXPAND | wx.ALL, 10)

        self.SetSizer(self._root)

    # --- Public API --------------------------------------------------------

    def set_item(self, item: Item | None, read_only: bool = False) -> None:
        """Convenience single-item setter matching ItemFormPanel & NotesPanel."""
        self.set_items([item] if item is not None else [], in_trash=read_only)

    def set_items(self, items: list[Item], in_trash: bool = False) -> None:
        """Update citation preview for zero, one, or multiple selected items."""
        self._items = [it for it in items if it is not None]
        self._in_trash = in_trash
        self._refresh_preview()

    def apply_theme(self, mode: str = "light") -> None:
        """Switch between 'light' and 'dark' palettes cleanly."""
        self._theme_mode = mode
        p = _get_palette(mode)
        self._palette = p

        self.SetBackgroundColour(p["bg"])
        self._empty_card.set_palette(p)
        self._empty_label.SetForegroundColour(p["muted"])

        self._card.set_palette(p)
        self._title_lbl.SetForegroundColour(p["text"])
        self._style_toggle.set_palette(p)
        self._ref_label.SetForegroundColour(p["text"])
        self._btn_copy_ref.set_palette(p)
        self._ref_box.set_palette(p)

        self._intext_panel.SetBackgroundColour(p["surface"])
        self._intext_heading.SetForegroundColour(p["text"])
        self._inline1_caption.SetForegroundColour(p["muted"])
        self._inline1_box.set_palette(p)
        self._btn_copy_inline1.set_palette(p)

        self._inline2_container.SetBackgroundColour(p["surface"])
        self._inline2_caption.SetForegroundColour(p["muted"])
        self._inline2_box.set_palette(p)
        self._btn_copy_inline2.set_palette(p)
        self._intext_hint.SetForegroundColour(p["muted"])

        self._health_panel.SetBackgroundColour(p["surface"])
        for div in (self._div1, self._div2, self._div3):
            div.SetBackgroundColour(p["divider"])

        self._refresh_preview()
        self.Refresh()

    # --- Preview rendering -------------------------------------------------

    def _on_style_changed(self, style: str) -> None:
        self._style = style
        self._refresh_preview()

    def _refresh_preview(self) -> None:
        self.Freeze()
        try:
            if not self._items:
                self._empty_card.Show()
                self._card.Hide()
                self.Layout()
                self.FitInside()
                return

            self._empty_card.Hide()
            self._card.Show()

            count = len(self._items)
            is_multi = count > 1
            style = self._style
            p = self._palette

            if is_multi:
                self._title_lbl.SetLabel(f"Bibliography ({count})")
                self._btn_copy_ref.SetLabel(
                    "Copy BibTeX" if style == "bibtex" else "Copy Bibliography"
                )
            else:
                self._title_lbl.SetLabel("Citation")
                self._btn_copy_ref.SetLabel(
                    "Copy BibTeX" if style == "bibtex" else "Copy Reference"
                )

            # Main formatted text
            if style == "bibtex":
                formatted = bibtex.export_bibtex(self._items).strip()
                self._ref_label.SetLabel("BibTeX Entries" if is_multi else "BibTeX Entry")
                self._ref_box.set_monospace(True)
                self._ref_box.SetMinSize((-1, self.FromDIP(185)))
            else:
                name = bibliography.STYLES[style]
                if is_multi:
                    formatted = bibliography.format_bibliography(self._items, style)
                    self._ref_label.SetLabel(f"{name} Bibliography")
                    self._ref_box.SetMinSize((-1, self.FromDIP(185)))
                else:
                    formatted = bibliography.format_reference(self._items[0], style)
                    self._ref_label.SetLabel(f"{name} Reference")
                    self._ref_box.SetMinSize((-1, self.FromDIP(120)))
                self._ref_box.set_monospace(False)

            self._ref_box.set_value(formatted)

            # In-text / LaTeX section
            if style == "bibtex":
                keys = _extract_bibtex_keys(formatted)
                cite_cmd = f"\\cite{{{', '.join(keys)}}}" if keys else ""
                self._intext_panel.Show(bool(cite_cmd))
                self._intext_heading.SetLabel("LaTeX Command")
                self._inline1_caption.SetLabel("Insert in .tex document")
                self._inline1_box.set_monospace(True)
                self._inline1_box.set_value(cite_cmd)
                self._inline2_container.Hide()
                self._intext_hint.SetLabel("")
                self._intext_hint.Hide()
            elif not is_multi and style != "ieee":
                if style == "apa":
                    paren, narr = format_apa_intext(self._items[0])
                else:
                    paren, narr = bibliography.format_intext(self._items[0], style)
                self._intext_panel.Show(True)
                self._intext_heading.SetLabel("In-Text Citation")
                self._inline1_caption.SetLabel("Parenthetical")
                self._inline1_box.set_monospace(False)
                self._inline1_box.set_value(paren)
                self._inline2_caption.SetLabel("Narrative (in sentence)")
                self._inline2_box.set_monospace(False)
                self._inline2_box.set_value(narr)
                self._inline2_container.Show(True)
                # MLA names the page instead of the year.
                self._intext_hint.SetLabel(
                    "Add the page number: (Smith 12)." if style == "mla" else "")
                self._intext_hint.Show(style == "mla")
            elif not is_multi:  # ieee
                self._intext_panel.Show(True)
                self._intext_heading.SetLabel("In-Text Citation")
                self._inline1_caption.SetLabel("Numeric marker")
                self._inline1_box.set_monospace(False)
                self._inline1_box.set_value("[1]")
                self._inline2_container.Hide()
                self._intext_hint.SetLabel(
                    "Replace [1] with the source's order number in your paper."
                )
                self._intext_hint.Show(True)
            else:
                self._intext_panel.Hide()

            # Completeness footer (single item)
            if not is_multi:
                missing = _missing_citation_fields(self._items[0])
                if missing:
                    fields_str = ", ".join(missing)
                    self._health_label.SetLabel(
                        f"Missing {fields_str} — update in Info tab for a complete citation."
                    )
                    self._health_label.SetForegroundColour(p["warning"])
                else:
                    self._health_label.SetLabel("✓ Complete citation metadata")
                    self._health_label.SetForegroundColour(p["primary"])
                self._health_panel.Show(True)
            else:
                self._health_panel.Hide()

            self._card.Layout()
            self.Layout()
            self.FitInside()
        finally:
            self.Thaw()

    # --- Clipboard helpers -------------------------------------------------

    def _copy_with_feedback(
        self,
        text: str,
        button: _ActionChip,
        default_label: str,
        status_msg: str,
    ) -> None:
        if not text:
            return
        copied = False
        if wx.TheClipboard.Open():
            try:
                wx.TheClipboard.SetData(wx.TextDataObject(text))
                copied = True
            finally:
                wx.TheClipboard.Close()

        if not copied:
            if self.on_copied is not None:
                self.on_copied("Could not open clipboard. Please try again.")
            return

        if self.on_copied is not None:
            self.on_copied(status_msg)

        btn_id = button.GetId()
        old_timer = self._reset_timers.pop(btn_id, None)
        if old_timer is not None and old_timer.IsRunning():
            old_timer.Stop()

        button.SetLabel("Copied ✓")

        def _restore() -> None:
            self._reset_timers.pop(btn_id, None)
            if self and button:
                button.SetLabel(default_label)

        self._reset_timers[btn_id] = wx.CallLater(1400, _restore)

    def _on_copy_reference(self, _event: wx.Event) -> None:
        is_multi = len(self._items) > 1
        if self._style == "bibtex":
            default_label = "Copy BibTeX"
            kind = "BibTeX"
        elif is_multi:
            default_label = "Copy Bibliography"
            kind = f"{self._style.upper()} bibliography"
        else:
            default_label = "Copy Reference"
            kind = f"{self._style.upper()} reference"

        self._copy_with_feedback(
            self._ref_box.get_value(),
            self._btn_copy_ref,
            default_label,
            f"Copied {kind} to clipboard.",
        )

    def _on_copy_inline1(self, _event: wx.Event) -> None:
        label = "LaTeX \\cite command" if self._style == "bibtex" else f"{self._style.upper()} in-text citation"
        self._copy_with_feedback(
            self._inline1_box.get_value(),
            self._btn_copy_inline1,
            "Copy",
            f"Copied {label} to clipboard.",
        )

    def _on_copy_inline2(self, _event: wx.Event) -> None:
        self._copy_with_feedback(
            self._inline2_box.get_value(),
            self._btn_copy_inline2,
            "Copy",
            f"Copied {self._style.upper()} narrative citation to clipboard.",
        )

    def _on_destroy(self, event: wx.WindowDestroyEvent) -> None:
        if event.GetEventObject() is self:
            for timer in list(self._reset_timers.values()):
                if timer.IsRunning():
                    timer.Stop()
            self._reset_timers.clear()
        event.Skip()


if __name__ == "__main__":
    from app.db import fake_repository as demo_repo

    demo_repo.seed_sample_data()
    demo_items = demo_repo.list_items()

    app = wx.App()
    frame = wx.Frame(None, title="Cite Panel Preview", size=(420, 620))
    panel = CitePanel(frame, on_copied=lambda msg: print(f"[Clipboard] {msg}"))
    panel.set_items([demo_items[0]])
    frame.Show()
    app.MainLoop()