"""Right-pane UI widget for Task 3: item notes, pill tags, and collections.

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


def _default_theme_mode() -> str:
    try:
        return "dark" if wx.SystemSettings.GetAppearance().IsDark() else "light"
    except Exception:
        return "light"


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
            "primary": wx.Colour(45, 164, 126),
            "primary_soft": wx.Colour(26, 62, 51),
            "primary_text": wx.Colour(255, 255, 255),
            "danger": wx.Colour(239, 108, 101),
            "danger_soft": wx.Colour(74, 34, 34),
            "pill_bg": wx.Colour(42, 47, 51),
            "pill_hover": wx.Colour(53, 59, 64),
            "pill_border": wx.Colour(72, 79, 85),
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
        "primary_text": wx.Colour(255, 255, 255),
        "danger": wx.Colour(178, 56, 52),
        "danger_soft": wx.Colour(252, 235, 234),
        "pill_bg": wx.Colour(247, 246, 242),
        "pill_hover": wx.Colour(236, 234, 226),
        "pill_border": wx.Colour(218, 215, 206),
    }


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


class _ActionChip(wx.Panel):
    """Modern rounded button with neutral, primary, or danger variants."""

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
        super().__init__(parent)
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


class _SegmentedTabBar(wx.Panel):
    """Sleek pill-style tab bar (Notes | Tags | Collections) avoiding double native tabs."""

    def __init__(
        self,
        parent: wx.Window,
        labels: list[str],
        palette: dict[str, wx.Colour],
        on_change: Callable[[int], None],
    ) -> None:
        super().__init__(parent)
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

        # Outer segmented track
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


class _RemovableTagPill(wx.Panel):
    """Tag badge showing 'tag ×' that removes the tag when clicked."""

    def __init__(
        self,
        parent: wx.Window,
        tag: str,
        editable: bool,
        palette: dict[str, wx.Colour],
        on_remove: Callable[[str], None],
    ) -> None:
        super().__init__(parent)
        self.tag = tag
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
            border = p["pill_border"]
            fg = p["text"]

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
        self, tags: list[str], editable: bool, empty_message: str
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
        self._wrap.InformFirstDirection(wx.HORIZONTAL, max(40, w - 12), -1)
        self.FitInside()
        self.Layout()


class _SurfaceCard(wx.Panel):
    """Clean white rounded card holding each tab's content."""

    def __init__(self, parent: wx.Window, palette: dict[str, wx.Colour]) -> None:
        super().__init__(parent)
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
        self._notes: list[Note] = []
        self._active_note_index: int = -1
        self._note_dirty: bool = False
        self._collection_entries: list[tuple[int, str]] = []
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

        self.note_list = wx.ListBox(card, style=wx.LB_SINGLE | wx.BORDER_SIMPLE)
        self.note_list.SetBackgroundColour(p["surface_alt"])
        self.note_list.SetForegroundColour(p["text"])
        sizer.Add(self.note_list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 12)

        self.note_editor = wx.TextCtrl(
            card, style=wx.TE_MULTILINE | wx.BORDER_SIMPLE
        )
        self.note_editor.SetBackgroundColour(p["surface"])
        self.note_editor.SetForegroundColour(p["text"])
        sizer.Add(self.note_editor, 2, wx.EXPAND | wx.ALL, 12)

        footer = wx.BoxSizer(wx.HORIZONTAL)
        self.note_status = wx.StaticText(card, label="")
        self.note_status.SetForegroundColour(p["muted"])
        self.btn_save_note = _ActionChip(card, "Save Note", p, variant="primary")

        footer.Add(self.note_status, 1, wx.ALIGN_CENTER_VERTICAL)
        footer.Add(self.btn_save_note, 0, wx.ALIGN_CENTER_VERTICAL)
        sizer.Add(footer, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)

        card.SetSizer(sizer)
        self.book.AddPage(card, "Notes")

        self.note_list.Bind(wx.EVT_LISTBOX, self._on_note_selected)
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

        divider = wx.Panel(card, size=(-1, 1))
        divider.SetBackgroundColour(p["divider"])
        self._tags_divider = divider
        sizer.Add(divider, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 12)

        controls = wx.BoxSizer(wx.HORIZONTAL)
        self.tag_input = wx.TextCtrl(card, style=wx.TE_PROCESS_ENTER)
        self.tag_input.SetHint("+ Add tag...")
        self.btn_add_tag = _ActionChip(card, "+ Add", p, variant="primary")

        controls.Add(self.tag_input, 1, wx.EXPAND)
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
            card, label="Check collections containing this item:"
        )
        hint_font = self._cols_hint.GetFont()
        hint_font.SetPointSize(max(8, hint_font.GetPointSize() - 1))
        self._cols_hint.SetFont(hint_font)
        self._cols_hint.SetForegroundColour(p["muted"])
        sizer.Add(self._cols_hint, 0, wx.LEFT | wx.RIGHT | wx.TOP, 4)

        self.collections_checklist = wx.CheckListBox(
            card, choices=[], style=wx.BORDER_SIMPLE
        )
        self.collections_checklist.SetBackgroundColour(p["surface"])
        self.collections_checklist.SetForegroundColour(p["text"])
        sizer.Add(self.collections_checklist, 1, wx.EXPAND | wx.ALL, 12)

        card.SetSizer(sizer)
        self.book.AddPage(card, "Collections")

        self.collections_checklist.Bind(
            wx.EVT_CHECKLISTBOX, self._on_collection_toggled
        )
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
        for btn in (
            self.btn_add_note,
            self.btn_del_note,
            self.btn_save_note,
            self.btn_add_tag,
        ):
            btn.set_palette(p)

        self._tags_divider.SetBackgroundColour(p["divider"])
        self.note_list.SetBackgroundColour(p["surface_alt"])
        self.note_list.SetForegroundColour(p["text"])
        self.note_editor.SetBackgroundColour(p["surface"])
        self.note_editor.SetForegroundColour(p["text"])
        self.collections_checklist.SetBackgroundColour(p["surface"])
        self.collections_checklist.SetForegroundColour(p["text"])
        self.item_tag_cloud.set_palette(p)
        self._render_item_tags()
        self.Refresh()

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

        for widget in (
            self.btn_add_note,
            self.tag_input,
            self.btn_add_tag,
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
            self.note_status.SetLabel("Select an item to view notes.")
            self.btn_save_note.Enable(False)
            self.btn_del_note.Enable(False)
            self._render_item_tags()
            self._loading_collections = True
            try:
                self._collection_entries = []
                self.collections_checklist.Set([])
            finally:
                self._loading_collections = False
            self._update_tab_badges()
            return

        self._reload_notes(select_index=0)
        self._render_item_tags()
        self.refresh_collections()
        self._update_tab_badges()

    def _update_tab_badges(self) -> None:
        if self._current_item is None:
            self._tab_bar.set_badge(0, "Notes")
            self._tab_bar.set_badge(1, "Tags")
            self._tab_bar.set_badge(2, "Collections")
            return
        n_notes = len(self._notes)
        n_tags = len(self._current_item.tags)
        self._tab_bar.set_badge(0, f"Notes ({n_notes})" if n_notes else "Notes")
        self._tab_bar.set_badge(1, f"Tags ({n_tags})" if n_tags else "Tags")
        self._tab_bar.set_badge(2, "Collections")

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
        self.item_tag_cloud.set_tags(list(self._current_item.tags), editable, empty_msg)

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
        if self._read_only:
            self.note_status.SetLabel("Read-only (Trash)")
        elif not self._notes:
            self.note_status.SetLabel("No notes yet. Click '+ Note' to add one.")
        else:
            self.note_status.SetLabel("")
        self._update_tab_badges()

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

    def _on_note_selected(self, _event: wx.Event) -> None:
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

    def _on_note_text_changed(self, _event: wx.Event) -> None:
        if self._read_only:
            return
        if 0 <= self._active_note_index < len(self._notes):
            self._note_dirty = True
            self.note_status.SetLabel("Unsaved changes...")

    def _on_add_note(self, _event: wx.Event) -> None:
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
        idx = self.note_list.GetSelection()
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

    def _on_collection_toggled(self, _event: wx.CommandEvent) -> None:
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
        set_item_collections(self.repo, self._current_item.id, selected_ids)
        if self.on_collections_changed is not None:
            self.on_collections_changed()


if __name__ == "__main__":
    from app.db import fake_repository as demo_repo

    demo_repo.seed_sample_data()
    demo_items = demo_repo.list_items()

    app = wx.App()
    frame = wx.Frame(None, title="Task 3 Preview - Notes, Tags & Collections", size=(400, 620))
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