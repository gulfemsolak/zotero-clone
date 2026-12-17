"""A card that previews a fetched item before it is added to the library."""

from __future__ import annotations

import io

import wx

from app.models import Item
from app.ui.task5.formatting import (
    BORDER,
    format_authors,
    format_identifier,
    format_source,
    format_type_note,
    make_badge,
    set_badge,
)

COVER_HEIGHT = 140
TEXT_WIDTH = 380  # long titles wrap at this width instead of widening the dialog


class PreviewCard(wx.Panel):
    """Type badge, bold title, authors, source and identifier, plus a cover for books."""

    def __init__(self, parent: wx.Window):
        super().__init__(parent, style=wx.BORDER_THEME)
        self.cover = wx.StaticBitmap(self)
        self.badge = make_badge(self, "journalArticle")
        # Grey note next to the badge when the type is only approximate.
        self.type_note = wx.StaticText(self)
        self.type_note.SetForegroundColour(
            wx.SystemSettings.GetColour(wx.SYS_COLOUR_GRAYTEXT))
        self.type_note.SetFont(self.type_note.GetFont().Smaller())
        self.title = wx.StaticText(self)
        self.title.SetFont(self.title.GetFont().Larger().Bold())
        self.authors = wx.StaticText(self)
        self.source = wx.StaticText(self)
        self.identifier = wx.StaticText(self)
        self.identifier.SetForegroundColour(
            wx.SystemSettings.GetColour(wx.SYS_COLOUR_GRAYTEXT))
        self._build_layout()

    def _build_layout(self) -> None:
        text = wx.BoxSizer(wx.VERTICAL)
        badge_row = wx.BoxSizer(wx.HORIZONTAL)
        badge_row.Add(self.badge, 0)
        badge_row.Add(self.type_note, 0, wx.LEFT | wx.ALIGN_CENTER_VERTICAL, BORDER // 2)
        text.Add(badge_row, 0, wx.BOTTOM, BORDER // 2)
        text.Add(self.title, 0, wx.EXPAND | wx.BOTTOM, BORDER // 2)
        for label in (self.authors, self.source, self.identifier):
            text.Add(label, 0, wx.BOTTOM, 2)

        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(self.cover, 0, wx.RIGHT, BORDER)
        row.Add(text, 1, wx.EXPAND)
        outer = wx.BoxSizer()
        outer.Add(row, 1, wx.EXPAND | wx.ALL, BORDER)
        self.SetSizer(outer)

    def show_item(self, item: Item, cover: bytes | None = None) -> None:
        """Fill the card with an item; `cover` is JPEG/PNG data or None.

        SetLabelText (not SetLabel) shows "&" as "&": SetLabel would treat it
        as a keyboard-shortcut marker and hide it, e.g. in "LeCun & Hinton".
        """
        set_badge(self.badge, item.item_type)
        self.type_note.SetLabelText(format_type_note(item))
        self.title.SetLabelText(item.title or "(no title)")
        self.title.Wrap(TEXT_WIDTH)
        self.authors.SetLabelText(format_authors(item))
        self.source.SetLabelText(format_source(item))
        self.identifier.SetLabelText(format_identifier(item))
        self._show_cover(cover)
        self.Layout()

    def _show_cover(self, cover: bytes | None) -> None:
        image = None
        if cover:
            # Without LogNull, broken image data makes wx pop up a modal
            # error box. A missing cover is not worth interrupting the user.
            no_log = wx.LogNull()
            image = wx.Image(io.BytesIO(cover))
            del no_log
        if image is None or not image.IsOk():
            self.cover.Hide()
            return
        # Scale to a fixed height and keep the aspect ratio of the cover.
        width = max(1, image.GetWidth() * COVER_HEIGHT // image.GetHeight())
        image = image.Scale(width, COVER_HEIGHT, wx.IMAGE_QUALITY_HIGH)
        self.cover.SetBitmap(wx.Bitmap(image))
        self.cover.Show()
